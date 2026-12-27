"""押した処理の様子を自分で見せるボタン。「しました」は、処理が本当に終わったときにだけ show_done() で出す。"""
from typing import NamedTuple

from PySide6.QtCore import QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainterPath
from PySide6.QtWidgets import QPushButton, QSizePolicy, QStyle, QStyleOptionButton, QStylePainter

from graphica.gui import icon_utils, motion, theme

LINE_HEIGHT, LINE_SHARE, LINE_MS = 3, 0.35, 1100


class Look(NamedTuple):
    """1つの状態の見た目。before / after は文字の前と後ろの絵(アイコンの名前か QIcon)、色は theme のトークンの名前。"""
    text: str
    before: str | QIcon | None = None
    after: str | None = None
    text_color: str = "text_primary"
    icon_color: str = "text_primary"


class ProgressButton(QPushButton):
    """絵と文字を真ん中に並べる。幅は状態で変えず、狭くて入らない絵や文字は省く。"""

    def __init__(self, idle, busy, done, *, done_ms=1600, margin=8, before_size=14, after_size=17, gap=5):
        super().__init__()
        self._looks = (idle, busy, done)
        self._margin, self._before_size, self._after_size, self._gap = margin, before_size, after_size, gap
        self._line_at = None  # 線の場所(0 = 左の外、1 = 右の外)。流れていなければ None
        self._done_timer = QTimer(self)
        self._done_timer.setSingleShot(True)
        self._done_timer.setInterval(done_ms)
        self._done_timer.timeout.connect(self.show_idle)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._show(idle)

    @property
    def look(self):
        return self._look

    def is_on_screen(self):
        return self.isVisible() and not self.visibleRegion().isEmpty()

    # --- 状態 ---

    def show_idle(self):
        self._show(self._looks[0])

    def show_busy(self, flow=True):
        """画面を止める処理の前なら flow=False(線は動けないので文字だけにし、始まる前に描き終える)。"""
        self._show(self._looks[1])
        if flow:
            self._start_line()
        else:
            self.repaint()

    def show_done(self):
        if self.isVisible():
            self._show(self._looks[2])
            self._done_timer.start()
        else:
            self.show_idle()

    def is_busy(self):
        return self._look is self._looks[1]

    def _show(self, look):
        self._done_timer.stop()
        self._stop_line()
        self._look = look
        self.setText(look.text)
        # QSS が「終わった」の地の色を選ぶ
        done = look is self._looks[2]
        if self.property("showsDone") != done:
            self.setProperty("showsDone", done)
            self.style().unpolish(self)
            self.style().polish(self)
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
        if self.is_busy():
            self._start_line()

    def hideEvent(self, event):
        super().hideEvent(event)
        if self.is_busy():
            self._stop_line()
        else:
            self.show_idle()

    # --- 大きさと描画 ---

    def _width_of(self, look, with_icons=True):
        width = self.fontMetrics().horizontalAdvance(look.text)
        if with_icons and look.before:
            width += self._before_size + self._gap
        if with_icons and look.after:
            width += self._after_size + self._gap
        return width

    def sizeHint(self):
        self.ensurePolished()
        idle, busy, done = self._looks
        # 終わったときのチェックは、入るときだけ出す(狭い行で、ふだんの絵と文字を優先する)
        width = max(self._width_of(idle), self._width_of(busy), self._width_of(done, with_icons=False))
        return QSize(width + 2 * self._margin, super().sizeHint().height())

    def minimumSizeHint(self):
        """文字の広い環境で画面の幅を押し広げないよう、ふだんの文字だけが入る幅まで縮める。"""
        self.ensurePolished()
        return QSize(self._width_of(self._looks[0], with_icons=False) + 2 * self._margin, self.sizeHint().height())

    def _fitting_look(self):
        look, room = self._look, self.width() - 2 * self._margin
        if self._width_of(look) <= room:
            return look
        without_icons = look._replace(before=None, after=None)
        if look is self._looks[2] and self._width_of(without_icons) > room:
            return look._replace(text="")  # チェックだけでも終わったことは分かる
        return without_icons

    def paintEvent(self, _event):
        tokens = theme.current_tokens()
        painter = QStylePainter(self)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)

        look = self._fitting_look()
        x = (self.width() - self._width_of(look)) // 2
        if look.before:
            self._draw_icon(painter, look.before, x, self._before_size, tokens[look.icon_color])
            x += self._before_size + self._gap
        width = self.fontMetrics().horizontalAdvance(look.text)
        painter.setPen(QColor(tokens[look.text_color]))
        painter.drawText(QRect(x, 0, width + 1, self.height()), Qt.AlignmentFlag.AlignVCenter, look.text)
        if look.after:
            self._draw_icon(painter, look.after, x + width + self._gap, self._after_size, tokens[look.icon_color])
        if self._line_at is not None:
            self._draw_line(painter, QColor(tokens["accent"]))

    def _draw_icon(self, painter, icon, x, size, color):
        if not isinstance(icon, QIcon):
            icon = icon_utils.icon(icon, color, round(size * self.devicePixelRatioF()))
        icon.paint(painter, QRect(x, round((self.height() - size) / 2), size, size))

    def _draw_line(self, painter, color):
        edge = QPainterPath()
        edge.addRoundedRect(QRectF(self.rect()), theme.RADIUS_MD, theme.RADIUS_MD)
        painter.setClipPath(edge)
        length = self.width() * LINE_SHARE
        left = self._line_at * (self.width() + length) - length
        painter.fillRect(QRectF(left, self.height() - LINE_HEIGHT, length, LINE_HEIGHT), color)
