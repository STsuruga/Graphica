"""「種別」のコンボの名前の前の絵(gui/widgets/plot_type_icons.py)。"""
import pytest
from PySide6.QtCore import QEvent, QSize
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QComboBox

from graphica.core.plugin_catalog import LOADED, PluginEntry
from graphica.gui import theme
from graphica.gui.widgets.plot_type_icons import ICON_SIZE, PLOT_TYPE_GLYPHS, PlotTypeIcons
from test_main_window import _make_isolated_plotter_app

BUILTIN = ["Line", "Scatter", "Line+Scatter", "Area", "Bar", "Step", "Density Scatter", "Z-Color Scatter"]


@pytest.fixture
def window(tmp_path, monkeypatch, qapp):
    w = _make_isolated_plotter_app(tmp_path, monkeypatch)
    yield w
    w.close()


def _combo(names, plugin_pixmap=lambda *_args: None):
    combo = QComboBox()
    combo.addItems(names)
    return combo, PlotTypeIcons(combo, plugin_pixmap)


def _image(combo, name, mode=QIcon.Mode.Normal, ratio=1.0):
    return combo.itemIcon(combo.findText(name)).pixmap(ICON_SIZE, ratio, mode).toImage()


def _strongest(image):
    pixels = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    return max(pixels, key=lambda pixel: pixel.alpha())


def _close(color, token):
    """縁の半透明の点は、乗算済みアルファから戻すときに色が少しずれる。"""
    wanted = QColor(theme.current_tokens()[token])
    return all(abs(a - b) <= 2 for a, b in zip(color.getRgb()[:3], wanted.getRgb()[:3], strict=True))


def test_the_window_keeps_the_names_and_order_and_adds_icons(window):
    combo = window.ui.plot_type_combo
    assert [combo.itemText(i) for i in range(len(BUILTIN))] == BUILTIN
    assert all(combo.itemData(i) is None for i in range(combo.count()))  # 値は今までどおり、表示の文字
    assert not any(combo.itemIcon(i).isNull() for i in range(combo.count()))


def test_every_known_type_has_a_different_picture(qapp):
    combo, _icons = _combo(list(PLOT_TYPE_GLYPHS))
    images = [_image(combo, name) for name in PLOT_TYPE_GLYPHS]
    assert set(BUILTIN) <= set(PLOT_TYPE_GLYPHS)
    for i, image in enumerate(images):
        assert _strongest(image).alpha() > 150
        assert all(image != other for other in images[i + 1:])


@pytest.mark.parametrize("name", list(PLOT_TYPE_GLYPHS))
def test_pictures_do_not_touch_the_edge(qapp, name):
    """端の点や線が切れていない(左右の1列が透明)。"""
    combo, _icons = _combo([name])
    image = _image(combo, name, ratio=2.0)
    for x in (0, image.width() - 1):
        assert all(image.pixelColor(x, y).alpha() == 0 for y in range(image.height()))


def test_colors_follow_the_state_and_the_theme(window):
    combo = window.ui.plot_type_combo
    for dark in (False, True):
        window._on_toggle_dark_mode(dark)
        for name in ("Line", "Bar", "Step"):
            assert _close(_strongest(_image(combo, name)), "text_secondary")
            assert _close(_strongest(_image(combo, name, QIcon.Mode.Selected)), "accent_fg")
            assert _close(_strongest(_image(combo, name, QIcon.Mode.Disabled)), "text_muted")


def test_z_color_is_colorful_until_disabled(qapp):
    combo, _icons = _combo(["Z-Color Scatter"])

    def hues(mode):
        image = _image(combo, "Z-Color Scatter", mode)
        return {round(c.hue() / 30) for x in range(image.width()) for y in range(image.height())
                if (c := image.pixelColor(x, y)).alpha() == 255 and c.saturation() > 90}

    assert len(hues(QIcon.Mode.Normal)) >= 4
    assert not hues(QIcon.Mode.Disabled)


@pytest.mark.parametrize("ratio", [1.0, 1.25, 1.5, 2.0])
def test_pictures_are_redrawn_for_the_screen_scale(qapp, monkeypatch, ratio):
    combo, _icons = _combo(["Line"])
    monkeypatch.setattr(combo, "devicePixelRatioF", lambda: ratio, raising=False)
    QApplication.sendEvent(combo, QEvent(QEvent.Type.DevicePixelRatioChange))
    image = combo.itemIcon(0).pixmap(ICON_SIZE, ratio)
    assert image.size() == QSize(round(ICON_SIZE.width() * ratio), round(ICON_SIZE.height() * ratio))


def test_an_unknown_type_uses_its_plugins_picture_or_the_common_one(qapp):
    asked = []

    def plugin_pixmap(name, size, _token):
        asked.append(name)
        if name != "自分の絵がある種類":
            return None
        pixmap = QPixmap(size, size)
        pixmap.fill(QColor("#ff0000"))
        return pixmap

    combo, _icons = _combo(["Line", "自分の絵がある種類", "絵の無い種類"], plugin_pixmap)
    assert set(asked) == {"自分の絵がある種類", "絵の無い種類"}
    assert _strongest(_image(combo, "自分の絵がある種類")).name() == "#ff0000"
    assert _strongest(_image(combo, "自分の絵がある種類", QIcon.Mode.Disabled)).alpha() < 160
    assert _close(_strongest(_image(combo, "絵の無い種類")), "text_secondary")


def test_the_plugin_page_finds_the_plugin_that_added_the_type(window, monkeypatch):
    entry = PluginEntry(folder="my_plugin", name="my_plugin", status=LOADED, title="My Plugin", plot_types=["私の種類"])
    monkeypatch.setattr(window.plugin_page, "_catalog", lambda: [entry])
    found = window.plugin_page.plot_type_pixmap("私の種類", 16, "text_secondary")
    assert found is not None and not found.isNull()
    assert window.plugin_page.plot_type_pixmap("知らない種類", 16, "text_secondary") is None


def test_the_field_keeps_its_height(qapp):
    plain = QComboBox()
    plain.addItems(BUILTIN)
    combo, _icons = _combo(BUILTIN)
    font = plain.font()
    font.setPixelSize(16)  # テストの書体は実際の書体(9pt で高さ 16 前後)より低いので、高さをそろえる
    plain.setFont(font)
    combo.setFont(font)
    assert combo.sizeHint().height() == plain.sizeHint().height()


def test_refreshing_the_icons_does_not_change_the_choice(window):
    combo = window.ui.plot_type_combo
    combo.setCurrentText("Step")
    changes = []
    combo.currentIndexChanged.connect(changes.append)
    window.plot_type_icons.refresh()
    assert combo.currentText() == "Step" and not changes
