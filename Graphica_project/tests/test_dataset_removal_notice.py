"""一覧から消した直後の知らせ(gui/shell/removal_notice.py)と、行が縮む動き(gui/shell/row_collapse.py)。"""
import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from graphica.core.dataset import Dataset
from graphica.core.update_staleness import CONNECTION
from graphica.gui import app_settings, motion
from graphica.gui.main_app_window import MainAppWindow
from graphica.gui.main_window import PlotterApp
from graphica.gui.shell.removal_notice import RemovalNotice
from graphica.gui.widgets.bottom_notice import BottomNotice
from graphica.gui.widgets.update_stale_notice import UpdateStaleNotice


@pytest.fixture
def window():
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    window.resize(1100, 700)
    window.show()
    _settle()
    return window


def _settle():
    for _ in range(5):
        QApplication.processEvents()


def _add(window, *names, folder=None):
    x = np.linspace(0.0, 1.0, 5)
    datasets = [Dataset(name=name, df=pd.DataFrame({'x': x, 'y': x}), x_col_name='x', y_col_name='y') for name in names]
    with window.deferred_redraw():
        for dataset in datasets:
            window.add_dataset(dataset, folder)
    return datasets


def _remove(window, *targets):
    """一覧で選んで「削除」を押す。"""
    tree = window.ui.dataset_list_widget
    tree.clearSelection()
    for target in targets:
        item = window.dataset_order.item_for(target) if isinstance(target, Dataset) else target
        item.setSelected(True)
    window.ui.remove_dataset_button.click()


def _notice(window):
    """出ている知らせの文。出ていなければ None。"""
    shown = [notice for notice in window.window().findChildren(BottomNotice) if notice.isVisible()]
    return shown[0].label.text() if shown else None


def _press_undo(window):
    (notice,) = [notice for notice in window.window().findChildren(BottomNotice) if notice.isVisible()]
    notice.undo_button.click()


def _names(window):
    return [ds.name for ds in window.project.datasets]


def _tree_names(window):
    return [ds.name for ds in window.dataset_order.tree_order()]


# --- 知らせ ---

def test_button_puts_the_removed_dataset_back(window):
    _a, b, _c = _add(window, 'a', 'b', 'c')
    _remove(window, b)
    assert _names(window) == _tree_names(window) == ['a', 'c']
    assert _notice(window) == '「b」を削除しました'
    _press_undo(window)
    assert _names(window) == _tree_names(window) == ['a', 'b', 'c']
    assert _notice(window) is None


def test_several_and_folders_are_counted(window):
    a, b, _c, _d = _add(window, 'a', 'b', 'c', 'd')
    _remove(window, a, b)
    assert _notice(window) == '2件を削除しました'
    folder = window._add_dataset_folder_item('F')
    _add(window, 'e', 'f', 'g', folder=folder)
    _remove(window, folder)
    assert _notice(window) == '3件を削除しました'
    _press_undo(window)
    assert _tree_names(window) == ['c', 'd', 'e', 'f', 'g']
    assert folder.childCount() == 3


def test_empty_folder_is_named(window):
    _remove(window, window._add_dataset_folder_item('F'))
    assert _notice(window) == '「F」を削除しました'


def test_removing_again_offers_only_the_last_one(window):
    a, b, _c = _add(window, 'a', 'b', 'c')
    _remove(window, a)
    _remove(window, b)
    assert _notice(window) == '「b」を削除しました'
    _press_undo(window)
    assert _names(window) == ['b', 'c']
    assert _notice(window) is None


def test_another_operation_takes_the_notice_away(window):
    a, _b = _add(window, 'a', 'b')
    _remove(window, a)
    window._add_dataset_with_undo(Dataset(name='new', df=a.df.copy(), x_col_name='x', y_col_name='y'), None)
    assert _notice(window) is None


