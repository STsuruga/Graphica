"""見出しと列の数が合わないテキストファイルの読み込み(列がずれず、値が黙って消えない)。"""
import pytest

import graphica.gui.notify as notify_module
from graphica.core.dataset import Dataset
from graphica.gui.dialogs import ColumnPreviewDialog
from graphica.gui.workers import read_data_file, read_pasted_text


def _write(tmp_path, text, name="data.csv", encoding="utf-8"):
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return str(path)


def _table(df):
    return {column: df[column].tolist() for column in df.columns}


def _preview(path):
    return ColumnPreviewDialog(read_data_file(path), "data", file_path=path)


def _rows(count, separator=",", end=""):
    return "".join(f"{i}{separator}{i * 10}{end}\n" for i in range(1, count + 1))


TRAILING = {
    "every data row": "x,y\n1,10,\n2,20,\n3,30,\n",
    "some rows": "x,y\n1,10\n2,20,\n3,30\n",
    "two commas": "x,y\n1,10,,\n2,20,,\n3,30,,\n",
    "a blank line first": "\nx,y\n1,10,\n\n2,20,\n3,30,\n",
    "repeated names": "x,x\n1,10,\n2,20,\n3,30,\n",
}


@pytest.mark.parametrize("text", TRAILING.values(), ids=TRAILING)
def test_commas_at_the_end_of_rows_do_not_shift_the_columns(tmp_path, text):
    path = _write(tmp_path, text)
    df = read_data_file(path)
    assert [df[c].tolist() for c in df.columns] == [[1, 2, 3], [10, 20, 30]]
    assert list(df.index) == [0, 1, 2]
    dialog = _preview(path)
    assert _table(dialog.get_dataframe()) == _table(df)
    assert dialog.alignment_label.isHidden()


@pytest.mark.parametrize("separator, encoding", [("\t", "utf-8-sig"), (";", "cp932"), (",", "utf-16")])
def test_other_separators_and_encodings(tmp_path, separator, encoding):
    path = _write(tmp_path, f"時間{separator}強度\n" + _rows(30, separator, separator), encoding=encoding)
    df = read_data_file(path)
    assert _table(df) == {"時間": list(range(1, 31)), "強度": list(range(10, 301, 10))}
    assert _table(_preview(path).get_dataframe()) == _table(df)


def test_a_comma_at_the_end_does_not_turn_the_first_row_into_a_header(tmp_path):
    df = read_data_file(_write(tmp_path, "1,10,\n2,20,\n3,30,\n"))
    assert df["列1"].tolist() == [1, 2, 3]
    assert df["列2"].tolist() == [10, 20, 30]


@pytest.mark.parametrize("separator", [",", "\t", " "])
def test_one_long_row_does_not_drop_the_rows_before_it(tmp_path, separator):
    rows = _rows(30, separator).splitlines()
    rows[9] += separator + "7"
    path = _write(tmp_path, f"x{separator}y\n" + "\n".join(rows))
    df = read_data_file(path)
    assert df["x"].tolist() == list(range(1, 31))
    assert df["y"].tolist() == list(range(10, 301, 10))
    assert df["列3"].dropna().tolist() == [7]
    dialog = _preview(path)
    assert dialog.get_dataframe().equals(df)
    assert not dialog.alignment_label.isHidden()
    assert "11 行目" in dialog.alignment_label.text()


def test_columns_without_a_name_are_kept_and_the_side_can_be_chosen(tmp_path):
    path = _write(tmp_path, "x,y\n1,10,100\n2,20,200\n3,30,300\n")
    dialog = _preview(path)
    # 今までと同じ組み合わせ(R の行の名前が付いた表が正しく読める)。隠れていた左端の列も見せる
    assert _table(dialog.get_dataframe()) == {"列1": [1, 2, 3], "x": [10, 20, 30], "y": [100, 200, 300]}
    assert dialog.get_selected_columns() == ("x", "y")
    assert not dialog.alignment_label.isHidden()
    assert not dialog.unnamed_columns_combo.isHidden()
    assert dialog.get_read_settings() is None

    dialog.unnamed_columns_combo.setCurrentIndex(1)
    expected = {"x": [1, 2, 3], "y": [10, 20, 30], "列3": [100, 200, 300]}
    assert _table(dialog.get_dataframe()) == expected
    settings = dialog.get_read_settings()
    assert _table(read_data_file(path, settings)) == expected
    dataset = Dataset(name="d", df=dialog.get_dataframe(), x_col_name="x", y_col_name="y", source_read_settings=settings)
    assert Dataset.from_dict(dataset.to_dict()).source_read_settings == settings


