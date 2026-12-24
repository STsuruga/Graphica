"""橋渡し(graphica/ai/bridge.py)からの依頼を受け、許可を確かめてから、前に出ているタブで行う。

1つの接続で1行の JSON を受け取り、1行で返す: {"token", "tool", "arguments", "client"} → {"result", "image"} か {"error"}。
AI がだまされて頼んできても困らないよう、公開範囲を広げる決定は必ずここで利用者に聞く。
"""
import hmac
import json
import logging
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from graphica.ai import tools
from graphica.ai.link_file import new_link_info, read_link_info, remove_link_info, write_link_info
from graphica.core.i18n import tr
from graphica.gui import app_settings
from graphica.gui import ai_link
from graphica.gui.ai_link import operations
from graphica.gui.ai_link.notice import AiNotice
from graphica.gui.ai_link.operations import AiRequestError

logger = logging.getLogger(__name__)

MAX_REQUEST_BYTES = 1_000_000
MAX_CLIENT_NAME = 40
_PROBE_TIMEOUT_MS = 300
TAKEOVER_INTERVAL_MS = 15_000
# 「今回だけ」の許可は、橋渡しが待ちきれずに切ったあとの呼び直しにも使えるように、少しの間だけ残す
ONCE_SECONDS = 120
# 断られた直後に AI が繰り返し頼んでも、画面を出し直さない
DECLINED_SECONDS = 30

BUSY = ("Graphica is busy: a dialog or menu is open, or the user is dragging. Nothing was changed. "
        "Ask the user to finish that, then try again.")
WAITING = "Graphica is already asking the user for permission. Ask the user to answer in the Graphica window."
DECLINED = "The user declined to show the graph image. Do not ask again unless the user tells you to."
WRONG_TAB = ("That tab is not in front any more. Nothing was changed. Call get_overview to see what is in front now, "
             "and check with the user if it is not what you expected.")

_ARGUMENTS = {
    tools.GET_OVERVIEW: set(),
    tools.GET_LOOK: {"tab_id", "graph"},
    tools.CHANGE_LOOK: {"tab_id", "graphs", "datasets"},
    tools.GET_GRAPH_IMAGE: {"tab_id"},
    tools.UNDO_LAST_AI_CHANGE: {"tab_id"},
}


class ImagePermission:
    """グラフの画像を見せてよいか。文書(タブに開いているプロジェクト)ごとに覚え、アプリを閉じると忘れる。"""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._documents = set()
        self._once = {}
        self._declined = {}

    def allowed(self, document_id):
        return document_id in self._documents or self._once.get(document_id, 0) > self._clock()

    def use(self, document_id):
        """画像を1回渡した。「今回だけ」の許可はここで消える。"""
        self._once.pop(document_id, None)

    def recently_declined(self, document_id):
        return self._declined.get(document_id, 0) > self._clock()

    def allow_document(self, document_id):
        self._documents.add(document_id)

    def allow_once(self, document_id):
        self._once[document_id] = self._clock() + ONCE_SECONDS

    def decline(self, document_id):
        self._declined[document_id] = self._clock() + DECLINED_SECONDS

    def forget(self):
        self._documents.clear()
        self._once.clear()
        self._declined.clear()


