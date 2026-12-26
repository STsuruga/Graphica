"""「しばらく更新を確認できていません」の帯。ウィンドウの下の真ん中に重ね、ほかの操作は止めない。"""
from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from graphica.core.i18n import tr
from graphica.core.update_staleness import CERTIFICATE, CONNECTION
from graphica.gui import motion


def _detail_text(kind):
    if kind == CERTIFICATE:
        return tr("通信先の証明書を確かめられませんでした。")
    if kind == CONNECTION:
        return tr("インターネットにつながりませんでした。")
    return tr("新しい版があるかは、公開ページで確かめられます。")


class UpdateStaleNotice(QFrame):
    SHOW_MS = 30_000
    BOTTOM_MARGIN = 42  # ステータスバーの上
    SIDE_MARGIN = 12

    open_page_requested = Signal()
    never_again_requested = Signal()

    def __init__(self, window, days, kind):
        super().__init__(window)
        self.setObjectName("update_stale_notice")
        self.title_label = QLabel(tr("しばらく更新を確認できていません({days}日間)").format(days=days))
        self.title_label.setObjectName("update_stale_title")
        self.detail_label = QLabel(_detail_text(kind))
        self.detail_label.setObjectName("update_stale_detail")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        for label in (self.title_label, self.detail_label):
            label.setTextFormat(Qt.TextFormat.PlainText)
            texts.addWidget(label)

        self.open_button = QPushButton(tr("公開ページを開く"))
        self.never_button = QPushButton(tr("今後は知らせない"))
        self.close_button = QPushButton(tr("閉じる"))
        self.open_button.clicked.connect(self.open_page_requested)
        self.never_button.clicked.connect(self.never_again_requested)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 8, 8)
        layout.setSpacing(8)
        layout.addLayout(texts, 1)
        layout.addSpacing(8)
        for button in (self.open_button, self.never_button, self.close_button):
            # 打鍵の途中に出ても、入力先を奪わない
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(self.hide)
            layout.addWidget(button)
        self.hide()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        window.installEventFilter(self)

    def show_notice(self):
        self._place()
        self.show()
        self.raise_()
        motion.fade_in(self)
        self._timer.start(self.SHOW_MS)

    def _on_timeout(self):
        # ほかのアプリを見ている間に消えると、次の14日間は気づけない
        if self.underMouse() or not self.window().isActiveWindow():
            self._timer.start(self.SHOW_MS)
        else:
            self.hide()

    def _place(self):
        window = self.parentWidget()
        self._wrap_texts(False)
        size, room = self.sizeHint(), window.width() - 2 * self.SIDE_MARGIN
        if size.width() > room:
            self._wrap_texts(True)
            size = QSize(room, self.layout().totalHeightForWidth(room))
        self.resize(size)
        self.move((window.width() - self.width()) // 2, window.height() - self.height() - self.BOTTOM_MARGIN)

    def _wrap_texts(self, on):
        for label in (self.title_label, self.detail_label):
            label.setWordWrap(on)
        self.layout().invalidate()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        return super().eventFilter(watched, event)
