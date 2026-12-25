"""「文字も一緒に縮める」の書き出し(export_settings.save_figure の scale)。書いたファイルの中身を測って確かめる。"""
import io
import re

import matplotlib as mpl
import numpy as np
import pandas as pd
import pytest
from PIL import Image

from graphica.core.dataset import Dataset
from graphica.gui.canvas import _HeadlessRenderCanvas
from graphica.gui.export_settings import save_figure, settle_layout
from graphica.gui.export_text_sizes import figure_text_sizes

FONT_SIZES = {"axis_label_font": 11, "tick_font": 8, "legend_font": 7}


def _canvas(width=6.0, height=4.0, dpi=100):
    x = np.linspace(0, 10, 50)
    dataset = Dataset(name="sin", df=pd.DataFrame({"x": x, "y": np.sin(x)}), x_col_name="x", y_col_name="y")
    settings = {"title": "Title", "x_label": "X label", "y_label": "Y label", "legend_visible": True}
    settings.update({key: {"family": ["DejaVu Sans"], "size": size} for key, size in FONT_SIZES.items()})
    canvas = _HeadlessRenderCanvas(width=width, height=height, dpi=dpi)
    canvas.redraw_all([dataset], 1, 1, [settings])
    return canvas


def _saved(fmt, scale, dpi=150, prepare=None, **kwargs):
    canvas = _canvas(dpi=dpi)
    if prepare is not None:
        prepare(canvas.fig)
    out = io.BytesIO()
    with mpl.rc_context({"pdf.compression": 0}):
        save_figure(canvas.fig, out, fmt, dpi=dpi, transparent=False, scale=scale, **kwargs)
    return out.getvalue()


def _svg_head(data):
    head = re.search(r"<svg[^>]*>", data.decode("utf-8")).group(0)
    width, height = (float(re.search(rf'\s{key}="([\d.]+)pt"', head).group(1)) for key in ("width", "height"))
    return width, height, [float(v) for v in re.search(r'viewBox="([^"]+)"', head).group(1).split()]


@pytest.mark.parametrize("scale", [0.5, 0.37, 2.0])
def test_png_has_the_scaled_pixels_and_keeps_the_dpi(scale):
    image = Image.open(io.BytesIO(_saved("png", scale)))
    assert image.size == (round(6 * scale * 150), round(4 * scale * 150))
    assert image.info["dpi"] == pytest.approx((150, 150), abs=0.1)


def test_scaled_png_looks_like_the_full_size_png_shrunk():
    full = Image.open(io.BytesIO(_saved("png", 1.0, dpi=300))).convert("L")
    half = Image.open(io.BytesIO(_saved("png", 0.5, dpi=300))).convert("L")
    difference = np.abs(np.asarray(full.resize(half.size, Image.Resampling.BOX), float) - np.asarray(half, float))
    assert difference.mean() < 3
    # 大きさだけを変えた図(文字は元のまま)とは、はっきり違う
    canvas = _canvas(width=3.0, height=2.0)
    out = io.BytesIO()
    save_figure(canvas.fig, out, "png", dpi=300, transparent=False)
    reflowed = np.asarray(Image.open(out).convert("L"), float)
    assert np.abs(reflowed - np.asarray(half, float)).mean() > 3 * difference.mean()


@pytest.mark.parametrize("scale", [0.05, 0.02])
def test_png_smaller_than_the_font_renderer_can_draw(scale):
    """1文字が1画素より小さくなる解像度では、FreeType が文字を描けない。"""
    image = Image.open(io.BytesIO(_saved("png", scale, dpi=72)))
    assert image.size == (round(6 * scale * 72), round(4 * scale * 72))
    assert image.info["dpi"] == pytest.approx((72, 72), abs=0.1)


def test_svg_changes_only_its_outer_size():
    width, height, view_box = _svg_head(_saved("svg", 0.5))
    assert (width, height) == pytest.approx((6 * 72 * 0.5, 4 * 72 * 0.5), abs=0.01)
    assert view_box == pytest.approx([0, 0, 6 * 72, 4 * 72], abs=0.02)


