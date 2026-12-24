"""軸の設定(題・範囲・対数・目盛り・凡例など)の変更を元に戻せる(信頼性ボード V-64)。"""
import copy

import numpy as np
import pandas as pd
import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QMessageBox

import graphica.core.commands as commands_module
import graphica.gui.panels.axis_settings as axis_settings_module
from graphica.core.dataset import Dataset
from graphica.gui.data_import_flow import add_imported_dataset
from tests.test_dataset_mixin import _make_isolated_plotter_app


@pytest.fixture
def clock(monkeypatch):
    """操作の間隔。テストが進めない限り、続けての操作とみなされる時間の中にいる。"""
    now = [0.0]
    monkeypatch.setattr(commands_module.time, "monotonic", lambda: now[0])
    return now


@pytest.fixture
def window(tmp_path, monkeypatch, clock):
    tab = _make_isolated_plotter_app(tmp_path, monkeypatch)
    x = np.arange(1.0, 11.0)
    tab.dataset_order.append(
        Dataset(name="a", df=pd.DataFrame({"x": x, "y": x * 2}), x_col_name="x", y_col_name="y"), None)
    tab.redraw()
    tab.undo_stack.clear()
    return tab


def _settings(tab, index=0):
    return copy.deepcopy(tab.project.all_plot_settings[index])


def _pick_tick_color(tab, monkeypatch):
    monkeypatch.setattr(axis_settings_module, "get_color_with_history", lambda *_a, **_k: QColor("#123456"))
    tab.ui.tick_color_button.click()


OPERATIONS = {
    "title": lambda tab, _m: tab.ui.title_text_edit.setText("新しい題"),
    "x_log": lambda tab, _m: tab.ui.x_log_checkbox.setChecked(True),
    "spine_width": lambda tab, _m: tab.ui.spine_width_spinbox.setValue(3.0),
    "legend_loc": lambda tab, _m: tab.legend_loc_combo.setCurrentIndex(3),
    "grid_visible": lambda tab, _m: tab.ui.grid_visible_checkbox.setChecked(True),
    "y_autoscale": lambda tab, _m: tab.ui.y_autoscale_checkbox.setChecked(False),
    "y2_autoscale": lambda tab, _m: tab.y2_autoscale_checkbox.setChecked(False),
    "tick_color": _pick_tick_color,
}


@pytest.mark.parametrize("key", OPERATIONS)
def test_one_undo_takes_back_one_operation(window, monkeypatch, key):
    before = _settings(window)
    OPERATIONS[key](window, monkeypatch)
    after = _settings(window)
    assert after[key] != before[key]
    assert window.undo_stack.count() == 1

    window.undo_stack.undo()
    assert _settings(window) == before
    # 画面の欄も戻っていないと、次の変更で元の値に書き戻される
    assert window._gather_settings_from_ui() == before

    window.undo_stack.redo()
    assert _settings(window) == window._gather_settings_from_ui() == after


def test_the_figure_follows_undo(window):
    limits = window.canvas.all_axes[0].get_xlim()
    window.ui.x_autoscale_checkbox.setChecked(False)
    window.ui.x_max_spinbox.setValue(5.0)
    window.ui.title_text_edit.setText("題")
    assert window.canvas.all_axes[0].get_xlim()[1] == 5.0

    window.undo_stack.undo()
    assert window.canvas.all_axes[0].get_title() == ""
    while window.undo_stack.canUndo():
        window.undo_stack.undo()
    assert window.canvas.all_axes[0].get_xlim() == pytest.approx(limits)


def test_steps_of_one_field_are_one_undo(window, clock):
    spinbox = window.ui.spine_width_spinbox
    first = spinbox.value()
    for step in range(1, 5):
        spinbox.setValue(first + step)
    assert window.undo_stack.count() == 1
    clock[0] += 60
    spinbox.setValue(first + 5)
    assert window.undo_stack.count() == 2
    window.ui.tick_width_spinbox.setValue(4.0)
    assert window.undo_stack.count() == 3

    window.undo_stack.undo()
    window.undo_stack.undo()
    assert spinbox.value() == first + 4
    window.undo_stack.undo()
    assert spinbox.value() == first


def test_going_back_by_hand_leaves_nothing_to_undo(window):
    first = window.ui.spine_width_spinbox.value()
    window.ui.spine_width_spinbox.setValue(first + 1)
    window.ui.spine_width_spinbox.setValue(first)
    assert not window.undo_stack.canUndo()


