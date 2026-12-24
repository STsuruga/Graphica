"""見出しの行が無いファイル・貼り付けの読み込みと、列の選択での列名の書き換え、同じ読み方での再読み込み。"""
import pandas as pd
import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QDialog

import graphica.gui.notify as notify_module
from graphica.core import i18n
from graphica.core.dataset import Dataset
from graphica.gui import data_import_flow
from graphica.gui.dialogs import ColumnPreviewDialog
from graphica.gui.main_window import PlotterApp
from graphica.gui.workers import read_data_file, read_excel_sheet, read_pasted_text, take_detected_header_row

HEADERLESS = "1.0\t10\n2.0\t20\n3.0\t30\n"
NUMERIC_HEADER = "300,310,320\n1,2,3\n4,5,6\n"


def _write(tmp_path, name, text, encoding="utf-8"):
    path = tmp_path / name
    path.write_text(text, encoding=encoding)
    return str(path)


def _write_excel(tmp_path, rows, name="book.xlsx", sheets=("Sheet1",)):
    path = str(tmp_path / name)
    with pd.ExcelWriter(path) as writer:
        for sheet in sheets:
            pd.DataFrame(rows).to_excel(writer, sheet_name=sheet, header=False, index=False)
    return path


def _preview(path):
    return ColumnPreviewDialog(read_data_file(path), "data", file_path=path)


# --- 読み込み ---

@pytest.mark.parametrize("name, text", [
    ("tab.txt", HEADERLESS),
    ("comma.csv", HEADERLESS.replace("\t", ",")),
    ("semicolon.csv", HEADERLESS.replace("\t", ";")),
    ("aligned.txt", "  1.0    10\n  2.0    20\n  3.0    30\n"),
    ("blank_first.txt", "\n" + HEADERLESS),
])
def test_a_text_file_without_a_header_keeps_its_first_row(tmp_path, name, text):
    df = read_data_file(_write(tmp_path, name, text))
    assert list(df.columns) == ["列1", "列2"]
    assert df["列1"].tolist() == [1.0, 2.0, 3.0]
    assert df["列2"].tolist() == [10, 20, 30]


def test_scientific_notation_and_nan_count_as_numbers(tmp_path):
    df = read_data_file(_write(tmp_path, "a.csv", "1e-3,nan\n-2.5E+4,3\n"))
    assert list(df.columns) == ["列1", "列2"] and len(df) == 2


@pytest.mark.parametrize("text", [
    "x,10\n1,2\n3,4\n",  # 文字が混ざる
    ",300,310\n1,2,3\n4,5,6\n",  # 左上が空欄の表
    "1_1,1_2\n1,2\n3,4\n",  # float() では数値になるが試料名
    "2026-01-01,1\n2026-01-02,2\n",
])
def test_a_first_row_that_is_not_all_numbers_is_still_the_header(tmp_path, text):
    path = _write(tmp_path, "a.csv", text)
    df = read_data_file(path)
    expected = pd.read_csv(path)
    assert list(df.columns) == list(expected.columns)
    assert df.shape == expected.shape


def test_a_numeric_header_with_a_column_of_row_names(tmp_path):
    """行の名前の列に見出しが無い表(1行目だけ欄が1つ少ない)。"""
    df = read_data_file(_write(tmp_path, "a.csv", "10,20\na,1,2\nb,3,4\n"))
    assert {c: df[c].tolist() for c in df.columns} == {"列1": ["a", "b"], "10": [1, 3], "20": [2, 4]}


def test_a_footer_below_headerless_data_is_dropped(tmp_path):
    df = read_data_file(_write(tmp_path, "a.txt", HEADERLESS + "\nend of data\n"))
    assert df["列2"].tolist() == [10, 20, 30]


def test_settings_override_the_detection(tmp_path):
    path = _write(tmp_path, "a.csv", NUMERIC_HEADER)
    assert list(read_data_file(path).columns) == ["列1", "列2", "列3"]
    df = read_data_file(path, {"header_row": 1, "column_names": {"310": "低温"}})
    assert list(df.columns) == ["300", "低温", "320"]
    assert len(df) == 2


# --- Excel ---

