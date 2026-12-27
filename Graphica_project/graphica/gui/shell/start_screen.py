"""データが無いときに、グラフのカードの上に重ねる案内(ファイルを落とす枠・最近使ったファイル・空のグラフから始める)。

図には描かず Qt の部品として重ねるだけなので、書き出しやコピーの絵には写らない。いつ出すかは empty_state.py が決める。
"""
import json
import os
from datetime import date, timedelta

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (QBoxLayout, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from graphica.core.i18n import get_language, tr
from graphica.gui import app_settings, theme
from graphica.gui.shell.icons import themed_icon
from graphica.gui.widgets import ElidedLabel
from graphica.models.project import PROJECT_FILE_EXTENSIONS

CONTENT_WIDTH = 460
MIN_RECENT_ROWS = 2
MAX_RECENT_ROWS = 4
# カードの枠線の内側に収める
CARD_BORDER = 1
_MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def recent_file_dates(settings):
    """最近使ったファイルを最後に開いた日 {パス: "2026-12-24"}。ファイルには触らない(つながらない共有フォルダで固まる)。"""
    try:
        dates = json.loads(app_settings.RECENT_FILE_DATES.read(settings) or "{}")
    except (TypeError, ValueError):
        return {}
    return dates if isinstance(dates, dict) else {}


def day_text(iso_day, today):
    """「きょう」「きのう」「12月24日」。日付として読めなければ空。"""
    try:
        day = date.fromisoformat(iso_day)
    except (TypeError, ValueError):
        return ""
    if day == today:
        return tr("きょう")
    if day == today - timedelta(days=1):
        return tr("きのう")
    if get_language() == "en":
        text = f"{_MONTHS_EN[day.month - 1]} {day.day}"
        return text if day.year == today.year else f"{text}, {day.year}"
    text = f"{day.month}月{day.day}日"
    return text if day.year == today.year else f"{day.year}年{text}"


def _button(text, object_name=None):
    button = QPushButton(text)
    if object_name:
        button.setObjectName(object_name)
    # ダイアログの外の QPushButton は、これが無いと Enter で押せない
    button.setAutoDefault(True)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class RecentFileRow(QPushButton):
    def __init__(self, path, day, parent=None):
        super().__init__(parent)
        self.path = path
        name = os.path.basename(path)
        self.setObjectName("start_recent_row")
        self.setAutoDefault(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(path)
        self.setAccessibleName(f"{name} {day}".strip())
        self._icon_name = "chart-line" if path.lower().endswith(PROJECT_FILE_EXTENSIONS) else "table"
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(8)
        self._icon_label = QLabel()
        self.name_label = ElidedLabel(name)
        self.name_label.setObjectName("start_recent_name")
        self.day_label = QLabel(day)
        self.day_label.setObjectName("start_recent_day")
        layout.addWidget(self._icon_label)
        layout.addWidget(self.name_label, 1)
        layout.addWidget(self.day_label)
        for label in (self._icon_label, self.name_label, self.day_label):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        theme.set_own_size(self, height=theme.CONTROL_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.refresh_icon()

    def refresh_icon(self):
        self._icon_label.setPixmap(themed_icon(self._icon_name, size=16).pixmap(16, 16))


class StartScreen(QWidget):
    open_requested = Signal()
    sample_requested = Signal()
    recent_requested = Signal(str)
    empty_graph_requested = Signal()

    def __init__(self, card, settings):
        super().__init__(card)
        self.setObjectName("start_screen")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._settings = settings
        self._recent_files = []
        self.recent_rows = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        self._scroll = QScrollArea()
        self._scroll.setObjectName("start_scroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self._scroll)
        page = QWidget()
        page.setObjectName("start_page")
        self._scroll.setWidget(page)
        centering = QHBoxLayout(page)
        centering.setContentsMargins(8, 8, 8, 8)
        self._column = QWidget()
        self._column.setMaximumWidth(CONTENT_WIDTH)
        centering.addStretch(1)
        centering.addWidget(self._column, 1000)
        centering.addStretch(1)
        column = QVBoxLayout(self._column)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addStretch(1)
        column.addWidget(self._build_drop_box())
        column.addWidget(self._build_recent())
        column.addSpacing(8)
        self.empty_button = _button(tr("空のグラフから始める"), "start_link")
        self.empty_button.clicked.connect(self.empty_graph_requested)
        column.addWidget(self.empty_button, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addStretch(1)

        self.hide()
        self.refresh_icons()
        card.installEventFilter(self)

    def _build_drop_box(self):
        box = QFrame()
        box.setObjectName("start_drop_box")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(16, 24, 16, 24)
        layout.setSpacing(8)
        self._drop_icon = QLabel()
        self._drop_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel(tr("ここにファイルを落とす"))
        title.setObjectName("start_title")
        kinds = QLabel(tr("CSV・Excel・Graphica のファイル(.gra)"))
        kinds.setObjectName("start_note")
        for label in (title, kinds):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
        self.open_button = _button(tr("ファイルを開く..."), "start_open_button")
        self.open_button.setProperty("primaryButton", True)
        self.sample_button = _button(tr("サンプルで試す"), "start_sample_button")
        self.open_button.clicked.connect(self.open_requested)
        self.sample_button.clicked.connect(self.sample_requested)
        self._buttons = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._buttons.setSpacing(8)
        self._buttons.addStretch(1)
        self._buttons.addWidget(self.open_button)
        self._buttons.addWidget(self.sample_button)
        self._buttons.addStretch(1)
        layout.addWidget(self._drop_icon)
        layout.addWidget(title)
        layout.addWidget(kinds)
        layout.addSpacing(8)
        layout.addLayout(self._buttons)
        return box

    def _build_recent(self):
        self.recent_box = QWidget()
        layout = QVBoxLayout(self.recent_box)
        layout.setContentsMargins(0, 16, 0, 0)
        layout.setSpacing(0)
        line = QFrame()
        line.setObjectName("start_line")
        line.setFixedHeight(1)
        heading = QLabel(tr("最近使ったファイル"))
        heading.setObjectName("start_heading")
        self._rows_layout = QVBoxLayout()
        self._rows_layout.setSpacing(0)
        layout.addWidget(line)
        layout.addSpacing(12)
        layout.addWidget(heading)
        layout.addSpacing(4)
        layout.addLayout(self._rows_layout)
        self.recent_box.hide()
        return self.recent_box

    def set_recent_files(self, paths):
        """無くなったファイルも、「最近使ったファイル」のメニューと同じく並べる(押したときに知らせて外す)。"""
        dates = recent_file_dates(self._settings)
        today = date.today()
        entries = [(path, day_text(dates.get(path), today)) for path in paths[:MAX_RECENT_ROWS]]
        if entries == self._recent_files:
            return
        self._recent_files = entries
        for row in self.recent_rows:
            self._rows_layout.removeWidget(row)
            row.hide()
            # 押した行の知らせの途中で並べ直すことがあるので、すぐには消さない
            row.deleteLater()
        self.recent_rows = []
        for path, day in entries:
            row = RecentFileRow(path, day)
            row.clicked.connect(lambda _checked=False, p=path: self.recent_requested.emit(p))
            self._rows_layout.addWidget(row)
            self.recent_rows.append(row)
        # 行は後から作るので、キーボードで移る順を見た目の順に直す
        order = [self.sample_button, *self.recent_rows, self.empty_button]
        for before, after in zip(order, order[1:]):
            QWidget.setTabOrder(before, after)
        self.recent_box.setVisible(bool(entries))
        self._fit()

    def refresh_icons(self):
        # 拡大した画面でもにじまないよう、倍の大きさで描いて縮める
        picture = themed_icon("file-download", size=80, token="accent_fg").pixmap(80, 80)
        picture.setDevicePixelRatio(picture.width() / 40)
        self._drop_icon.setPixmap(picture)
        for row in self.recent_rows:
            row.refresh_icon()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is self.parentWidget():
            self._cover_card()
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        super().showEvent(event)
        self._cover_card()

    def _cover_card(self):
        inset = CARD_BORDER
        self.setGeometry(self.parentWidget().rect().adjusted(inset, inset, -inset, -inset))
        self._fit()

    def _fit(self):
        """狭ければボタンを縦に、低ければ最近使ったファイルを減らす(それでも入らなければスクロール)。"""
        room = self._scroll.viewport().width() - 20
        side_by_side = self.open_button.sizeHint().width() + self.sample_button.sizeHint().width() + 48 <= room
        self._buttons.setDirection(QBoxLayout.Direction.LeftToRight if side_by_side
                                   else QBoxLayout.Direction.TopToBottom)
        for row in self.recent_rows:
            row.show()
        for row in reversed(self.recent_rows[MIN_RECENT_ROWS:]):
            self._column.layout().activate()
            if self._column.layout().totalSizeHint().height() + 20 <= self._scroll.viewport().height():
                break
            row.hide()
