"""X 軸・Y 軸を共有したサブプロットの「軸を反転」は、どの段で変えても全部に効き、欄も見えている向きと同じになる。"""
import copy

import numpy as np
import pandas as pd
import pytest

from graphica.core.axis_settings import axis_inverted
from graphica.core.dataset import Dataset
from graphica.models.project import ProjectModel
from tests.test_dataset_mixin import _make_isolated_plotter_app


def _dataset(subplot):
    x = np.arange(1.0, 11.0) * (subplot + 1)
    return Dataset(name=f"d{subplot}", df=pd.DataFrame({"x": x, "y": x * 2}), x_col_name="x", y_col_name="y",
                   subplot_target=subplot)


@pytest.fixture
def window(tmp_path, monkeypatch):
    tab = _make_isolated_plotter_app(tmp_path, monkeypatch)
    tab.subplot_rows_spinbox.setValue(2)
    for subplot in range(2):
        tab.dataset_order.append(_dataset(subplot), None)
    tab.redraw()
    return tab


def _share(tab, axis="x"):
    getattr(tab, f"share_{axis}_checkbox").setChecked(True)
    tab.undo_stack.clear()


def _box(tab, axis="x"):
    return getattr(tab.ui, f"{axis}_invert_checkbox")


def _seen(tab, axis="x"):
    return [bool(getattr(ax, f"{axis}axis_inverted")()) for ax in tab.canvas.all_axes]


def _in_the_box(tab, axis="x"):
    """それぞれのサブプロットを選んだときの、欄のチェック。"""
    active = tab.project.active_axis_index
    boxes = []
    for index in range(len(tab.project.all_plot_settings)):
        tab.active_axis_combo.setCurrentIndex(index)
        boxes.append(_box(tab, axis).isChecked())
    tab.active_axis_combo.setCurrentIndex(active)
    return boxes


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("subplot", [0, 1])
def test_inverting_any_subplot_turns_all_of_them(window, axis, subplot):
    _share(window, axis)
    window.active_axis_combo.setCurrentIndex(subplot)
    _box(window, axis).setChecked(True)
    assert _seen(window, axis) == [True, True] == _in_the_box(window, axis)
    window.undo_stack.undo()
    assert _seen(window, axis) == [False, False] == _in_the_box(window, axis)
    window.undo_stack.redo()
    assert _seen(window, axis) == [True, True] == _in_the_box(window, axis)
    _box(window, axis).setChecked(False)
    assert _seen(window, axis) == [False, False] == _in_the_box(window, axis)


def test_without_sharing_each_subplot_has_its_own_direction(window):
    _box(window).setChecked(True)
    assert _seen(window) == [True, False] == _in_the_box(window)


def test_the_other_axis_stays_separate(window):
    _share(window, "x")
    _box(window, "y").setChecked(True)
    assert _seen(window, "y") == [True, False] == _in_the_box(window, "y")


def test_redrawing_one_subplot_keeps_the_direction(window):
    """色を変えただけの描き直しは、そのサブプロットだけに設定を当てる。"""
    _share(window)
    _box(window).setChecked(True)
    for subplot in (0, 1):
        window.canvas.update_single_axis(subplot, window.project.datasets, window.project.all_plot_settings[subplot],
                                         rows=2, cols=1, share_x_axis=True)
        assert _seen(window) == [True, True]


@pytest.mark.parametrize("subplot", [0, 1])
def test_a_plugin_turns_all_of_them(window, subplot):
    _share(window)
    context = window.plugin_context("nmr")
    context.set_x_axis_inverted(True, subplot=subplot)
    assert _seen(window) == [True, True] == _in_the_box(window)
    assert window.undo_stack.count() == 1
    context.set_x_axis_inverted(True, subplot=1 - subplot)
    assert window.undo_stack.count() == 1
    window.undo_stack.undo()
    assert _seen(window) == [False, False] == _in_the_box(window)


