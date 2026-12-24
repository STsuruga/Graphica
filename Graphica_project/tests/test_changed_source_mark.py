"""計算に使ったデータが後で変わったら、結果に印を付ける (V-61)。"""
import numpy as np
import pandas as pd
import pytest

from graphica.core.analysis import calculate_curve_fit
from graphica.core.commands import EditCellCommand, SetMaskedRowsCommand
from graphica.core.data_fingerprint import changed_sources, data_fingerprint, source_fingerprint
from graphica.core.dataset import Dataset
from graphica.core.methods_text import generate_methods_text
from graphica.core.provenance import build_provenance
from graphica.gui.datasets.operations import fitting
from graphica.gui.datasets.operations.fitting import build_fit_result_dict
from graphica.models.project import ProjectModel
from tests.test_dataset_mixin import _add_and_select_dataset, _make_isolated_plotter_app


def _source(**columns):
    x = np.arange(10.0)
    return Dataset(name="元", df=pd.DataFrame({"x": x, "y": 2 * x + 1, **columns}), x_col_name="x", y_col_name="y")


def _derived(source, name="結果", columns=("x", "y")):
    return Dataset(name=name, df=pd.DataFrame({"x": [0.0], "y": [1.0]}), x_col_name="x", y_col_name="y",
                   provenance=build_provenance("normalize", {}, [source], columns))


def test_a_changed_cell_marks_the_result_and_undoing_it_clears_the_mark():
    source = _source()
    result = _derived(source)
    assert changed_sources(result, [source, result]) == []
    command = EditCellCommand(source, 3, "y", 7.0, 100.0)
    command.redo()
    assert changed_sources(result, [source, result]) == ["元"]
    command.undo()
    assert changed_sources(result, [source, result]) == []


def test_excluding_a_point_or_choosing_another_column_marks_the_result():
    source = _source(other=np.zeros(10))
    result = _derived(source)
    source.masked_row_indices = [2]
    assert changed_sources(result, [source, result]) == ["元"]
    source.masked_row_indices = []
    source.y_col_name = "other"
    assert changed_sources(result, [source, result]) == ["元"]


def test_changes_that_do_not_touch_the_data_used_are_not_marked():
    source = _source(memo=["a"] * 10)
    result = _derived(source)
    source.df["memo"] = "b"
    source.invalidate_visible_df_cache()
    source.add_column("extra")
    source.rename_column("y", "signal")
    source.name, source.color = "別の名前", "#ff0000"
    assert changed_sources(result, [source, result]) == []


def test_a_column_remembered_by_name_survives_a_rename():
    source = _source(group=list("aabbccddee"))
    result = _derived(source, columns=("column:group",))
    source.rename_column("group", "群")
    assert changed_sources(result, [source, result]) == []
    source.set_cell(0, "群", "z")
    assert changed_sources(result, [source, result]) == ["元"]


def test_a_change_further_up_is_found():
    source = _source()
    middle = _derived(source, "途中")
    last = _derived(middle, "最後")
    source.df = source.df * 2
    assert changed_sources(last, [source, middle, last]) == ["元"]


def test_results_of_older_files_and_removed_sources_are_not_marked():
    source = _source()
    result = _derived(source)
    del result.provenance["source_fingerprints"]
    source.df = source.df * 2
    assert changed_sources(result, [source, result]) == []
    assert changed_sources(_derived(source), []) == []


def test_a_fingerprint_of_another_version_is_not_compared():
    source = _source()
    result = _derived(source)
    result.provenance["source_fingerprints"] = [{"x": "9:abc", "new_role": "1:abc"}]
    assert changed_sources(result, [source, result]) == []


COLUMNS = {
    "整数": [1, 2, 3],
    "小数": [0.1, 1 / 3, -0.0],
    "欠測あり": [1.0, np.nan, 3.0],
    "文字": ["a", "", None],
    "混ざった列": [1, 2.5, "x"],
    "日時": pd.to_datetime(["2024-01-01 00:00:00.000", None, "2024-01-03 12:34:56.789"]),
    "真偽": [True, False, True],
    "分類": pd.Categorical(["a", "b", "a"]),
}


