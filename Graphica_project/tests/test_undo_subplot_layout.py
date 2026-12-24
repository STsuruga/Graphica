"""行数・列数・自由配置の変更を元に戻せて、減らしたサブプロットの設定も失わない(信頼性ボード V-64)。"""
import copy

import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from tests.test_dataset_mixin import _make_isolated_plotter_app


def _add(tab, name, target):
    x = np.arange(1.0, 6.0)
    dataset = Dataset(name=name, df=pd.DataFrame({"x": x, "y": x * (target + 1)}), x_col_name="x", y_col_name="y",
                      subplot_target=target)
    tab.dataset_order.append(dataset, None)
    return dataset


def _state(tab):
    project = tab.project
    return {
        "settings": copy.deepcopy(project.all_plot_settings), "active": project.active_axis_index,
        "targets": [ds.subplot_target for ds in project.datasets], "mode": project.layout_mode,
        "share": (project.share_x_axis, project.share_y_axis),
        "fields": (tab.subplot_rows_spinbox.value(), tab.subplot_cols_spinbox.value(),
                   tab.free_layout_checkbox.isChecked(), tab.share_x_checkbox.isChecked()),
        "axes": len(tab.canvas.all_axes), "drawn": [len(ax.lines) for ax in tab.canvas.all_axes],
        "titles": [ax.get_title() for ax in tab.canvas.all_axes],
        "choices": tab.active_axis_combo.count(), "shown_title": tab.ui.title_text_edit.text(),
    }


@pytest.fixture
def window(tmp_path, monkeypatch):
    """1行3列。題は「1」〜「3」、データは1本ずつ。3つめを編集中。"""
    tab = _make_isolated_plotter_app(tmp_path, monkeypatch)
    tab.subplot_cols_spinbox.setValue(3)
    for index in range(3):
        _add(tab, f"d{index}", index)
        tab.active_axis_combo.setCurrentIndex(index)
        tab.ui.title_text_edit.setText(str(index + 1))
    tab.redraw()
    tab.undo_stack.clear()
    return tab


def _free(tab):
    tab.free_layout_checkbox.setChecked(True)


OPERATIONS = {
    "fewer columns": (lambda tab: tab.subplot_cols_spinbox.setValue(1), 1),
    "more rows": (lambda tab: tab.subplot_rows_spinbox.setValue(2), 6),
    "share x": (lambda tab: tab.share_x_checkbox.setChecked(True), 3),
    "free layout": (_free, 3),
}


@pytest.mark.parametrize("name", OPERATIONS)
def test_one_undo_takes_back_the_change(window, name):
    operate, axes = OPERATIONS[name]
    before = _state(window)
    operate(window)
    after = _state(window)
    assert after["axes"] == axes and window.undo_stack.count() == 1

    window.undo_stack.undo()
    undone = _state(window)
    if name == "free layout":
        # 初めて自由配置にしたときに付く既定の位置は、グリッドでは使われないので残ってよい
        for settings in undone["settings"] + before["settings"]:
            settings["free_rect"] = None
    assert undone == before
    window.undo_stack.redo()
    assert _state(window) == after


def test_adding_and_removing_free_subplots_can_be_undone(window):
    _free(window)
    before = _state(window)
    window.remove_free_subplot_button.click()
    removed = _state(window)
    assert removed["axes"] == 2 and removed["targets"] == [0, 1, 1]
    window.add_free_subplot_button.click()
    # 削除のあとの追加は、新しいサブプロット(削除したものではない)
    assert _state(window)["axes"] == 3
    assert window.project.datasets[2].subplot_target == 1
    window.undo_stack.undo()
    assert _state(window) == removed
    window.undo_stack.undo()
    assert _state(window) == before


