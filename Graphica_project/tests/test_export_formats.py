"""「名前を付けて保存」の6つの形式(PNG・PDF・SVG・TIFF・JPEG・EPS)と、保存の画面での形式の選び方。"""
import re

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure
from PIL import Image
from PySide6.QtWidgets import QFileDialog, QMessageBox

from graphica.core.dataset import Dataset
from graphica.gui import app_settings, notify
from graphica.gui import export_preview_panel as panel_module
from graphica.gui.export_settings import has_translucent_parts, save_figure
from tests.test_main_window import _make_isolated_plotter_app

MM = "ミリメートル (mm)"
RASTER = ("png", "tif", "tiff", "jpg", "jpeg")
VECTOR = ("pdf", "svg", "eps")
TIFF_FILTER = "TIFF (*.tif *.tiff)"


@pytest.fixture
def panel(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    x = np.linspace(0, 10, 30)
    window._add_dataset(Dataset(name="試料", df=pd.DataFrame({"x": x, "y": np.sin(x)}), x_col_name="x", y_col_name="y"),
                        None, select=True)
    window.project.all_plot_settings[0].update({"x_label": "時間 (秒)", "y_label": "強度", "legend_visible": True})
    window._update_plot()
    panel = window.export_preview_panel
    panel.unit_combo.setCurrentIndex(panel.unit_combo.findData(MM))
    _set_size(panel, 120, 80)
    return panel


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(notify, "warning", lambda *a, **k: shown.append(a[2]))
    return shown


def _set_size(panel, width, height):
    panel.width_spinbox.setValue(width)
    panel.height_spinbox.setValue(height)


def _choose(monkeypatch, path, chosen_filter=""):
    """保存の画面の代わり。渡された引数のリストを返す。"""
    calls = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a: calls.append(a) or (str(path), chosen_filter)))
    return calls


def _size_mm(path):
    kind = path.suffix[1:]
    if kind in RASTER:
        with Image.open(path) as image:
            image.load()
            return tuple(side / float(dpi) * 25.4 for side, dpi in zip(image.size, image.info["dpi"], strict=True))
    text = path.read_bytes().decode("latin-1")
    if kind == "pdf":
        points = re.search(r"/MediaBox \[ ?0 0 ([\d.]+) ([\d.]+)", text).groups()
    elif kind == "svg":
        points = re.search(r'<svg[^>]*?width="([\d.]+)pt"', text)[1], re.search(r'<svg[^>]*?height="([\d.]+)pt"', text)[1]
    else:
        assert text.startswith("%!PS-Adobe-3.0 EPSF")
        points = re.search(r"%%HiResBoundingBox: 0\.0+ 0\.0+ ([\d.]+) ([\d.]+)", text).groups()
    return tuple(float(value) / 72 * 25.4 for value in points)


# --- 大きさ ---

@pytest.mark.parametrize("scaled", [False, True])
@pytest.mark.parametrize("extension", RASTER + VECTOR)
def test_every_format_has_the_size_that_was_asked_for(panel, tmp_path, monkeypatch, warnings, extension, scaled):
    panel.scale_text_checkbox.setChecked(scaled)
    _set_size(panel, 60, 40)
    path = tmp_path / f"figure.{extension}"
    _choose(monkeypatch, path)

    panel.save_to_chosen_file()

    assert warnings == []
    assert _size_mm(path) == pytest.approx((60, 40), abs=0.1)
    if extension in RASTER:
        with Image.open(path) as image:
            assert image.size == (round(60 / 25.4 * 150), round(40 / 25.4 * 150))
            assert [round(float(dpi)) for dpi in image.info["dpi"]] == [150, 150]


@pytest.mark.parametrize("extension", ("tif", "jpg"))
def test_a_tiny_scaled_image_keeps_its_size(panel, tmp_path, monkeypatch, extension):
    """とても小さいときは、大きく描いてから縮める別の道を通る。"""
    panel.scale_text_checkbox.setChecked(True)
    panel.width_spinbox.setValue(6)
    path = tmp_path / f"figure.{extension}"
    _choose(monkeypatch, path)
    panel.save_to_chosen_file()
    with Image.open(path) as image:
        assert image.size == (round(6 / 25.4 * 150), round(4 / 25.4 * 150))
        assert [round(float(dpi)) for dpi in image.info["dpi"]] == [150, 150]


