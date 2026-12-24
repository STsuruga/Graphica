"""「AI が見た目を変えました」と「元に戻す」を出す小さな帯。ウィンドウの下の真ん中に重ね、少したつと消える。"""
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from graphica.core.i18n import tr


class AiNotice(QFrame):
    SHOW_MS = 15_000
    BOTTOM_MARGIN = 42  # ステータスバーの上

    undo_requested = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("ai_notice")
        self.document_id = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 8, 8)
        layout.setSpacing(12)
        self.label = QLabel()
        # AI のアプリが名乗った名前が入るので、書式として読ませない
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.undo_button = QPushButton(tr("元に戻す"))
        self.undo_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.undo_button.clicked.connect(self.undo_requested)
        self.close_button = QPushButton(tr("閉じる"))
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_button.clicked.connect(self.hide)
        for widget in (self.label, self.undo_button, self.close_button):
            layout.addWidget(widget)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        window.installEventFilter(self)

    def show_change(self, text, document_id):
        self.document_id = document_id
        self.label.setText(text)
        self._place()
        self.show()
        self.raise_()
        self._timer.start(self.SHOW_MS)

    def _place(self):
        self.adjustSize()
        window = self.parentWidget()
        self.move(max(0, (window.width() - self.width()) // 2), window.height() - self.height() - self.BOTTOM_MARGIN)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        return super().eventFilter(watched, event)
