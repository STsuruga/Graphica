"""自動の範囲の上下の余白。新しい図だけにあけ、保存済みのファイルの見た目は変えない。"""
import json

import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.gui.canvas import MplCanvas
from graphica.gui.main_window import PlotterApp

MARGIN = {"y_autoscale_margin": True}


@pytest.fixture
def make_window(qapp):
    def make():
        window = PlotterApp(run_startup_checks=False, tab_id=2)
        window.show()
        qapp.processEvents()
        return window
    return make


@pytest.fixture
def canvas(qapp):
    return MplCanvas(width=4, height=3, dpi=80)


def _dataset(y=(10.0, 20.0, 30.0), plot_type="Line", **attributes):
    ds = Dataset(name="d", df=pd.DataFrame({"x": np.arange(len(y), dtype=float), "y": list(y), "err": 4.0}),
                 x_col_name="x", y_col_name="y")
    ds.plot_type = plot_type
    for key, value in attributes.items():
        setattr(ds, key, value)
    return ds


def _y_range(canvas, ds, settings=MARGIN):
    canvas.redraw_all([ds], 1, 1, [settings])
    return tuple(sorted(canvas.all_axes[0].get_ylim()))


def test_a_new_figure_has_room_above_and_below_but_not_beside(make_window):
    window = make_window()
    window.project.datasets.append(_dataset())
    window.redraw()
    ax = window.canvas.all_axes[0]
    assert ax.get_ylim() == pytest.approx((9.0, 31.0))
    assert ax.get_xlim() == pytest.approx((0.0, 2.0))


def test_added_subplots_of_a_new_figure_have_room_too(make_window):
    window = make_window()
    window.subplot_rows_spinbox.setValue(2)
    assert [s["y_autoscale_margin"] for s in window.project.all_plot_settings] == [True, True]


def test_a_file_without_the_key_keeps_its_look_after_open_edit_and_save(make_window, tmp_path):
    source = make_window()
    source.project.datasets.append(_dataset())
    path = tmp_path / "old.gra"
    source.project.save_project(str(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    for settings in data["all_plot_settings"]:
        del settings["y_autoscale_margin"]
    path.write_text(json.dumps(data), encoding="utf-8")

    window = make_window()
    window._load_project_from_path(str(path))
    assert window.canvas.all_axes[0].get_ylim() == pytest.approx((10.0, 30.0))
    assert not window.y_autoscale_margin_checkbox.isChecked()

    window.ui.grid_visible_checkbox.setChecked(True)
    assert window.canvas.all_axes[0].get_ylim() == pytest.approx((10.0, 30.0))
    window.y_autoscale_margin_checkbox.setChecked(True)
    assert window.canvas.all_axes[0].get_ylim() == pytest.approx((9.0, 31.0))


@pytest.mark.parametrize("template", [
    {"format_version": 1, "subplot_styles": [{"spine_width": 3.0}]},
    {"format_version": 1, "subplot_styles": [{"spine_width": 3.0, "y_autoscale_margin": False}]},
    {"plot_settings": {"spine_width": 3.0}},
])
def test_a_format_template_does_not_change_the_room(make_window, template):
    window = make_window()
    assert window._apply_plot_template(template)
    settings = window.project.all_plot_settings[0]
    assert settings["spine_width"] == 3.0
    assert settings["y_autoscale_margin"] is True


def test_error_bars_are_inside_the_frame(canvas):
    low, high = _y_range(canvas, _dataset(y_err_col_name="err"))
    assert low < 6.0 and high > 34.0


def test_the_secondary_axis_has_room_too(canvas):
    canvas.redraw_all([_dataset(use_secondary_y=True)], 1, 1, [MARGIN])
    assert canvas.all_secondary_axes[0].get_ylim() == pytest.approx((9.0, 31.0))


def test_the_room_on_a_log_axis_is_the_same_share_of_the_axis(canvas):
    low, high = _y_range(canvas, _dataset((1.0, 10.0, 100.0)), {**MARGIN, "y_log": True})
    assert (np.log10(low), np.log10(high)) == pytest.approx((-0.1, 2.1))


@pytest.mark.parametrize("attributes", [
    {"plot_type": "Bar"}, {"plot_type": "Area"},
    {"plot_type": "Area", "gradient_enabled": True, "gradient_target": "fill"},
    {"plot_type": "Area", "gradient_enabled": True, "gradient_target": "line"},
])
def test_bars_and_fills_stay_on_the_axis(canvas, attributes):
    assert _y_range(canvas, _dataset(**attributes)) == pytest.approx((0.0, 31.5))


@pytest.mark.parametrize("mode", ["heatmap", "contour", "contour_filled", "heatmap_contour"])
def test_2d_maps_fill_the_frame(canvas, mode):
    x, y = np.meshgrid(np.arange(6.0), np.arange(5.0))
    ds = Dataset(name="map", df=pd.DataFrame({"x": x.ravel(), "y": y.ravel(), "z": (x * y).ravel()}),
                 x_col_name="x", y_col_name="y", z_col_name="z", data_kind="2d_grid", map_display_mode=mode)
    assert _y_range(canvas, ds) == pytest.approx(_y_range(canvas, ds, {}))
