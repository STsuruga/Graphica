"""メニュー・ボタン・グラフの上の操作が、一覧で選ばれているデータセットだけに効くこと。

Ctrl+クリックで選択を外すと、Qt の「今の項目」は外した行に残る。それを対象にすると、選んでいないものが変わる。
"""
import pandas as pd
import pytest
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QMenu

from graphica.core.dataset import Dataset
from graphica.gui.datasets.actions_menu import populate_dataset_actions_menu
from graphica.gui.main_window import PlotterApp


@pytest.fixture
def window(qapp):
    w = PlotterApp(run_startup_checks=False, tab_id=2)
    yield w
    w.close()


def _add(window, *names, folder=None):
    added = []
    for name in names:
        df = pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [3.0, 5.0, 4.0]})
        added.append(Dataset(name=name, df=df, x_col_name="x", y_col_name="y"))
        window.add_dataset(added[-1], folder)
    return added


def _item(window, target):
    return window.dataset_order.item_for(target) if isinstance(target, Dataset) else target


def _select(window, *selected, current):
    """selected だけを選び、今の項目は current に置く(Ctrl+クリックで外した後の形)。"""
    tree = window.ui.dataset_list_widget
    tree.clearSelection()
    tree.setCurrentItem(_item(window, current), 0, QItemSelectionModel.SelectionFlag.NoUpdate)
    for target in selected:
        _item(window, target).setSelected(True)
    assert tree.currentItem() is _item(window, current)
    assert len(tree.selectedItems()) == len(selected)


def _menu_texts(window):
    menu = QMenu(window)
    populate_dataset_actions_menu(window, menu)
    texts = []
    for action in menu.actions():
        texts.append(action.text())
    for sub in menu._graphica_submenus:
        texts.extend(action.text() for action in sub.actions())
    return texts


def test_nothing_selected_means_no_target(window):
    _a, b = _add(window, "a", "b")
    _select(window, current=b)
    assert window.current_dataset() is None
    assert window.property_panel.shown_dataset() is None


def test_the_target_is_the_selected_one_not_the_current_item(window):
    a, b = _add(window, "a", "b")
    _select(window, a, current=b)
    assert window.current_dataset() is a
    assert window.plugin_context("p").current_dataset() is a


def test_the_current_item_comes_first_among_the_selected(window):
    a, b, _c = _add(window, "a", "b", "c")
    _select(window, a, b, current=b)
    assert window.current_dataset() is b


def test_a_dataset_hidden_by_the_search_is_not_a_target(window):
    a, _b = _add(window, "a", "b")
    _select(window, a, current=a)
    window.dataset_search_edit.setText("b")
    assert window.current_dataset() is None
    window.dataset_search_edit.setText("")
    assert window.current_dataset() is a


def test_copy_style_copies_the_selected_one(window):
    a, b = _add(window, "a", "b")
    a.color, b.color = "#112233", "#445566"
    _select(window, a, current=b)
    window.transfer.copy_style()
    assert window.transfer.copied_style["color"] == "#112233"


def test_the_menu_offers_dataset_actions_only_with_a_selection(window):
    _a, b = _add(window, "a", "b")
    _select(window, b, current=b)
    with_selection = _menu_texts(window)
    _select(window, current=b)
    without = _menu_texts(window)
    for text in ("スタイルをコピー", "元ファイルから再読み込み", "規格化(ノーマライズ)...", "統計値アンカーラベルを追加..."):
        assert text in with_selection
        assert text not in without


def test_nothing_happens_without_a_selection(window):
    """ツールバー・左の帯・プラグインから呼ばれても、窓も出さず何も変えない(窓が出ると conftest が失敗にする)。"""
    _a, b = _add(window, "a", "b")
    _select(window, current=b)
    for action in (window.transfer.copy_style, window.processing.normalize, window.processing.savgol_smooth,
                   window.processing.filter_rows, window.fitting.fit_current_dataset,
                   window.fitting.multi_peak_fit_current_dataset, window.peaks.find_peaks,
                   window.overlays.add_stat_label, window.overlays.add_inset,
                   window.panels["dataset_tree"]._on_show_data_editor):
        action()
    assert window.transfer.copied_style is None
    assert window.data_editor_dialog is None
    assert window.undo_stack.count() == 0


def test_folder_actions_follow_the_selection(window):
    folder = window.dataset_order.add_folder("F")
    inside, = _add(window, "inside", folder=folder)
    outside, = _add(window, "outside")
    tree_panel = window.panels["dataset_tree"]

    _select(window, current=folder)
    assert window.dataset_order.target_folder() is None
    assert "フォルダ名を変更..." not in _menu_texts(window)
    tree_panel._on_hide_all_in_folder()
    tree_panel._on_rename_dataset_folder()
    assert inside.visible

    _select(window, folder, current=outside)
    assert window.dataset_order.target_folder() is folder
    assert "フォルダ名を変更..." in _menu_texts(window)
    tree_panel._on_hide_all_in_folder()
    assert not inside.visible


def test_undo_refreshes_the_panel_of_the_selected_dataset(window):
    a, b = _add(window, "a", "b")
    _select(window, a, current=b)
    window.property_panel.update_ui_state()
    window.push_dataset_property_command(a, {"name": "a"}, {"name": "renamed"}, "名前")
    assert window.ui.legend_name_edit.text() == "renamed"
    window.undo_stack.undo()
    assert window.ui.legend_name_edit.text() == "a"
