"""書き出しとコピーの大きさが、指定した大きさどおりになることのテスト(export_settings.save_figure)。"""
import io
import re

import matplotlib.image as mpimg
import numpy as np
import pandas as pd
import pytest
from matplotlib.collections import QuadMesh
from PySide6.QtWidgets import QApplication

from graphica.core.dataset import Dataset
from graphica.gui.canvas import _HeadlessRenderCanvas
from graphica.gui.export_settings import exact_output_frame, mesh_seams_covered, save_figure
from tests.test_main_window import _make_isolated_plotter_app


def _dataset():
    x = np.linspace(0, 10, 50)
    return Dataset(name="sin", df=pd.DataFrame({"x": x, "y": np.sin(x)}), x_col_name="x", y_col_name="y")


def _map_dataset(alpha=1.0):
    xx, yy = np.meshgrid(np.arange(6.0), np.arange(5.0))
    df = pd.DataFrame({"x": xx.ravel(), "y": yy.ravel(), "z": (xx * yy).ravel()})
    return Dataset(name="map", df=df, x_col_name="x", y_col_name="y", z_col_name="z", data_kind="2d_grid", alpha=alpha)


@pytest.fixture
def window(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    window._add_dataset(_dataset(), None, select=True)
    window._update_plot()
    return window


def _png_shape(data):
    return mpimg.imread(io.BytesIO(data), format="png").shape[:2]


def _svg_size_in_points(data):
    text = data.decode("utf-8")
    return tuple(float(re.search(rf'<svg[^>]*\s{key}="([\d.]+)pt"', text).group(1)) for key in ("width", "height"))


@pytest.mark.parametrize("settings", [
    {},
    {"title": "題名", "x_label": "Temperature (K)", "y_label": "Intensity"},
    {"legend_visible": True, "legend_position": [1.05, 0.5]},   # 枠の外に置いた凡例
], ids=["plain", "labels", "legend outside"])
@pytest.mark.parametrize("size_mm", [(160, 100), (80, 60)])
def test_png_and_svg_have_exactly_the_requested_size(window, settings, size_mm):
    window.project.all_plot_settings[0].update(settings)
    width, height = (v / 25.4 for v in size_mm)
    panel = window.export_preview_panel
    png = panel._render_full_figure_bytes(width, height, 150, fmt="png", transparent=False)
    svg = panel._render_full_figure_bytes(width, height, 150, fmt="svg", transparent=False)
    assert _png_shape(png) == (round(height * 150), round(width * 150))
    assert _svg_size_in_points(svg) == pytest.approx((width * 72, height * 72), abs=0.01)


def test_content_outside_a_free_layout_is_fitted_into_the_requested_size():
    """自由配置は余白を自動で取らないので、軸ラベルや枠の外の凡例が図の外に出る。"""
    canvas = _HeadlessRenderCanvas(width=5, height=3, dpi=100)
    settings = {"free_rect": [0.0, 0.0, 1.0, 1.0], "x_label": "X", "y_label": "Y",
                "legend_visible": True, "legend_position": [1.02, 0.5]}
    canvas.redraw_all([_dataset()], 0, 0, [settings], layout_mode="free")
    with exact_output_frame(canvas.fig) as frame:
        width, height = canvas.fig.get_size_inches()
        assert width < 5 and height < 3
        content = canvas.fig.get_tightbbox()
        assert frame.x0 <= content.x0 + 2e-3 and frame.x1 >= content.x1 - 2e-3
        assert frame.y0 <= content.y0 + 2e-3 and frame.y1 >= content.y1 - 2e-3
        assert (frame.width, frame.height) == pytest.approx((5, 3), abs=2e-3)
    assert tuple(canvas.fig.get_size_inches()) == pytest.approx((5, 3))
    out = io.BytesIO()
    save_figure(canvas.fig, out, "png", dpi=100, transparent=False)
    assert _png_shape(out.getvalue()) == (300, 500)


def test_a_figure_too_small_to_fit_grows_instead_of_losing_content():
    canvas = _HeadlessRenderCanvas(width=0.5, height=0.4, dpi=100)
    canvas.redraw_all([_dataset()], 1, 1, [{"title": "とても長い題名" * 5}])
    with exact_output_frame(canvas.fig) as frame:
        assert frame.width > 0.5


def test_menu_copy_uses_the_size_of_the_export_tab_not_of_the_window(window):
    panel = window.export_preview_panel
    panel.unit_combo.setCurrentIndex(panel.unit_combo.findData("ミリメートル (mm)"))
    panel.width_spinbox.setValue(100)
    panel.height_spinbox.setValue(70)
    panel.dpi_spinbox.setValue(200)
    for copy in (window._on_copy_plot_to_clipboard, panel._on_copy_clicked):
        copy()
        image = QApplication.clipboard().image()
        assert (image.width(), image.height()) == (round(100 / 25.4 * 200), round(70 / 25.4 * 200))


def test_map_cells_have_no_seams_in_vector_output_and_are_restored():
    canvas = _HeadlessRenderCanvas(width=4, height=3, dpi=100)
    canvas.redraw_all([_map_dataset()], 1, 1, [{}])
    mesh = next(iter(canvas.fig.findobj(QuadMesh)))
    before = (mesh.get_linewidth(), np.array(mesh.get_edgecolor()))
    with mesh_seams_covered(canvas.fig):
        canvas.fig.draw_without_rendering()
        assert np.array_equal(mesh.get_edgecolor(), mesh.get_facecolor())
    canvas.fig.draw_without_rendering()
    assert np.array_equal(mesh.get_linewidth(), before[0]) and np.array_equal(mesh.get_edgecolor(), before[1])


def test_translucent_map_becomes_an_image_in_svg():
    """半透明のマスに縁を付けると、縁の重なりが濃く見える。"""
    canvas = _HeadlessRenderCanvas(width=4, height=3, dpi=100)
    canvas.redraw_all([_map_dataset(alpha=0.5)], 1, 1, [{}])
    before = [mesh.get_rasterized() for mesh in canvas.fig.findobj(QuadMesh)]   # カラーバーは元から画像
    out = io.BytesIO()
    save_figure(canvas.fig, out, "svg", dpi=100, transparent=False)
    assert b"data:image/png;base64" in out.getvalue()
    assert [mesh.get_rasterized() for mesh in canvas.fig.findobj(QuadMesh)] == before and not all(before)


def test_a_font_without_japanese_falls_back_to_one_that_has_it():
    canvas = _HeadlessRenderCanvas(width=4, height=3, dpi=100)
    font = {"family": ["Times New Roman"], "size": 12}
    settings = {"x_label": "温度", "axis_label_font": font, "tick_font": font, "legend_font": font, "legend_visible": True}
    canvas.redraw_all([_dataset()], 1, 1, [settings])
    ax = canvas.fig.axes[0]
    for text in (ax.xaxis.label, ax.get_xticklabels()[0], ax.get_legend().get_texts()[0]):
        families = text.get_fontfamily()
        assert families[0] == "Times New Roman" and "Yu Gothic" in families
    assert settings["axis_label_font"] == {"family": ["Times New Roman"], "size": 12}
