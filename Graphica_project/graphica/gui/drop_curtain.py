"""ファイルを窓に重ねている間、落とすと何が起きるかを窓全体に出す幕。

ここは見せて受け取るだけで、開く処理は表示中のタブの dropEvent がする。
"""
import os
from typing import NamedTuple

from PySide6.QtCore import QEvent, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QWindow
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QTextEdit, QWidget

from graphica.core.i18n import tr
from graphica.gui import motion, theme
from graphica.gui.shell.icons import themed_icon
from graphica.models.project import PROJECT_FILE_EXTENSIONS

MARGIN = 14
CARD_WIDTH = 460
ICON_SIZE = 48


class DropMessage(NamedTuple):
    accepted: bool
    title: str
    detail: str
    files: str
    note: str


def describe_drop(paths, data_extensions):
    """paths を落とすと起きることを文にする。data_import_flow.open_files_in_tab() の動きと食い違わせない。"""
    projects = [path for path in paths if path.lower().endswith(PROJECT_FILE_EXTENSIONS)]
    others = [path for path in paths if not path.lower().endswith(PROJECT_FILE_EXTENSIONS)]
    data = [path for path in others if path.lower().endswith(data_extensions)]
    skipped = len(others) - len(data)

    if not projects and not data:
        if all(os.path.isdir(path) for path in paths):
            detail = tr("フォルダの中のファイルは、メニューの「フォルダから一括インポート」で読み込めます")
            return DropMessage(False, tr("フォルダは読み込めません"), detail, _names(paths), "")
        kinds = " ".join(ext.lstrip(".") for ext in (*data_extensions, *PROJECT_FILE_EXTENSIONS))
        return DropMessage(False, tr("このファイルは読み込めません"),
                           tr("読み込める種類: {kinds}").format(kinds=kinds), _names(paths), "")

    notes = []
    if projects:
        title = tr("ここに落としてプロジェクトを開く")
        detail = tr("このタブで開き、データをそのグラフに足します") if data else tr("このタブで開きます")
        if len(projects) > 1:
            notes.append(tr("開けるプロジェクトは1つです。「{name}」だけを開きます").format(
                name=os.path.basename(projects[0])))
    else:
        title = tr("ここに落として読み込む")
        detail = tr("今のグラフにデータを足します")
    if skipped:
        notes.append(tr("読み込めないファイル {count}件は飛ばします").format(count=skipped))
    return DropMessage(True, title, detail, _names(projects[:1] + data), "\n".join(notes))


def _names(paths):
    first = os.path.basename(os.path.normpath(paths[0]))
    if len(paths) == 1:
        return first
    return tr("{name} ほか{count}件").format(name=first, count=len(paths) - 1)