# --- 形式ごとの決まり ---

@pytest.mark.parametrize("width", [120, 60, 6])
def test_jpeg_has_a_white_background_even_when_transparent(panel, tmp_path, monkeypatch, width):
    panel.transparent_checkbox.setChecked(True)
    panel.scale_text_checkbox.setChecked(True)
    panel.width_spinbox.setValue(width)
    path = tmp_path / "figure.jpg"
    _choose(monkeypatch, path)
    panel.save_to_chosen_file()
    with Image.open(path) as image:
        assert image.mode == "RGB"
        right, bottom = image.width - 1, image.height - 1
        corners = [image.getpixel(corner) for corner in ((0, 0), (right, 0), (0, bottom), (right, bottom))]
    assert min(min(pixel) for pixel in corners) >= 250


def test_jpeg_of_a_dark_figure_keeps_its_dark_background(panel, tmp_path, monkeypatch):
    """背景を白にすると、明るい色の文字が読めなくなる。"""
    monkeypatch.setattr(panel.main_window, "output_dark_mode", lambda: True)
    panel.transparent_checkbox.setChecked(True)
    path = tmp_path / "figure.jpg"
    _choose(monkeypatch, path)
    panel.save_to_chosen_file()
    with Image.open(path) as image:
        assert max(image.getpixel((0, 0))) < 80


def test_tiff_is_compressed_without_loss_and_can_be_transparent(panel, tmp_path, monkeypatch):
    panel.transparent_checkbox.setChecked(True)
    for name in ("figure.tif", "figure.png"):
        _choose(monkeypatch, tmp_path / name)
        panel.save_to_chosen_file()
    with Image.open(tmp_path / "figure.tif") as tiff, Image.open(tmp_path / "figure.png") as png:
        assert tiff.info["compression"] == "tiff_lzw"
        assert np.array_equal(np.asarray(tiff), np.asarray(png))
        assert tiff.getpixel((0, 0))[3] == 0


def test_eps_defines_every_character_it_draws(panel, tmp_path, monkeypatch):
    """matplotlib の Type 42 の埋め込みは字形の名前が合わず、日本語が消える。"""
    path = tmp_path / "figure.eps"
    _choose(monkeypatch, path)
    panel.save_to_chosen_file()
    text = path.read_text(encoding="latin-1")
    fonts = {block.split()[0]: set(re.findall(r"^/(\S+?)\{", block, re.M))
             for block in re.split(r"/FontName /", text)[1:]}
    drawn = set()
    font = None
    for selected, glyph in re.findall(r"/(\S+) [\d.]+ selectfont|/(\S+) glyphshow", text):
        if selected:
            font = selected
        else:
            drawn.add((font, glyph))
    assert "/FontType 42" not in text
    assert any("Gothic" in name or "Hiragino" in name or "CJK" in name for name, _glyph in drawn) or len(fonts) > 1
    assert drawn and all(glyph in fonts[name] for name, glyph in drawn)


# --- 知らせ ---

@pytest.mark.parametrize("changes, extension, expected", [
    ({}, "eps", 0),
    ({"alpha": 0.5}, "eps", 1),
    ({"alpha": 0.5}, "pdf", 0),
    ({"plot_type": "Area"}, "eps", 1),
    ({"plot_type": "Area", "gradient_enabled": True, "gradient_target": "both"}, "pdf", 1),
    ({"plot_type": "Area", "gradient_enabled": True, "gradient_target": "both"}, "eps", 2),
    ({"plot_type": "Area", "gradient_enabled": True, "gradient_target": "both"}, "tif", 0),
])
def test_notices_about_the_look_do_not_stop_the_export(
        panel, tmp_path, monkeypatch, warnings, changes, extension, expected):
    for name, value in changes.items():
        setattr(panel.main_window.project.datasets[0], name, value)
    path = tmp_path / f"figure.{extension}"
    _choose(monkeypatch, path)
    panel.save_to_chosen_file()
    assert path.exists()
    assert len(warnings) == (1 if expected else 0)
    text = warnings[0] if warnings else ""
    assert ("半透明" in text) + ("グラデーション" in text) == expected


