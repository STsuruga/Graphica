"""データセットを足す・消す操作を Ctrl+Z / Ctrl+Y しても、選んでいた行が選ばれたままになること。"""
import pandas as pd
import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMenu

from graphica.core.dataset import Dataset
from graphica.gui.datasets.actions_menu import populate_dataset_actions_menu
from graphica.gui.datasets.operations import processing as processing_operations
from graphica.gui.main_window import PlotterApp


@pytest.fixture
def window(qapp):
    w = PlotterApp(run_startup_checks=False, tab_id=2)
    w.resize(1400, 900)
    w.show()
    w.activateWindow()
    qapp.processEvents()
    yield w
    w.close()


def _dataset(name):
    df = pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [3.0, 5.0, 4.0]})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y")


def _load(window, *names, folder=None):
    added = [_dataset(name) for name in names]
    for dataset in added:
        window.add_dataset(dataset, folder)
    return added


def _item(window, target):
    return window.dataset_order.item_for(target) if isinstance(target, Dataset) else target


def _select(window, *targets):
    """最後のものを今の項目にする。"""
    tree = window.ui.dataset_list_widget
    tree.clearSelection()
    for target in targets:
        _item(window, target).setSelected(True)
    if targets:
        tree.setCurrentItem(_item(window, targets[-1]), 0, QItemSelectionModel.SelectionFlag.NoUpdate)


def _press(window, key):
    """本物のショートカット。押している間は Ctrl が効いていて、Qt の setCurrentItem() は選択を変えない。"""
    QTest.keyClick(window, key, Qt.KeyboardModifier.ControlModifier)
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton)
    assert QApplication.keyboardModifiers() == Qt.KeyboardModifier.NoModifier


def _undo(window):
    index = window.undo_stack.index()
    _press(window, Qt.Key.Key_Z)
    assert window.undo_stack.index() == index - 1


def _redo(window):
    index = window.undo_stack.index()
    _press(window, Qt.Key.Key_Y)
    assert window.undo_stack.index() == index + 1


def _assert_selected(window, *names):
    """names が選ばれていて、右の見出し・書き込み先・メニューの対象が、同じ1つを指している。"""
    order = window.dataset_order
    assert [ds.name for ds in order.selected_datasets()] == list(names)
    target = window.current_dataset()
    assert window.property_panel.shown_dataset() is target
    menu = QMenu(window)
    populate_dataset_actions_menu(window, menu)
    assert ("スタイルをコピー" in [action.text() for action in menu.actions()]) == bool(names)
    if names:
        assert target.name in names
        assert window.inspector_target.name_label.text() == target.name
        assert window.ui.legend_name_edit.text() == target.name
    else:
        assert target is None
        assert not window.ui.legend_name_edit.isEnabled()


def _process(window, *names):
    """処理の結果を1つずつ足す(足したものが選ばれる)。"""
    for name in names:
        window.add_dataset_with_undo(_dataset(name), description="処理")


def test_undoing_a_real_processing_step_and_doing_it_again(window, monkeypatch):
    monkeypatch.setattr(processing_operations.NormalizeDatasetDialog, "exec",
                        lambda _self: QDialog.DialogCode.Accepted)
    _a, b, _c = _load(window, "a", "b", "c")
    _select(window, b)
    for _ in range(2):
        window.processing.normalize()
        made = window.project.datasets[-1]
        assert made is not b and "b" in made.name
        _assert_selected(window, made.name)
        _undo(window)
        _assert_selected(window, "b")


def test_every_selected_row_comes_back(window):
    a, _b, c = _load(window, "a", "b", "c")
    _select(window, c, a)
    _process(window, "平均")
    _assert_selected(window, "平均")
    _undo(window)
    _assert_selected(window, "c", "a")
    assert window.current_dataset() is a


def test_redo_selects_what_the_step_selected(window):
    a, _b = _load(window, "a", "b")
    _select(window, a)
    _process(window, "p1", "p2")
    for _ in range(2):
        _undo(window)
        _assert_selected(window, "p1")
        _undo(window)
        _assert_selected(window, "a")
        _redo(window)
        _assert_selected(window, "p1")
        _redo(window)
        _assert_selected(window, "p2")