def test_loading_a_file_takes_the_notice_away(window):
    """読み込みは Undo の履歴に載らないので、履歴だけを見ていると削除がまだ一番上に見える。"""
    a, _b = _add(window, 'a', 'b')
    _remove(window, a)
    steps = window.undo_stack.index()
    _add(window, 'loaded')
    assert window.undo_stack.index() == steps
    assert _notice(window) is None


def test_moving_a_row_into_a_folder_takes_the_notice_away(window):
    folder = window._add_dataset_folder_item('F')
    a, b = _add(window, 'a', 'b')
    _remove(window, a)
    tree = window.ui.dataset_list_widget
    item = tree.takeTopLevelItem(tree.indexOfTopLevelItem(window.dataset_order.item_for(b)))
    folder.addChild(item)
    assert _notice(window) is None


def test_undo_from_the_keyboard_takes_the_notice_away(window):
    a, _b = _add(window, 'a', 'b')
    _remove(window, a)
    window.undo_stack.undo()
    assert _names(window) == ['a', 'b']
    assert _notice(window) is None
    window.undo_stack.redo()
    assert _notice(window) is None


def test_button_never_undoes_anything_else(window):
    """知らせが消えそこねていても、一番上がその削除でなければ何も戻さない。"""
    a, b, _c = _add(window, 'a', 'b', 'c')
    _remove(window, a)
    announcer = window.removal_announcer
    announcer._app.undo_stack.indexChanged.disconnect(announcer._on_history_changed)
    window._remove_dataset_items_with_undo([window.dataset_order.item_for(b)])
    announcer._undo()
    assert _names(window) == ['c']


def test_loading_another_project_takes_the_notice_away(window, tmp_path):
    a, _b = _add(window, 'a', 'b')
    path = str(tmp_path / 'p.gra')
    window.project.save_project(path)
    _remove(window, a)
    window._load_project_from_path(path)
    assert _notice(window) is None
    assert _names(window) == ['a', 'b']


def test_changing_or_closing_the_tab_takes_the_notice_away():
    app_settings.HAS_SHOWN_WELCOME.write(app_settings.open_settings(), True)
    main = MainAppWindow()
    main.show()
    first = main.tab_widget.currentWidget()
    a, _b = _add(first, 'a', 'b')
    _remove(first, a)
    assert _notice(first) == '「a」を削除しました'
    main.add_new_project_tab()
    _settle()
    second = main.tab_widget.currentWidget()
    assert second is not first and _notice(second) is None
    main.tab_widget.setCurrentWidget(first)
    _settle()
    assert _notice(first) is None

    main.tab_widget.setCurrentWidget(second)
    c, _d = _add(second, 'c', 'd')
    _remove(second, c)
    assert _notice(second) == '「c」を削除しました'
    second._remember_saved_content()
    main._on_tab_close_requested(main.tab_widget.indexOf(second))
    _settle()
    assert _notice(first) is None


def test_moving_to_another_tab_is_not_announced_as_a_removal(window):
    a, _b = _add(window, 'a', 'b')
    window.dataset_host.remove_datasets([a], description='別のタブへ移動(1件)')
    assert _notice(window) is None


def test_notice_leaves_by_itself_but_not_from_under_the_mouse(window, monkeypatch):
    a, _b = _add(window, 'a', 'b')
    _remove(window, a)
    (notice,) = window.findChildren(BottomNotice)
    assert notice._timer.interval() == 6000
    monkeypatch.setattr(notice, 'underMouse', lambda: True)
    notice._on_timeout()
    assert notice.isVisible()
    monkeypatch.setattr(notice, 'underMouse', lambda: False)
    notice._on_timeout()
    assert not notice.isVisible()
    assert _names(window) == ['b']


def test_long_name_fits_a_narrow_window(window):
    a, _b = _add(window, 'とても長い名前' * 40, 'b')
    _remove(window, a)
    (notice,) = window.findChildren(BottomNotice)
    assert notice.x() >= 0 and notice.geometry().right() <= window.width()
    assert notice.undo_button.geometry().right() <= notice.width()


