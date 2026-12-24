"""元ファイルから再読み込みするとき、直した値や足した列などが、知らせなしに消えない。"""
import json

import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from graphica.core.commands import (AddColumnCommand, AddRowCommand, DeleteColumnCommand, DeleteRowsCommand, EditCellCommand,
                                    RenameColumnCommand)
from graphica.core.data_content import column_digest, content_of, find_lost_edits
from graphica.core.dataset import Dataset
from graphica.gui import data_import_flow
from graphica.gui.main_window import PlotterApp
from graphica.gui.workers import read_data_file

LINES = ["x,y,w,s", "1,10,5,a", "2,20,6,b", "3,30,7,c", "4,40,8,d"]


class Answers:
    """出た窓を控え、確認には answer で答える。"""

    def __init__(self):
        self.shown, self.answer = [], QMessageBox.StandardButton.Yes

    @property
    def questions(self):
        return [text for kind, text in self.shown if kind == "question"]


@pytest.fixture
def answers(monkeypatch):
    answers = Answers()
    for kind in ("information", "warning", "question"):
        def show(*args, _kind=kind, **kwargs):
            answers.shown.append((_kind, args[2]))
            return answers.answer
        monkeypatch.setattr(QMessageBox, kind, staticmethod(show))
    return answers


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("\n".join(LINES), encoding="utf-8")
    return path


@pytest.fixture
def tab(qapp):
    return PlotterApp(run_startup_checks=False)


def _loaded(tab, path, remembered=True, **options):
    dataset = Dataset(name="d", df=read_data_file(str(path)), x_col_name="x", y_col_name="y", source_file=str(path), **options)
    if remembered:
        dataset.remember_source_content()
    tab._add_dataset(dataset)
    tab.ui.dataset_list_widget.setCurrentItem(tab._get_dataset_tree_item(dataset))
    return dataset


def _edit_cell(dataset):
    EditCellCommand(dataset, 1, "y", 20, 99).redo()


def _calculate(dataset):
    dataset.df["z"] = dataset.df["y"] * 2


def _overwrite(dataset):
    dataset.df["w"] = dataset.df["w"] * 2


def _delete_row(dataset):
    DeleteRowsCommand(dataset, [1], dataset.df.loc[[1]].copy()).redo()


def _delete_last_row(dataset):
    DeleteRowsCommand(dataset, [3], dataset.df.loc[[3]].copy()).redo()


def _add_row(dataset):
    AddRowCommand(dataset).redo()


def _delete_column(dataset):
    DeleteColumnCommand(dataset, "w", dataset.df["w"].copy()).redo()


EDITS = [(_edit_cell, "・直した値: 「y」1 個"), (_calculate, "・ファイルに無い列: 「z」"), (_overwrite, "・直した値: 「w」4 個"),
         (_delete_row, "・消した行(ファイルにあれば、また現れます): 1 行"),
         (_delete_last_row, "・消した行(ファイルにあれば、また現れます): 1 行"),
         (_add_row, "・足した行: 1 行"), (_delete_column, "・消した列(また現れます): 「w」")]


@pytest.mark.parametrize("edit,line", EDITS)
@pytest.mark.parametrize("go_on", [False, True])
def test_every_edit_is_told_before_it_is_lost(tab, path, answers, edit, line, go_on):
    dataset = _loaded(tab, path)
    edit(dataset)
    edited = dataset.df.copy()
    answers.answer = QMessageBox.StandardButton.Yes if go_on else QMessageBox.StandardButton.No
    tab.transfer.reload_from_source()
    assert len(answers.shown) == 1 and line in answers.questions[0].split("\n")
    if not go_on:
        pd.testing.assert_frame_equal(dataset.df, edited)
        assert not tab.undo_stack.canUndo()
        return
    pd.testing.assert_frame_equal(dataset.df, read_data_file(str(path)))
    tab.undo_stack.undo()
    pd.testing.assert_frame_equal(dataset.df, edited)
    # 取り消した後の再読み込みでも、また知らせる
    tab.transfer.reload_from_source()
    assert len(answers.questions) == 2


@pytest.mark.parametrize("lines", [
    LINES, LINES + ["5,50,9,e"], LINES[:3], ["x,y,w,s", "1,11,5,a", "2,20.5,6,b", "3,30,7,z", "4,40,8,d"],
    ["x,y,s,n", "1,10,a,1", "2,20,b,2"], ["x,y,w", "1,10,5", "2,20,6"],
])
def test_without_edits_nothing_is_asked(tab, path, answers, lines):
    """ファイルの側だけが変わったときは、今までどおり確認なしで読み直す。"""
    dataset = _loaded(tab, path)
    path.write_text("\n".join(lines), encoding="utf-8")
    tab.transfer.reload_from_source()
    tab.transfer.reload_from_source()
    assert answers.shown == []
    pd.testing.assert_frame_equal(dataset.df, read_data_file(str(path)))


