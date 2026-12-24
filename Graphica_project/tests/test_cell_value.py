"""データエディタのセルに打った値が、別の値や空欄に変わらないこと。"""
import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QMessageBox

from graphica.core import translations_en
from graphica.core.cell_value import parse_cell_text
from graphica.core.dataset import Dataset
from graphica.gui.data_editor import DataEditorDialog

BIG = 2 ** 60 + 1


@pytest.fixture
def warnings_shown(monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *args, **kwargs: shown.append(args[2])))
    return shown


@pytest.fixture
def edit(qapp):
    """1列の表のセル (0, 0) に文字を打ち、(エディタ, データセット) を返す。"""
    editors = []

    def _edit(values, text):
        df = pd.DataFrame({"a": values, "x": range(len(values))})
        dataset = Dataset(name="D", df=df, x_col_name="x", y_col_name="x")
        editor = DataEditorDialog(dataset)
        editors.append(editor)
        editor.table_widget.item(0, 0).setText(text)
        return editor, dataset

    yield _edit
    for editor in editors:
        editor.close()


@pytest.mark.parametrize("text,expected", [
    ("3.5", 3.5), ("7", 7), ("1e3", 1000), ("2.0", 2), (" 4.25 ", 4.25), ("-0.1", -0.1), ("99999999999999999999", 1e20),
])
def test_a_number_typed_in_an_integer_column_is_kept(edit, warnings_shown, text, expected):
    editor, dataset = edit([1, 2, 3], text)
    assert dataset.df["a"].tolist() == [expected, 2, 3]
    assert pd.api.types.is_numeric_dtype(dataset.df["a"].dtype)
    assert warnings_shown == []
    editor.undo_stack.undo()
    assert dataset.df["a"].tolist() == [1, 2, 3] and dataset.df["a"].dtype == "int64"
    editor.undo_stack.redo()
    assert dataset.df["a"].tolist() == [expected, 2, 3]


@pytest.mark.parametrize("values,text", [
    ([1, 2, 3], "abc"), ([1, 2, 3], "1,234"), ([1, 2, 3], "1_000"), ([1.5, 2.5, 3.5], "0,5"),
    ([True, False, True], "maybe"), (pd.to_datetime(["2024-01-01"] * 3), "not_a_date"),
    (pd.to_datetime(["2024-01-01"] * 3), "7"), (pd.to_datetime(["2024-01-01"] * 3), "2024"),
    (pd.to_datetime(["2024-01-01"] * 3), "03/04/2025"),
    (pd.to_timedelta([1, 2, 3], unit="s"), "7"), (pd.to_timedelta([1, 2, 3], unit="s"), "1,234"),
    (pd.Categorical(["a", "b", "a"]), "c"),
])
def test_text_that_does_not_fit_the_column_is_refused_and_told(edit, warnings_shown, values, text):
    before = pd.Series(values, name="a")
    editor, dataset = edit(values, text)
    pd.testing.assert_series_equal(dataset.df["a"], before)
    assert editor.table_widget.item(0, 0).text() == str(before.iloc[0])
    assert editor.undo_stack.count() == 0
    assert len(warnings_shown) == 1 and text in warnings_shown[0]


@pytest.mark.parametrize("text", ["3.5", "", "99999999999999999999"])
def test_other_large_integers_are_not_rounded(edit, warnings_shown, text):
    _, dataset = edit([1, BIG, 3], text)
    assert dataset.df["a"].tolist() == [1, BIG, 3]
    assert len(warnings_shown) == 1


def test_a_large_integer_can_still_be_replaced_by_an_integer(edit, warnings_shown):
    _, dataset = edit([1, BIG, 3], str(BIG + 2))
    assert dataset.df["a"].tolist() == [BIG + 2, BIG, 3]


@pytest.mark.parametrize("text,expected", [
    ("2026-02-03", "2026-02-03"), ("2026/02/03 12:30", "2026-02-03 12:30"), ("2026-02-03T01:02:03", "2026-02-03 01:02:03"),
    ("13/04/2025", "2025-04-13"), ("04/13/2025", "2025-04-13"),
])
def test_a_date_can_be_typed(edit, warnings_shown, text, expected):
    _, dataset = edit(pd.to_datetime(["2024-01-01"] * 3), text)
    assert dataset.df["a"].iloc[0] == pd.Timestamp(expected)
    assert pd.api.types.is_datetime64_any_dtype(dataset.df["a"].dtype) and warnings_shown == []


@pytest.mark.parametrize("values", [[1, 2], [1.0, 2.0], [True, False], ["a", "b"], pd.to_datetime(["2024-01-01"] * 2)])
def test_clearing_a_cell_still_makes_it_missing_and_can_be_undone(edit, warnings_shown, values):
    before = pd.Series(values, name="a")
    editor, dataset = edit(values, "")
    assert pd.isna(dataset.df["a"].iloc[0]) and warnings_shown == []
    editor.undo_stack.undo()
    pd.testing.assert_series_equal(dataset.df["a"], before)


def test_true_stays_a_bool_in_a_bool_column_with_blanks():
    column = pd.Series([True, np.nan, False], dtype=object)
    assert parse_cell_text("False", column) is False
    with pytest.raises(ValueError):
        parse_cell_text("maybe", column)


def test_mixed_and_text_columns():
    assert parse_cell_text("3.5", pd.Series([1, "a", 2.5], dtype=object)) == 3.5
    assert parse_cell_text("b", pd.Series([1, "a", 2.5], dtype=object)) == "b"
    assert parse_cell_text("3.5", pd.Series(["a", "b"], dtype=object)) == "3.5"


def test_nullable_integers_keep_their_blanks(edit, warnings_shown):
    _, dataset = edit(pd.array([1, None, 3], dtype="Int64"), "3.5")
    assert dataset.df["a"].iloc[0] == 3.5 and dataset.df["a"].iloc[2] == 3
    assert pd.isna(dataset.df["a"].iloc[1]) and str(dataset.df["a"].dtype) == "Float64"


def test_the_reasons_are_translated():
    for text in ("「{text}」を数値として読めません。", "値を入れられません", "列「{name}」の値は変えていません。"):
        assert text in translations_en.TRANSLATIONS
