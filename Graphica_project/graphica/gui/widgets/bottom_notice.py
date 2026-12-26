"""ウィンドウの下の真ん中に重ねる、ボタンの付いた知らせの土台。ほかの操作は止めない。同時に出たものは上に積む。"""
from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtWidgets import QFrame

from graphica.gui import motion


class BottomNotice(QFrame):
    """中身(ボタンなど)は派生クラスが作る。"""
    SHOW_MS = 6000
    BOTTOM_MARGIN = 42  # ステータスバーの上
    SIDE_MARGIN = 12
    GAP = 8

    def __init__(self, window):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self.hide()
        window.installEventFilter(self)

    def show_notice(self):
        self.show()
        # 重なりの一番上は、最後に出した知らせ(積む順もこの順)
        self.raise_()
        _place_all(self.parentWidget())
        motion.fade_in(self)
        self._timer.start(self.SHOW_MS)

    def _on_timeout(self):
        if self._should_stay():
            self._timer.start(self.SHOW_MS)
        else:
            self.hide()

    def _should_stay(self):
        """時間が来ても残すか。ボタンを押そうとしている間は消さない。"""
        return self.underMouse()

    def size_in(self, room):
        """幅 room に収まる大きさ。"""
        size = self.sizeHint()
        return QSize(min(size.width(), room), size.height())

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()
        _place_all(self.parentWidget())

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and self.isVisible():
            _place_all(self.parentWidget())
        return False


def _place_all(window):
    bottom = window.height() - BottomNotice.BOTTOM_MARGIN
    for notice in window.findChildren(BottomNotice, options=Qt.FindChildOption.FindDirectChildrenOnly):
        if notice.isHidden():
            continue
        notice.resize(notice.size_in(window.width() - 2 * notice.SIDE_MARGIN))
        notice.move((window.width() - notice.width()) // 2, bottom - notice.height())
        bottom = notice.y() - notice.GAP