def test_pdf_page_and_its_text_are_scaled_together():
    text = _saved("pdf", 0.5).decode("latin-1")
    box = [float(v) for v in re.search(r"/MediaBox \[([^\]]+)\]", text).group(1).split()]
    assert box == pytest.approx([0, 0, 6 * 72 * 0.5, 4 * 72 * 0.5], abs=0.02)
    matrix = re.search(r"([\d. -]+) cm\b", text).group(1).split()
    assert [float(v) for v in matrix] == [0.5, 0, 0, 0.5, 0, 0]
    drawn = {float(v) * 0.5 for v in re.findall(r"/F\d+ ([\d.]+) Tf", text)}
    assert drawn == {size * 0.5 for size in FONT_SIZES.values()}


def test_pdf_hatches_are_scaled_with_the_page():
    def add_hatch(figure):
        figure.axes[0].axhspan(-0.5, 0.5, hatch="//", facecolor="none", edgecolor="k")

    text = _saved("pdf", 0.5, prepare=add_hatch).decode("latin-1")
    matrix = re.search(r"/Matrix \[([^\]]+)\]", text).group(1).split()
    assert [float(v) for v in matrix] == pytest.approx([0.5, 0, 0, 0.5, 0, 4 * 72 * 0.5], abs=0.02)


def test_saving_to_a_path_works_for_every_scalable_format(tmp_path):
    canvas = _canvas()
    for fmt in ("png", "svg", "pdf"):
        path = tmp_path / f"figure.{fmt}"
        save_figure(canvas.fig, str(path), f".{fmt}", dpi=100, transparent=True, scale=0.5, crop_outside_frame=True)
        assert path.stat().st_size > 1000
    assert tuple(canvas.fig.get_size_inches()) == pytest.approx((6, 4))


@pytest.mark.parametrize("fmt", ["webp", "ps", "pgf"])
def test_other_formats_refuse_instead_of_writing_another_size(fmt):
    out = io.BytesIO()
    with pytest.raises(ValueError):
        save_figure(_canvas().fig, out, fmt, dpi=100, transparent=False, scale=0.5)
    assert out.getvalue() == b""


def test_eps_shrinks_the_paper_and_the_drawing_together():
    texts = []
    for scale in (1.0, 0.5):
        out = io.BytesIO()
        save_figure(_canvas().fig, out, "eps", dpi=100, transparent=False, scale=scale)
        texts.append(out.getvalue().decode("latin-1"))
    full, half = texts
    assert "%%BoundingBox: 0 0 432 288\n%%HiResBoundingBox: 0.000000 0.000000 432.000000 288.000000\n" in full
    assert "%%BoundingBox: 0 0 216 144\n%%HiResBoundingBox: 0.000000 0.000000 216.000000 144.000000\n" in half
    body = [text.split("%%EndProlog\nmpldict begin\n")[1] for text in texts]
    assert body[1] == "0.50000000 0.50000000 scale\n" + body[0]


def test_text_sizes_are_read_from_the_drawn_figure():
    canvas = _canvas()
    canvas.fig.axes[0].text(1, 0, "note", fontsize=9)
    canvas.fig.axes[0].text(1, 0, "hidden", fontsize=30, visible=False)
    canvas.fig.draw_without_rendering()
    assert figure_text_sizes(canvas.fig) == {
        "title": [11.0], "axis_label": [11.0], "tick": [8.0], "legend": [7.0], "other": [9.0]}


def test_an_automatic_legend_stays_where_the_full_size_output_puts_it():
    """この図では、凡例の置き場所の候補が競り合い、描く解像度で別の隅へ移る。"""
    x = np.linspace(0, 10, 200)
    datasets = [Dataset(name=f"series {i + 1}", df=pd.DataFrame({"x": x, "y": np.sin(x + i) * (i + 1)}),
                        x_col_name="x", y_col_name="y") for i in range(3)]
    corners = {}
    for settled in (False, True):
        for dpi in (20, 60, 110, 150, 300):
            canvas = _HeadlessRenderCanvas(width=4.32, height=3.24, dpi=dpi)
            canvas.redraw_all(datasets, 1, 1, [{"title": "T", "x_label": "X", "y_label": "Y", "legend_visible": True}])
            if settled:
                settle_layout(canvas.fig, 150)
                assert canvas.fig.dpi == dpi
            ax = canvas.fig.axes[0]
            canvas.fig.draw_without_rendering()
            box = ax.get_legend().get_window_extent().transformed(ax.transAxes.inverted())
            corners[settled, dpi] = (box.x0, box.y0)
    for dpi in (20, 60, 110, 300):
        assert corners[True, dpi] == pytest.approx(corners[False, 150], abs=0.02)
