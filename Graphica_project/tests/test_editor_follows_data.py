"""データエディタを開いたままデータが入れ替わっても、古い値や違う行を書き込まない (V-57)。"""
import pandas as pd
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QMessageBox

from graphica.core.dataset import Dataset
from graphica.gui.data_editor import DataEditorDialog
from graphica.gui.datasets.operations import processing
from graphica.gui.workers import read_data_file
from tests.test_dataset_mixin import _add_and_select_dataset, _make_isolated_plotter_app
from tests.test_recalculation import _open_fit

LINES = ["x,y", "1,10", "2,20", "3,30", "4,40"]
CHANGED = ["x,y", "1,11", "2,21", "3,31", "4,41"]


@pytest.fixture
def window(tmp_path, monkeypatch):
    for kind in ("information", "warning", "question", "critical"):
        monkeypatch.setattr(QMessageBox, kind, staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.Yes))
    return _make_isolated_plotter_app(tmp_path, monkeypatch)


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("\n".join(LINES), encoding="utf-8")
    return path


@pytest.fixture
def dataset(window, path):
    dataset = Dataset(name="d", df=read_data_file(str(path)), x_col_name="x", y_col_name="y", source_file=str(path))
    dataset.remember_source_content()
    _add_and_select_dataset(window, dataset)
    return dataset


def _open(window):
    window.panels["dataset_tree"]._on_show_data_editor()
    return window.data_editor_dialog


@pytest.fixture
def editor(window, dataset):
    return _open(window)


def _type(editor, row, column, text):
    editor.table_widget.item(row, column).setText(text)


def _table(editor):
    table = editor.table_widget
    return [[table.item(row, column).text() for column in range(table.columnCount())] for row in range(table.rowCount())]


def _reload(window, path, lines):
    path.write_text("\n".join(lines), encoding="utf-8")
    window.transfer.reload_from_source()
    window.canvas.draw()


def _check_editor_undo_does_nothing(editor):
    """入れ替わる前の編集は、エディタの「元に戻す」「やり直し」で当てられない。"""
    now = editor.dataset.df.copy()
    assert editor.view_df.equals(now) and len(_table(editor)) == len(now)
    for name in ("undo", "redo"):
        getattr(editor.undo_stack, name)()
        pd.testing.assert_frame_equal(editor.dataset.df, now)


def _edit_a_cell(editor):
    _type(editor, 1, 1, "99")


def _add_a_row(editor):
    editor._on_add_row()


def _delete_a_row(editor):
    editor.table_widget.selectRow(1)
    editor._on_delete_rows()


def _mask_a_row(editor):
    editor.table_widget.selectRow(1)
    editor._on_toggle_mask_rows()


@pytest.mark.parametrize("edit", [_edit_a_cell, _add_a_row, _delete_a_row, _mask_a_row])
@pytest.mark.parametrize("lines", [CHANGED, LINES[:2]], ids=["same_rows", "fewer_rows"])
def test_reload(window, editor, path, edit, lines):
    edit(editor)
    _reload(window, path, lines)
    assert _table(editor) == [line.split(",") for line in lines[1:]]
    _check_editor_undo_does_nothing(editor)
    # 本体の「元に戻す」では、エディタで直した分も含めて戻る
    after = editor.dataset.df.copy()
    window.undo_stack.undo()
    window.canvas.draw()
    assert not editor.dataset.df.equals(after)
    _check_editor_undo_does_nothing(editor)


def test_typing_after_a_reload_changes_the_row_that_is_shown(window, editor, path):
    _reload(window, path, ["x,y", "0,5", *LINES[1:]])
    row = _table(editor).index(["2", "20"])
    _type(editor, row, 1, "99")
    assert editor.dataset.df["y"].tolist() == [5, 10, 99, 30, 40]
    editor.undo_stack.undo()
    assert editor.dataset.df["y"].tolist() == [5, 10, 20, 30, 40]