def test_swapping_the_range_counts_as_a_direction(window):
    """最小に大きい方を入れると、「軸を反転」がオフでも向きが逆になる。"""
    _share(window)
    window.active_axis_combo.setCurrentIndex(1)
    window.ui.x_autoscale_checkbox.setChecked(False)
    window.ui.x_min_spinbox.setValue(50)
    assert _seen(window) == [True, True]
    assert all(axis_inverted(settings, "x") for settings in window.project.all_plot_settings)
    window.ui.x_max_spinbox.setValue(60)
    assert _seen(window) == [False, False] == _in_the_box(window)


def test_turning_sharing_on_keeps_what_was_drawn_and_one_undo_takes_it_back(window):
    """共有すると最後のサブプロットの向きになる(今までと同じ)。"""
    _box(window).setChecked(True)
    window.undo_stack.clear()
    window.share_x_checkbox.setChecked(True)
    assert _seen(window) == [False, False] == _in_the_box(window)
    window.undo_stack.undo()
    assert not window.share_x_checkbox.isChecked()
    assert _seen(window) == [True, False] == _in_the_box(window)
    window.undo_stack.redo()
    assert window.share_x_checkbox.isChecked()
    assert _seen(window) == [False, False] == _in_the_box(window)


def test_a_new_subplot_joins_the_shared_direction(window):
    # 3段目を反転させてから減らすと、次に増やしたときにその設定が戻る
    window.subplot_rows_spinbox.setValue(3)
    window.active_axis_combo.setCurrentIndex(2)
    _box(window).setChecked(True)
    window.subplot_rows_spinbox.setValue(2)
    _share(window)
    assert _seen(window) == [False, False]
    window.subplot_rows_spinbox.setValue(3)
    assert _seen(window) == [False] * 3 == _in_the_box(window)
    window.undo_stack.undo()
    assert _seen(window) == [False, False] == _in_the_box(window)


def test_free_layout_does_not_share(window):
    _share(window)
    window.free_layout_checkbox.setChecked(True)
    _box(window).setChecked(True)
    assert _seen(window) == [True, False]
    window.undo_stack.clear()
    window.free_layout_checkbox.setChecked(False)
    assert _seen(window) == [False, False] == _in_the_box(window)
    window.undo_stack.undo()
    assert _seen(window) == [True, False] == _in_the_box(window)


def test_a_template_with_different_directions(window):
    _share(window)
    assert window._apply_plot_template(
        {"format_version": 1, "subplot_styles": [{"x_invert": False}, {"x_invert": True}]}, with_content=True)
    assert _seen(window) == [True, True] == _in_the_box(window)
    window.undo_stack.undo()
    assert _seen(window) == [False, False] == _in_the_box(window)


@pytest.mark.parametrize("top, bottom", [(True, False), (False, True), (True, True)])
@pytest.mark.parametrize("bottom_range", [{}, {"x_autoscale": False, "x_min": 9, "x_max": 2}])
def test_a_saved_file_looks_the_same_and_the_box_matches_it(window, tmp_path, top, bottom, bottom_range):
    settings = copy.deepcopy(window.project.all_plot_settings[0])
    saved = ProjectModel()
    saved.datasets = [_dataset(0), _dataset(1)]
    saved.dataset_group_tree = {"name": "", "children": [{"dataset": ds} for ds in saved.datasets]}
    saved.all_plot_settings = [{**settings, "x_invert": top}, {**settings, "x_invert": bottom, **bottom_range}]
    saved.layout_rows, saved.share_x_axis = 2, True
    path = str(tmp_path / "old.gra")
    saved.save_project(path)

    window._load_project_from_path(path)
    drawn = bottom != bool(bottom_range)
    assert _seen(window) == [drawn, drawn]
    assert all(axis_inverted(settings, "x") == drawn for settings in window.project.all_plot_settings)
    assert window.ui.x_invert_checkbox.isChecked() == drawn
    assert not window.has_unsaved_changes()
