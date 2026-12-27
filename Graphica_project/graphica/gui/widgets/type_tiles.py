"""グラフの種類の小さな絵(draw_glyph)と、シンプル表示で「種別」のコンボの代わりに出すタイル(線・点・線+点・棒)。"""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QSizePolicy, QToolButton, QWidget

from graphica.gui import theme

GLYPHS = ("line", "scatter", "line_scatter", "bar", "area", "step", "density", "z_color", "stick", "nmr_integral",
          "nmr_peaks")
# 値で色が変わる点(左から右へ)。明暗どちらの背景でも見える濃さ
Z_COLORS = ("#6a5acd", "#2f86d1", "#1fa187", "#7cb342", "#e09f1f")
# 線だけの絵。20×16 の枠の座標(SVG の path と同じ書き方の M / L / C だけ)
_STROKES = {
    "step": ("M1 14 L5 14 L5 8 L10 8 L10 11 L14 11 L14 3 L19 3",),
    "stick": ("M1 15 L19 15", "M3.5 15 L3.5 9", "M7 15 L7 3", "M10 15 L10 11", "M13.5 15 L13.5 6", "M17 15 L17 12"),
    "nmr_integral": ("M1 14 L6 14 C8.5 14 8.7 7 10 7 C11.3 7 11.5 14 14 14 L19 14",),
    "nmr_peaks": ("M1 15 L3.5 15 C5 15 5 8 6 8 C7 8 7 15 8.5 15 L11 15 C12.6 15 12.6 6 13.7 6 C14.8 6 15 15 16.5 15 L19 15",
                  "M6 2 L6 5.5", "M13.7 1 L13.7 3.5"),
}
_INTEGRAL_CURVE = "M3 9.5 L7 9.5 C10 9.5 10 2 13 2 L17 2"
# 密度の点: (x, y, 濃さ)。真ん中が濃く、外が薄い
_DENSITY_POINTS = ((10, 8, 1.0), (7.6, 9.4, 1.0), (12.2, 6.8, 1.0), (10.6, 11, 0.6), (8.6, 5.2, 0.6), (13.8, 9.8, 0.6),
                   (4.6, 7.4, 0.35), (5.2, 12.4, 0.35), (15.6, 4.6, 0.35), (2.2, 11, 0.2), (12.6, 2.2, 0.2),
                   (17.8, 8.2, 0.2), (15.2, 13.4, 0.2))


def _path(text, rect):
    """M / L / C だけの線を、20×16 の枠から rect に移す。"""
    def points(numbers):
        return [QPointF(rect.x() + rect.width() * a / 20, rect.y() + rect.height() * b / 16)
                for a, b in zip(numbers[::2], numbers[1::2], strict=True)]

    path = QPainterPath()
    for part in text.replace("M", "|M").replace("L", "|L").replace("C", "|C").split("|")[1:]:
        found = points([float(number) for number in part[1:].split()])
        {"M": path.moveTo, "L": path.lineTo, "C": path.cubicTo}[part[0]](*found)
    return path