def test_the_batch_calculation_and_its_undo(window, dataset, editor, monkeypatch):
    class Answered:
        def __init__(self, *args):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

        def get_formula(self):
            return "y", "y * 2"

    monkeypatch.setattr(processing, "ColumnCalculatorDialog", Answered)
    window.dataset_order.append(Dataset(name="e", df=dataset.df.copy(), x_col_name="x", y_col_name="y"), None)
    window.ui.dataset_list_widget.selectAll()
    _type(editor, 0, 1, "11")
    window.processing.batch_column_calculate()
    window.canvas.draw()
    assert [row[1] for row in _table(editor)] == ["22", "40", "60", "80"]
    _check_editor_undo_does_nothing(editor)
    for step, expected in ((window.undo_stack.undo, "11"), (window.undo_stack.redo, "22")):
        step()
        window.canvas.draw()
        assert _table(editor)[0][1] == expected
        _check_editor_undo_does_nothing(editor)


def test_recalculating_a_result(window):
    source, fitted = _open_fit(window)
    editor = _open(window)
    assert editor.dataset is fitted
    column = list(fitted.df.columns).index(fitted.y_col_name)
    _type(editor, 0, column, "777")
    source.df["y"] = source.df["y"] * 3
    source.invalidate_visible_df_cache()
    window.fitting.recalculate(fitted)
    for _ in range(500):
        QApplication.processEvents()
        if fitted.df.iloc[0, column] != 777:
            break
        QTest.qWait(10)
    window.canvas.draw()
    assert fitted.df.iloc[0, column] != 777
    _check_editor_undo_does_nothing(editor)


@pytest.mark.parametrize("draws", [True, False])
def test_a_plugin_that_writes_the_table(window, dataset, editor, draws):
    """描き直さずに書き込むプラグインでも、エディタの次の操作の前に気づく。"""
    _type(editor, 1, 1, "99")
    dataset.df["y"] = [1, 2, 3, 4]
    dataset.invalidate_visible_df_cache()
    if draws:
        window.redraw()
        window.canvas.draw()
        assert [row[1] for row in _table(editor)] == ["1", "2", "3", "4"]
    menu_action = next(action for action in editor.findChildren(QAction) if action.text().startswith("元に戻す"))
    menu_action.trigger()
    assert dataset.df["y"].tolist() == [1, 2, 3, 4]
    assert [row[1] for row in _table(editor)] == ["1", "2", "3", "4"]


@pytest.mark.parametrize("action", ["_on_delete_rows", "_on_toggle_mask_rows", "_on_delete_column", "_type"])
def test_an_action_on_an_outdated_table_only_refreshes_it(dataset, editor, action):
    editor.table_widget.setCurrentCell(1, 1)
    editor.table_widget.selectRow(1)
    dataset.df = pd.DataFrame({"x": [7, 8], "y": [70, 80], "z": [1, 2]})
    dataset.invalidate_visible_df_cache()
    _type(editor, 1, 1, "99") if action == "_type" else getattr(editor, action)()
    assert dataset.df.to_dict("list") == {"x": [7, 8], "y": [70, 80], "z": [1, 2]} and not dataset.masked_row_indices
    assert _table(editor) == [["7", "70", "1"], ["8", "80", "2"]]


def test_a_new_edit_does_not_bring_the_old_ones_back(dataset, editor):
    _type(editor, 1, 1, "99")
    dataset.df["y"] = [1, 2, 3, 4]
    dataset.invalidate_visible_df_cache()
    editor._on_add_row()
    assert editor.undo_stack.count() == 1 and len(dataset.df) == 5
    editor.undo_stack.undo()
    editor.undo_stack.undo()
    assert dataset.df["y"].tolist() == [1, 2, 3, 4]


