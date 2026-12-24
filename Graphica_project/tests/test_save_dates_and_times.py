"""日付・時刻・経過時間・欠測を含む表が、保存して開いても同じ値と型で戻る。"""
import datetime as dt
import json

import numpy as np
import openpyxl
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.gui.workers import load_data_file_task
from graphica.models.project import ProjectModel


def _objects(*values):
    return pd.Series(list(values), dtype=object)


COLUMNS = {
    "dates_with_a_total_row": _objects(dt.datetime(2025, 1, 1), dt.datetime(2025, 1, 2, 3, 4, 5, 600000), "合計"),
    "pandas_dates_with_text": _objects(pd.Timestamp("2025-01-01T00:00:00.123456789"), "単位", None),
    "dates_only_in_an_object_column": _objects(dt.datetime(2025, 1, 1), dt.datetime(2025, 1, 2)),
    "days": _objects(dt.date(2025, 1, 1), dt.date(1899, 12, 31), "x"),
    "clock": _objects(dt.time(9, 30), dt.time(23, 59, 59, 999999), dt.time(0, 0)),
    "clock_and_dates": _objects(dt.time(23, 0), dt.datetime(1900, 1, 1), dt.datetime(1900, 1, 1, 1, 0)),
    "elapsed_objects": _objects(dt.timedelta(hours=30), dt.timedelta(seconds=-1, microseconds=5), "計"),
    "elapsed_beyond_pandas": _objects(dt.timedelta(days=200000), dt.timedelta(0)),
    "pandas_elapsed_with_text": _objects(pd.Timedelta(5, "ns"), "x"),
    "elapsed": pd.Series(pd.to_timedelta(["1h", "-2h", None])),
    "missing_dates_with_text": _objects(pd.NaT, "x", None, np.nan, pd.NA),
    "missing_dates_only": _objects(pd.NaT, pd.NaT),
    "nullable_integers": pd.Series([1, None], dtype="Int64"),
    "nullable_floats": pd.Series([1.5, None], dtype="Float64"),
    "nullable_booleans": pd.Series([True, None], dtype="boolean"),
    "nullable_text": pd.Series(["a", None], dtype="string"),
    "date_column": pd.Series([pd.Timestamp("2025-01-01"), pd.NaT]),
    "date_column_with_fractions_in_some_rows": pd.Series(
        [pd.Timestamp("2025-01-01T00:00:00"), pd.Timestamp("2025-01-01T00:00:00.5")]),
    "empty_date_column": pd.Series([pd.NaT, pd.NaT], dtype="datetime64[ns]"),
    "zoned": pd.Series(pd.to_datetime(["2025-01-01", "2025-06-01"]).tz_localize("Asia/Tokyo")),
    "zoned_with_summer_time": pd.Series(pd.to_datetime(["2025-01-01", "2025-06-01"]).tz_localize("Europe/London")),
    "far_future": pd.Series(np.array(["2025-01-01", "3000-01-01", "NaT"], dtype="datetime64[s]")),
    "flags_with_text": _objects(np.bool_(True), "x"),
}


def _reopen(df, tmp_path, **attributes):
    project = ProjectModel()
    project.datasets = [Dataset(name="d", df=df, x_col_name="x", y_col_name="c", **attributes)]
    path = str(tmp_path / "saved.gra")
    project.save_project(path)
    fingerprint = project.content_fingerprint()
    reopened = ProjectModel()
    reopened.load_project(path)
    assert reopened.content_fingerprint() == fingerprint
    return reopened.datasets[0].df


@pytest.mark.parametrize("name", list(COLUMNS))
def test_a_column_comes_back_with_the_same_values_and_types(name, tmp_path):
    column = COLUMNS[name]
    df = pd.DataFrame({"x": np.arange(len(column), dtype=float), "c": column})
    restored = _reopen(df, tmp_path)["c"]
    assert restored.dtype == column.dtype
    pd.testing.assert_series_equal(restored, df["c"])
    if column.dtype == object and name != "flags_with_text":
        assert [type(v) for v in restored] == [type(v) for v in column]


def test_an_excel_sheet_with_times_and_a_total_row(tmp_path):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["day", "clock", "elapsed", "value"])
    sheet.append([dt.datetime(2025, 1, 1), dt.time(9, 0), dt.timedelta(hours=1), 1.0])
    sheet.append([dt.datetime(2025, 1, 2), dt.time(9, 30, 15), dt.timedelta(hours=26), 2.0])
    sheet.append(["合計", None, None, 3.0])
    path = str(tmp_path / "log.xlsx")
    book.save(path)
    df = load_data_file_task(path)
    assert {type(v) for v in df["clock"].dropna()} == {dt.time}

    pd.testing.assert_frame_equal(_reopen(df, tmp_path), df)


def test_a_table_indexed_by_dates(tmp_path):
    df = pd.DataFrame({"x": [1.0, 2.0], "c": [3.0, 4.0]}, index=pd.to_datetime(["2025-01-01T00:00", "2025-01-02T12:00"]))
    pd.testing.assert_frame_equal(_reopen(df, tmp_path), df, check_freq=False)


def test_a_table_without_such_values_is_written_as_before():
    df = pd.DataFrame({"x": [1.0, 2.0], "c": ["a", None], "d": pd.to_datetime(["2025-01-01", None])})
    assert Dataset._df_to_dict(df) == {
        "columns": ["x", "c", "d"], "index": [0, 1], "index_dtype": "int64",
        "data": {"x": [1.0, 2.0], "c": ["a", None], "d": ["2025-01-01T00:00:00", None]},
        "dtypes": {"x": "float64", "c": "object", "d": "datetime64[ns]"},
    }


def test_the_values_are_readable_text_in_the_file(tmp_path):
    """種類の印を知らない古い版でも、文字として表示できる。"""
    _reopen(pd.DataFrame({"x": [1.0, 2.0], "c": _objects(dt.time(9, 30), "合計")}), tmp_path)
    table = json.loads((tmp_path / "saved.gra").read_text(encoding="utf-8"))["datasets"][0]["df"]
    assert table["data"]["c"] == ["09:30:00", "合計"]
    assert table["value_types"] == {"c": {"time": [0]}}


def test_an_unknown_mark_from_a_newer_version_leaves_the_text():
    table = Dataset._df_to_dict(pd.DataFrame({"c": ["1/2", "x"]}))
    table["value_types"] = {"c": {"fraction": [0]}}
    assert Dataset._df_from_dict(table)["c"].tolist() == ["1/2", "x"]


def test_a_value_that_cannot_be_saved_is_named():
    with pytest.raises(TypeError, match="列「c」.*complex"):
        Dataset._df_to_dict(pd.DataFrame({"c": [1 + 2j]}))