class AiLinkServer(QObject):
    """MainAppWindow が1つ持つ。設定がオンの間だけ受け口を開く。"""

    active_changed = Signal(bool)

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._settings = app_settings.open_settings()
        self._server = None
        self._info = None
        self._buffers = {}
        self._running = False
        self._dialog = None
        self.permission = ImagePermission()
        self.notice = AiNotice(window)
        self.notice.undo_requested.connect(self._on_notice_undo)
        # 文書ごとの、AI の変更を当てた直後の Undo の位置。利用者が何かしたら消える
        self._own_changes = {}
        window.undo_group.indexChanged.connect(self._on_undo_moved)
        # 先に起動した Graphica が受け付けている間は、終わったら代わるために見に行く
        self._takeover_timer = QTimer(self)
        self._takeover_timer.setInterval(TAKEOVER_INTERVAL_MS)
        self._takeover_timer.timeout.connect(self.refresh_from_settings)

    # --- 開く・閉じる ---

    def is_active(self):
        return self._server is not None

    def refresh_from_settings(self):
        """設定(オン・オフと公開範囲)に合わせる。オフにしたときは、そのタブだけの許可も忘れる。"""
        if ai_link.AVAILABLE and app_settings.AI_LINK_ENABLED.read(self._settings):
            if not self.is_active():
                self._start()
        else:
            self.stop()

    def _start(self):
        if self._another_graphica_is_listening():
            if not self._takeover_timer.isActive():
                logger.info("AI 連携は、先に起動した Graphica が受け付けています")
                self._takeover_timer.start()
            return
        self._takeover_timer.stop()
        info = new_link_info()
        server = QLocalServer(self)
        # 同じ PC の別の利用者からはつなげない
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        server.newConnection.connect(self._on_new_connection)
        if not server.listen(info.name):
            logger.warning("AI 連携の受け口を開けませんでした: %s", server.errorString())
            server.deleteLater()
            return
        try:
            write_link_info(info)
        except OSError:
            logger.warning("AI 連携の情報を書けませんでした", exc_info=True)
            server.close()
            server.deleteLater()
            return
        self._server, self._info = server, info
        self.active_changed.emit(True)

    def stop(self):
        self._takeover_timer.stop()
        if self._dialog is not None:
            self._dialog.reject()
        self.permission.forget()
        if self._server is None:
            return
        for socket in list(self._buffers):
            socket.abort()
        self._server.close()
        self._server.deleteLater()
        remove_link_info(self._info)
        self._server = self._info = None
        self.active_changed.emit(False)

    @staticmethod
    def _another_graphica_is_listening():
        info = read_link_info()
        if info is None:
            return False
        socket = QLocalSocket()
        socket.connectToServer(info.name)
        listening = socket.waitForConnected(_PROBE_TIMEOUT_MS)
        socket.abort()
        return listening

    # --- 通信 ---

    def _on_new_connection(self):
        while self._server is not None and self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            self._buffers[socket] = b""
            socket.readyRead.connect(self._on_ready_read)
            socket.disconnected.connect(self._on_disconnected)
            # つながった時点で届いていた分には readyRead が来ないことがある
            if socket.bytesAvailable():
                self._read(socket)

    def _on_ready_read(self):
        socket = self.sender()
        if socket is not None:
            self._read(socket)

    def _on_disconnected(self):
        socket = self.sender()
        if socket is not None:
            self._buffers.pop(socket, None)
            socket.deleteLater()

    def _read(self, socket):
        if socket not in self._buffers:
            return
        data = self._buffers[socket] + socket.readAll().data()
        if len(data) > MAX_REQUEST_BYTES:
            socket.abort()
            return
        self._buffers[socket] = data
        if b"\n" in data:
            self._buffers[socket] = b""
            self._handle(socket, data.split(b"\n", 1)[0])

    def _reply(self, socket, answer):
        """渡せたか。利用者の返事を待つ間に橋渡しが時間切れで切っていれば False。"""
        if socket not in self._buffers:
            return False
        socket.write(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
        socket.flush()
        return True

    def _handle(self, socket, line):
        try:
            request = json.loads(line.decode("utf-8"))
            token, tool, arguments = request["token"], request["tool"], request["arguments"]
            client = request.get("client", "")
        except (ValueError, KeyError, TypeError, AttributeError):
            socket.abort()
            return
        if not isinstance(token, str) or not hmac.compare_digest(token.encode(), self._info.token.encode()):
            logger.warning("AI 連携: 合言葉の違う依頼を断りました")
            socket.abort()
            return
        client = " ".join(client.split())[:MAX_CLIENT_NAME] if isinstance(client, str) else ""
        self.run(tool, arguments, client, lambda answer: self._reply(socket, answer))

    # --- 依頼 ---

    def run(self, tool, arguments, client, reply):
        """依頼を行い、結果を reply に渡す(利用者の返事を待つときは後から渡す)。reply は渡せたかを返す。"""
        if self._running:
            reply({"error": BUSY})
            return
        self._running = True
        try:
            answer = self._run(tool, arguments, client, reply)
        except AiRequestError as e:
            answer = {"error": str(e)}
        except Exception:  # 通信の境界。ここで抜けると AI が返事を待ち続ける
            logger.exception("AI 連携: %s に失敗しました", tool)
            answer = {"error": "Graphica failed to do this. The details are in Graphica's log file."}
        finally:
            self._running = False
        if answer is not None:
            reply(answer)

    def _run(self, tool, arguments, client, reply):
        allowed_names = _ARGUMENTS.get(tool) if isinstance(tool, str) else None
        if allowed_names is None:
            raise AiRequestError("Unknown tool.")
        if not isinstance(arguments, dict) or set(arguments) - allowed_names:
            raise AiRequestError("Unknown arguments.")
        logger.info("AI 連携: %s(%s)", tool, client)
        tab = self._window.tab_widget.currentWidget()
        if tab is None:
            raise AiRequestError("No tab is open.")
        if tool == tools.GET_OVERVIEW:
            return {"result": operations.overview(tab, self._window.tab_widget.count(), self._image_allowed(tab))}
        if arguments.get("tab_id") != tab.document_id:
            raise AiRequestError(WRONG_TAB)
        if tool == tools.GET_LOOK:
            return {"result": operations.look(tab, arguments.get("graph"))}
        if self._dialog is not None:
            raise AiRequestError(WAITING)
        if self._user_is_busy():
            raise AiRequestError(BUSY)
        if tool == tools.CHANGE_LOOK:
            return self._change_look(tab, arguments, client)
        if tool == tools.UNDO_LAST_AI_CHANGE:
            if not self._undo_own_change(tab):
                raise AiRequestError("There is no AI change to undo, or the user has changed something since.")
            return {"result": {"undone": True}}
        return self._graph_image(tab, client, reply)

    @staticmethod
    def _user_is_busy():
        return (QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None
                or QApplication.mouseButtons() != Qt.MouseButton.NoButton)

    # --- 見た目の変更と、その取り消し ---

    def _change_look(self, tab, arguments, client):
        changed = operations.change_look(tab, arguments.get("graphs"), arguments.get("datasets"),
                                         tr("AI: 見た目の変更"))
        if not changed:
            return {"result": {"changed": False, "note": "The settings already had these values."}}
        self._own_changes.setdefault(tab.document_id, []).append(tab.undo_stack.index())
        who = tr("AI({name})").format(name=client) if client else "AI"
        self.notice.show_change(tr("{who} が見た目を変えました").format(who=who), tab.document_id)
        return {"result": {"changed": True, "note": "The user can undo this as one step."}}

    def _on_undo_moved(self, *_args):
        """AI の依頼の外で Undo の位置が動いた = 利用者が何かした。もう AI からは戻させない。

        タブを切り替えただけでも届くので、位置が変わったかで見分ける。
        """
        tab = self._window.tab_widget.currentWidget()
        if self._running or tab is None:
            return
        own = self._own_changes.get(tab.document_id)
        if own and tab.undo_stack.index() != own[-1]:
            del self._own_changes[tab.document_id]
            self.notice.hide()

    def _undo_own_change(self, tab):
        own = self._own_changes.get(tab.document_id)
        if not own or tab.undo_stack.index() != own[-1]:
            return False
        own.pop()
        was_running, self._running = self._running, True
        try:
            tab.undo_stack.undo()
        finally:
            self._running = was_running
        self.notice.hide()
        return True

    def _on_notice_undo(self):
        tab = self._window.tab_widget.currentWidget()
        if tab is not None and tab.document_id == self.notice.document_id:
            self._undo_own_change(tab)
        self.notice.hide()

    def on_current_tab_changed(self):
        self.notice.hide()

    # --- 画像と許可 ---

    def _image_allowed(self, tab):
        return (app_settings.AI_SCOPE.read(self._settings) == app_settings.AI_SCOPE_IMAGE
                or self.permission.allowed(tab.document_id))

    def _graph_image(self, tab, client, reply):
        if self._image_allowed(tab):
            return self._image_answer(tab)
        if self.permission.recently_declined(tab.document_id):
            raise AiRequestError(DECLINED)
        self._ask_for_image(tab, client, reply)
        return None

    def _image_answer(self, tab):
        image = operations.graph_image(tab)
        self.permission.use(tab.document_id)
        return {"result": {"graphs": len(tab.canvas.all_axes)}, "image": image}

    def _ask_for_image(self, tab, client, reply):
        from graphica.gui.dialogs import AiPermissionDialog
        dialog = AiPermissionDialog(client, tab.document_title(), parent=self._window)
        document_id = tab.document_id
        self._dialog = dialog

        def finished(_result):
            self._dialog = None
            dialog.deleteLater()
            if dialog.choice == AiPermissionDialog.ONCE:
                self.permission.allow_once(document_id)
            elif dialog.choice == AiPermissionDialog.DOCUMENT:
                self.permission.allow_document(document_id)
            else:
                self.permission.decline(document_id)
                reply({"error": DECLINED})
                return
            if self._window.tab_widget.currentWidget() is not tab or tab.document_id != document_id:
                reply({"error": WRONG_TAB})
                return
            try:
                answer = self._image_answer(tab)
            except Exception:  # Qt のシグナルの境界。返事を必ず返す
                logger.exception("AI 連携: 画像の作成に失敗しました")
                answer = {"error": "Graphica could not make the image."}
            if not reply(answer) and dialog.choice == AiPermissionDialog.ONCE:
                # 届かなかった分は、AI の呼び直しに使えるように残す
                self.permission.allow_once(document_id)

        dialog.finished.connect(finished)
        # 別のアプリの作業を遮らないよう、前には出さずにタスクバーで知らせる
        dialog.open()
        QApplication.alert(self._window)