def test_a_cell_being_typed_is_not_written_to_the_new_data(window, editor, path):
    table = editor.table_widget
    table.setCurrentCell(1, 1)
    table.editItem(table.item(1, 1))
    field = table.findChild(QLineEdit)
    QTest.keyClicks(field, "99")
    _reload(window, path, ["x,y", "0,5", *LINES[1:]])
    if not field.isHidden():
        QTest.keyClick(field, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert editor.dataset.df["y"].tolist() == [5, 10, 20, 30, 40]


def test_reopening_a_closed_editor_shows_the_data_now(window, editor, path):
    _type(editor, 1, 1, "99")
    editor.close()
    _reload(window, path, CHANGED)
    assert _open(window) is editor and _table(editor)[1] == ["2", "21"]
    _check_editor_undo_does_nothing(editor)


def test_rows_masked_on_the_graph_are_not_unmasked_by_the_editor(window, dataset, editor):
    _type(editor, 0, 1, "11")
    window.dataset_host.push_masked_rows(dataset, [], [3], "範囲で除外")
    window.canvas.draw()
    item = editor.table_widget.item(3, 1)
    assert "除外" in item.toolTip()
    # 行の並びも値も変わっていないので、セルの編集はそのまま戻せる
    editor.undo_stack.undo()
    assert dataset.df["y"].tolist() == [10, 20, 30, 40] and dataset.masked_row_indices == [3]

    _mask_a_row(editor)
    window.dataset_host.push_masked_rows(dataset, [3, 1], [3, 1, 0], "範囲で除外")
    window.canvas.draw()
    editor.undo_stack.undo()
    assert dataset.masked_row_indices == [3, 1, 0]


def test_the_editor_of_a_removed_dataset_closes(window, dataset, editor):
    window.panels["dataset_tree"]._on_remove_dataset()
    window.canvas.draw()
    assert not window.project.datasets and not editor.isVisible()
    window.undo_stack.undo()
    window.canvas.draw()
    window.ui.dataset_list_widget.setCurrentItem(window._get_dataset_tree_item(dataset))
    assert _open(window).isVisible() and _table(window.data_editor_dialog)[0] == ["1", "10"]


def test_the_editor_closes_when_another_project_is_opened(window, dataset, editor, tmp_path):
    project = str(tmp_path / "p.gra")
    window._sync_project_from_ui()
    window.project.save_project(project)
    window._load_project_from_path(project)
    window.canvas.draw()
    assert not editor.isVisible()
    window.ui.dataset_list_widget.setCurrentItem(window._get_dataset_tree_item(window.project.datasets[0]))
    assert _open(window).dataset is window.project.datasets[0]


def test_editing_only_in_the_editor_works_as_before(window, dataset, editor, monkeypatch):
    built = []
    build = DataEditorDialog._populate_table
    monkeypatch.setattr(DataEditorDialog, "_populate_table", lambda self: (built.append(1), build(self))[1])
    for row in range(3):
        _type(editor, row, 1, str(row))
        window.canvas.draw()
    assert len(built) == 3 and editor.undo_stack.count() == 3
    editor.table_widget.selectRow(2)
    editor._on_header_clicked(1)
    window.canvas.draw()
    assert editor.sort_state == ("y", True) and len(built) == 4
    assert editor.data_changed_note.isHidden()
    editor.undo_stack.undo()
    assert dataset.df["y"].tolist() == [0, 1, 30, 40]


def test_the_note_says_that_the_history_is_gone(window, editor, path):
    _reload(window, path, CHANGED)
    assert editor.data_changed_note.isVisibleTo(editor) and "履歴" not in editor.data_changed_note.text()
    _type(editor, 1, 1, "99")
    assert editor.data_changed_note.isHidden()
    _reload(window, path, LINES)
    assert editor.data_changed_note.isVisibleTo(editor) and "履歴" in editor.data_changed_note.text()


def test_masking_on_the_graph_keeps_the_sorted_table_and_the_history(window, dataset, editor):
    _type(editor, 0, 1, "11")
    editor._on_header_clicked(1)
    editor._on_header_clicked(1)
    window.dataset_host.push_masked_rows(dataset, [], [3], "範囲で除外")
    for _ in range(2):
        window.canvas.draw()
    assert [row[1] for row in _table(editor)] == ["40", "30", "20", "11"] and editor.undo_stack.count() == 1