def test_undo_reaches_a_subplot_that_is_not_shown_in_the_panel(window):
    window.subplot_cols_spinbox.setValue(2)
    window.active_axis_combo.setCurrentIndex(1)
    window.ui.title_text_edit.setText("右")
    window.active_axis_combo.setCurrentIndex(0)
    window.ui.x_label_text_edit.setText("左の X")

    window.undo_stack.undo()
    assert window.ui.x_label_text_edit.text() == ""
    window.undo_stack.undo()
    assert window.project.all_plot_settings[1]["title"] == ""
    assert window.canvas.all_axes[1].get_title() == ""
    window.undo_stack.redo()
    assert window.project.all_plot_settings[1]["title"] == "右"
    assert window.project.all_plot_settings[0]["title"] == window.ui.title_text_edit.text() == ""


def test_dragging_the_legend_can_be_undone(window):
    window.canvas.all_axes[0].get_legend()._loc = (0.25, 0.5)
    assert window._store_dragged_legend_positions()
    assert window.project.all_plot_settings[0]["legend_position"] == [0.25, 0.5]
    window.legend_loc_combo.setCurrentIndex(3)
    assert window.project.all_plot_settings[0]["legend_position"] is None

    window.undo_stack.undo()
    assert window.project.all_plot_settings[0]["legend_position"] == [0.25, 0.5]
    window.undo_stack.undo()
    assert window.project.all_plot_settings[0]["legend_position"] is None
    assert not window.undo_stack.canUndo()


def test_the_legend_order_can_be_undone(window, monkeypatch):
    class FakeDialog:
        DialogCode = axis_settings_module.QDialog.DialogCode

        def __init__(self, *_args):
            pass

        def exec(self):
            return self.DialogCode.Accepted

        def get_order(self):
            return ["b", "a"]

    monkeypatch.setattr(axis_settings_module, "LegendOrderDialog", FakeDialog)
    window._on_edit_legend_order()
    assert window.project.all_plot_settings[0]["legend_order"] == ["b", "a"]
    window.undo_stack.undo()
    assert not window.project.all_plot_settings[0]["legend_order"]


def test_copying_the_format_to_every_subplot_can_be_undone(window, monkeypatch):
    window.subplot_cols_spinbox.setValue(3)
    window.ui.spine_width_spinbox.setValue(4.0)
    before = copy.deepcopy(window.project.all_plot_settings)
    asked = []
    monkeypatch.setattr(axis_settings_module.notify, "question",
                        lambda _p, _t, text, *_a: asked.append(text) or QMessageBox.StandardButton.Ok)
    window.panels["axis_settings"].apply_format_to_all_subplots()
    assert "元に戻せません" not in asked[0]
    assert [s["spine_width"] for s in window.project.all_plot_settings] == [4.0] * 3
    window.undo_stack.undo()
    assert window.project.all_plot_settings == before


def test_only_the_users_changes_are_recorded(window):
    window.subplot_cols_spinbox.setValue(2)
    window.undo_stack.clear()
    window.active_axis_combo.setCurrentIndex(1)
    window.active_axis_combo.setCurrentIndex(0)
    window._on_axis_setting_changed()
    window.redraw()
    window.redraw_appearance()
    assert window.undo_stack.count() == 0


def test_annotations_keep_their_own_undo(window):
    """軸の設定を戻しても、その後に足した注釈は残る。"""
    window.ui.title_text_edit.setText("題")
    window.project.all_plot_settings[0]["annotations"] = [{"id": "1", "type": "text", "text": "t", "xy": (2, 2),
                                                           "xytext": None, "color": "#000000"}]
    window.undo_stack.undo()
    assert len(window.project.all_plot_settings[0]["annotations"]) == 1


def test_choosing_another_column_and_its_label_are_one_undo(window):
    dataset = window.project.datasets[0]
    dataset.df["Time (s)"] = dataset.df["x"] * 2
    window.ui.dataset_list_widget.topLevelItem(0).setSelected(True)
    window.ui.dataset_list_widget.setCurrentItem(window.ui.dataset_list_widget.topLevelItem(0))
    window.property_panel.update_ui_state()
    window.x_col_combo.setCurrentText("Time (s)")
    assert dataset.x_col_name == "Time (s)" and window.ui.x_label_text_edit.text() == "Time (s)"
    assert window.undo_stack.count() == 1
    window.undo_stack.undo()
    assert dataset.x_col_name == "x" and window.ui.x_label_text_edit.text() == ""


def test_the_label_filled_at_import_is_not_an_undo_step(window):
    window._on_remove_dataset()
    window.project.datasets.clear()
    window.undo_stack.clear()
    data = pd.DataFrame({"Time (s)": [0.0, 1.0], "Mass (kg)": [1.0, 2.0]})
    add_imported_dataset(window, Dataset(name="b", df=data, x_col_name="Time (s)", y_col_name="Mass (kg)"), None)
    assert window.ui.x_label_text_edit.text() == "Time (s)"
    assert window.undo_stack.count() == 0


def test_a_new_tab_has_nothing_to_undo(tmp_path, monkeypatch):
    assert _make_isolated_plotter_app(tmp_path, monkeypatch).undo_stack.count() == 0