def test_an_excel_sheet_without_a_header_keeps_its_first_row(tmp_path):
    df = read_data_file(_write_excel(tmp_path, [[0, 0], [1, 10], [2, 20]]))
    assert list(df.columns) == ["列1", "列2"]
    assert df["列2"].tolist() == [0, 10, 20]


def test_excel_headers_with_text_or_blanks_are_read_as_before(tmp_path):
    for rows in ([["T", 300], [1, 2]], [[None, 300], [1, 2]], [["1", "2"], [1, 2]]):
        path = _write_excel(tmp_path, rows)
        pd.testing.assert_frame_equal(read_data_file(path), pd.read_excel(path))


def test_columns_picked_by_usecols_keep_the_name_of_their_position(tmp_path):
    path = _write_excel(tmp_path, [[1, 2, 3, 4], [5, 6, 7, 8]])
    assert list(read_excel_sheet(path, usecols="C:D").columns) == ["列3", "列4"]


def test_the_excel_preview_starts_at_none_and_can_go_back_to_a_header(tmp_path):
    path = _write_excel(tmp_path, [[300, 310], [1, 2], [3, 4]])
    dialog = _preview(path)
    assert dialog.header_row_spinbox.value() == 0
    assert dialog.header_row_spinbox.text() == "なし"
    assert "見出しの行が無いデータ" in dialog.info_label.text()
    assert dialog.get_read_settings() is None

    dialog.header_row_spinbox.setValue(1)
    assert [str(c) for c in dialog.get_dataframe().columns] == ["300", "310"]
    assert len(dialog.get_dataframe()) == 2
    assert "見出しの行が無いデータ" not in dialog.info_label.text()
    assert dialog.get_read_settings() == {"header_row": 1}


def test_the_excel_preview_detects_the_header_of_each_sheet(tmp_path):
    path = str(tmp_path / "book.xlsx")
    with pd.ExcelWriter(path) as writer:
        pd.DataFrame({"a": [1], "b": [2]}).to_excel(writer, sheet_name="見出しあり", index=False)
        pd.DataFrame([[1, 2], [3, 4]]).to_excel(writer, sheet_name="見出しなし", header=False, index=False)
    dialog = _preview(path)
    assert dialog.header_row_spinbox.value() == 1
    dialog.sheet_combo.setCurrentText("見出しなし")
    assert dialog.header_row_spinbox.value() == 0
    assert len(dialog.get_dataframe()) == 2
    dialog.sheet_combo.setCurrentText("見出しあり")
    assert list(dialog.get_dataframe().columns) == ["a", "b"]


# --- 列の選択(テキスト) ---

def test_the_text_preview_starts_at_none_and_can_go_back_to_a_header(tmp_path):
    dialog = _preview(_write(tmp_path, "a.csv", NUMERIC_HEADER))
    assert dialog.csv_header_row_spinbox.value() == 0
    assert len(dialog.get_dataframe()) == 2 + 1
    assert "見出しの行が無いデータ" in dialog.info_label.text()

    dialog.csv_header_row_spinbox.setValue(1)
    assert list(dialog.get_dataframe().columns) == ["300", "310", "320"]
    assert dialog.get_read_settings() == {"header_row": 1}


def test_none_can_be_chosen_when_the_first_row_is_not_numeric(tmp_path):
    dialog = _preview(_write(tmp_path, "a.csv", "2026-01-01,1\n2026-01-02,2\n"))
    dialog.csv_header_row_spinbox.setValue(0)
    assert dialog.get_dataframe()["列1"].tolist() == [pd.Timestamp("2026-01-01"), pd.Timestamp("2026-01-02")]
    assert dialog.get_read_settings() == {"header_row": 0}


def test_the_header_is_detected_again_when_the_delimiter_changes(tmp_path):
    dialog = _preview(_write(tmp_path, "a.txt", "1|10\n2|20\n"))
    dialog.delimiter_combo.setCurrentText(dialog._DELIMITER_CUSTOM_LABEL)
    dialog.custom_delimiter_edit.setText("|")
    dialog.custom_delimiter_edit.editingFinished.emit()
    assert dialog.csv_header_row_spinbox.value() == 0
    assert dialog.get_dataframe()["列2"].tolist() == [10, 20]
    assert dialog.get_read_settings() == {"delimiter": "|"}