def test_a_table_with_row_names_reads_the_same_values_as_before(tmp_path):
    df = read_data_file(_write(tmp_path, "x y\nA 5 10\nB 6 20\nC 7 30\n", "r.txt"))
    assert _table(df) == {"列1": ["A", "B", "C"], "x": [5, 6, 7], "y": [10, 20, 30]}


def test_rows_with_missing_fields_are_reported(tmp_path):
    dialog = _preview(_write(tmp_path, "x,y,z\n1,10,100\n2,20\n3,30,300\n"))
    assert dialog.get_dataframe()["z"].isna().tolist() == [False, True, False]
    assert "3 行目" in dialog.alignment_label.text()


def test_the_note_disappears_when_the_settings_fix_it(tmp_path):
    dialog = _preview(_write(tmp_path, "sample A\nx,y\n1,10\n2,20\n3,30\n"))
    dialog.csv_header_row_spinbox.setValue(2)
    assert _table(dialog.get_dataframe()) == {"x": [1, 2, 3], "y": [10, 20, 30]}
    assert dialog.alignment_label.isHidden()


def test_a_header_row_set_by_hand_reads_long_rows_too(tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(notify_module, "warning", lambda *args, **kwargs: warnings.append(args))
    path = _write(tmp_path, "sample,A\nx,y\n1,10\n2,20,5\n3,30\n4,40\n")
    dialog = _preview(path)
    dialog.csv_header_row_spinbox.setValue(2)
    assert warnings == []
    assert dialog.get_dataframe()["x"].tolist() == [1, 2, 3, 4]
    assert read_data_file(path, dialog.get_read_settings()).equals(dialog.get_dataframe())


def test_numeric_rows_left_out_of_an_instrument_table_are_reported(tmp_path):
    text = "Instrument:A\nDate:2026-01-01\n" + _rows(5) + "6,60,1\n" + _rows(4)
    dialog = _preview(_write(tmp_path, text))
    assert len(dialog.get_dataframe()) == 5
    assert "5 行" in dialog.alignment_label.text()


def test_a_limited_number_of_rows(tmp_path):
    dialog = _preview(_write(tmp_path, "x,y\n1,10,\n2,20,\n3,30,\n"))
    dialog.csv_nrows_spinbox.setValue(2)
    assert _table(dialog.get_dataframe()) == {"x": [1, 2], "y": [10, 20]}


def test_pasted_text():
    text = "x\ty\n" + _rows(5, "\t", "\t7")
    df = read_pasted_text(text)
    assert list(df.columns) == ["列1", "x", "y"]
    dialog = ColumnPreviewDialog(df, "paste", pasted_text=text)
    assert not dialog.alignment_label.isHidden()
    dialog.unnamed_columns_combo.setCurrentIndex(1)
    assert _table(dialog.get_dataframe()) == {
        "x": [1, 2, 3, 4, 5], "y": [10, 20, 30, 40, 50], "列3": [7] * 5}


def test_an_even_table_has_no_note(tmp_path):
    dialog = _preview(_write(tmp_path, 'x,"y, z"\n1,"a, b"\n2,"c\nd"\n'))
    assert dialog.alignment_label.text() == "Y軸の「y, z」は文字の列なので、値ではなく項目として並びます。"
    assert dialog.unnamed_columns_combo.isHidden()
    assert dialog.get_dataframe()["y, z"].tolist() == ["a, b", "c\nd"]
