"""元ファイルからの再読み込みと系列への分割で、除外した行・誤差列・列の型を保つ。保てないときは知らせる。"""
import pandas as pd
import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from graphica.core.dataset import Dataset
from graphica.core.row_matching import find_same_rows
from graphica.gui.dialogs import ColumnPreviewDialog
from graphica.gui.main_window import PlotterApp
from graphica.gui.workers import load_data_file_task, read_data_file

ROWS = [(1, 10, 0.1, "A"), (2, 20, 0.2, "A"), (3, 99, 0.3, "A"), (4, 40, 0.4, "B"), (5, 50, 0.5, "B"), (6, 98, 0.6, "B")]


def _write(path, rows):
    path.write_text("x,y,e,s\n" + "".join(",".join(map(str, row)) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture
def messages(monkeypatch):
    shown = []
    for name in ("information", "warning", "question"):
        def show(*args, _name=name, **kwargs):
            shown.append((_name, args[2]))
            return QMessageBox.StandardButton.Yes
        monkeypatch.setattr(QMessageBox, name, staticmethod(show))
    return shown


@pytest.fixture
def tab(qapp):
    return PlotterApp(run_startup_checks=False)


def _add(tab, dataset):
    tab._add_dataset(dataset)
    tab.ui.dataset_list_widget.setCurrentItem(tab._get_dataset_tree_item(dataset))
    return dataset


def _loaded(tab, path, **options):
    dataset = Dataset(name="d", df=read_data_file(str(path)), x_col_name="x", y_col_name="y", x_err_col_name="e",
                      y_err_col_name="e", source_file=str(path), **options)
    dataset.remember_source_content()
    return _add(tab, dataset)


@pytest.mark.parametrize("rows,kept", [
    (ROWS, [2, 5]),
    (ROWS + [(7, 70, 0.7, "B")], [2, 5]),
    ([(0, 0, 0.0, "A")] + ROWS, [3, 6]),
    (ROWS[1:], [1, 4]),
    ([(x, float(y) + 0.0, e, s) for x, y, e, s in ROWS], [2, 5]),
])
def test_reloading_keeps_the_excluded_rows(tab, tmp_path, messages, rows, kept):
    path = tmp_path / "a.csv"
    _write(path, ROWS)
    dataset = _loaded(tab, path, masked_row_indices=[2, 5])
    _write(path, rows)
    tab.transfer.reload_from_source()
    assert dataset.masked_row_indices == kept
    assert 99 not in list(dataset.y_data) and 98 not in list(dataset.y_data)
    assert (dataset.x_err_col_name, dataset.y_err_col_name) == ("e", "e")
    assert messages == []


def test_an_excluded_row_that_changed_is_told(tab, tmp_path, messages):
    path = tmp_path / "a.csv"
    _write(path, ROWS)
    dataset = _loaded(tab, path, masked_row_indices=[2, 5])
    _write(path, [*ROWS[:2], (3, 30, 0.3, "A"), *ROWS[3:]])
    tab.transfer.reload_from_source()
    assert dataset.masked_row_indices == [5]
    assert messages == [("information", "除外していた 2 行のうち 1 行は、ファイルの中に同じ値の行が無いので、除外を引き継げませんでした。")]
    tab.undo_stack.undo()
    assert dataset.masked_row_indices == [2, 5] and dataset.df["y"].iloc[2] == 99


def test_only_the_same_one_of_identical_rows_is_excluded():
    old = pd.DataFrame({"x": [1, 1, 1, 2], "y": [5, 5, 5, 6]})
    assert find_same_rows(old, [1], old.copy(), ["x", "y"]) == [1]
    assert find_same_rows(old, [2], old.iloc[1:].reset_index(drop=True), ["x", "y"]) == []


def test_rows_are_compared_by_value_not_by_type():
    old = pd.DataFrame({"x": [1, 2], "t": pd.to_datetime(["2025-01-01", None]), "s": ["a", None], "extra": [1, 2]})
    new = pd.DataFrame({"s": ["a", None], "x": [1.0, 2.0], "t": pd.to_datetime(["2025-01-01", None]), "added": [3, 4]})
    assert find_same_rows(old, [1], new, ["x"]) == [1]
    assert find_same_rows(old, [1], new.assign(x=["1", "2"]), ["x"]) == []
    # 使っていない列の型だけが変わったときは、残りの列で比べる
    assert find_same_rows(old, [1], new.assign(s=[1, 2]), ["x"]) == [1]


def test_a_chosen_type_is_used_when_reloading(tab, tmp_path, messages):
    path = tmp_path / "a.csv"
    _write(path, [(1, "1.5", 0.1, "01"), (2, "<0.1", 0.2, "02"), (3, "2.5", 0.3, "03")])
    dialog = ColumnPreviewDialog(load_data_file_task(str(path)), "a", file_path=str(path))
    dialog.type_overrides = {"y": "数値", "s": "文字列"}
    dialog._apply_type_overrides()
    dialog.rename_column(1, "値")
    settings = dialog.get_read_settings()
    assert settings["column_types"] == {"y": "数値", "s": "文字列"}
    dataset = _add(tab, Dataset(name="d", df=dialog.get_dataframe(), x_col_name="x", y_col_name="値", source_file=str(path),
                                source_read_settings=settings))
    before = dataset.df
    tab.transfer.reload_from_source()
    pd.testing.assert_frame_equal(dataset.df, before)
    assert messages == []


def test_a_number_column_of_an_older_project_stays_a_number(tab, tmp_path, messages):
    """型を選んだことを保存していないデータでも、Y の列が黙って文字に変わらない。"""
    path = tmp_path / "a.csv"
    _write(path, ROWS)
    dataset = _loaded(tab, path)
    _write(path, [*ROWS[:2], (3, "<5", 0.3, "A"), *ROWS[3:]])
    tab.transfer.reload_from_source()
    assert dataset.df["y"].isna().tolist() == [False, False, True, False, False, False]
    assert messages == [("information", "「y」の、数値として読めない値 1 個(「<5」など)を空欄にしました。")]


def test_a_column_that_is_no_longer_numbers_stops_the_reload(tab, tmp_path, messages):
    path = tmp_path / "a.csv"
    _write(path, ROWS)
    dataset = _loaded(tab, path, masked_row_indices=[2])
    before = dataset.df
    _write(path, [(x, "abc", e, s) for x, _y, e, s in ROWS])
    tab.transfer.reload_from_source()
    assert dataset.df is before and dataset.masked_row_indices == [2]
    assert messages[0][0] == "warning" and "再読み込みは中止しました" in messages[0][1]


def test_splitting_keeps_the_excluded_rows_and_the_error_columns(tab, monkeypatch):
    df = pd.DataFrame(ROWS, columns=["x", "y", "excluded", "s"], index=[10, 11, 12, 13, 14, 15])
    original = _add(tab, Dataset(name="d", df=df, x_col_name="x", y_col_name="y", x_err_col_name="excluded",
                                 y_err_col_name="excluded", masked_row_indices=[12, 15]))
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *args, **kwargs: ("s", True)))
    tab.processing.split_by_column()
    first, second = [dataset for dataset in tab.project.datasets if dataset is not original]
    assert list(first.y_data) == [10, 20] and list(second.y_data) == [40, 50]
    assert list(first.df.columns) == list(df.columns) and first.masked_row_indices == [2]
    assert first.y_err_col_name == second.x_err_col_name == "excluded"
    assert list(second.y_err_data) == [0.4, 0.5]
    assert list(original.df.columns) == list(df.columns)
