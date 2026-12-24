"""軸を共有した図の書き出しが、画面と同じ範囲・同じ目盛の数字になるか。"""
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.gui.main_window import PlotterApp


def _shown(figure):
    figure.canvas.draw()
    return [
        {
            "xlim": np.round(ax.get_xlim(), 9).tolist(), "ylim": np.round(ax.get_ylim(), 9).tolist(),
            "x_numbers": ax.xaxis.get_tick_params()["labelbottom"],
            "y_numbers": ax.yaxis.get_tick_params()["labelleft"],
        }
        for ax in figure.axes
    ]


@pytest.fixture(params=[(True, True), (True, False), (False, True), (False, False)],
                ids=["both", "x", "y", "none"])
def window(request):
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    window.subplot_rows_spinbox.setValue(2)
    window.subplot_cols_spinbox.setValue(2)
    for index in range(4):
        x = np.linspace(0, 10 * (index + 1), 20)
        window.project.datasets.append(Dataset(
            name=f"d{index}", df=pd.DataFrame({"x": x, "y": (x + 1) * 10 ** index}),
            x_col_name="x", y_col_name="y", subplot_target=index))
    window.project.share_x_axis, window.project.share_y_axis = request.param
    window.redraw()
    return window


def test_the_export_tab_draws_shared_axes_like_the_screen(window):
    exported = window.export_preview_panel._make_temp_canvas_for_full_figure(6, 4, 100)
    assert _shown(exported.fig) == _shown(window.canvas.fig)


def test_batch_export_draws_shared_axes_like_the_screen(window, tmp_path, monkeypatch):
    window._sync_project_from_ui()
    path = tmp_path / "shared.gra"
    window.project.save_project(str(path))
    drawn = []
    monkeypatch.setattr(window, "_save_figure_with_options", lambda figure, *_args: drawn.append(_shown(figure)))
    results = window._batch_export_project_files(
        [str(path)], {"prefix": "p", "format": "png", "output_dir": str(tmp_path), "dpi": 80})
    assert [error for _name, error in results] == [None]
    assert drawn == [_shown(window.canvas.fig)]
