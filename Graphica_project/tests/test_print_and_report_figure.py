"""印刷と実験レポートの図: 画面と同じ範囲・大きさのまま、間引かずに全部の点で描く。"""
import numpy as np
import pandas as pd
import pytest
from matplotlib.colors import to_hex
from matplotlib.figure import Figure

from graphica.core.dataset import Dataset
from graphica.gui import notify as notify_module
from graphica.gui.rendering import annotations, common
from tests.test_dataset_mixin import _make_isolated_plotter_app
from tests.test_export_mixin import _patch_print_dialog

N = 5000


@pytest.fixture
def window(tmp_path, monkeypatch):
    for module in (common, annotations):
        monkeypatch.setattr(module, "LTTB_DOWNSAMPLE_THRESHOLD", 400)
        monkeypatch.setattr(module, "LTTB_DOWNSAMPLE_TARGET_POINTS", 90)
    tab = _make_isolated_plotter_app(tmp_path, monkeypatch)
    x = np.arange(N, dtype=float)
    tab.dataset_order.append(
        Dataset(name="big", df=pd.DataFrame({"x": x, "y": np.sin(x / 7) + x / N}), x_col_name="x", y_col_name="y"), None)
    tab.project.all_plot_settings[0]["annotations"] = [
        {"type": "inset", "corner": "右上", "size": 0.3, "zoom_x_range": (0, N), "color": "#000000"}]
    tab.redraw()
    return tab


@pytest.fixture
def saved(monkeypatch):
    """保存された図ごとの (線の点の数, 拡大図の線の点の数, X の範囲, 大きさ, 背景の色)。"""
    figures = []
    original = Figure.savefig

    def savefig(figure, *args, **kwargs):
        if figure.axes:
            ax = figure.axes[0]
            inset = next(child for child in ax.child_axes if child.lines)
            figures.append((len(ax.lines[0].get_xdata()), len(inset.lines[0].get_xdata()), ax.get_xlim(),
                            tuple(figure.get_size_inches()), to_hex(figure.get_facecolor())))
        return original(figure, *args, **kwargs)
    monkeypatch.setattr(Figure, "savefig", savefig)
    return figures


def _print(tab, tmp_path, monkeypatch):
    _patch_print_dialog(monkeypatch, accepted=True, output_pdf_path=str(tmp_path / "printed.pdf"))
    tab._on_print_plot()
    assert tab.statusBar().currentMessage() == "印刷を実行しました"


def _report(extension):
    def run(tab, tmp_path, monkeypatch):
        path = tmp_path / f"report{extension}"
        monkeypatch.setattr(notify_module.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(path), "")))
        tab._on_generate_report()
        assert path.stat().st_size > 0
    return run


OUTPUTS = {"print": _print, "html report": _report(".html"), "pdf report": _report(".pdf")}


@pytest.mark.parametrize("output", OUTPUTS)
def test_every_point_is_drawn(window, saved, tmp_path, monkeypatch, output):
    on_screen = window.canvas.all_axes[0]
    assert len(on_screen.lines[0].get_xdata()) == 90
    OUTPUTS[output](window, tmp_path, monkeypatch)
    (points, inset_points, limits, size, _color), = saved
    assert (points, inset_points) == (N, N)
    assert limits == on_screen.get_xlim() and size == pytest.approx(tuple(window.canvas.fig.get_size_inches()))
    # 画面の図は描き直さない
    assert window.canvas.all_axes[0] is on_screen and len(on_screen.lines[0].get_xdata()) == 90


@pytest.mark.parametrize("output", OUTPUTS)
def test_the_range_and_the_colours_are_those_of_the_screen(window, saved, tmp_path, monkeypatch, output):
    window.canvas.all_axes[0].set_xlim(1000, 3000)
    window.view_navigation.remember_view(0, ["x"])
    # 「表示中の範囲で書き出す」は、エクスポートのタブの保存とコピーだけの設定
    window.export_preview_panel.visible_range_checkbox.setChecked(False)
    window.canvas.dark_mode = True
    window.redraw()
    OUTPUTS[output](window, tmp_path, monkeypatch)
    assert saved[-1][2] == (1000, 3000) and saved[-1][4] == to_hex(common.LIGHT_FIGURE_FACECOLOR)
    window.export_preview_panel.light_colors_checkbox.setChecked(False)
    OUTPUTS[output](window, tmp_path, monkeypatch)
    assert saved[-1][4] == to_hex(common.DARK_FIGURE_FACECOLOR)
    assert window.canvas.dark_mode
