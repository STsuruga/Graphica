"""左端のアイコンの帯。押すと左パネルのページを替える。下にはダークモードと設定。

ページの並びの下に、固定したプラグイン(set_pins)を並べる。パネルを持つものは、開いている間そこに選んだ印が付く。
"""
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import QButtonGroup, QFrame, QToolButton, QVBoxLayout, QWidget

from graphica.gui import motion, theme
from graphica.gui.shell.icons import checkable_icon, themed_icon

RAIL_WIDTH = 56
RAIL_BUTTON_SIZE = 38
RAIL_SPACING = 4
PIN_SEPARATOR_HEIGHT = 9  # 区切りの線と、その上下の余白
PLUGINS_PAGE = "plugins"


def _rail_button(icon_name, tooltip, checkable):
    button = QToolButton()
    button.setObjectName("rail_button")
    button.setToolTip(tooltip)
    button.setCheckable(checkable)
    button.setFixedSize(RAIL_BUTTON_SIZE, RAIL_BUTTON_SIZE)
    button.setIconSize(QSize(20, 20))
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setProperty("iconName", icon_name)
    return button


@dataclass
class RailPin:
    """帯に固定したプラグイン。opens_panel が False のものは、押しても帯の選択を動かさない(別の画面を開く)。"""
    key: str
    icon: QIcon
    tooltip: str
    title: str
    opens_panel: bool


# 左の帯の選んだ四角の動き: 全体の長さ(ms)、進む側の辺がその何割で着くか、後ろの辺がどれだけ遅れて動き出すか
RAIL_SLIDE_MS = 340
RAIL_LEAD_SHARE = 0.5
RAIL_TRAIL_DELAY = 0.4


def _ease_out(t):
    return 1 - (1 - t) ** 3


