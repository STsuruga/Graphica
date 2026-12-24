"""日/月/年 と 月/日/年。1つの列は1つの順番で読み、決められないときは窓で知らせて選べる。"""
import random

import pandas as pd
import pytest

from graphica.core.date_reading import DAY_FIRST, MONTH_FIRST, as_dates, read_dates
from graphica.gui.dialogs import ColumnPreviewDialog
from graphica.gui.workers import load_data_file_task, read_data_file


def _file(tmp_path, dates, header="t,y"):
    path = tmp_path / "a.csv"
    path.write_text(header + "\n" + "".join(f"{d},{i}\n" for i, d in enumerate(dates)), encoding="utf-8")
    return str(path)


def _preview(path):
    return ColumnPreviewDialog(load_data_file_task(path), "a", file_path=path)


def _days(series):
    return series.dt.strftime("%Y-%m-%d").tolist()


@pytest.mark.parametrize("sep", ["/", ".", "-"])
def test_a_day_over_12_decides_the_whole_column(tmp_path, sep):
    dates = [sep.join(d) for d in (("03", "04", "2025"), ("13", "04", "2025"), ("01", "05", "2025"))]
    df = read_data_file(_file(tmp_path, dates))
    assert _days(df["t"]) == ["2025-04-03", "2025-04-13", "2025-05-01"]
    dates = [sep.join(d) for d in (("03", "04", "2025"), ("04", "13", "2025"))]
    assert _days(read_data_file(_file(tmp_path, dates))["t"]) == ["2025-03-04", "2025-04-13"]


def test_times_after_the_date_are_kept(tmp_path):
    df = read_data_file(_file(tmp_path, ["3/4/2025 9:05", "13/4/2025 21:30", "14/4/2025 1:00 PM"]))
    assert df["t"].tolist() == [pd.Timestamp("2025-04-03 09:05"), pd.Timestamp("2025-04-13 21:30"),
                                pd.Timestamp("2025-04-14 13:00")]


def test_a_decided_column_says_nothing(tmp_path, qapp):
    dialog = _preview(_file(tmp_path, ["03/04/2025", "13/04/2025"]))
    assert dialog.alignment_label.isHidden() and dialog.date_order_combo.isHidden()
    assert dialog.get_read_settings() is None


def test_an_undecided_column_is_told_and_can_be_chosen(tmp_path, qapp):
    path = _file(tmp_path, ["03/04/2025", "05/04/2025"])
    dialog = _preview(path)
    assert _days(dialog.get_dataframe()["t"]) == ["2025-03-04", "2025-05-04"]
    assert not dialog.date_order_combo.isHidden()
    assert "「03/04/2025」を 3月4日" in dialog.alignment_label.text()
    assert dialog.get_read_settings() is None

    dialog.date_order_combo.setCurrentIndex(1)
    dialog.date_order_combo.activated.emit(1)
    assert _days(dialog.get_dataframe()["t"]) == ["2025-04-03", "2025-04-05"]
    assert dialog.alignment_label.isHidden() and not dialog.date_order_combo.isHidden()
    settings = dialog.get_read_settings()
    assert settings == {"date_order": DAY_FIRST}
    pd.testing.assert_frame_equal(read_data_file(path, settings), dialog.get_dataframe())


def test_the_choice_does_not_break_a_decided_column(tmp_path):
    path = _file(tmp_path, ["03/04/2025", "04/13/2025"])
    assert _days(read_data_file(path, {"date_order": DAY_FIRST})["t"]) == ["2025-03-04", "2025-04-13"]


def test_a_column_that_fits_no_single_order_stays_text_and_is_told(tmp_path, qapp):
    path = _file(tmp_path, ["13/04/2025", "04/14/2025", "01/02/2025"])
    assert read_data_file(path)["t"].tolist() == ["13/04/2025", "04/14/2025", "01/02/2025"]
    dialog = _preview(path)
    assert "「13/04/2025」と「04/14/2025」" in dialog.alignment_label.text()
    assert dialog.date_order_combo.isHidden()


