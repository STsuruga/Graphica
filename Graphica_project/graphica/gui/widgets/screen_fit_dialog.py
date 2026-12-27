"""画面に入る高さで開くダイアログ。入りきらないときは中身だけをスクロールさせ、下のボタンはいつも見せる。"""
from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QLayout, QScrollArea, QVBoxLayout, QWidget


class ScrollPage(QScrollArea):
    """中身が入りきらないときだけ、縦にスクロールする入れ物。"""

    contents_changed = Signal()

    def __init__(self, page):
        super().__init__()
        self.setObjectName("dialog_page")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # 既定のままだと、開いたときに最初の欄ではなくこの入れ物が選ばれる
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._room_for_bar = False
        self.setWidget(page)
        self.verticalScrollBar().rangeChanged.connect(self._on_range_changed)

    def sizeHint(self):
        # 既定の値は文字の大きさから決まる上限で切られ、中身の高さが窓に伝わらない
        return self.widget().sizeHint()

    def minimumSizeHint(self):
        width = self.widget().minimumSizeHint().width()
        if self._room_for_bar:
            width += self.verticalScrollBar().sizeHint().width()
        return QSize(width, super().minimumSizeHint().height())

    def hidden_height(self):
        """最小まで縮めたときに、スクロールしないと見えない分の高さ。"""
        return max(0, self.widget().minimumSizeHint().height() - self.minimumSizeHint().height())

    def make_room_for_bar(self):
        """横にはスクロールしないので、バーの分だけ幅を広げないと、中身の右端が切れる。"""
        if not self._room_for_bar:
            self._room_for_bar = True
            self.updateGeometry()

    def _on_range_changed(self, _minimum, maximum):
        # 窓の大きさが決まる途中では、すぐ消えるバーが出ることがある
        if maximum > 0 and not self._room_for_bar:
            QTimer.singleShot(0, self, self._check_bar)

    def _check_bar(self):
        if self.verticalScrollBar().maximum() > 0:
            self.make_room_for_bar()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.LayoutRequest and watched is self.widget():
            # バーが出る前に、窓を伸ばせるだけ伸ばす
            self.contents_changed.emit()
        return super().eventFilter(watched, event)


class _Body(QWidget):
    """QScrollArea は、折り返す文を含む中身を heightForWidth() の高さにする。既定の値は表などを縮める前の高さなので、
    入りきるときまでスクロールになる。"""

    scrolling = False

    def heightForWidth(self, width):
        layout = self.layout()
        if not layout.hasHeightForWidth():
            return -1
        return layout.minimumHeightForWidth(width) if self.scrolling else layout.minimumSize().height()


class ScreenFitDialog(QDialog):
    """高さを画面に合わせるダイアログ。

    縮めても低い画面に入らない窓は、中身を add_scroll_body() のレイアウトに、ボタンを self.layout() に入れる。
    """

    _scroll_page = None
    _readable_heights = ()
    _fitted_need = 0

    def add_scroll_body(self):
        """窓のレイアウトを作り、スクロールする中身のレイアウトを返す。"""
        body = _Body()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        self._scroll_page = ScrollPage(body)
        self._scroll_page.contents_changed.connect(self._on_contents_changed)
        QVBoxLayout(self).addWidget(self._scroll_page)
        return layout

    def keep_readable(self, view, height):
        """画面に入りきらずにスクロールさせるとき、表や一覧をこの高さより縮めない。"""
        self._readable_heights += ((view, height),)

    def showEvent(self, event):
        # super() が窓の位置を決めるので、大きさはその前に決める
        if not event.spontaneous():
            self._fit_height((self.parentWidget() or self).screen())
        super().showEvent(event)

    def _is_fixed_size(self):
        return self.layout() is not None and self.layout().sizeConstraint() == QLayout.SizeConstraint.SetFixedSize

    def _needed_height(self):
        """中身を全部見せるのに要る高さ(表などは、縮められるところまで縮める)。"""
        layout = self.layout()
        if layout is None:
            return 0
        if self._is_fixed_size():
            return layout.totalSizeHint().height()
        hidden = self._scroll_page.hidden_height() if self._scroll_page is not None else 0
        needed = layout.totalMinimumSize().height()
        if layout.hasHeightForWidth():
            # 折り返す文は、今の幅で何行になるかで高さが決まる
            needed = max(needed, layout.totalMinimumHeightForWidth(max(self.width(), layout.totalMinimumSize().width())))
        return needed + hidden

    def _fit_height(self, screen):
        margins = self.windowHandle().frameMargins()
        available = screen.availableGeometry().height() - margins.top() - margins.bottom()
        needed = self._needed_height()
        extra = sum(max(0, height - max(view.minimumHeight(), view.minimumSizeHint().height()))
                    for view, height in self._readable_heights if view.isVisibleTo(self))
        if needed + extra > available:
            for view, height in self._readable_heights:
                view.setMinimumHeight(height)
            needed += extra
        # 利用者が縮めた窓は、中身が増えたときだけ伸ばす
        grown, self._fitted_need = needed > self._fitted_need, needed
        if needed > available and self._scroll_page is not None:
            self._scroll_page.widget().scrolling = True
            self._scroll_page.make_room_for_bar()
            self.layout().activate()
        if self._is_fixed_size():
            # 窓の大きさはレイアウトが決めるので、入れ物のほうを縮める
            if needed > available and self._scroll_page is not None:
                self._scroll_page.setMaximumHeight(self._scroll_page.sizeHint().height() - (needed - available))
            return
        self.resize(self.width(), min(max(self.height(), needed if grown else 0), available))

    def _on_contents_changed(self):
        """開いたあとで中身が増えたら、画面に入るところまで窓を伸ばす。"""
        if not self.isVisible() or self.isMaximized() or self.isFullScreen():
            return
        height = self.height()
        self._scroll_page.updateGeometry()
        self.layout().activate()  # 幅が足りなければ、ここで広がる
        self._fit_height(self.screen())
        area, frame = self.screen().availableGeometry(), self.frameGeometry()
        below = frame.bottom() - area.bottom()
        if below > 0 and self.height() > height:
            self.move(self.x(), max(area.top(), self.y() - below))