def test_undone_edits_are_not_edits(tab, path, answers):
    dataset = _loaded(tab, path)
    for command in (EditCellCommand(dataset, 1, "y", 20, 99.5), AddRowCommand(dataset), AddColumnCommand(dataset, "n"),
                    DeleteRowsCommand(dataset, [1], dataset.df.loc[[1]].copy()), RenameColumnCommand(dataset, "w", "幅")):
        command.redo()
        command.undo()
    assert dataset.source_read_settings is None
    tab.transfer.reload_from_source()
    assert answers.shown == []


def test_an_edited_column_that_left_the_file_is_told(tab, path, answers):
    dataset = _loaded(tab, path)
    _overwrite(dataset)
    path.write_text("x,y,s\n1,10,a\n", encoding="utf-8")
    tab.transfer.reload_from_source()
    assert "・ファイルに無い列: 「w」" in answers.questions[0] and "「s」" not in answers.questions[0]


def test_an_edit_is_told_even_if_the_file_changed(tab, path, answers):
    dataset = _loaded(tab, path)
    _edit_cell(dataset)
    path.write_text("\n".join(LINES + ["5,50,9,e"]), encoding="utf-8")
    tab.transfer.reload_from_source()
    assert "・直した値: 「y」\n" in answers.questions[0]
    _delete_row(dataset)
    path.write_text("\n".join(LINES), encoding="utf-8")
    tab.transfer.reload_from_source()
    assert "消した行" in answers.questions[1] and "ほかに直した値があるかは分かりません" in answers.questions[1]


def test_a_value_already_corrected_in_the_file_is_not_lost(tab, path, answers):
    dataset = _loaded(tab, path)
    _edit_cell(dataset)
    path.write_text("\n".join(LINES).replace("2,20,", "2,99,"), encoding="utf-8")
    tab.transfer.reload_from_source()
    assert answers.shown == []


def test_a_renamed_column_keeps_its_name_and_new_values(tab, path, answers):
    dataset = _loaded(tab, path)
    for old, new in (("y", "強度"), ("強度", "強度 (a.u.)"), ("w", "幅")):
        RenameColumnCommand(dataset, old, new).redo()
    path.write_text("\n".join(LINES).replace("2,20,", "2,21,"), encoding="utf-8")
    tab.transfer.reload_from_source()
    assert answers.shown == []
    assert list(dataset.df.columns) == ["x", "強度 (a.u.)", "幅", "s"] and list(dataset.y_data) == [10, 21, 30, 40]
    assert dataset.source_read_settings == {"column_names": {"y": "強度 (a.u.)", "w": "幅"}}
    # 読み直した後に名前を変え、読み直しを取り消しても、使う列は見つかる
    RenameColumnCommand(dataset, "強度 (a.u.)", "I").redo()
    tab.undo_stack.undo()
    assert dataset.y_col_name in dataset.df.columns and list(dataset.y_data) == [10, 20, 30, 40]


def test_a_new_name_that_the_file_also_uses_stops_the_reload(tab, path, answers):
    """消した列の名前を別の列に付けたとき、ファイルのもとの列を黙って使わない。"""
    dataset = _loaded(tab, path)
    _delete_column(dataset)
    RenameColumnCommand(dataset, "y", "w").redo()
    tab.transfer.reload_from_source()
    assert answers.shown[0][0] == "warning" and "ほかの列と同じ名前" in answers.shown[0][1]
    assert list(dataset.y_data) == [10, 20, 30, 40]


def test_a_calculated_column_in_use_stops_the_reload_with_the_reason(tab, path, answers):
    dataset = _loaded(tab, path)
    _calculate(dataset)
    dataset.y_col_name = "z"
    tab.transfer.reload_from_source()
    assert answers.shown[0][0] == "warning" and "使っている列 「z」 は、読み込んだ後に足した列" in answers.shown[0][1]
    assert "z" in dataset.df.columns


