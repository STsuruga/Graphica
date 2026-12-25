"""プラグインの絵: plugin.json の icon、公開中のプラグイン用の線画、名前の文字の順に選ぶ。"""
import logging
import os

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImageReader, QPainter, QPen, QPixmap

from graphica.gui import theme
from graphica.gui.shell.icons import checkable_icon, themed_icon

logger = logging.getLogger(__name__)

COLOR_STUDIO_FOLDER = "color_studio"
# 公開中のプラグインのフォルダ名 -> assets/icons の線画。ここに無いものは名前の文字になるので、足し忘れても困らない
LINE_ICONS = {
    COLOR_STUDIO_FOLDER: "palette",
    "element_constants": "atom",
    "mass_spec": "plugin-mass-spec",
    "data_sheet": "table",
    "nmr": "plugin-nmr",
    "digitizer": "plugin-digitizer",
}
MAX_ICON_BYTES = 1024 * 1024
MAX_ICON_PIXELS = 2048
_ICON_FORMATS = {".png": b"png", ".jpg": b"jpeg", ".jpeg": b"jpeg"}


def load_plugin_icon(path, size, ratio=1.0):
    """プラグインのフォルダの絵。読めない・大きすぎるときは None。

    展開する前に、ファイルの大きさと画素数を確かめる(小さなファイルでも、展開すると巨大になる画像がある)。
    形式は拡張子で決め、中身からは推測させない(中身が SVG などの別の形式のものを読まない)。
    """
    try:
        if not path or not 0 < os.path.getsize(path) <= MAX_ICON_BYTES:
            return None
    except OSError:
        return None
    reader = QImageReader()
    reader.setAutoDetectImageFormat(False)
    reader.setFormat(_ICON_FORMATS.get(os.path.splitext(path)[1].lower(), b"png"))
    reader.setFileName(path)
    full = reader.size()
    if not full.isValid() or max(full.width(), full.height()) > MAX_ICON_PIXELS:
        return None
    pixels = round(size * ratio)
    reader.setScaledSize(full.scaled(pixels, pixels, Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1)))
    image = reader.read()
    if image.isNull():
        logger.info("プラグインの絵を読めません: %s (%s)", path, reader.errorString())
        return None
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def letter_labels(titles):
    """名前ごとの1〜2文字。並べたときに見分けられるよう、同じものは出さない(出しようが無いときだけ重なる)。"""
    labels, used = [], set()
    for title in titles:
        words = "".join(c if c.isalnum() else " " for c in title).split() or ["?"]
        first, rest = words[0][0].upper(), "".join(words)[1:]
        candidates = [first] if not first.isascii() else []
        if len(words) > 1:
            candidates.append(first + words[1][0].upper())
        rest = sorted(rest, key=lambda c: not c.isdigit())  # 番号だけが違う名前は、番号で見分ける
        candidates += [first + c for c in rest] + [f"{first}{n}" for n in range(2, 100)]
        label = next((c for c in candidates if c not in used), candidates[0])
        used.add(label)
        labels.append(label)
    return labels


def _letter_pixmap(label, size, token, ratio):
    pixmap = QPixmap(round(size * ratio), round(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    color = QColor(theme.current_tokens()[token])
    painter.setPen(QPen(color, 1.5))
    painter.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), 5, 5)
    font = QFont(painter.font())
    font.setBold(True)
    font.setPixelSize(round(size * (0.6 if len(label) == 1 else 0.48)))
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, label)
    painter.end()
    return pixmap


def plugin_pixmap(entry, label, size, token="text_secondary", ratio=1.0):
    """一覧の行の絵。label は letter_labels() で決めた文字。"""
    own = load_plugin_icon(entry.icon_path, size, ratio)
    if own is not None:
        return own
    if entry.folder in LINE_ICONS:
        return themed_icon(LINE_ICONS[entry.folder], size=size, token=token).pixmap(QSize(size, size))
    return _letter_pixmap(label, size, token, ratio)


def plugin_rail_icon(entry, label, size=20, ratio=1.0):
    """帯のボタンの絵(押していないときと、強調の色の上で色を変える)。"""
    own = load_plugin_icon(entry.icon_path, size, ratio)
    if own is not None:
        return QIcon(own)
    if entry.folder in LINE_ICONS:
        return checkable_icon(LINE_ICONS[entry.folder], size=size)
    result = QIcon()
    for state, token in ((QIcon.State.Off, "text_secondary"), (QIcon.State.On, "on_accent")):
        result.addPixmap(_letter_pixmap(label, size, token, ratio), QIcon.Mode.Normal, state)
    return result