def test_notices_shown_together_are_stacked(window):
    stale = UpdateStaleNotice(window, 16, CONNECTION)
    stale.show_notice()
    alone = stale.geometry()
    a, _b = _add(window, 'a', 'b')
    _remove(window, a)
    (notice,) = window.findChildren(RemovalNotice)
    assert stale.geometry() == alone
    assert notice.geometry().bottom() < stale.geometry().top()
    stale.hide()
    assert notice.geometry().bottom() == alone.bottom()


# --- 行が縮む動き ---

@pytest.fixture
def moving(monkeypatch):
    """offscreen でも動かし、時計は test が進める。"""
    monkeypatch.setattr(motion, 'is_enabled', lambda: True)


def _collapse(window):
    return window.ui.dataset_list_widget.row_collapse


def _finish_motion(window):
    _settle()
    animation = _collapse(window)._motion_collapse
    animation.setCurrentTime(animation.duration())
    _settle()


def _strip_ends(window):
    return sorted((round(strip.top), round(strip.end), strip.vanishing) for strip in _collapse(window)._strips)


def test_data_is_gone_before_the_row_finishes_shrinking(window, moving):
    _a, b, _c = _add(window, 'a', 'b', 'c')
    _settle()
    tops = [window.ui.dataset_list_widget.visualItemRect(window.dataset_order.item_for(ds)).top()
            for ds in window.project.datasets]
    _remove(window, b)
    assert _names(window) == _tree_names(window) == ['a', 'c']
    assert _collapse(window).isVisible()
    assert _strip_ends(window) == [(tops[0], tops[0], False), (tops[1], tops[1], True), (tops[2], tops[1], False)]
    _finish_motion(window)
    assert not _collapse(window).isVisible()


def test_no_motion_still_shows_the_notice(window):
    a, _b = _add(window, 'a', 'b')
    _remove(window, a)
    assert _collapse(window) is None
    assert _notice(window) == '「a」を削除しました'


def test_undo_while_the_row_is_shrinking_shows_the_real_list(window, moving):
    a, _b = _add(window, 'a', 'b')
    _settle()
    _remove(window, a)
    _press_undo(window)
    assert not _collapse(window).isVisible()
    assert _tree_names(window) == ['a', 'b']


def test_click_while_the_rows_move_does_not_pick_another_row(window, moving):
    a, _b, c = _add(window, 'a', 'b', 'c')
    _settle()
    _remove(window, a)
    window.dataset_order.item_for(c).setSelected(True)
    selected = window.ui.dataset_list_widget.selectedItems()
    collapse = _collapse(window)
    QApplication.sendEvent(collapse, QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(20, 5), collapse.mapToGlobal(QPointF(20, 5)), Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    assert not collapse.isVisible()
    assert window.ui.dataset_list_widget.selectedItems() == selected


def test_removing_again_while_moving_and_a_whole_folder(window, moving):
    a, _b = _add(window, 'a', 'b')
    folder = window._add_dataset_folder_item('F')
    _add(window, 'c', 'd', folder=folder)
    window.ui.dataset_list_widget.expandAll()
    _settle()
    _remove(window, a)
    _remove(window, folder)
    assert _names(window) == _tree_names(window) == ['b']
    assert sum(vanishing for *_ends, vanishing in _strip_ends(window)) == 3
    _finish_motion(window)
    assert not _collapse(window).isVisible()


def test_removing_everything_and_scrolled_lists(window, moving):
    datasets = _add(window, *(f'd{i}' for i in range(60)))
    tree = window.ui.dataset_list_widget
    _settle()
    tree.scrollToBottom()
    _remove(window, datasets[-1])
    assert _names(window) == _tree_names(window)
    _finish_motion(window)
    _remove(window, *window.project.datasets)
    assert _names(window) == []
    assert tree.itemAt(QPoint(1, 0)) is None