def test_a_chosen_header_row_survives_other_changes(tmp_path):
    dialog = _preview(_write(tmp_path, "a.csv", NUMERIC_HEADER))
    dialog.csv_header_row_spinbox.setValue(1)
    dialog.encoding_combo.setCurrentText("Shift_JIS")
    assert dialog.csv_header_row_spinbox.value() == 1
    assert dialog.get_read_settings() == {"header_row": 1, "encoding": "cp932"}


def test_a_fixed_width_file_without_a_header(tmp_path):
    path = _write(tmp_path, "a.txt", "1   10  \n2   20  \n")
    dialog = _preview(path)
    dialog.fixed_width_checkbox.setChecked(True)
    dialog.fixed_width_edit.setText("4,4")
    dialog.fixed_width_edit.editingFinished.emit()
    assert dialog.get_dataframe()["列2"].tolist() == [10, 20]
    settings = dialog.get_read_settings()
    assert settings == {"column_widths": [4, 4]}
    pd.testing.assert_frame_equal(read_data_file(path, settings), dialog.get_dataframe())


# --- 貼り付け ---

def test_pasted_data_without_a_header_keeps_its_first_row():
    df = read_pasted_text(HEADERLESS)
    assert df["列2"].tolist() == [10, 20, 30]
    assert take_detected_header_row(df) == 0
    assert not df.attrs


def test_the_paste_preview_can_change_the_header_row():
    text = NUMERIC_HEADER.replace(",", "\t")
    dialog = ColumnPreviewDialog(read_pasted_text(text), "貼り付け", pasted_text=text)
    assert dialog.pasted_header_row_spinbox.value() == 0
    dialog.pasted_header_row_spinbox.setValue(1)
    assert list(dialog.get_dataframe().columns) == ["300", "310", "320"]
    dialog.pasted_header_row_spinbox.setValue(0)
    assert len(dialog.get_dataframe()) == 3


def test_a_header_row_beyond_the_pasted_text_warns_and_keeps_the_table(monkeypatch):
    warnings = []
    monkeypatch.setattr(notify_module, "warning", lambda *args, **kwargs: warnings.append(args[2]))
    dialog = ColumnPreviewDialog(read_pasted_text(HEADERLESS), "貼り付け", pasted_text=HEADERLESS)
    dialog.pasted_header_row_spinbox.setValue(50)
    assert len(warnings) == 1
    assert len(dialog.get_dataframe()) == 3


# --- 列名の書き換え ---

