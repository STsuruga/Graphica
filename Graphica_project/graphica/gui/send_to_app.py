"""今のグラフの写しを、図を組むソフト Folica に渡す(Windows だけ)。

渡し方は Folica と決めた約束: 入れた場所はレジストリで探し、写しの場所を引数にして Folica.exe を起動して、終わりの番号で
結果を知る。命令は Folica の起動から始まると約 2 分かかる。名前・登録の場所・命令の形は、下の定数だけが持つ。
"""
import ctypes
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

import PySide6
import shiboken6
from PySide6.QtCore import QCoreApplication, QObject, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainterPath
from PySide6.QtWidgets import QApplication, QPushButton, QStyle, QStyleOptionButton, QStylePainter

from graphica.core.app_paths import get_app_data_dir
from graphica.core.i18n import tr
from graphica.gui import dialog_dirs, icon_utils, motion, notify, theme
from graphica.gui.visible_only import without_hidden_datasets
from graphica.models.project import PROJECT_FILE_EXTENSION

logger = logging.getLogger(__name__)

APP = "Folica"
APP_ICON = "folica"
INSTALL_KEY = r"Software\Folica\Install"
EXE_VALUE = "ExePath"
ACCEPTS_VALUE = "AddGraph"  # 1 以上なら、この約束で受け取れる
ADD_GRAPH_FLAG = "--add-graph"
RECEIVED, BAD_FILE = 0, 2  # ほかの番号は「起動しない・答えない」として扱う

POLL_MS = 100
# 約束の 2 分より十分長く。相手が固まったとき、ボタンが押せないままにならないように
GIVE_UP_SEC = 300

MARK = ".sending"
MAX_NAME_LENGTH = 120
_RESERVED_NAME = re.compile(r"(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?=\.|$)", re.IGNORECASE)


# --- 相手を探す ---

def _winreg():
    import winreg
    return winreg


def find_app(winreg=None):
    """受け取れる Folica の exe の場所。無ければ None。"""
    if sys.platform != "win32":
        return None
    winreg = winreg or _winreg()
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, INSTALL_KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                exe = winreg.QueryValueEx(key, EXE_VALUE)[0]
                accepts = winreg.QueryValueEx(key, ACCEPTS_VALUE)[0]
        except OSError:
            continue
        if isinstance(accepts, int) and accepts >= 1 and isinstance(exe, str) and os.path.isfile(exe):
            return exe
    return None


# --- 渡す写し ---
# 送っている間は「<フォルダ>.sending」を Graphica と命令の両方が開いておく。Windows は開いているファイルを消させないので、
# 次に起動した Graphica は、消せない印のあるフォルダに触らないだけでよい(どちらが落ちても、印は OS が閉じる)。

def _outgoing_dir():
    folder = os.path.join(get_app_data_dir(), "outgoing")
    os.makedirs(folder, exist_ok=True)
    return folder


def file_stem(name):
    """name を Windows のファイル名に使える形にする(相手では、これがグラフの名前になる)。"""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)[:MAX_NAME_LENGTH].strip().rstrip(".")
    return "_" + name if not name or _RESERVED_NAME.match(name) else name


def _new_copy_folder():
    """空のフォルダと、開いたままの印を返す。同じ名前を続けて送っても重ならないよう、送るたびに分ける。"""
    handle, mark_path = tempfile.mkstemp(suffix=MARK, dir=_outgoing_dir())
    mark = os.fdopen(handle)
    folder = mark_path[:-len(MARK)]
    os.mkdir(folder)
    return folder, mark


def _remove_copy(folder, mark):
    shutil.rmtree(folder, ignore_errors=True)
    mark.close()
    try:
        os.remove(folder + MARK)
    except OSError:
        logger.info("送った写しの印を消せませんでした(次の起動で消す): %s", folder)


def remove_leftover_copies():
    """途中で終わったときに残った写しを消す。まだ使われているもの(印を消せないもの)は残す。"""
    if sys.platform != "win32":
        return
    try:
        base = _outgoing_dir()
        folders = {os.path.join(base, name.removesuffix(MARK)) for name in os.listdir(base)}
    except OSError:
        logger.warning("残った写しを調べられませんでした", exc_info=True)
        return
    for folder in folders:
        try:
            os.remove(folder + MARK)
        except FileNotFoundError:
            pass
        except OSError:
            continue
        shutil.rmtree(folder, ignore_errors=True)