@pytest.mark.parametrize("dates", [
    ["03/03/2025", "04/04/2025"], ["2025/03/04", "2025/05/04"], ["2025-03-04", "2025-05-04 10:00"],
    ["4 Mar 2025", "13 Mar 2025"], ["20250304", "20250413"], ["03/2025", "04/2025"],
])
def test_dates_with_only_one_reading_are_read_as_before(tmp_path, qapp, dates):
    dialog = _preview(_file(tmp_path, dates))
    assert dialog.alignment_label.isHidden() and dialog.date_order_combo.isHidden()


def test_the_default_reads_undecided_values_as_pandas_does():
    rng = random.Random(0)
    text = pd.Series([f"{rng.randint(1, 12)}{s}{rng.randint(1, 12)}{s}{rng.randint(1900, 2100)}{t}"
                      for s in "/.- " for t in ("", " 9:05", " 21:30:15", " 1:30 PM") for _ in range(30)])
    pd.testing.assert_series_equal(read_dates(text).values, pd.to_datetime(text, format="mixed"))


# --- 型を「日付」にしたとき ---

def _choose(dialog, **overrides):
    dialog.type_overrides = overrides
    dialog._apply_type_overrides()
    dialog._rebuild_preview_table()


def test_choosing_date_reads_every_value_with_one_order(tmp_path, qapp):
    """1つめの値の書式に合わない値も、空欄にしない。"""
    dialog = _preview(_file(tmp_path, ["peak", "03/04/2025", "13/04/2025 10:00"]))
    _choose(dialog, t="日付")
    dates = dialog.get_dataframe()["t"]
    assert pd.isna(dates[0]) and dates[1] == pd.Timestamp("2025-04-03") and dates[2] == pd.Timestamp("2025-04-13 10:00")
    assert "日付として読めない値が 1 個あります(「peak」" in dialog.alignment_label.text()


def test_choosing_date_for_a_pasted_column_offers_the_order(qapp):
    from graphica.gui.workers import read_pasted_text
    text = "t\ty\n03/04/2025\t1\n05/04/2025\t2\n"
    dialog = ColumnPreviewDialog(read_pasted_text(text), "p", pasted_text=text)
    assert dialog.date_order_combo.isHidden()
    _choose(dialog, t="日付")
    assert _days(dialog.get_dataframe()["t"]) == ["2025-03-04", "2025-05-04"]
    assert not dialog.date_order_combo.isHidden()
    dialog.date_order_combo.setCurrentIndex(1)
    dialog.date_order_combo.activated.emit(1)
    assert _days(dialog.get_dataframe()["t"]) == ["2025-04-03", "2025-04-05"]


def test_numbers_like_20250304_become_that_day(tmp_path, qapp):
    dialog = _preview(_file(tmp_path, ["20250304", "20250413"], header="t,y"))
    _choose(dialog, t="日付")
    assert _days(dialog.get_dataframe()["t"]) == ["2025-03-04", "2025-04-13"]
    assert as_dates(pd.Series([20250304.0, None, 0.5]))[0].isna().tolist() == [False, True, True]


def test_going_back_to_automatic_restores_the_read_values(tmp_path, qapp):
    dialog = _preview(_file(tmp_path, ["a", "5"]))
    _choose(dialog, t="数値")
    assert "数値として読めない値が 1 個あります(「a」" in dialog.alignment_label.text()
    _choose(dialog, t="文字列")
    assert dialog.get_dataframe()["t"].tolist() == ["a", "5"]
    _choose(dialog)
    assert dialog.get_dataframe()["t"].tolist() == ["a", "5"] and dialog.alignment_label.isHidden()


def test_month_first_is_the_default():
    assert read_dates(pd.Series(["03/04/2025"])).values[0] == read_dates(pd.Series(["03/04/2025"]), MONTH_FIRST).values[0]