class ActivityRail(QWidget):
    page_requested = Signal(str)
    pin_clicked = Signal(str)
    menu_requested = Signal(str, QPoint)  # 固定したものか、「プラグイン」のボタン(キーは空)の右クリック
    page_clicked = Signal(str)  # 利用者がボタンを押したときだけ。page_requested より先(ページを見せる前に中身を整える)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("activity_rail")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(RAIL_WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 8, 9, 8)
        layout.setSpacing(RAIL_SPACING)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._page_buttons = {}
        self._top_count = 0
        self._bottom_buttons = []
        self._current = None
        # 固定したもの。レイアウトには入れない(窓の最小の高さを増やさず、入る分だけを _place_pins が置く)
        self._pin_buttons = {}
        self._open_pin = None
        self._placing = False
        self._pin_separator = QFrame(self)
        self._pin_separator.setObjectName("rail_separator")
        self._pin_separator.hide()
        layout.addStretch(1)
        # 選んだ四角が動いている間の位置(止まっていれば選んだボタンの位置に描く)と、四角が今いるボタン。
        # ボタンを押すと、こちらが呼ばれる前に QButtonGroup がもう選び替えているので、選び替えからは動き出せない
        self._sliding = None
        self._plate_button = None

    def add_page(self, key, icon_name, tooltip):
        """上の並びにページのボタンを足す。最初のものを選んだ状態にする。"""
        button = _rail_button(icon_name, tooltip, checkable=True)
        button.setIcon(checkable_icon(icon_name))
        button.clicked.connect(lambda _checked=False, k=key: self._on_clicked(k))
        self._group.addButton(button)
        self.layout().insertWidget(self._top_count, button, 0, Qt.AlignmentFlag.AlignHCenter)
        self._top_count += 1
        self._page_buttons[key] = button
        if len(self._page_buttons) == 1:
            button.setChecked(True)
            self._current = key
            self._plate_button = button
        if key == PLUGINS_PAGE:
            self._forward_right_click(button, "")
        return button

    def _forward_right_click(self, button, key):
        button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        button.customContextMenuRequested.connect(
            lambda pos: self.menu_requested.emit(key, button.mapToGlobal(pos)))

    def add_bottom_button(self, icon_name, tooltip, slot):
        button = _rail_button(icon_name, tooltip, checkable=False)
        button.setIcon(themed_icon(icon_name, size=20))
        button.clicked.connect(slot)
        self.layout().addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        self._bottom_buttons.append(button)
        return button

    # --- 固定したプラグイン ---

    def set_pins(self, pins):
        for button in self._pin_buttons.values():
            self._group.removeButton(button)
            if self._plate_button is button:
                self._plate_button = None
            button.hide()
            button.deleteLater()
        self._pin_buttons = {}
        for pin in pins:
            button = _rail_button("", pin.tooltip, checkable=pin.opens_panel)
            button.setParent(self)
            button.setIcon(pin.icon)
            button.setAccessibleName(pin.title)
            if pin.opens_panel:
                self._group.addButton(button)
            button.clicked.connect(lambda _checked=False, k=pin.key: self._on_pin_clicked(k))
            self._forward_right_click(button, pin.key)
            self._pin_buttons[pin.key] = button
        self._place_pins()

    def pin_button(self, key):
        return self._pin_buttons.get(key)

    def pin_keys(self):
        return list(self._pin_buttons)

    def _on_pin_clicked(self, key):
        self.pin_clicked.emit(key)
        self._move_mark()  # 開けなかったときに、押したボタンへ付いた印を戻す

    def set_open_pin(self, key):
        """「プラグイン」のページに今出ているパネルのプラグイン(一覧なら None)。"""
        self._open_pin = key
        self._move_mark()

    def _place_pins(self):
        # ボタンを見せると Qt がその場で親の配置をやり直し、帯の高さが変わることがある。途中の高さで決めない
        if self._placing:
            return
        self._placing = True
        try:
            height = None
            while height != self.height():
                height = self.height()
                self._place_pins_once()
        finally:
            self._placing = False
        self._move_mark(animate=False)

    def _place_pins_once(self):
        """ページの並びと下のボタンの間に、上から入るだけ置く。入らないものは隠す(一覧からは開ける)。"""
        self.layout().activate()
        pages = [button.geometry().bottom() + 1 for button in self._page_buttons.values()]
        top = max(pages, default=0) + RAIL_SPACING
        limit = min((button.geometry().top() for button in self._bottom_buttons), default=self.height()) - RAIL_SPACING
        x = (self.width() - RAIL_BUTTON_SIZE) // 2
        y = top + PIN_SEPARATOR_HEIGHT
        shown = 0
        for button in self._pin_buttons.values():
            button.move(x, y)
            fits = y + RAIL_BUTTON_SIZE <= limit
            button.setVisible(fits)
            shown += fits
            y += RAIL_BUTTON_SIZE + RAIL_SPACING
        self._pin_separator.setGeometry(x + 6, top + PIN_SEPARATOR_HEIGHT // 2 - 2, RAIL_BUTTON_SIZE - 12, 1)
        self._pin_separator.setVisible(shown > 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_pins()

    def page_button(self, key):
        return self._page_buttons.get(key)

    def current_page(self):
        return self._current

    def marked_button(self):
        """選んだ印を付けるボタン。パネルを出していて、その固定が見えていれば固定の方。"""
        pin = self._pin_buttons.get(self._open_pin) if self._current == PLUGINS_PAGE else None
        if pin is not None and pin.isCheckable() and not pin.isHidden():
            return pin
        return self._page_buttons.get(self._current)

    def _on_clicked(self, key):
        self.page_clicked.emit(key)
        self.select_page(key)

    def select_page(self, key):
        self._current = key
        # ページの切り替え(重い)を先に済ませ、描けてから四角を動かす
        self._move_mark(before_slide=lambda: self.page_requested.emit(key))

    def _move_mark(self, animate=True, before_slide=None):
        button = self.marked_button()
        start = self._plate_rect() if button is not self._plate_button else None
        if button is not None:
            button.setChecked(True)
        self._plate_button = button
        if before_slide is not None:
            before_slide()
        if start is not None and animate:
            self._slide_plate(start, self._plate_rect())
        self.update()

    def _plate_rect(self):
        button = self._plate_button
        if button is None or not button.isVisible():
            return None
        return QRectF(button.geometry())

    def _slide_plate(self, start, end):
        """先に進む側の辺を先に、後ろの辺を遅れて動かす(四角が伸びてから縮み、にゅるっと移る)。"""
        if start is None or end is None or start == end or not motion.is_enabled() or not self.isVisible():
            self._sliding = None
            return
        downward = end.top() > start.top()
        self._sliding = QRectF(start)

        def step(progress):
            lead = _ease_out(min(1.0, progress / RAIL_LEAD_SHARE))
            trail = _ease_out(max(0.0, (progress - RAIL_TRAIL_DELAY) / (1.0 - RAIL_TRAIL_DELAY)))
            top_t, bottom_t = (trail, lead) if downward else (lead, trail)
            top = start.top() + (end.top() - start.top()) * top_t
            bottom = start.bottom() + (end.bottom() - start.bottom()) * bottom_t
            self._sliding = QRectF(start.left(), top, start.width(), bottom - top)
            self.update()

        def finish():
            self._sliding = None
            self.update()

        motion.animate_value(self, "_motion_plate", 0.0, 1.0, step, finish, RAIL_SLIDE_MS, after_paint=True)

    def paintEvent(self, event):
        super().paintEvent(event)
        rect = self._sliding if self._sliding is not None else self._plate_rect()
        if rect is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.current_tokens()["accent"]))
        painter.drawRoundedRect(rect, theme.RADIUS_LG, theme.RADIUS_LG)
        painter.end()

    def refresh_icons(self):
        for button in self.findChildren(QToolButton, "rail_button"):
            name = button.property("iconName")
            if not name:
                continue
            button.setIcon(checkable_icon(name) if button.isCheckable() else themed_icon(name, size=20))