@pytest.mark.parametrize("name", COLUMNS)
def test_saving_and_opening_a_project_does_not_mark_anything(tmp_path, name):
    df = pd.DataFrame({"x": [0, 1, 2], "y": COLUMNS[name]})
    source = Dataset(name="元", df=df, x_col_name="x", y_col_name="y")
    result = _derived(source)
    assert set(result.provenance["source_fingerprints"][0]) == {"x", "y"}
    project = ProjectModel()
    project.datasets = [source, result]
    path = str(tmp_path / "p.gra")
    project.save_project(path)
    loaded = ProjectModel()
    loaded.load_project(path)
    assert loaded.datasets[1].provenance["source_fingerprints"] == result.provenance["source_fingerprints"]
    assert changed_sources(loaded.datasets[1], loaded.datasets) == []


def test_the_fingerprint_sees_order_and_column_boundaries():
    a = pd.DataFrame({"p": [1.0, 2.0], "q": [3.0, 4.0]})
    assert data_fingerprint(a) == data_fingerprint(a.astype(int))
    assert data_fingerprint(a) != data_fingerprint(a.iloc[::-1])
    assert data_fingerprint(a) != data_fingerprint(a[["q", "p"]])
    assert data_fingerprint(a, ["p"]) != data_fingerprint(a, ["q"])
    text = pd.DataFrame({"p": ["ab", "c"], "q": ["a", "bc"]})
    assert data_fingerprint(text, ["p"]) != data_fingerprint(text, ["q"])


def test_the_errors_count_only_when_they_were_used():
    source = _source(err=np.ones(10))
    source.y_err_col_name = "err"
    plain, weighted = _derived(source), _derived(source, columns=("x", "y", "y_err"))
    source.df["err"] = 2.0
    source.invalidate_visible_df_cache()
    assert changed_sources(plain, [source]) == []
    assert changed_sources(weighted, [source]) == ["元"]


# --- 画面 ---

def _window_with_a_fit(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    source = _source()
    _add_and_select_dataset(window, source)
    fit = calculate_curve_fit(source.x_data, source.y_data, "線形 (y = ax + b)")
    result = build_fit_result_dict("線形 (y = ax + b)", None, fit, False, None, source)
    fitted = Dataset(name="Fit (元)", df=pd.DataFrame({"x_fit": fit["x_fit"], "y_fit": fit["y_fit"]}),
                     x_col_name="x_fit", y_col_name="y_fit", fit_result=result, fit_info="文",
                     provenance=build_provenance("curve_fit", result, [source]))
    _add_and_select_dataset(window, fitted)
    window.redraw()
    window.canvas.draw()
    return window, source, fitted


def _shown(window, dataset):
    """一覧の説明・右の見出し・フィット結果の欄・来歴に、印が出ているか。"""
    window.canvas.draw()
    provenance_item = window.provenance_panel.tree.topLevelItem(0).child(0).child(0)
    marks = [bool(window._get_dataset_tree_item(dataset).toolTip(0)),
             not window.inspector_target.changed_label.isHidden(),
             "元のデータが変わりました" in window.fit_result_view.problem_label.text(),
             "⚠" in provenance_item.text(0)]
    assert len(set(marks)) == 1, marks
    return marks[0]


def test_the_window_shows_the_mark_and_undo_removes_it(tmp_path, monkeypatch):
    window, source, fitted = _window_with_a_fit(tmp_path, monkeypatch)
    assert not _shown(window, fitted)
    window.undo_stack.push(SetMaskedRowsCommand(source, [], [1], on_applied=window.redraw))
    assert _shown(window, fitted)
    window.undo_stack.undo()
    assert not _shown(window, fitted)


def test_the_methods_text_and_the_result_window_say_so(tmp_path, monkeypatch):
    window, source, fitted = _window_with_a_fit(tmp_path, monkeypatch)
    before = generate_methods_text(fitted, window.project)
    assert "※" not in before
    source.df = source.df * 2
    window.redraw()
    after = generate_methods_text(fitted, window.project)
    assert after.startswith(before) and "元のデータ「元」が変わっている" in after

    monkeypatch.setattr("graphica.gui.notify.question", lambda *a, **k: None)
    window.fitting.show_fit_result()
    text = window.fitting.result_dialog.text_edit.toPlainText()
    assert text.startswith("⚠ 計算した後に、元のデータが変わりました: 元")


def test_a_fit_remembers_the_data_it_started_with(tmp_path, monkeypatch):
    source = _source(err=np.ones(10))
    source.y_err_col_name = "err"
    assert set(fitting._fingerprints(source, True)[0]) == {"x", "y", "y_err"}
    assert fitting._fingerprints(source, False) == [source_fingerprint(source)]