def test_growing_again_by_hand_brings_the_settings_and_the_data_back(window):
    before = _state(window)
    for columns in (2, 1):
        window.subplot_cols_spinbox.setValue(columns)
    assert [ds.subplot_target for ds in window.project.datasets] == [0, 0, 0]
    for columns in (2, 3):
        window.subplot_cols_spinbox.setValue(columns)
    after = _state(window)
    assert after["titles"] == ["1", "2", "3"] and after["targets"] == [0, 1, 2]
    assert after["settings"] == before["settings"]


def test_a_dataset_moved_by_hand_stays_where_the_user_put_it(window):
    window.subplot_cols_spinbox.setValue(2)
    window.project.datasets[2].subplot_target = 0
    window.subplot_cols_spinbox.setValue(3)
    assert [ds.subplot_target for ds in window.project.datasets] == [0, 1, 0]


def test_edits_before_and_after_the_change_are_undone_in_order(window):
    window.ui.title_text_edit.setText("三")
    window.subplot_cols_spinbox.setValue(1)
    window.ui.title_text_edit.setText("一")
    window.subplot_cols_spinbox.setValue(2)
    after = _state(window)
    for _ in range(4):
        window.undo_stack.undo()
    assert _state(window)["titles"] == ["1", "2", "3"]
    for _ in range(4):
        window.undo_stack.redo()
    assert _state(window) == after


def test_data_imported_into_a_new_subplot_survives_undo(window):
    window.subplot_cols_spinbox.setValue(4)
    dataset = _add(window, "new", 3)
    window.undo_stack.undo()
    assert dataset.subplot_target == 2 and len(window.canvas.all_axes[2].lines) == 2
    window.undo_stack.redo()
    assert dataset.subplot_target == 3


def test_leaving_the_free_layout_hides_no_data(window):
    """自由配置で増やした分がグリッドに入りきらないとき、データはどこにも描かれないまま消えず、最後のサブプロットに移る。"""
    _free(window)
    window.add_free_subplot_button.click()
    window.project.datasets[0].subplot_target = 3
    window.redraw()
    window.undo_stack.clear()
    before = _state(window)
    window.free_layout_checkbox.setChecked(False)
    assert len(window.canvas.all_axes) == len(window.project.all_plot_settings) == 3
    assert window.project.datasets[0].subplot_target == 2
    window.undo_stack.undo()
    assert _state(window) == before


def test_moving_a_free_subplot_can_be_undone(window):
    _free(window)
    tool = window.mouse_tools["layout_edit"]
    tool._layout_selected_axis_index = 1
    tool._sync_free_layout_position_controls()
    first = tuple(window.canvas.all_axes[1].get_position().bounds)
    count = window.undo_stack.count()
    window.free_layout_x_spinbox.setValue(0.4)
    assert window.canvas.all_axes[1].get_position().x0 == pytest.approx(0.4)
    assert window.undo_stack.count() == count + 1
    window.undo_stack.undo()
    assert tuple(window.canvas.all_axes[1].get_position().bounds) == pytest.approx(first)
    assert window.free_layout_x_spinbox.value() == pytest.approx(first[0], abs=0.01)


def test_the_target_field_shows_the_dataset_after_the_change(window):
    item = window.ui.dataset_list_widget.topLevelItem(2)
    window.ui.dataset_list_widget.setCurrentItem(item)
    item.setSelected(True)
    window.property_panel.update_ui_state()
    assert window.subplot_target_combo.currentIndex() == 2
    window.subplot_rows_spinbox.setValue(2)
    assert window.subplot_target_combo.currentIndex() == 2
    window.undo_stack.undo()
    assert window.subplot_target_combo.currentIndex() == 2


def test_the_kept_settings_do_not_reach_another_project(window, tmp_path):
    path = str(tmp_path / "p.gra")
    window.subplot_cols_spinbox.setValue(1)
    window.project.save_project(path)
    window._load_project_from_path(path)
    window.subplot_cols_spinbox.setValue(2)
    assert window.project.all_plot_settings[1]["title"] != "2"
    assert [ds.subplot_target for ds in window.project.datasets] == [0, 0, 0]