@pytest.mark.parametrize("edit,expected", [
    (_edit_cell, "・ファイルと値が違う列: 「y」\n"), (_calculate, "・ファイルに無い列: 「z」"),
    (_delete_row, "・消した行(ファイルにあれば、また現れます): 1 行"), (_add_row, "・ファイルと値が違う列:"),
    (lambda dataset: (_delete_row(dataset), EditCellCommand(dataset, 2, "y", 30, 99).redo()), "・ファイルと値が違う列: 「y」\n"),
])
def test_data_from_an_older_version_is_also_asked_about(tab, path, answers, edit, expected):
    dataset = _loaded(tab, path, remembered=False)
    edit(dataset)
    tab.transfer.reload_from_source()
    assert expected in answers.questions[0]
    # 1度読み直せば控えができ、次からは編集だけを知らせる
    path.write_text("\n".join(LINES).replace("2,20,", "2,21,"), encoding="utf-8")
    tab.transfer.reload_from_source()
    assert len(answers.shown) == 1


@pytest.mark.parametrize("lines", [LINES, LINES + ["5,50,9,e"]])
def test_older_data_that_only_gained_rows_is_not_asked_about(tab, path, answers, lines):
    dataset = _loaded(tab, path, remembered=False)
    path.write_text("\n".join(lines), encoding="utf-8")
    tab.transfer.reload_from_source()
    assert answers.shown == [] and len(dataset.df) == len(lines) - 1


def test_the_window_lists_only_some_of_many_columns(tab, path, answers):
    dataset = _loaded(tab, path)
    for index in range(30):
        dataset.df[f"c{index}"] = index
    tab.transfer.reload_from_source()
    assert "「c4」 ほか 25 列" in answers.questions[0] and "「c5」" not in answers.questions[0]


def test_the_content_survives_saving():
    df = pd.DataFrame({
        "i": [1, 2, 3], "f": [0.1, np.nan, -0.0], "big": [2 ** 60, 2 ** 60 + 1, 3], "t": ["a", None, "日本"],
        "d": pd.to_datetime(["2025-01-01", None, "2025-01-02 03:04:05.123456789"], format="ISO8601"), "b": [True, False, True],
        "far": np.array(["3000-01-01", "2025-01-01", "NaT"], dtype="datetime64[s]"), "mixed": [1, "x", 2.5]})
    dataset = Dataset(name="d", df=df, x_col_name="i", y_col_name="f", source_file="a.csv")
    dataset.remember_source_content()
    restored = Dataset.from_dict(json.loads(json.dumps(dataset.to_dict())))
    assert restored.source_content == dataset.source_content == content_of(restored.df)
    assert not find_lost_edits(restored.df, restored.source_content, {}, df)


def test_a_project_without_the_content_opens_as_before():
    data = Dataset(name="d", df=pd.DataFrame({"x": [1], "y": [2]}), x_col_name="x", y_col_name="y").to_dict()
    del data["source_content"]
    assert Dataset.from_dict(data).source_content is None


def test_a_digest_tells_values_not_types():
    assert column_digest(pd.Series([1, 2])) == column_digest(pd.Series([1.0, 2.0]))
    different = [pd.Series(values) for values in ([1, 2], [2, 1], ["1", "2"], [1, 2, 3], [1.0, np.nan], [2 ** 60, 1], [2 ** 60 + 1, 1])]
    assert len({column_digest(series) for series in different}) == len(different)


def test_rows_labelled_by_an_importer_are_not_edits():
    df = pd.DataFrame({"x": [1, 2, 3]}, index=["a", "b", "c"])
    content = content_of(df)
    assert not find_lost_edits(df, content, {}, df.copy())
    assert find_lost_edits(df.drop("b"), content, {}, df).deleted_rows == 1
    assert find_lost_edits(df.assign(x=[1, 5, 3]), content, {}, df).changed_columns == {"x": 1}


def test_importing_a_file_remembers_its_content(tab, tmp_path, answers, monkeypatch):
    """実際の読み込みの流れ。ファイル名から足した列は、再読み込みで消えることを知らせる。"""
    path = tmp_path / "20C.csv"
    path.write_text("\n".join(LINES), encoding="utf-8")
    monkeypatch.setattr(data_import_flow.ColumnPreviewDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    for pattern in (None, r"(?P<temp>\d+)C"):
        tab._batch_import_filename_regex = pattern
        tab._import_loaded_dataframe(read_data_file(str(path)), str(path))
    plain, with_name = tab.project.datasets
    for dataset, expected in ((plain, []), (with_name, ["・ファイルに無い列: 「temp」"])):
        tab.ui.dataset_list_widget.setCurrentItem(tab._get_dataset_tree_item(dataset))
        answers.shown.clear()
        tab.transfer.reload_from_source()
        assert [line for text in answers.questions for line in text.split("\n") if line.startswith("・")] == expected
