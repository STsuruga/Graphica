"""小さい文字用の画像(埋め込みビットマップ)を持つ書体の文字が、画像の書き出しと画面で消えないこと。"""
import io
import logging
import sys

import numpy as np
import pytest
from matplotlib import font_manager, mathtext
from matplotlib.backends import backend_agg
from matplotlib.figure import Figure
from matplotlib.ft2font import LoadFlags
from PIL import Image

from graphica.gui import matplotlib_fixes
from graphica.gui.canvas import _HeadlessRenderCanvas
from graphica.gui.export_settings import save_figure

JAPANESE = ("MS Gothic", "MS PGothic", "MS UI Gothic", "MS Mincho", "MS PMincho")
LATIN = ("Calibri", "Cambria")
WITHOUT_BITMAPS = ("DejaVu Sans", "Yu Gothic", "Yu Mincho", "Meiryo", "BIZ UDGothic", "Arial", "Times New Roman",
                   "Hiragino Sans")
# 直す前に文字が消えていた (dpi, pt)
LOST_JAPANESE = ((72, 10), (72, 12), (72, 14), (100, 8), (100, 10), (100, 12), (100, 14), (150, 6), (150, 8), (150, 10))
# この書体が画像を持つのは、12〜19 px の中のとびとびの大きさ
LOST_LATIN = ((72, 12), (72, 17), (144, 6), (144, 8.5))
INSTALLED = {entry.name for entry in font_manager.fontManager.ttflist}


def _need(family):
    if family not in INSTALLED:
        pytest.skip(f"この環境に {family} が入っていないので、確かめていない")


def _drawn(text, family, dpi, size, **style):
    figure = Figure(figsize=(3, 3), dpi=dpi)
    backend_agg.FigureCanvasAgg(figure)
    figure.text(0.5, 0.5, text, fontfamily=family, fontsize=size, ha="center", va="center", **style)
    figure.canvas.draw()
    return np.asarray(figure.canvas.buffer_rgba())[..., 0].copy()


def _ink(pixels, dpi, size):
    """文字の大きさによらない、黒さの合計。"""
    return float((255.0 - pixels).sum()) / 255 / (size * dpi / 72) ** 2


@pytest.mark.skipif(sys.platform != "win32", reason="MS ゴシックは Windows の書体なので、ほかの OS では確かめていない")
def test_windows_has_the_font_this_file_is_about():
    """無いと下のテストが全部飛ばされ、直っているかを誰も確かめなくなる。"""
    assert "MS Gothic" in INSTALLED


@pytest.mark.parametrize("dpi, size", LOST_JAPANESE)
@pytest.mark.parametrize("family", JAPANESE)
def test_small_japanese_text_is_drawn(family, dpi, size):
    _need(family)
    text = "波長 (nm) 12"
    assert _ink(_drawn(text, family, dpi, size), dpi, size) > 0.6 * _ink(_drawn(text, family, 300, 10), 300, 10)


@pytest.mark.parametrize("dpi, size", LOST_LATIN)
@pytest.mark.parametrize("family", LATIN)
def test_small_latin_text_is_drawn(family, dpi, size):
    _need(family)
    text = "Wavelength 12"
    assert _ink(_drawn(text, family, dpi, size), dpi, size) > 0.6 * _ink(_drawn(text, family, 300, 10), 300, 10)


@pytest.mark.parametrize("style", [{"rotation": 90}, {"rotation": 30}, {"fontweight": "bold"}, {"style": "italic"}])
def test_rotated_and_styled_text_is_drawn(style):
    _need("MS Gothic")
    text = "波長 (nm) 12"
    plain, styled = (_ink(_drawn(text, "MS Gothic", 100, 12, **s), 100, 12) for s in ({}, style))
    assert styled == pytest.approx(plain, rel=0.35) and plain > 1


def test_text_beside_a_formula_is_drawn():
    _need("MS Gothic")
    text = "波長 (nm) $x^2$"
    small, large = (_ink(_drawn(text, "MS Gothic", *at), *at) for at in ((100, 12), (300, 10)))
    assert small > 0.6 * large


