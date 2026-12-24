"""列の計算など、列をまとめて書き込む操作を元に戻せる (V-63)。"""
import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QDialog

from graphica.core.commands import SetColumnsCommand
from graphica.core.dataset import Dataset
from graphica.gui import data_editor
from graphica.gui.data_editor import DataEditorDialog
from graphica.gui.datasets.operations import processing
from tests.test_dataset_mixin import _add_and_select_dataset, _make_isolated_plotter_app


def _dataset(name="D"):
    df = pd.DataFrame({"A": [1, 2, 2 ** 60 + 1], "B": [1.5, np.nan, 3.0], "T": ["a_1", "b_2", "c_3"]}, index=[0, 2, 5])
    return Dataset(name=name, df=df, x_col_name="A", y_col_name="B")


def _answer(monkeypatch, module, dialog_name, **answers):
    """窓を出さず、answers の値を選んで OK を押したことにする。"""
    dialog = getattr(module, dialog_name)

    class Answered:
        def __init__(self, *args):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

    for name, value in vars(dialog).items():
        if name.startswith("MODE_"):
            setattr(Answered, name, value)
    for name, value in answers.items():
        setattr(Answered, name, lambda self, value=value: value)
    monkeypatch.setattr(module, dialog_name, Answered)
    return Answered


def _check_undo_and_redo(stack, dataset, before):
    after = dataset.df.copy()
    assert not after.equals(before)
    stack.undo()
    pd.testing.assert_frame_equal(dataset.df, before)
    stack.redo()
    pd.testing.assert_frame_equal(dataset.df, after)
    stack.undo()
    pd.testing.assert_frame_equal(dataset.df, before)


@pytest.mark.parametrize("output", ["A", "B", "新しい列"])
def test_a_column_calculation_can_be_undone(monkeypatch, output):
    dataset = _dataset()
    editor = DataEditorDialog(dataset)
    before = dataset.df.copy()
    _answer(monkeypatch, data_editor, "ColumnCalculatorDialog", get_formula=(output, "B * 2"))
    shown = []
    editor.dataChanged.connect(lambda: shown.append(dataset.y_data.tolist()))
    editor._on_calculate_column()
    assert dataset.df[output].iloc[0] == 3.0 and len(shown) == 1
    assert editor.view_df.equals(dataset.df)
    _check_undo_and_redo(editor.undo_stack, dataset, before)
    assert editor.view_df.equals(before)
    assert dataset.y_data[0] == 1.5


def test_a_failed_calculation_leaves_nothing_to_undo(monkeypatch):
    dataset = _dataset()
    editor = DataEditorDialog(dataset)
    before = dataset.df.copy()
    _answer(monkeypatch, data_editor, "ColumnCalculatorDialog", get_formula=("B", "nothing + 1"))
    told = []
    monkeypatch.setattr(data_editor.notify, "critical", lambda *args: told.append(args))
    editor._on_calculate_column()
    assert len(told) == 1 and editor.undo_stack.count() == 0
    pd.testing.assert_frame_equal(dataset.df, before)


def test_replicate_errors_are_one_step(monkeypatch):
    dataset = _dataset()
    editor = DataEditorDialog(dataset)
    before = dataset.df.copy()
    _answer(monkeypatch, data_editor, "ReplicateErrorDialog", get_settings=(["A", "B"], "SD", "rep"))
    editor._on_calculate_replicate_error()
    assert {"rep_mean", "rep_SD"} <= set(dataset.df.columns) and editor.undo_stack.count() == 1
    _check_undo_and_redo(editor.undo_stack, dataset, before)


@pytest.mark.parametrize("mode, answers", [
    ("MODE_SPLIT", {"get_split_settings": ("T", "_", "")}),
    ("MODE_MERGE", {"get_merge_settings": (["A", "T"], "-", "M")}),
    ("MODE_EXTRACT_NUMERIC", {"get_extract_settings": ("T", r"\d", "N")}),
])
def test_string_operations_are_one_step(monkeypatch, mode, answers):
    dataset = _dataset()
    editor = DataEditorDialog(dataset)
    before = dataset.df.copy()
    dialog = _answer(monkeypatch, data_editor, "ColumnStringOpsDialog", **answers)
    chosen = getattr(dialog, mode)
    dialog.get_mode = lambda self: chosen
    editor._on_column_string_ops()
    assert editor.undo_stack.count() == 1
    _check_undo_and_redo(editor.undo_stack, dataset, before)


def test_a_column_that_is_plotted_now_is_not_taken_away():
    """「列追加」の取り消しと同じ。X や Y に使った列を消すと描けなくなる。"""
    dataset = _dataset()
    command = SetColumnsCommand(dataset, {"M": [1, 2, 3], "S": [0, 0, 1]}, "計算")
    command.redo()
    dataset.y_col_name = "M"
    command.undo()
    assert "M" in dataset.df.columns and "S" not in dataset.df.columns and command.isObsolete()


def test_a_batch_calculation_is_one_step_for_all(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    first, second, third = _dataset("1"), _dataset("2"), _dataset("3")
    third.df["B"] = ["x", "y", "z"]
    third.invalidate_visible_df_cache()
    for dataset in (first, second, third):
        _add_and_select_dataset(window, dataset)
    window.ui.dataset_list_widget.selectAll()
    before = [ds.df.copy() for ds in (first, second, third)]
    _answer(monkeypatch, processing, "ColumnCalculatorDialog", get_formula=("B", "B / 2"))
    told = []
    monkeypatch.setattr("graphica.gui.notify.information", lambda parent, title, text: told.append(text))
    steps = window.undo_stack.count()
    window.processing.batch_column_calculate()
    assert "2件のデータセットに適用しました" in told[0] and "3: " in told[0]
    assert first.y_data[0] == second.y_data[0] == 0.75 and window.undo_stack.count() == steps + 1

    drawn = []
    monkeypatch.setattr(window, "_update_plot", lambda *a, **k: drawn.append(first.y_data[0]))
    window.undo_stack.undo()
    for dataset, old in zip((first, second, third), before):
        pd.testing.assert_frame_equal(dataset.df, old)
    assert drawn[-1] == 1.5
    window.undo_stack.redo()
    assert first.y_data[0] == second.y_data[0] == 0.75