def _type_name(dialog, index, text, key=Qt.Key.Key_Return):
    dialog.table.horizontalHeader().sectionDoubleClicked.emit(index)
    editor, _index = dialog._name_editor
    editor.setText(text)
    if key is not None:
        QApplication.sendEvent(editor, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


@pytest.fixture
def headerless_dialog(tmp_path):
    return _preview(_write(tmp_path, "a.txt", HEADERLESS))


def test_a_column_is_renamed_at_the_table_heading(headerless_dialog):
    dialog = headerless_dialog
    _type_name(dialog, 1, " 温度 ")
    assert dialog.table.horizontalHeaderItem(1).text() == "温度"
    assert dialog.get_selected_columns() == ("列1", "温度")
    assert list(dialog.get_dataframe().columns) == ["列1", "温度"]
    assert dialog.get_read_settings() == {"column_names": {"列2": "温度"}}
    assert dialog.result() != QDialog.DialogCode.Accepted  # Enter で OK まで進まない


def test_escape_leaves_the_name_and_the_dialog(headerless_dialog):
    headerless_dialog.show()
    _type_name(headerless_dialog, 0, "時間", Qt.Key.Key_Escape)
    assert list(headerless_dialog.get_dataframe().columns) == ["列1", "列2"]
    assert headerless_dialog.isVisible()


def test_ok_takes_the_name_being_typed(headerless_dialog):
    _type_name(headerless_dialog, 0, "時間", key=None)
    headerless_dialog.accept()
    assert headerless_dialog.result() == QDialog.DialogCode.Accepted
    assert headerless_dialog.get_selected_columns() == ("時間", "列2")


def test_a_name_used_by_another_column_is_refused(headerless_dialog, monkeypatch):
    warnings = []
    monkeypatch.setattr(notify_module, "warning", lambda *args, **kwargs: warnings.append(args[2]))
    _type_name(headerless_dialog, 0, "列2", key=None)
    headerless_dialog.accept()
    assert len(warnings) == 1 and "列2" in warnings[0]
    assert headerless_dialog.result() != QDialog.DialogCode.Accepted
    assert list(headerless_dialog.get_dataframe().columns) == ["列1", "列2"]


def test_an_empty_name_restores_the_original(headerless_dialog):
    headerless_dialog.rename_column(0, "時間")
    headerless_dialog.rename_column(0, "")
    assert list(headerless_dialog.get_dataframe().columns) == ["列1", "列2"]
    assert headerless_dialog.get_read_settings() is None


def test_names_and_types_are_kept_when_the_file_is_read_again(headerless_dialog):
    dialog = headerless_dialog
    dialog.type_overrides = {"列2": "文字列"}
    dialog.rename_column(1, "温度")
    dialog.csv_nrows_spinbox.setValue(2)
    assert list(dialog.get_dataframe().columns) == ["列1", "温度"]
    assert dialog.get_dataframe()["温度"].tolist() == ["10", "20"]


def test_renaming_does_not_touch_the_table_that_was_passed_in():
    df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
    dialog = ColumnPreviewDialog(df, "data")
    dialog.rename_column(0, "c")
    assert list(df.columns) == ["a", "b"]
    assert list(dialog.get_dataframe().columns) == ["c", "b"]


# --- 読み込みの入口と再読み込み ---

@pytest.fixture
def window():
    w = PlotterApp(run_startup_checks=False, tab_id=2)
    QApplication.instance().processEvents()
    yield w
    w.close()


def _accept_preview(monkeypatch, adjust=lambda dialog: None):
    """本物の列の選択を、adjust で操作してから OK する。"""
    class AcceptingPreview(ColumnPreviewDialog):
        def exec(self):
            adjust(self)
            self.accept()
            return self.result()

    monkeypatch.setattr(data_import_flow, "ColumnPreviewDialog", AcceptingPreview)


def _fail_on_warning(monkeypatch):
    monkeypatch.setattr(notify_module, "warning", lambda *args, **kwargs: pytest.fail(f"警告: {args[2]}"))


def _reload(window):
    window.transfer.reload_from_source()
    return window.current_dataset()


def _import(window, path):
    window._import_loaded_dataframe(read_data_file(path), path)
    QApplication.instance().processEvents()
    return window.project.datasets[-1]


def test_names_given_on_import_are_used_when_reloading(window, monkeypatch, tmp_path):
    _fail_on_warning(monkeypatch)
    _accept_preview(monkeypatch, lambda dialog: (dialog.rename_column(0, "時間"), dialog.rename_column(1, "温度")))
    path = _write(tmp_path, "a.txt", HEADERLESS)
    dataset = _import(window, path)
    assert (dataset.x_col_name, dataset.y_col_name) == ("時間", "温度")

    _write(tmp_path, "a.txt", HEADERLESS + "4.0\t40\n")
    assert _reload(window).df["温度"].tolist() == [10, 20, 30, 40]


def test_a_numeric_header_chosen_on_import_is_used_when_reloading(window, monkeypatch, tmp_path):
    _fail_on_warning(monkeypatch)
    _accept_preview(monkeypatch, lambda dialog: dialog.csv_header_row_spinbox.setValue(1))
    dataset = _import(window, _write(tmp_path, "a.csv", NUMERIC_HEADER))
    assert dataset.x_col_name == "300"
    assert list(_reload(window).df.columns) == ["300", "310", "320"]


def test_an_excel_sheet_without_a_header_is_reloaded_with_its_names(window, monkeypatch, tmp_path):
    _fail_on_warning(monkeypatch)
    _accept_preview(monkeypatch, lambda dialog: dialog.rename_column(1, "温度"))
    path = _write_excel(tmp_path, [[1, 10], [2, 20]])
    _import(window, path)
    _write_excel(tmp_path, [[1, 10], [2, 20], [3, 30]])
    dataset = _reload(window)
    assert dataset.df["温度"].tolist() == [10, 20, 30]
    assert not dataset.df.attrs


def test_each_selected_sheet_is_read_without_a_header(window, monkeypatch, tmp_path):
    class AllSheets:
        def __init__(self, sheet_names, parent=None):
            self._names = sheet_names

        def exec(self):
            return QDialog.DialogCode.Accepted

        def get_selected_sheets(self):
            return self._names

    monkeypatch.setattr(data_import_flow, "ExcelMultiSheetDialog", AllSheets)
    _accept_preview(monkeypatch)
    path = _write_excel(tmp_path, [[1, 10], [2, 20]], sheets=("A", "B"))
    window._import_loaded_dataframe(read_data_file(path), path)
    assert [ds.source_sheet for ds in window.project.datasets[-2:]] == ["A", "B"]
    assert all(ds.df["列2"].tolist() == [10, 20] for ds in window.project.datasets[-2:])


def test_a_project_that_took_the_first_row_as_names_still_reloads(window, monkeypatch, tmp_path):
    """v2.7.0 までに読み込んだデータセット(source_read_settings が無く、列名が1行目の数値)。"""
    _fail_on_warning(monkeypatch)
    path = _write(tmp_path, "a.txt", HEADERLESS)
    window._add_dataset_with_undo(Dataset(name="old", df=pd.read_csv(path, sep="\t"), x_col_name="1.0",
                                          y_col_name="10", source_file=path))
    QApplication.instance().processEvents()
    assert _reload(window).df["10"].tolist() == [20, 30]


def test_the_queue_used_by_drop_and_folder_import_reads_headerless_files(window, monkeypatch, tmp_path):
    _accept_preview(monkeypatch)
    paths = [_write(tmp_path, "a.txt", HEADERLESS), _write(tmp_path, "b.csv", HEADERLESS.replace("\t", ","))]
    before = len(window.project.datasets)
    window._queue_data_files(paths)
    for _ in range(500):
        if window._data_load_task_runner is None and not window._data_load_queue:
            break
        window._data_load_task_runner.wait(20)
        QApplication.instance().processEvents()
    added = window.project.datasets[before:]
    assert [len(ds.df) for ds in added] == [3, 3]


def test_pasting_without_a_header_keeps_the_first_row(window, monkeypatch):
    monkeypatch.setattr(QApplication.clipboard(), "text", lambda mode=None: HEADERLESS)
    _accept_preview(monkeypatch, lambda dialog: dialog.rename_column(1, "温度"))
    window._on_paste_data_from_clipboard()
    assert window.project.datasets[-1].df["温度"].tolist() == [10, 20, 30]


def test_the_read_settings_survive_saving_the_project(window, tmp_path):
    settings = {"header_row": 0, "column_widths": [4, 4], "column_names": {"列1": "時間"}}
    dataset = Dataset(name="a", df=pd.DataFrame({"時間": [1], "列2": [2]}), x_col_name="時間", y_col_name="列2",
                      source_read_settings=settings)
    assert Dataset.from_dict(dataset.to_dict()).source_read_settings == settings


# --- 英語表示 ---

def test_the_preview_is_translated(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel

    monkeypatch.setattr(i18n, "_current_language", "en")
    path = _write(tmp_path, "a.txt", HEADERLESS)
    dialog = _preview(path)
    assert dialog.csv_header_row_spinbox.text() == "None"
    texts = [dialog.windowTitle()]
    texts += [w.text() for kind in (QLabel, QAbstractButton) for w in dialog.findChildren(kind)]
    texts += [w.toolTip() for w in dialog.findChildren(QComboBox)] + [dialog.csv_header_row_spinbox.toolTip()]
    texts += [combo.itemText(i) for combo in (dialog.encoding_combo, dialog.delimiter_combo)
              for i in range(combo.count())]
    leftover = [text for text in texts if any("ぁ" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in text)]
    assert leftover == []