def test_the_measured_width_matches_what_is_drawn():
    _need("MS Gothic")
    figure = Figure(figsize=(3, 1), dpi=100)
    backend_agg.FigureCanvasAgg(figure)
    text = figure.text(0.1, 0.4, "波長 (nm) 12", fontfamily="MS Gothic", fontsize=12)
    figure.canvas.draw()
    box = text.get_window_extent()
    columns = np.flatnonzero((np.asarray(figure.canvas.buffer_rgba())[..., 0] < 128).any(axis=0))
    assert columns[0] == pytest.approx(box.x0, abs=3) and columns[-1] == pytest.approx(box.x1, abs=3)


@pytest.mark.parametrize("family", WITHOUT_BITMAPS)
def test_other_fonts_are_drawn_exactly_as_matplotlib_draws_them(family, monkeypatch):
    _need(family)
    styles = [{}, {"rotation": 90}, {"fontweight": "bold"}]
    cases = [(dpi, size, style) for dpi, size in ((72, 12), (100, 10), (150, 10), (300, 8)) for style in styles]
    text = "Abs 12.5 $x^2$" if family in ("DejaVu Sans", "Arial", "Times New Roman") else "波長 12.5 $x^2$"
    ours = [_drawn(text, family, dpi, size, **style) for dpi, size, style in cases]
    monkeypatch.setattr(backend_agg, "get_hinting_flag", backend_agg.get_hinting_flag.__wrapped__)
    for pixels, (dpi, size, style) in zip(ours, cases, strict=True):
        assert np.array_equal(pixels, _drawn(text, family, dpi, size, **style)), (dpi, size, style)


# --- アプリの描く道 ---

def _axis_label_is_drawn(pixels):
    """下の余白(横軸の題)に文字があるか。"""
    return bool((pixels[int(len(pixels) * 0.88):] < 128).any())


@pytest.mark.parametrize("fmt, scale", [("png", 1.0), ("png", 0.5), ("tiff", 1.0), ("jpg", 1.0)])
def test_saved_pictures_have_the_text(fmt, scale):
    _need("MS Gothic")
    canvas = _HeadlessRenderCanvas(width=4 / scale, height=3 / scale, dpi=100 * scale)
    ax = canvas.fig.subplots()
    ax.set_position((0.2, 0.2, 0.7, 0.7))
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("波長 (nm)", fontfamily="MS Gothic", fontsize=12 / scale, labelpad=15)
    out = io.BytesIO()
    save_figure(canvas.fig, out, fmt, dpi=100, transparent=False, scale=scale)
    out.seek(0)
    assert _axis_label_is_drawn(np.asarray(Image.open(out).convert("L")))


# --- 差し替え ---

def test_measuring_drawing_and_formulas_all_ignore_the_bitmaps(monkeypatch):
    """matplotlib がこの関数を使わなくなったら、ここか上のテストが不合格になる。"""
    used = []
    ours = backend_agg.get_hinting_flag
    monkeypatch.setattr(backend_agg, "get_hinting_flag", lambda: used.append(ours()) or used[-1])
    renderer = backend_agg.RendererAgg(200, 50, 100)
    prop = font_manager.FontProperties(family="DejaVu Sans", size=12)
    for step in (lambda: renderer.get_text_width_height_descent("abc", prop, False),
                 lambda: renderer.draw_text(renderer.new_gc(), 5, 30, "abc", prop, 0),
                 lambda: mathtext.MathTextParser("agg").parse("abc $x$", 100, prop)):
        used.clear()
        step()
        assert used and all(flag & LoadFlags.NO_BITMAP for flag in used)


def test_applying_twice_changes_nothing():
    before = backend_agg.get_hinting_flag
    assert matplotlib_fixes.ignore_embedded_bitmaps()
    assert backend_agg.get_hinting_flag is before


def test_a_version_without_the_function_still_starts(monkeypatch, caplog):
    monkeypatch.delattr(backend_agg, "get_hinting_flag")
    with caplog.at_level(logging.WARNING):
        assert matplotlib_fixes.ignore_embedded_bitmaps() is False
    assert caplog.records and not hasattr(backend_agg, "get_hinting_flag")