def test_a_group_of_additions_is_one_step(window):
    a, b = _load(window, "a", "b")
    _select(window, a, b)
    with window.batched_undo_group("まとめて"):
        _process(window, "p1", "p2")
    _undo(window)
    _assert_selected(window, "a", "b")
    _redo(window)
    _assert_selected(window, "p2")


def test_duplicating_several_rows(window):
    a, b = _load(window, "a", "b")
    _select(window, a, b)
    window.panels["dataset_tree"]._on_duplicate_dataset()
    after = [ds.name for ds in window.dataset_order.selected_datasets()]
    _undo(window)
    _assert_selected(window, "a", "b")
    _redo(window)
    _assert_selected(window, *after)


def test_a_step_that_leaves_the_selection_alone(window):
    a, _b = _load(window, "a", "b")
    _select(window, a)
    window.dataset_host.add_derived_datasets([_dataset("曲線")], a, "フィット")
    _assert_selected(window, "a")
    _undo(window)
    _assert_selected(window, "a")
    _redo(window)
    _assert_selected(window, "a")


def test_a_selected_folder_comes_back(window):
    folder = window.dataset_order.add_folder("F")
    _load(window, "a")
    _select(window, folder)
    _process(window, "p")
    _undo(window)
    assert window.ui.dataset_list_widget.selectedItems() == [folder]
    assert window.dataset_order.target_folder() is folder


def test_removed_rows_are_selected_again(window):
    _a, b, c, _d = _load(window, "a", "b", "c", "d")
    _select(window, b, c)
    window.panels["dataset_tree"]._on_remove_dataset()
    neighbour = window.current_dataset().name
    _assert_selected(window, neighbour)
    _undo(window)
    _assert_selected(window, "b", "c")
    _redo(window)
    _assert_selected(window, neighbour)


def test_removing_everything_and_coming_back(window):
    a, b = _load(window, "a", "b")
    _select(window, a, b)
    window.panels["dataset_tree"]._on_remove_dataset()
    _assert_selected(window)
    _undo(window)
    _assert_selected(window, "a", "b")
    _redo(window)
    _assert_selected(window)


# --- 使う人が選び直したとき ---

def test_another_choice_made_since_is_kept(window):
    a, _b = _load(window, "a", "b")
    _select(window, a)
    _process(window, "p")
    new, = _load(window, "new")
    _select(window, new)
    _undo(window)
    _assert_selected(window, "new")


def test_a_choice_that_goes_away_falls_back_to_the_rows_before(window):
    a, _b = _load(window, "a", "b")
    _select(window, a)
    window.panels["dataset_tree"]._on_duplicate_dataset()
    _select(window, window.project.datasets[-1])
    _undo(window)
    _assert_selected(window, "a")


def test_a_selection_the_user_cleared_stays_cleared(window):
    a, _b = _load(window, "a", "b")
    _select(window, a)
    _process(window, "p1", "p2")
    _select(window)
    for step in (_undo, _undo, _redo, _redo, _undo):
        step(window)
        _assert_selected(window)


def test_clearing_after_undo_is_respected_by_redo(window):
    a, _b = _load(window, "a", "b")
    _select(window, a)
    _process(window, "p")
    _undo(window)
    _select(window)
    _redo(window)
    _assert_selected(window)


def test_nothing_is_selected_when_nothing_was(window):
    _load(window, "a", "b")
    _select(window)
    _process(window, "p")
    _assert_selected(window, "p")
    _undo(window)
    _assert_selected(window)
    _redo(window)
    _assert_selected(window, "p")


def test_no_other_row_is_chosen_when_the_rows_before_are_gone(window):
    a, _b = _load(window, "a", "b")
    _select(window, a)
    _process(window, "p")
    # Undo に載らない形で無くなった
    window.dataset_order.remove_added(a)
    _select(window, window.project.datasets[-1])
    _undo(window)
    _assert_selected(window)
    _redo(window)
    _assert_selected(window, "p")


def test_plugins_hear_about_the_selection(window):
    a, _b = _load(window, "a", "b")
    _select(window, a)
    heard = []
    window.plugin_context("p").on_selection_changed(lambda ds: heard.append(ds and ds.name))
    _process(window, "p1")
    _undo(window)
    assert heard[-1] == "a"