# --- 起動 ---

def environment_for_app():
    """Graphica の部品(まとめた exe の中身や PySide6)の場所を除いた環境変数。残すと、相手が版の違う Qt を読み込む。"""
    folders = [os.path.dirname(module.__file__) for module in (PySide6, shiboken6)]
    own_names = ("_PYI_", "_MEIPASS")
    if hasattr(sys, "_MEIPASS"):
        folders.append(sys._MEIPASS)
        # PyInstaller が Graphica のために作り、Graphica が終わると消える
        own_names += ("MPLCONFIGDIR",)
    folders = [os.path.normcase(os.path.normpath(folder)) for folder in folders]

    def is_ours(path):
        path = os.path.normcase(os.path.normpath(path)) if path else ""
        return any(path == folder or path.startswith(folder + os.sep) for folder in folders)

    env = {}
    for name, value in os.environ.items():
        if name.upper().startswith(own_names):
            continue
        parts = value.split(os.pathsep)
        kept = [part for part in parts if not is_ours(part)]
        if len(kept) == len(parts):
            env[name] = value
        elif any(kept):
            env[name] = os.pathsep.join(kept)
    return env


@contextmanager
def _without_dll_directory():
    """まとめた exe が SetDllDirectory で決めた場所は、環境変数と別に子へ伝わるので、起動の間だけ外す。"""
    if sys.platform != "win32":
        yield
        return
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.SetDllDirectoryW.argtypes = [ctypes.c_wchar_p]
    before = ctypes.create_unicode_buffer(32768)
    kernel32.GetDllDirectoryW(len(before), before)
    kernel32.SetDllDirectoryW(None)
    try:
        yield
    finally:
        kernel32.SetDllDirectoryW(before.value or None)


