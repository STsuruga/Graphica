"""削除や並べ替えを取り消す・やり直すとき、その間に読み込んだデータが一覧・図・保存したファイルに残ること。

読み込みとフォルダの操作は Undo に載らないので、間に挟まってもコマンドは捨てられない。
"""
import pandas as pd
import pytest

from graphica.core.commands import ReorderDatasetsCommand
from graphica.core.dataset import Dataset
from graphica.gui.datasets.order import item_dataset
from graphica.gui.main_window import PlotterApp
from graphica.models.project import ProjectModel


@pytest.fixture
def window(qapp, tmp_path):
    w = PlotterApp(run_startup_checks=False, tab_id=2)
    w.saved_copy = str(tmp_path / "saved.gra")
    yield w
    w.close()


def _load(window, *names, folder=None):
    """ファイルを読み込んだときと同じ足し方(Undo に載らない)。"""
    added = []
    for name in names:
        df = pd.DataFrame({"x": [1.0, 2.0], "y": [3.0, 4.0]})
        added.append(Dataset(name=name, df=df, x_col_name="x", y_col_name="y"))
        window.add_dataset(added[-1], folder)
    return added


def _remove(window, *targets):
    order = window.dataset_order
    items = [order.item_for(t) if isinstance(t, Dataset) else t for t in targets]
    window.remove_dataset_items_with_undo(items)


def _shape(window):
    """一覧の形。フォルダは (名前, 中身)。"""
    def walk(node):
        return [child["dataset"].name if "dataset" in child else (child["name"], walk(child))
                for child in node["children"]]
    return walk(window.dataset_order.group_tree())


def _assert_all_agree(window, *names):
    """描画順が names のとおりで、一覧・図・保存したファイルにも同じデータセットがある。"""
    assert [ds.name for ds in window.project.datasets] == list(names)
    assert sorted(ds.name for ds in window.dataset_order.tree_order()) == sorted(names)
    drawn = [line.get_label() for ax in window.canvas.all_axes for line in ax.get_lines()]
    assert [label for label in drawn if not label.startswith("_")] == list(names)

    window._sync_project_from_ui()
    window.project.save_project(window.saved_copy)
    reopened = ProjectModel()
    reopened.load_project(window.saved_copy)
    assert [ds.name for ds in reopened.datasets] == list(names)

    def leaves(node):
        for child in node["children"]:
            if "dataset" in child:
                yield child["dataset"].name
            else:
                yield from leaves(child)
    assert sorted(leaves(reopened.dataset_group_tree)) == sorted(names)


@pytest.mark.parametrize("removed, after_removal", [
    ("a", ["b", "c", "new"]), ("b", ["a", "c", "new"]), ("c", ["a", "b", "new"])])
def test_a_file_loaded_after_a_removal_survives_undo_and_redo(window, removed, after_removal):
    datasets = {ds.name: ds for ds in _load(window, "a", "b", "c")}
    _remove(window, datasets[removed])
    _load(window, "new")
    _assert_all_agree(window, *after_removal)

    for _ in range(2):
        window.undo_stack.undo()
        _assert_all_agree(window, "a", "b", "c", "new")
        assert _shape(window) == ["a", "b", "c", "new"]
        window.undo_stack.redo()
        _assert_all_agree(window, *after_removal)


def test_loading_into_an_emptied_list_then_undoing(window):
    _remove(window, *_load(window, "a", "b"))
    _load(window, "new")
    window.undo_stack.undo()
    _assert_all_agree(window, "a", "b", "new")


def test_removals_and_loads_taking_turns(window):
    a, b, _c = _load(window, "a", "b", "c")
    _remove(window, a)
    d, = _load(window, "d")
    _remove(window, b, d)
    _load(window, "e")
    _assert_all_agree(window, "c", "e")

    window.undo_stack.undo()
    _assert_all_agree(window, "b", "c", "d", "e")
    _load(window, "f")
    window.undo_stack.undo()
    _assert_all_agree(window, "a", "b", "c", "d", "e", "f")
    assert _shape(window) == ["a", "b", "c", "d", "e", "f"]

    window.undo_stack.redo()
    _assert_all_agree(window, "b", "c", "d", "e", "f")
    window.undo_stack.redo()
    _assert_all_agree(window, "c", "e", "f")
    window.undo_stack.undo()
    window.undo_stack.undo()
    _assert_all_agree(window, "a", "b", "c", "d", "e", "f")


def test_loading_into_the_folder_a_dataset_was_removed_from(window):
    folder = window.dataset_order.add_folder("F")
    a, _b = _load(window, "a", "b", folder=folder)
    _load(window, "top")
    _remove(window, a)
    _load(window, "new", folder=folder)
    window.undo_stack.undo()
    _assert_all_agree(window, "a", "b", "new", "top")
    assert _shape(window) == [("F", ["a", "b", "new"]), "top"]


def test_redoing_a_folder_removal_keeps_what_was_loaded_into_it(window):
    folder = window.dataset_order.add_folder("F")
    _load(window, "a", folder=folder)
    _load(window, "top")
    _remove(window, folder)
    window.undo_stack.undo()
    inner = window.dataset_order.add_folder("inner", folder)
    _load(window, "new", folder=inner)

    window.undo_stack.redo()
    assert _shape(window) == ["new", "top"]
    _assert_all_agree(window, "new", "top")

    window.undo_stack.undo()
    _assert_all_agree(window, "a", "new", "top")


def test_redoing_a_folder_removal_also_removes_what_was_dragged_out_of_it(window):
    order = window.dataset_order
    folder = order.add_folder("F")
    a, _b = _load(window, "a", "b", folder=folder)
    _load(window, "top")
    _remove(window, folder)
    window.undo_stack.undo()
    # フォルダをまたぐドラッグは Undo に載らない
    item = order.item_for(a)
    order.detach_item(item)
    order.tree.addTopLevelItem(item)
    window.panels["dataset_tree"]._sync_dataset_order_to_tree(False)
    assert _shape(window) == [("F", ["b"]), "top", "a"]

    window.undo_stack.redo()
    _assert_all_agree(window, "top")
    window.undo_stack.undo()
    assert _shape(window) == [("F", ["b"]), "top", "a"]
    _assert_all_agree(window, "b", "top", "a")


def test_undoing_a_reorder_keeps_a_file_loaded_after_it(window):
    a, b = _load(window, "a", "b")
    window.undo_stack.push(ReorderDatasetsCommand(
        window.project, [a, b], [b, a], on_applied=window.panels["dataset_tree"]._sync_dataset_list_and_replot))
    _load(window, "new")
    _assert_all_agree(window, "b", "a", "new")

    window.undo_stack.undo()
    _assert_all_agree(window, "a", "b", "new")
    assert _shape(window) == ["a", "b", "new"]
    window.undo_stack.redo()
    _assert_all_agree(window, "b", "a", "new")


def test_moving_to_another_tab_can_be_undone_after_a_load(window):
    a, _b = _load(window, "a", "b")
    window.dataset_host.remove_datasets([a], description="別のタブへ移動(1件)")
    _load(window, "new")
    window.undo_stack.undo()
    _assert_all_agree(window, "a", "b", "new")


def test_the_same_rows_come_back(window):
    """ツリーの項目は作り直さない(ほかのコマンドがフォルダの項目を持っている)。"""
    folder = window.dataset_order.add_folder("F")
    a, = _load(window, "a", folder=folder)
    _remove(window, folder)
    window.undo_stack.undo()
    item = window.dataset_order.item_for(a)
    assert item_dataset(item) is a and item.parent() is folder
