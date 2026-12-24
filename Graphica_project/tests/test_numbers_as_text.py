"""「1,234」や「0,50」のように、文字のまま読まれる数値の列。黙って文字にせず、知らせて選べる。"""
import openpyxl
import pandas as pd
import pytest

from graphica.core import number_reading
from graphica.core.dataset import Dataset
from graphica.core.number_reading import COMMA_DECIMAL, COMMA_THOUSANDS
from graphica.gui.datasets.operations.transfer import read_source_table
from graphica.gui.dialogs import ColumnPreviewDialog
from graphica.gui.workers import detect_csv_delimiter, load_data_file_task, read_data_file, read_pasted_text


def _file(tmp_path, text, name="a.csv"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def _preview(path):
    return ColumnPreviewDialog(load_data_file_task(path), "a", file_path=path)


def _choose_style(dialog, style):
    index = dialog.number_style_combo.findData(style)
    dialog.number_style_combo.setCurrentIndex(index)
    dialog.number_style_combo.activated.emit(index)


def _set_type(dialog, **overrides):
    dialog.type_overrides = overrides
    dialog._apply_type_overrides()
    dialog._rebuild_preview_table()


@pytest.mark.parametrize("values,styles", [
    (["1,234", "2,500", "900"], (COMMA_THOUSANDS, COMMA_DECIMAL)),
    (["1,234.5", "2"], (COMMA_THOUSANDS,)),
    (["1,234,567"], (COMMA_THOUSANDS,)),
    (["1.5", "1,234"], (COMMA_THOUSANDS,)),
    (["0,50", "1,25"], (COMMA_DECIMAL,)),
    (["0,500", "1,250"], (COMMA_DECIMAL,)),
    (["1.234,56", "2.345,67"], (COMMA_DECIMAL,)),
    (["1\u00a0234,5", "2"], (COMMA_DECIMAL,)),
    (["1e3", "2,5E-3", "-0,5"], (COMMA_DECIMAL,)),
])
def test_the_ways_a_column_can_be_read(values, styles):
    found = number_reading.inspect(pd.Series(values))
    assert found.kind == number_reading.STYLED and found.styles == styles


@pytest.mark.parametrize("values", [
    ["a", "b"], ["1,2,3", "4,5,6"], ["12.03.2025", "13.03.2025"], ["1.5 mV", "2.5 mV"], ["e5", "+", "-"], ["12:30", "13:30"],
    ["1", "b", "c"], [None, "", " "],
])
def test_other_text_is_not_taken_for_numbers(values):
    assert number_reading.inspect(pd.Series(values, dtype=object)) is None


def test_values_in_each_style():
    text = pd.Series(["1.234,5", "2,25", None, "3"], dtype=object)
    assert number_reading.as_numbers(text, COMMA_DECIMAL).tolist()[:2] == [1234.5, 2.25]
    assert number_reading.as_numbers(pd.Series(["1,234", "2,500"]), COMMA_THOUSANDS).tolist() == [1234, 2500]
    assert number_reading.as_numbers(pd.Series(["1,234", "2,500"]), COMMA_DECIMAL).tolist() == [1.234, 2.5]
    # 決められないときは、推測して別の値にしない
    assert number_reading.as_numbers(pd.Series(["1,234", "2,500"])).isna().all()
    assert number_reading.as_numbers(pd.Series(["\u22121.5", "\uff12.\uff15"])).tolist() == [-1.5, 2.5]


def test_an_undecided_comma_is_told_and_chosen(tmp_path, qapp):
    path = _file(tmp_path, 'x,y\n1,"1,234"\n2,"2,500"\n')
    dialog = _preview(path)
    assert dialog.get_dataframe()["y"].tolist() == ["1,234", "2,500"]
    assert "「1,234」のコンマが桁区切りか小数点かを決められません" in dialog.alignment_label.text()
    assert not dialog.number_style_combo.isHidden() and dialog.get_read_settings() is None

    _choose_style(dialog, COMMA_THOUSANDS)
    assert dialog.get_dataframe()["y"].tolist() == [1234, 2500] and dialog.alignment_label.isHidden()
    assert dialog.get_read_settings() == {"number_style": COMMA_THOUSANDS}
    pd.testing.assert_frame_equal(read_data_file(path, dialog.get_read_settings()), dialog.get_dataframe())

    _choose_style(dialog, COMMA_DECIMAL)
    assert dialog.get_dataframe()["y"].tolist() == [1.234, 2.5]
    _choose_style(dialog, None)
    assert dialog.get_dataframe()["y"].tolist() == ["1,234", "2,500"]


def test_a_style_that_does_not_fit_leaves_the_column_and_still_tells(tmp_path, qapp):
    dialog = _preview(_file(tmp_path, "x;y\n1;0,50\n2;1,25\n"))
    _choose_style(dialog, COMMA_THOUSANDS)
    assert dialog.get_dataframe()["y"].tolist() == ["0,50", "1,25"] and not dialog.alignment_label.isHidden()


@pytest.mark.parametrize("sep", [";", "\t"])
@pytest.mark.parametrize("header", ["", "a{sep}b\n"])
def test_a_decimal_comma_is_not_taken_for_a_delimiter(tmp_path, qapp, sep, header):
    path = _file(tmp_path, header.format(sep=sep) + "".join(f"0,{i}{sep}1,{i}5\n" for i in range(1, 6)))
    assert detect_csv_delimiter(path, "utf-8") == sep
    df = read_data_file(path, {"number_style": COMMA_DECIMAL})
    assert df.iloc[:, 0].tolist() == [0.1, 0.2, 0.3, 0.4, 0.5]
    assert df.iloc[:, 1].tolist() == [1.15, 1.25, 1.35, 1.45, 1.55]


@pytest.mark.parametrize("text,delimiter", [
    ("x,y\n1,2\n3,4\n", ","), ("a,b;c\nd,e;f\n1,x;2\n", ","), ("x,note\n1,a;b\n2,c;d\n", ","), ("x;y\n1;2\n", ";"),
])
def test_other_files_keep_their_delimiter(tmp_path, text, delimiter):
    assert detect_csv_delimiter(_file(tmp_path, text), "utf-8") == delimiter


def test_an_instrument_file_with_decimal_commas(tmp_path, qapp):
    text = "Sample A\nDate 2025\nnm\tAbs\n" + "".join(f"{400 + i},0\t0,{i}5\n" for i in range(1, 6)) + "End\n"
    dialog = _preview(_file(tmp_path, text, "a.txt"))
    _choose_style(dialog, COMMA_DECIMAL)
    df = dialog.get_dataframe()
    assert df["nm"].tolist() == [401, 402, 403, 404, 405] and df["Abs"].tolist() == [0.15, 0.25, 0.35, 0.45, 0.55]


def test_a_few_words_in_a_number_column_are_told(tmp_path, qapp):
    dialog = _preview(_file(tmp_path, "x,y\n1,1.5\n2,<0.1\n3,2.5\n4,3.5\n"))
    assert "数値でない値が 1 個あり(「<0.1」など)" in dialog.alignment_label.text()
    _set_type(dialog, y="数値")
    assert dialog.get_dataframe()["y"].isna().tolist() == [False, True, False, False]
    assert "数値として読めない値が 1 個" in dialog.alignment_label.text()


def test_choosing_number_reads_a_decimal_comma(tmp_path, qapp):
    dialog = _preview(_file(tmp_path, "x;y\n1;0,50\n2;-\n3;1,25\n"))
    _set_type(dialog, y="数値")
    values = dialog.get_dataframe()["y"]
    assert values.tolist()[::2] == [0.5, 1.25] and pd.isna(values[1])


def test_a_text_y_axis_is_told_when_it_is_selected(tmp_path, qapp):
    dialog = _preview(_file(tmp_path, "x,y,name\n1,2,a\n3,4,b\n"))
    assert dialog.alignment_label.isHidden()
    dialog.y_col_combo.setCurrentText("name")
    assert "Y軸の「name」は文字の列" in dialog.alignment_label.text()
    dialog.y_col_combo.setCurrentText("y")
    assert dialog.alignment_label.isHidden()


def test_a_pasted_table(qapp):
    text = "x\ty\n0,5\t1,25\n1,0\t2,50\n"
    dialog = ColumnPreviewDialog(read_pasted_text(text), "p", pasted_text=text)
    assert not dialog.alignment_label.isHidden()
    _choose_style(dialog, COMMA_DECIMAL)
    assert dialog.get_dataframe().to_dict("list") == {"x": [0.5, 1.0], "y": [1.25, 2.5]}


def test_grouped_numbers_stored_as_text_in_excel(tmp_path, qapp):
    book = openpyxl.Workbook()
    for row in (["x", "y", "z"], [1, "1.5", "1,234"], [2, "2.5", "2,345"]):
        book.active.append(row)
    path = str(tmp_path / "a.xlsx")
    book.save(path)
    dialog = ColumnPreviewDialog(load_data_file_task(path), "a", file_path=path)
    assert dialog.get_dataframe()["y"].tolist() == [1.5, 2.5]
    assert "「z」の数値は、文字のままです" in dialog.alignment_label.text()
    _choose_style(dialog, COMMA_THOUSANDS)
    assert dialog.get_dataframe()["z"].tolist() == [1234, 2345]
    settings = dialog.get_read_settings()
    assert settings["number_style"] == COMMA_THOUSANDS
    assert read_data_file(path, settings)["z"].tolist() == [1234, 2345]
    dataset = Dataset(name="d", df=dialog.get_dataframe(), x_col_name="x", y_col_name="z", source_file=path,
                      source_sheet=book.active.title, source_read_settings=settings)
    assert read_source_table(dataset, settings)["z"].tolist() == [1234, 2345]


def test_many_text_columns_do_not_fill_the_window(tmp_path, qapp):
    """使う列の注意を先に、数を絞って出す。"""
    names = [f"c{i}" for i in range(40)]
    row = ";".join(["0,5"] * 40)
    dialog = _preview(_file(tmp_path, ";".join(names) + f"\n{row}\n{row}\n"))
    dialog.y_col_combo.setCurrentText("c30")
    text = dialog.alignment_label.text()
    assert "「c0」" in text and "「c30」" in text and "ほかの 37 列にも" in text
    assert len(text.splitlines()) == 4