def start_command(exe, graph_path, mark):
    """exe に写しを渡す命令を始める。Popen なので、Graphica が終わっても命令は止まらない(QProcess は止める)。"""
    with _without_dll_directory():
        return subprocess.Popen(
            [exe, ADD_GRAPH_FLAG, graph_path], env=environment_for_app(),
            # 今のフォルダのままだと、相手が開いている間 Graphica のフォルダを消せない
            cwd=os.path.dirname(exe),
            # 印を命令にも開かせておく。残りは、窓だけのアプリでは無効なことがあるので決めておく
            stdin=mark, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --- 送る ---

class GraphSender(QObject):
    """アプリに1つ。送るのは1度に1つで、その間は全部のタブのボタンとメニューが押せない。"""
    busy_changed = Signal(bool)
    sent = Signal()  # 相手が受け取ったときだけ。busy_changed(False) の後

    def __init__(self, parent=None):
        super().__init__(parent)
        # 起動中に入れた・消したものは、次の起動でボタンに反映する(タブごとに違わないように)
        self.available = find_app() is not None
        self.busy = False
        self._command = self._folder = self._mark = self._window = None
        self._name = ""
        self._started_at = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._check)
        remove_leftover_copies()

    def send(self, tab):
        """tab の今の中身(保存していない変更も)を写して渡す。結果は後で、窓に知らせる。"""
        if self.busy:
            return
        self._window = tab.window()
        self._name = dialog_dirs.project_stem(tab) or tab.document_title()
        datasets = tab.project.datasets
        if datasets and not any(ds.visible for ds in datasets):
            self._tell_failure(tr("データセットが全部、非表示になっています。送るものの目のマークを押して表示してから、もう一度送ってください。"))
            return
        exe = find_app()
        if exe is None:
            self._tell_failure(tr("{app} が見つかりません。{app} を入れ直してから、もう一度送ってください。"))
            return
        self._set_busy(True)
        try:
            graph_path = self._write_copy(tab)
        except Exception as e:
            # プラグインの保存の処理も通るので、何が出るか決められない
            logger.exception("送る写しを書けませんでした")
            self._finish()
            self._tell_failure(tr("グラフの写しを書けませんでした。ディスクの空きを確かめて、もう一度送ってください。\n{reason}"),
                               reason=e)
            return
        try:
            self._command = start_command(exe, graph_path, self._mark)
        except OSError:
            logger.exception("%s を起動できませんでした", exe)
            self._finish()
            self._tell_result(None)
            return
        self._started_at = time.monotonic()
        self._timer.start()
        self._show_progress(tr("{app} に送っています..."))

    def _write_copy(self, tab):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._folder, self._mark = _new_copy_folder()
            path = os.path.join(self._folder, file_stem(self._name) + PROJECT_FILE_EXTENSION)
            tab._sync_project_from_ui()
            without_hidden_datasets(tab.project).write_copy(path)
            return path
        finally:
            QApplication.restoreOverrideCursor()

    def _check(self):
        code = self._command.poll()
        if code is None:
            if time.monotonic() - self._started_at > GIVE_UP_SEC:
                # 命令は止めない。写しは命令が印を開いているので、次の起動まで残る
                self._finish(keep_copy=True)
                self._tell_result(None)
            return
        self._finish()
        self._tell_result(code)

    def _finish(self, keep_copy=False):
        self._timer.stop()
        self._command = None
        if self._mark is not None:
            if keep_copy:
                self._mark.close()
            else:
                _remove_copy(self._folder, self._mark)
        self._folder = self._mark = None
        self._set_busy(False)

    def _set_busy(self, busy):
        self.busy = busy
        self.busy_changed.emit(busy)

    def _tell_result(self, code):
        """code は終わりの番号。None は、起動できなかったか、答えを待つのをやめたとき。"""
        if code == RECEIVED:
            self.sent.emit()
            if self._window_is_open():
                self._show_progress(tr("{app} に送りました"))
            return
        logger.warning("%s に送れませんでした(終わりの番号: %s)", APP, code)
        if code == BAD_FILE:
            self._tell_failure(tr("{app} がファイルを読めませんでした。もう一度送っても同じなら、プロジェクトを保存して、{app} の「グラフ」から"
                                  "そのファイルを選んでください。"))
        else:
            self._tell_failure(tr("{app} が起動しないか、答えませんでした。{app} を開いてから、もう一度送ってください。"))

    def _show_progress(self, text):
        """ボタンが見えていれば、そこに出ている。知らせは窓の右下に出て、ちょうどボタンを隠してしまう。"""
        if not any(button.is_on_screen() for button in self._window.findChildren(SendButton)):
            motion.toast(self._window, text.format(app=APP))

    def _tell_failure(self, text, **values):
        if not self._window_is_open():
            return
        title = tr("{app} に送る").format(app=APP)
        heading = tr("「{name}」を {app} に送れませんでした。").format(name=self._name, app=APP)
        notify.warning(self._window, title, heading + "\n\n" + text.format(app=APP, **values))

    def _window_is_open(self):
        """送ったタブが閉じていても、窓があれば知らせる。"""
        return self._window is not None and shiboken6.isValid(self._window) and self._window.isVisible()


_sender = None


def graph_sender():
    global _sender
    if _sender is None or not shiboken6.isValid(_sender):
        _sender = GraphSender(QCoreApplication.instance())
    return _sender


# --- 画面 ---

# 名前の後ろの印
MARK_ICON, SENT_ICON = "send", "check"
APP_ICON_SIZE, MARK_SIZE, GAP = 20, 17, 8
LINE_HEIGHT, LINE_SHARE, LINE_MS = 3, 0.35, 1100
SENT_MS = 1800