class DropCurtain(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("drop_curtain")
        self.setAcceptDrops(True)
        self.hide()
        self._window = window
        self._handle = None
        self._message = None
        self._shown_message = None
        self._opacity = 0.0
        self._closing = False
        window.installEventFilter(self)
        self._watch_handle()

    # --- 出す・消す ---

    def is_open(self):
        return self.isVisible() and not self._closing

    def _open(self):
        self._shown_message = self._message
        if self.is_open():
            return
        self._closing = False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setGeometry(self._window.rect())
        self.show()
        self.raise_()
        motion.animate_value(self, "_motion_fade", self._opacity, 1.0, self._set_opacity, duration=motion.FADE_MS)

    def close_curtain(self, animate=True):
        if not self.isVisible():
            return
        if not animate:
            motion.stop(self, "_motion_fade")
            self._hide_now()
            return
        if self._closing:
            return
        self._closing = True
        # 消えていく間のクリックやドロップは、下の画面が受ける
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        motion.animate_value(self, "_motion_fade", self._opacity, 0.0, self._set_opacity,
                             on_finished=self._finish_closing, duration=motion.FADE_MS)

    def _finish_closing(self):
        # 消えていく途中で次のファイルが重なったときは、もう出し直している
        if self._closing:
            self._hide_now()

    def _hide_now(self):
        self._closing = False
        self._opacity = 0.0
        self.hide()

    def _set_opacity(self, value):
        self._opacity = float(value)
        self.update()

    # --- 窓への出入りを見張る ---

    def _watch_handle(self):
        """部品より先に窓(QWindow)で見る。入力欄やプラグインの部品が先に受けると、幕を出せない。"""
        handle = self._window.windowHandle()
        if handle is self._handle or not isinstance(handle, QWindow):
            return
        self._handle = handle
        handle.installEventFilter(self)

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self._window:
            if kind in (QEvent.Type.Show, QEvent.Type.WinIdChange):
                self._watch_handle()
            elif kind == QEvent.Type.Resize:
                self.setGeometry(self._window.rect())
            elif kind in (QEvent.Type.Hide, QEvent.Type.Close):
                self.close_curtain(animate=False)
            return False
        if kind == QEvent.Type.DragEnter:
            self._message = self._message_for(event)
            self._follow(event.position().toPoint())
        elif kind == QEvent.Type.DragMove:
            self._follow(event.position().toPoint())
        elif kind == QEvent.Type.DragLeave:
            self._message = None
            self.close_curtain()
        elif kind in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress):
            # ドラッグの間は来ない。来たなら、終わりの知らせが届かないまま幕が残っている
            self._message = None
            self.close_curtain(animate=False)
        return False

    def _message_for(self, event):
        """幕を出すドラッグなら文を、そうでなければ None(今までどおり下の部品が受ける)。"""
        if event.source() is not None or QApplication.activeModalWidget() or QApplication.activePopupWidget():
            return None
        paths = _local_files(event.mimeData())
        tab = self._window.tab_widget.currentWidget()
        if not paths or tab is None:
            return None
        return describe_drop(paths, tab._all_supported_data_file_extensions())

    def _follow(self, position):
        if self._message is None or self._over_plugin_drop_target(position):
            self.close_curtain(animate=False)
        else:
            self._open()

    def _over_plugin_drop_target(self, position):
        """プラグインのパネルの、自分でファイルを受ける部品の上か。そこに落としたものはプラグインのもの。"""
        tab = self._window.tab_widget.currentWidget()
        widget = tab.childAt(tab.mapFrom(self._window, position))
        panels = list(tab._plugin_panels.values())
        if not any(widget is not None and (panel is widget or panel.isAncestorOf(widget)) for panel in panels):
            return False
        while widget is not None and widget not in panels:
            if widget.acceptDrops() and not _is_text_field(widget):
                return True
            widget = widget.parentWidget()
        return widget is not None and widget.acceptDrops()

    # --- 幕の上で受ける ---

    def dragEnterEvent(self, event):
        if self._message is not None and self._message.accepted:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        self._message = None
        self.close_curtain(animate=False)
        # 開くのに時間がかかったり確認の窓が出たりするので、先に幕の無い画面に描き直す
        self._window.repaint()
        self._window.tab_widget.currentWidget().dropEvent(event)

    # --- 絵 ---

    def paintEvent(self, _event):
        # 消えていく間も、出していた文のまま薄くする
        message = self._shown_message
        if message is None:
            return
        tokens = theme.current_tokens()
        accent = QColor(tokens["accent_fg"] if message.accepted else tokens["text_secondary"])
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(self._opacity)
        veil = QColor(tokens["bg"])
        veil.setAlphaF(0.72)
        painter.fillRect(self.rect(), veil)
        frame = QRectF(self.rect()).adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        tint = QColor(accent)
        tint.setAlphaF(0.08)
        painter.setBrush(tint)
        painter.setPen(QPen(accent, 2, Qt.PenStyle.DashLine))
        painter.drawRoundedRect(frame, 14, 14)
        self._paint_card(painter, message, tokens, accent)

    def _paint_card(self, painter, message, tokens, accent):
        width = min(CARD_WIDTH, self.width() - 4 * MARGIN)
        inner = width - 48
        lines = [
            (message.title, self._font(18, bold=True), tokens["text_primary"], 14),
            (message.detail, self._font(13), tokens["text_secondary"], 6),
            (self._elided(message.files, inner), self._font(13, bold=True), tokens["text_primary"], 14),
            (message.note, self._font(12), tokens["text_secondary"], 10),
        ]
        flags = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
        blocks = []
        height = 24 + ICON_SIZE
        for text, font, color, gap in lines:
            if not text:
                continue
            needed = QFontMetrics(font).boundingRect(QRect(0, 0, inner, 1000), int(flags), text).height()
            blocks.append((text, font, color, height + gap, needed))
            height += gap + needed
        height += 24
        card = QRect((self.width() - width) // 2, (self.height() - height) // 2, width, height)
        painter.setPen(QPen(QColor(tokens["border"]), 1))
        painter.setBrush(QColor(tokens["raised"]))
        painter.drawRoundedRect(QRectF(card), 14, 14)
        icon = themed_icon("file-download" if message.accepted else "ban", size=ICON_SIZE,
                           token="accent_fg" if message.accepted else "text_secondary")
        icon.paint(painter, QRect(card.center().x() - ICON_SIZE // 2, card.top() + 24, ICON_SIZE, ICON_SIZE))
        for text, font, color, top, needed in blocks:
            painter.setFont(font)
            painter.setPen(QColor(color))
            painter.drawText(QRect(card.left() + 24, card.top() + top, inner, needed), int(flags), text)

    def _font(self, pixels, bold=False):
        font = QFont(self.font())
        font.setPixelSize(pixels)
        if bold:
            font.setWeight(QFont.Weight.DemiBold)
        return font

    def _elided(self, text, width):
        return QFontMetrics(self._font(13, bold=True)).elidedText(text, Qt.TextElideMode.ElideMiddle, width)


def _local_files(mime):
    return [url.toLocalFile() for url in mime.urls() if url.toLocalFile()] if mime.hasUrls() else []


def _is_text_field(widget):
    """文字を入れる欄は、ファイルを重ねると場所の文字を受け取ってしまうだけなので、幕を優先する。"""
    text_edits = (QTextEdit, QPlainTextEdit)
    # 複数行の欄は、中の表示領域(viewport)が受け取る
    return isinstance(widget, (QLineEdit, *text_edits)) or isinstance(widget.parentWidget(), text_edits)
