"""右の欄が、見出しも中身も書き込み先も、一覧で選ばれているデータセットにそろうこと。"""
import pandas as pd
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from graphica.core.dataset import Dataset
from graphica.gui.builders.dataset_panel import DatasetTreeWidget
from graphica.gui.main_window import PlotterApp


@pytest.fixture
def window(qapp):
    w = PlotterApp(run_startup_checks=False, tab_id=2)
    w.resize(1400, 900)
    w.show()
    qapp.processEvents()
    yield w
    w.close()


def _add(window, *names, folder=None):
    added = []
    for name in names:
        df = pd.DataFrame({"x": [1.0, 2.0], "y": [3.0, 4.0], "z": [5.0, 6.0]})
        added.append(Dataset(name=name, df=df, x_col_name="x", y_col_name="y"))
        window.add_dataset(added[-1], folder)
    return added


def _click(window, dataset, modifier=Qt.KeyboardModifier.NoModifier):
    tree = window.ui.dataset_list_widget
    assert isinstance(tree, DatasetTreeWidget)
    item = window.dataset_order.item_for(dataset)
    tree.scrollToItem(item)
    rect = tree.visualItemRect(item)
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, modifier, QPoint(rect.left() + 40, rect.center().y()))
    # QTest の修飾キーは次のマウスの操作まで押されたままになり、後のテストの setCurrentItem() が選択を変えなくなる
    QTest.mouseRelease(tree.viewport(), Qt.MouseButton.LeftButton)
    assert QApplication.keyboardModifiers() == Qt.KeyboardModifier.NoModifier


def _press_remove(window):
    QTest.mouseClick(window.ui.remove_dataset_button, Qt.MouseButton.LeftButton)


def _assert_everything_shows(window, dataset):
    """見出し・名前の欄・下の表が、どれも dataset を指している。"""
    assert window.dataset_order.selected_datasets() == [dataset]
    assert window.inspector_target.name_label.text() == dataset.name
    assert window.ui.legend_name_edit.text() == dataset.name
    assert window.bottom_panel.meta_label.text().startswith(dataset.name)


def _select_one_but_leave_the_current_item_on_the_other(window, selected, current):
    """選んだ後、もう1つを Ctrl+クリックで足して外す。"""
    _click(window, selected)
    _click(window, current, Qt.KeyboardModifier.ControlModifier)
    _click(window, current, Qt.KeyboardModifier.ControlModifier)
    assert window.dataset_order.selected_datasets() == [selected]
    assert window.dataset_order.item_for(current) is window.ui.dataset_list_widget.currentItem()


def test_clicking_a_row_changes_the_header_without_a_redraw(window):
    a, b, _c = _add(window, "a", "b", "c")
    draws = []
    window.canvas.mpl_connect("draw_event", draws.append)

    _click(window, a)
    _assert_everything_shows(window, a)
    _click(window, b)
    _assert_everything_shows(window, b)

    assert not draws


def test_the_section_states_follow_the_selection(window):
    a, b = _add(window, "a", "b")
    a.plot_type, a.marker = "Line+Scatter", "s"
    toggle = window._prop_sections["marker"]["toggle"]
    _click(window, b)
    without_marker = toggle._state_text
    _click(window, a)
    assert toggle._state_text != without_marker


def test_removing_the_selected_row_shows_the_neighbour_everywhere(window):
    a, b, c = _add(window, "a", "b", "c")
    _click(window, b)
    _press_remove(window)
    assert window.project.datasets == [a, c]
    _assert_everything_shows(window, window.current_dataset())


def test_removing_a_folder_shows_the_neighbour_everywhere(window):
    a, = _add(window, "a")
    folder = window._add_dataset_folder_item("F")
    _add(window, "in 1", "in 2", folder=folder)
    window.ui.dataset_list_widget.setCurrentItem(folder)
    assert window.inspector_target.name_label.text() == "データセットを選んでください"
    _press_remove(window)
    assert window.project.datasets == [a]
    _assert_everything_shows(window, a)


def test_removing_a_row_that_is_not_the_current_item(window):
    a, _b, c = _add(window, "a", "b", "c")
    _select_one_but_leave_the_current_item_on_the_other(window, selected=a, current=c)
    _press_remove(window)
    assert a not in window.project.datasets
    _assert_everything_shows(window, c)


def test_removing_the_last_dataset_empties_everything(window):
    a, = _add(window, "a")
    _click(window, a)
    _press_remove(window)
    assert window.inspector_target.name_label.text() == "データセットを選んでください"
    assert window.ui.legend_name_edit.text() == ""
    assert window.bottom_panel.meta_label.text() == ""


def test_undo_and_redo_of_a_removal_keep_everything_together(window):
    _a, b, _c = _add(window, "a", "b", "c")
    _click(window, b)
    _press_remove(window)
    for step in (window.undo_stack.undo, window.undo_stack.redo):
        step()
        _assert_everything_shows(window, window.current_dataset())


CHANGES = {
    "x_col_name": lambda w: w.x_col_combo.setCurrentText("z"),
    "y_col_name": lambda w: w.y_col_combo.setCurrentText("z"),
    "x_err_col_name": lambda w: w.x_err_col_combo.setCurrentText("z"),
    "y_err_col_name": lambda w: w.y_err_col_combo.setCurrentText("z"),
    "data_kind": lambda w: w.data_2d_checkbox.click(),
    "subplot_target": lambda w: w.subplot_target_combo.setCurrentIndex(1),
    "linewidth": lambda w: w.ui.linewidth_spinbox.setValue(4.0),
}


@pytest.mark.parametrize("attr", list(CHANGES))
def test_a_change_goes_to_the_dataset_the_panel_shows(window, attr):
    """今の項目が選ばれていないとき、見えていないデータセットを書き換えない。"""
    shown, current = _add(window, "shown", "current")
    window.subplot_cols_spinbox.setValue(2)
    _select_one_but_leave_the_current_item_on_the_other(window, shown, current)
    _assert_everything_shows(window, shown)
    before = getattr(shown, attr), getattr(current, attr)

    CHANGES[attr](window)

    assert getattr(shown, attr) != before[0]
    assert getattr(current, attr) == before[1]