class SendButton(QPushButton):
    """アイコン・文字・印を真ん中に並べる。送っている間は下の縁を短い線が流れ、送れたら少しの間だけ印がチェックになる。"""

    def __init__(self, tab):
        super().__init__()
        self.setObjectName("send_to_app_button")
        sender = graph_sender()
        self.setToolTip(tr("今のグラフの写しを {app} の図に並べて、論文やスライドに仕上げます。非表示のデータセットは入りません。"
                           "{app} が開いていなければ起動します。").format(app=APP))
        self._app_icon = icon_utils.app_icon(APP_ICON)
        self._line_at = None  # 線の場所(0 = 左の外、1 = 右の外)。流れていなければ None
        self._sent_timer = QTimer(self)
        self._sent_timer.setSingleShot(True)
        self._sent_timer.setInterval(SENT_MS)
        self._sent_timer.timeout.connect(self._show_idle)
        self.clicked.connect(lambda: sender.send(tab))
        sender.busy_changed.connect(self._show_busy)
        sender.sent.connect(self._show_sent)
        self._show_busy(sender.busy)

    def is_on_screen(self):
        return self.isVisible() and not self.visibleRegion().isEmpty()

    def _show_busy(self, busy):
        self.setDisabled(busy)
        if not busy:
            self._show_idle()
            return
        self._sent_timer.stop()
        self._show(tr("{app} に送っています..."))
        self._start_line()

    def _show_idle(self):
        self._sent_timer.stop()
        self._stop_line()
        self._show(tr("{app} に送る"), MARK_ICON)

    def _show_sent(self):
        if self.isVisible():
            self._show(tr("{app} に送りました"), SENT_ICON)
            self._sent_timer.start()

    def _show(self, text, mark=None):
        self._mark = mark
        self.setText(text.format(app=APP))
        self.update()

    # --- 流れる線。見えない間は止める ---

    def _start_line(self):
        if self.isVisible():
            motion.repeat_value(self, "_motion_line", self._move_line, LINE_MS)

    def _stop_line(self):
        motion.stop(self, "_motion_line")
        self._line_at = None

    def _move_line(self, position):
        self._line_at = position
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if graph_sender().busy:
            self._start_line()

    def hideEvent(self, event):
        super().hideEvent(event)
        if graph_sender().busy:
            self._stop_line()
        else:
            self._show_idle()

    # --- 描く ---

    def sizeHint(self):
        """印とアイコンの分も含めた幅。送っている間に文字が替わっても幅を変えない。"""
        texts = [tr(text).format(app=APP) for text in ("{app} に送る", "{app} に送っています...", "{app} に送りました")]
        width = max(self.fontMetrics().horizontalAdvance(text) for text in texts)
        return QSize(width + APP_ICON_SIZE + MARK_SIZE + 2 * GAP + 16, super().sizeHint().height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        tokens = theme.current_tokens()
        painter = QStylePainter(self)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)

        sending = not self.isEnabled()
        text_width = self.fontMetrics().horizontalAdvance(self.text())
        width = APP_ICON_SIZE + GAP + text_width + (GAP + MARK_SIZE if self._mark else 0)
        x, middle = (self.width() - width) // 2, self.height() / 2
        self._app_icon.paint(painter, QRect(x, round(middle - APP_ICON_SIZE / 2), APP_ICON_SIZE, APP_ICON_SIZE))
        x += APP_ICON_SIZE + GAP
        painter.setPen(QColor(tokens["text_secondary" if sending else "text_primary"]))
        painter.drawText(QRect(x, 0, text_width + 1, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text())
        x += text_width + GAP
        if self._mark:
            color = tokens["success" if self._mark == SENT_ICON else "text_secondary"]
            mark = icon_utils.icon(self._mark, color, round(MARK_SIZE * self.devicePixelRatioF()))
            mark.paint(painter, QRect(x, round(middle - MARK_SIZE / 2), MARK_SIZE, MARK_SIZE))
        if self._line_at is not None:
            edge = QPainterPath()
            edge.addRoundedRect(QRectF(self.rect()), theme.RADIUS_MD, theme.RADIUS_MD)
            painter.setClipPath(edge)
            length = self.width() * LINE_SHARE
            left = self._line_at * (self.width() + length) - length
            painter.fillRect(QRectF(left, self.height() - LINE_HEIGHT, length, LINE_HEIGHT), QColor(tokens["accent"]))


def add_send_button(tab, layout):
    """相手が入っているときだけ、layout の末尾にボタンを足す。足したら True。"""
    if not graph_sender().available:
        return False
    layout.addWidget(SendButton(tab))
    return True


def add_menu_item(tab, menu, keep):
    """メニューの一覧表(menu_bar.Custom)から呼ぶ。"""
    sender = graph_sender()
    if not sender.available:
        return
    action = menu.addAction(icon_utils.app_icon(APP_ICON), tr("{app} に送る").format(app=APP))
    action.triggered.connect(lambda: sender.send(tab))
    action.setDisabled(sender.busy)
    sender.busy_changed.connect(action.setDisabled)
    keep.append(action)