def draw_glyph(painter, glyph, rect, color, colorful=True, fine=False):
    """種類の小さな絵。rect の中に収める。

    colorful が False なら、色の付いた絵も color だけで描く(使えないとき)。fine は文字の行に並べる小さい絵用で、
    点と線を細くする(タイルと同じ太さだと、点どうしがくっついて「点」と「線+点」を見分けられない)。
    """
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(color)
    pen.setWidthF(1.3 if fine else 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    # 右下がりから持ち上がる、測定データらしい形
    points = [QPointF(x + w * fx, y + h * fy) for fx, fy in
              ((0.05, 0.85), (0.3, 0.45), (0.55, 0.6), (0.8, 0.2), (0.95, 0.3))]
    if glyph == "area":
        fill = QColor(color)
        fill.setAlphaF(fill.alphaF() * 0.28)
        base = y + h * 0.97
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPolygon(QPolygonF([*points, QPointF(points[-1].x(), base), QPointF(points[0].x(), base)]))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
    if glyph in ("line", "line_scatter", "area"):
        for a, b in zip(points, points[1:]):
            painter.drawLine(a, b)
    if glyph in ("scatter", "line_scatter"):
        painter.setBrush(color)
        radius = 1.9 if glyph == "line_scatter" else 2.2
        if fine:
            painter.setPen(Qt.PenStyle.NoPen)
            radius = 1.7
        for point in points:
            painter.drawEllipse(point, radius, radius)
    if glyph == "bar":
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        bar_w = w * 0.16
        for fx, fh in ((0.12, 0.45), (0.42, 0.85), (0.72, 0.6)):
            painter.drawRoundedRect(QRectF(x + w * fx, y + h * (1 - fh), bar_w, h * fh), 1, 1)
    if glyph == "z_color":
        painter.setPen(Qt.PenStyle.NoPen)
        for point, name in zip(points, Z_COLORS, strict=True):
            painter.setBrush(QColor(name) if colorful else color)
            painter.drawEllipse(point, 1.8, 1.8)
    if glyph == "density":
        painter.setPen(Qt.PenStyle.NoPen)
        for px, py, strength in _DENSITY_POINTS:
            fill = QColor(color)
            fill.setAlphaF(fill.alphaF() * strength)
            painter.setBrush(fill)
            painter.drawEllipse(QPointF(x + w * px / 20, y + h * py / 16), 1.5, 1.5)
    if glyph in _STROKES:
        pen.setWidthF(1.3)
        painter.setPen(pen)
        for stroke in _STROKES[glyph]:
            painter.drawPath(_path(stroke, rect))
    if glyph == "nmr_integral":
        pen.setWidthF(1.1)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setDashPattern([1.8, 1.4])
        painter.setPen(pen)
        painter.drawPath(_path(_INTEGRAL_CURVE, rect))
    painter.restore()


class _TypeTile(QToolButton):
    def __init__(self, glyph, text, parent=None):
        super().__init__(parent)
        self._glyph = glyph
        self.setObjectName("type_tile")
        self.setText(text)
        self.setCheckable(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(48)
        # 文字は下に寄せ、上の空きに絵を描く
        self.setStyleSheet("padding-top: 22px;")  # 段階外: 絵の高さの分

    def sizeHint(self):
        return QSize(56, 48)

    def paintEvent(self, event):
        super().paintEvent(event)
        tokens = theme.current_tokens()
        color = QColor(tokens["accent_fg"] if self.isChecked() else tokens["text_secondary"])
        painter = QPainter(self)
        size = 20
        draw_glyph(painter, self._glyph, QRectF((self.width() - size) / 2, 5, size, 16), color)
        painter.end()


class TypeTileGroup(QWidget):
    """QComboBox と同じ呼び方ができるタイルの列(ComboMirror で今の「種別」のコンボと同期させる)。"""

    currentIndexChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.idClicked.connect(self.setCurrentIndex)
        self._items = []
        self._current = -1

    def addTile(self, glyph, text, data):
        if glyph not in GLYPHS:
            raise ValueError(f"知らない絵: {glyph}")
        tile = _TypeTile(glyph, text, self)
        index = len(self._items)
        self._items.append((text, data))
        self._group.addButton(tile, index)
        self.layout().addWidget(tile)
        if self._current < 0:
            self.setCurrentIndex(0)
        return index

    def count(self):
        return len(self._items)

    def itemText(self, index):
        return self._items[index][0] if 0 <= index < len(self._items) else ""

    def itemData(self, index):
        return self._items[index][1] if 0 <= index < len(self._items) else None

    def findData(self, data):
        for index, (_, item_data) in enumerate(self._items):
            if item_data == data:
                return index
        return -1

    def currentIndex(self):
        return self._current

    def currentData(self):
        return self.itemData(self._current)

    def setCurrentIndex(self, index):
        if index < -1 or index >= len(self._items) or index == self._current:
            return
        self._current = index
        if index >= 0:
            self._group.button(index).setChecked(True)
        else:
            # 4つに無い種類(面・ステップ・プラグインの種類など)のときは、どれも選ばない
            self._group.setExclusive(False)
            for button in self._group.buttons():
                button.setChecked(False)
            self._group.setExclusive(True)
        self.currentIndexChanged.emit(index)
