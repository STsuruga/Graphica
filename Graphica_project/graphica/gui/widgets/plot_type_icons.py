"""「種別」のコンボの、名前の前の小さな絵。値と並びはコンボのまま、項目に QIcon を付けるだけ。"""
from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from graphica.gui import theme
from graphica.gui.icon_utils import icon
from graphica.gui.widgets.type_tiles import draw_glyph

# 高さは文字の行に収まる 16(これより高いと、コンボの欄が高くなる)
ICON_SIZE = QSize(22, 16)
# 点の丸と線の太さがはみ出さない余白を残す
_GLYPH_RECT = QRectF(2, 1.5, 18, 13)
# Dataset.plot_type の値 -> draw_glyph の絵。Stick と NMR は公開中のプラグインの種類
PLOT_TYPE_GLYPHS = {
    "Line": "line",
    "Scatter": "scatter",
    "Line+Scatter": "line_scatter",
    "Area": "area",
    "Bar": "bar",
    "Step": "step",
    "Density Scatter": "density",
    "Z-Color Scatter": "z_color",
    "Stick": "stick",
    "NMR 積分": "nmr_integral",
    "NMR ピーク": "nmr_peaks",
}
_MODE_TOKENS = ((QIcon.Mode.Normal, "text_secondary"), (QIcon.Mode.Selected, "accent_fg"),
                (QIcon.Mode.Disabled, "text_muted"))


class PlotTypeIcons(QObject):
    """コンボの各項目に絵を付け、テーマ(refresh)と画面の倍率が変わったら作り直す。

    plugin_pixmap(種類の名前, 大きさ(px), 色のトークン) は、表に無い種類の絵(その種類を足したプラグインの絵)。
    無ければ None を返す。
    """

    def __init__(self, combo, plugin_pixmap):
        super().__init__(combo)
        self._combo = combo
        self._plugin_pixmap = plugin_pixmap
        combo.setIconSize(ICON_SIZE)
        combo.installEventFilter(self)
        self.refresh()

    def eventFilter(self, _watched, event):
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            self.refresh()
        return False

    def refresh(self):
        ratio = self._combo.devicePixelRatioF()
        for index in range(self._combo.count()):
            self._combo.setItemIcon(index, self._icon(self._combo.itemText(index), ratio))

    def _icon(self, type_name, ratio):
        result = QIcon()
        for mode, token in _MODE_TOKENS:
            result.addPixmap(self._pixmap(type_name, token, ratio, enabled=mode != QIcon.Mode.Disabled), mode)
        return result

    def _pixmap(self, type_name, token, ratio, enabled):
        pixmap = QPixmap(round(ICON_SIZE.width() * ratio), round(ICON_SIZE.height() * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        glyph = PLOT_TYPE_GLYPHS.get(type_name)
        if glyph is not None:
            draw_glyph(painter, glyph, _GLYPH_RECT, QColor(theme.current_tokens()[token]), colorful=enabled,
                       fine=True)
        else:
            side = ICON_SIZE.height()
            pixels = round(side * ratio)
            if not enabled:
                # プラグインの絵は色を替えられないので、ふだんの絵を薄くする
                token = "text_secondary"
                painter.setOpacity(0.5)
            drawn = self._plugin_pixmap(type_name, pixels, token)
            if drawn is None:
                drawn = icon("puzzle", color=theme.current_tokens()[token], size=pixels).pixmap(pixels, pixels)
            fitted = drawn.size().scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawPixmap(QRectF((ICON_SIZE.width() - fitted.width()) / 2, (side - fitted.height()) / 2,
                                      fitted.width(), fitted.height()), drawn, QRectF(drawn.rect()))
        painter.end()
        return pixmap
