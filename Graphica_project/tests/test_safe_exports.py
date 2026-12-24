"""CSV・書式テンプレート・設定の書き出しが途中で失敗しても、上書き先の元のファイルが無傷で残る。"""
import os

import pandas as pd
import pytest

import graphica.gui.notify as notify_module
from graphica.core import atomic_write
from graphica.core.dataset import Dataset
from graphica.gui import app_settings
from graphica.gui.data_editor import DataEditorDialog
from graphica.gui.dialogs import ResultDialog
from tests.test_dataset_mixin import _make_isolated_plotter_app, _select_items

OLD = "前に書き出した内容\n".encode("utf-8")
# UTF-8 で書けない文字。ファイルを開いた後で失敗する
UNWRITABLE = "\ud800"


def _table(last="z", rows=40):
    numbers = [float(i) for i in range(rows)]
    return pd.DataFrame({"x": numbers, "y": numbers, "note": ["a"] * (rows - 1) + [last]})


def _dataset(name="d", last="z"):
    return Dataset(name=name, df=_table(last), x_col_name="x", y_col_name="y")


@pytest.fixture
def window(tmp_path, monkeypatch):
    return _make_isolated_plotter_app(tmp_path, monkeypatch)


@pytest.fixture
def messages(monkeypatch):
    shown = {"warning": [], "information": []}
    for kind, texts in shown.items():
        monkeypatch.setattr(notify_module.QMessageBox, kind, staticmethod(lambda *a, _texts=texts, **k: _texts.append(a[2])))
    return shown


@pytest.fixture
def target(tmp_path, monkeypatch):
    """上書き先を選ぶ窓の代わり。フォルダには、元のファイルだけがある。"""
    folder = tmp_path / "exports"
    folder.mkdir()

    def choose(name):
        path = folder / name
        path.write_bytes(OLD)
        monkeypatch.setattr(notify_module.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(path), "")))
        monkeypatch.setattr(notify_module.QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(folder)))
        return path
    return choose


def _export_one(window, last):
    dataset = _dataset(last=last)
    window._add_dataset(dataset, None, select=False)
    _select_items(window, [dataset])
    window.transfer.export_data()


def _export_folder(window, last):
    datasets = [_dataset("first"), _dataset("out", last)]
    for dataset in datasets:
        window._add_dataset(dataset, None, select=False)
    _select_items(window, datasets)
    window.transfer.export_data()


def _data_editor(window, last):
    dialog = DataEditorDialog(_dataset(last=last), window)
    dialog._on_save_as_csv()
    dialog.deleteLater()


def _result_dialog(window, last):
    dialog = ResultDialog("結果", "本文", window, csv_data=_table(last))
    dialog._on_save_csv()
    dialog.deleteLater()


def _template(window, last):
    dataset = _dataset()
    window._add_dataset(dataset, None)
    dataset.linestyle = last
    window._on_save_plot_template()


def _settings(window, last):
    window.settings.setValue(app_settings.EXPORTED_SETTINGS[-1].key, last)
    window._on_export_settings()


EXPORTS = {
    "one dataset": ("out.csv", _export_one),
    "a folder": ("out.csv", _export_folder),
    "data editor": ("out.csv", _data_editor),
    "result window": ("out.csv", _result_dialog),
    "template": ("look.graphica-style", _template),
    "settings": ("settings.json", _settings),
}


@pytest.fixture(autouse=True)
def csv_per_dataset(monkeypatch):
    monkeypatch.setattr(notify_module.QInputDialog, "getItem",
                        staticmethod(lambda *a, **k: ("CSV (データセットごとに別ファイル)", True)))


# 設定は、保存した時点で書けない文字が置き換わるので、途中で失敗する中身を作れない
@pytest.mark.parametrize("name", [name for name in EXPORTS if name != "settings"])
def test_a_failure_halfway_leaves_the_old_file(window, messages, target, name):
    file_name, export = EXPORTS[name]
    path = target(file_name)
    export(window, UNWRITABLE)
    assert path.read_bytes() == OLD
    assert not [entry for entry in os.listdir(path.parent) if entry.endswith(".tmp")]
    told = messages["information"] if name == "a folder" else messages["warning"]
    assert len(told) == 1


@pytest.mark.parametrize("name", list(EXPORTS))
def test_a_full_disk_leaves_the_old_file(window, messages, target, monkeypatch, name):
    file_name, export = EXPORTS[name]
    path = target(file_name)

    def no_space(fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(atomic_write.os, "fsync", no_space)
    export(window, "z")
    assert path.read_bytes() == OLD
    assert "No space left" in "".join(messages["warning"] + messages["information"])


@pytest.mark.parametrize("name", ["one dataset", "a folder", "data editor", "result window"])
def test_a_csv_has_the_same_bytes_as_pandas_writes(window, messages, target, tmp_path, name):
    file_name, export = EXPORTS[name]
    path = target(file_name)
    export(window, 'セル内の\n改行と"引用符"')
    expected = tmp_path / "expected.csv"
    _table('セル内の\n改行と"引用符"').to_csv(expected, index=False, encoding="utf-8-sig")
    assert path.read_bytes() == expected.read_bytes()


def test_the_error_names_the_file_the_user_chose(tmp_path):
    path = str(tmp_path / "missing" / "out.csv")
    with pytest.raises(FileNotFoundError) as error:
        atomic_write.write_csv_atomically(path, _table())
    assert str(error.value) == str(FileNotFoundError(2, "No such file or directory", path))