def test_translucent_parts_are_found_in_what_is_shown():
    figure = Figure()
    ax = figure.subplots()
    ax.plot([0, 1], [0, 1], label="a")
    ax.legend(framealpha=0.9)
    assert not has_translucent_parts(figure)
    band = ax.fill_between([0, 1], [0, 1], color=(1, 0, 0, 0.3))
    assert has_translucent_parts(figure)
    band.set_visible(False)
    assert not has_translucent_parts(figure)


def test_a_translucent_map_is_not_turned_into_a_picture_in_eps(tmp_path):
    """EPS は透明な所を持てないので、画像にすると枠の外まで塗られる。"""
    figure = Figure()
    mesh = figure.subplots().pcolormesh(np.arange(9.0).reshape(3, 3), alpha=0.5)
    save_figure(figure, tmp_path / "map.eps", "eps", dpi=100, transparent=True)
    assert "colorimage" not in (tmp_path / "map.eps").read_text(encoding="latin-1").split("%%EndProlog")[1]
    assert not mesh.get_rasterized()


# --- 保存の画面 ---

def test_the_dialog_offers_the_six_formats_first(panel, monkeypatch):
    calls = _choose(monkeypatch, "")
    panel.save_to_chosen_file()
    assert calls[0][3].split(";;")[:6] == [
        "PNG (*.png)", "PDF (*.pdf)", "SVG (*.svg)", TIFF_FILTER, "JPEG (*.jpg *.jpeg)", "EPS (*.eps)"]


@pytest.mark.parametrize("name, chosen, saved", [
    ("figure", "PNG (*.png)", "figure.png"), ("figure", "PDF (*.pdf)", "figure.pdf"),
    ("figure", "SVG (*.svg)", "figure.svg"), ("figure", TIFF_FILTER, "figure.tif"),
    ("figure", "JPEG (*.jpg *.jpeg)", "figure.jpg"), ("figure", "EPS (*.eps)", "figure.eps"),
    ("sample.v2", TIFF_FILTER, "sample.v2.tif"),
    ("figure.TIFF", TIFF_FILTER, "figure.TIFF"), ("figure.pdf", TIFF_FILTER, "figure.pdf"),
])
def test_a_bare_name_gets_the_extension_of_the_chosen_format(panel, tmp_path, monkeypatch, name, chosen, saved):
    folder = tmp_path / "out"
    folder.mkdir()
    _choose(monkeypatch, folder / name, chosen)
    panel.save_to_chosen_file()
    assert [path.name for path in folder.iterdir()] == [saved]


@pytest.mark.parametrize("answer, overwritten", [
    (QMessageBox.StandardButton.Yes, True), (QMessageBox.StandardButton.No, False)])
def test_an_added_extension_does_not_overwrite_a_file_silently(panel, tmp_path, monkeypatch, answer, overwritten):
    (tmp_path / "figure.tif").write_bytes(b"old")
    asked = []
    monkeypatch.setattr(notify, "question", lambda *a, **k: asked.append(a[2]) or answer)
    _choose(monkeypatch, tmp_path / "figure", TIFF_FILTER)
    panel.save_to_chosen_file()
    assert len(asked) == 1 and "figure.tif" in asked[0]
    assert ((tmp_path / "figure.tif").read_bytes() != b"old") is overwritten


def test_the_last_format_is_chosen_first_the_next_time(panel, tmp_path, monkeypatch):
    calls = _choose(monkeypatch, tmp_path / "figure.tiff")
    panel.save_to_chosen_file()
    assert len(calls[0]) == 4
    assert app_settings.LAST_FIGURE_FORMAT.read(app_settings.open_settings()) == ".tiff"
    calls = _choose(monkeypatch, "")
    panel.save_to_chosen_file()
    assert calls[0][4] == TIFF_FILTER


def test_the_copy_formats_are_still_png_and_svg(panel):
    combo = panel.copy_format_combo
    assert [combo.itemText(i) for i in range(combo.count())] == ["PNG", "SVG"] == list(panel_module.COPY_FORMATS)
