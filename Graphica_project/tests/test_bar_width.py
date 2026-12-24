"""新しく作った棒の幅は X の間隔に合い、前の版で作った棒の幅は変わらない。"""
import copy

import numpy as np
import pandas as pd
import pytest

from graphica.core.commands import ChangeLookCommand
from graphica.core.dataset import Dataset
from graphica.gui.canvas import MplCanvas
from graphica.gui.main_window import PlotterApp


def bars(x, name="d", **kwargs):
    df = pd.DataFrame({"x": x, "y": np.arange(1.0, len(x) + 1)})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y",
                   **{"plot_type": "Bar", "bar_width_from_spacing": True, **kwargs})


def widths(*datasets, settings=None):
    canvas = MplCanvas(width=5, height=4, dpi=80)
    canvas.redraw_all(list(datasets), 1, 1, [settings or {}])
    return [round(float(ds.artist.patches[0].get_width()), 9) for ds in datasets]


@pytest.mark.parametrize("x, expected", [
    ([0.0, 0.1, 0.2], 0.08), ([0.0, 10.0, 20.0], 8.0), ([300.0, 310.0, 330.0], 8.0), ([20.0, 0.0, 10.0], 8.0),
    ([0.0, 0.0, 5.0], 4.0), ([5.0], 0.8), ([0.0, np.nan, 2.0], 1.6), (["a", "b"], 0.8),
    (pd.date_range("2025-01-01", periods=3, freq="h"), 0.8 / 24),
    (pd.date_range("2025-01-01", periods=3, freq="7D"), 5.6),
])
def test_a_new_bar_takes_80_percent_of_the_spacing(x, expected):
    assert widths(bars(x)) == pytest.approx([expected], rel=1e-6)
    assert widths(bars(x, bar_width_from_spacing=False)) == [0.8]


def test_new_bars_side_by_side_share_the_same_width():
    x = [0.0, 10.0, 20.0]
    assert widths(bars(x, "a"), bars(x, "b")) == [4.0, 4.0]
    assert widths(bars(x, "a"), bars(x, "b", bar_width_from_spacing=False)) == [0.4, 0.4]


def test_a_wide_bar_does_not_vanish_from_a_log_axis():
    ds = bars([1.0, 10.0, 100.0])
    canvas = MplCanvas(width=5, height=4, dpi=80)
    canvas.redraw_all([ds], 1, 1, [{"x_log": True}])
    first = ds.artist.patches[0]
    assert first.get_x() > 0 and canvas.all_axes[0].get_xlim()[0] <= first.get_x()


@pytest.fixture
def window():
    return PlotterApp(run_startup_checks=False, tab_id=2)


def add(window, dataset):
    window.add_dataset_with_undo(dataset)
    window.ui.dataset_list_widget.setCurrentItem(window._get_dataset_tree_item(dataset))
    return dataset


def test_choosing_bars_in_the_panel_makes_a_new_bar_and_undo_restores_it(window):
    ds = add(window, bars([0.0, 10.0], plot_type="Line", bar_width_from_spacing=False))
    window.ui.plot_type_combo.setCurrentText("Bar")
    assert ds.plot_type == "Bar" and ds.bar_width_from_spacing
    window.undo_stack.undo()
    assert ds.plot_type == "Line" and not ds.bar_width_from_spacing


def test_other_changes_to_an_old_bar_keep_its_width(window):
    ds = add(window, bars([0.0, 10.0], bar_width_from_spacing=False))
    window.plugin_context("p").set_dataset_properties(ds, {"plot_type": "Bar", "color": "#ff0000"})
    assert ds.color == "#ff0000" and not ds.bar_width_from_spacing
    assert not copy.deepcopy(ds).bar_width_from_spacing


def test_bars_from_plugins_and_look_changes_are_new_bars(window):
    ds = bars([0.0, 10.0], bar_width_from_spacing=False)
    window.plugin_context("p").add_dataset(ds)
    assert ds.bar_width_from_spacing
    line = bars([0.0, 10.0], plot_type="Line", bar_width_from_spacing=False)
    command = ChangeLookCommand(window.project, [], [(line, {"plot_type": "Line"}, {"plot_type": "Bar"})], lambda: None, "")
    command.redo()
    assert line.bar_width_from_spacing
    command.undo()
    assert not line.bar_width_from_spacing


def test_a_file_without_the_key_keeps_the_old_width():
    ds = bars([0.0, 10.0])
    saved = ds.to_dict()
    assert Dataset.from_dict(saved).bar_width_from_spacing
    del saved["bar_width_from_spacing"]
    assert not Dataset.from_dict(saved).bar_width_from_spacing
