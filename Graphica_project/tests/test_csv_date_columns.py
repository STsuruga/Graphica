"""CSV・TXT の日付の列(gui/workers.py parse_date_columns と、列の選択の画面での読み直し)。空でない値がすべて日付として読める文字の列だけを日付型にする。"""
import pandas as pd
import pytest
from PySide6.QtWidgets import QDialog

from graphica.gui import data_import_flow
from graphica.gui.dialogs import ColumnPreviewDialog
from graphica.gui.main_window import PlotterApp
from graphica.gui.workers import load_data_file_task, parse_date_columns

DAYS = "t,y\n2025/1/1,1\n2025/1/2,2\n"


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_a_csv_date_column_becomes_dates(tmp_path):
    path = _write(tmp_path, "days.csv", "date,value\n2025/1/1,1.5\n2025/1/2,2.5\n2025/1/3,3.5\n")
    df = load_data_file_task(path)
    assert pd.api.types.is_datetime64_any_dtype(df["date"])
    assert df["date"].iloc[1] == pd.Timestamp("2025-01-02")
    assert df["value"].tolist() == [1.5, 2.5, 3.5]


def test_a_tab_separated_text_file_gets_the_same_rule(tmp_path):
    path = _write(tmp_path, "log.txt", "time\tT\n2025-01-01T10:00\t20.1\n2025-01-01T11:00\t20.4\n2025-01-02\t20.9\n")
    df = load_data_file_task(path)
    assert pd.api.types.is_datetime64_any_dtype(df["time"])
    assert df["time"].iloc[2] == pd.Timestamp("2025-01-02")


def test_blanks_become_missing_dates():
    df = parse_date_columns(pd.DataFrame({"d": ["2025-03-01", "", None, "2025-03-04"]}))
    assert pd.api.types.is_datetime64_any_dtype(df["d"])
    assert df["d"].isna().tolist() == [False, True, True, False]


def test_columns_that_are_not_all_dates_stay_text():
    df = parse_date_columns(pd.DataFrame({
        # 時刻だけの値は読んだ日の日付が補われるので日付にしない
        "clock": ["12:30", "13:00", "13:30"],
        "label": ["2025-01-01", "peak", "2025-01-03"],
        "zones": ["2025-01-01T00:00+09:00", "2025-01-01T00:00+00:00", "2025-01-02"],
        "names": ["a", "b", "c"],
        "number": [1.0, 2.0, 3.0],
        "empty": [None, "", " "],
    }))
    assert {c: str(t) for c, t in df.dtypes.items()} == {
        "clock": "object", "label": "object", "zones": "object", "names": "object", "number": "float64",
        "empty": "object",
    }


def test_date_columns_survive_saving_and_opening_a_project(tmp_path):
    from graphica.core.dataset import Dataset
    from graphica.models.project import ProjectModel

    df = load_data_file_task(_write(tmp_path, "days.csv", "date,value\n2025/1/1,1\n2025/1/2,2\n"))
    project = ProjectModel()
    project.datasets.append(Dataset(df=df, name="days", x_col_name="date", y_col_name="value"))
    path = str(tmp_path / "days.graphica")
    project.save_project(path)

    loaded = ProjectModel()
    loaded.load_project(path)
    restored = loaded.datasets[0].df
    assert pd.api.types.is_datetime64_any_dtype(restored["date"])
    assert restored["date"].tolist() == df["date"].tolist()


# --- 列の選択の画面 ---

def _preview(path):
    return ColumnPreviewDialog(load_data_file_task(path), "d", file_path=path)


def _override(dialog, **overrides):
    dialog.type_overrides = overrides
    dialog._apply_type_overrides()


def test_the_imported_dataset_has_a_date_column(tmp_path, monkeypatch):
    monkeypatch.setattr(data_import_flow.ColumnPreviewDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    window = PlotterApp(run_startup_checks=False)
    path = _write(tmp_path, "days.csv", DAYS)
    window._import_loaded_dataframe(load_data_file_task(path), path)
    df = window.project.datasets[-1].df
    assert df["t"].tolist() == [pd.Timestamp("2025-01-01"), pd.Timestamp("2025-01-02")]
    assert df["y"].tolist() == [1, 2]


@pytest.mark.parametrize("text", [
    DAYS,
    "t,y\n2025-01-01,1\n,2\n2025-01-03T10:00,3\n",
    "clock,label,y\n12:30,2025-01-01,1\n13:00,peak,2\n",
    "name,x,y\na,1.5,\nb,2.5,3\n",
    "x,y\n1,2\n3,4\n",
    "測定日 2025-01-01\n1\t2\n3\t4\n5\t6\n終わり\n",
])
def test_the_preview_reads_the_same_types_as_the_import(tmp_path, text):
    path = _write(tmp_path, "a.txt", text)
    pd.testing.assert_frame_equal(_preview(path).get_dataframe(), load_data_file_task(path))


def test_dates_stay_dates_when_a_setting_changes(tmp_path):
    dialog = _preview(_write(tmp_path, "a.csv", DAYS + "2025/1/3,3\n"))
    dialog.rename_column(0, "日")
    dialog.csv_nrows_spinbox.setValue(2)
    assert dialog.get_dataframe()["日"].tolist() == [pd.Timestamp("2025-01-01"), pd.Timestamp("2025-01-02")]


def test_choosing_text_gives_the_text_of_the_file(tmp_path):
    dialog = _preview(_write(tmp_path, "a.csv", DAYS))
    _override(dialog, t="文字列")
    assert dialog.get_dataframe()["t"].tolist() == ["2025/1/1", "2025/1/2"]
    dialog.rename_column(0, "日")
    dialog.csv_nrows_spinbox.setValue(1)
    assert dialog.get_dataframe()["日"].tolist() == ["2025/1/1"]


def test_choosing_number_or_date_for_a_date_column(tmp_path):
    dialog = _preview(_write(tmp_path, "a.csv", "t,y\n2025-01-01,1\n2025-01-02T10:00,2\n"))
    dates = dialog.get_dataframe()["t"].tolist()
    _override(dialog, t="数値")
    assert dialog.get_dataframe()["t"].isna().all()  # ナノ秒の整数にしない
    _override(dialog, t="日付")
    assert dialog.get_dataframe()["t"].tolist() == dates
