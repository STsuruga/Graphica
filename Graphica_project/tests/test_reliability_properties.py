"""利用者の言葉で言える性質だけを確かめる。

期待値は、アプリの今の出力から作らない(今の動きの記録は tests/characterization/)。
まだ成り立たない性質には、直す項目の番号を付けた xfail(strict) を置く。直ると不合格になるので、そのとき印を外す。
"""

import numpy as np
import pandas as pd
import pytest

import graphica.gui.datasets.operations.peaks as peak_operations
from graphica.core.analysis import calculate_curve_fit, calculate_peak_quantification
from graphica.core.dataset import Dataset
from graphica.core.fit_models import BUILTIN_FIT_MODELS
from graphica.core.json_utils import to_plain_json
from graphica.gui import dialog_dirs
from graphica.gui.main_window import PlotterApp
from graphica.models.project import ProjectModel

X = np.linspace(0, 10, 201)


def _peak(center, sigma=0.3):
    return np.exp(-(X - center) ** 2 / (2 * sigma ** 2))


def _broken(reason):
    return pytest.mark.xfail(strict=True, reason=reason)


@pytest.fixture
def make_window(qapp):
    windows = []

    def make():
        window = PlotterApp(run_startup_checks=False, tab_id=2)
        window.resize(1200, 800)
        window.show()
        qapp.processEvents()
        windows.append(window)
        return window

    yield make
    for window in windows:
        window.close()


def _add(window, x, y, name="data", **attributes):
    dataset = Dataset(name=name, df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y")
    for key, value in attributes.items():
        setattr(dataset, key, value)
    window._add_dataset(dataset)
    return dataset


def _set_grid(window, rows, cols):
    window.subplot_rows_spinbox.setValue(rows)
    window.subplot_cols_spinbox.setValue(cols)


def _saved_content(window):
    """保存すると書き出される中身。編集中のサブプロットの番号は、見た目に関係しないので除く。"""
    window._sync_project_from_ui()
    content = to_plain_json(window.project._json_payload())
    content.pop("active_axis_index")
    return content


def _different_keys(before, after):
    return [key for key in before if before[key] != after.get(key)]


# --- 保存して、新しい窓で開いても同じ ---

@pytest.mark.parametrize("rows, cols", [
    (1, 2),
    (2, 1),
    (2, 2),
    (2, 3),
])
def test_reopening_in_a_new_window_gives_the_same_document(make_window, tmp_path, rows, cols):
    path = str(tmp_path / "saved.gra")
    window = make_window()
    _set_grid(window, rows, cols)
    for i in range(rows * cols):
        _add(window, X, _peak(3 + i), name=f"D{i}", subplot_target=i)
        window.project.all_plot_settings[i]["title"] = f"T{i}"
    window._apply_settings_to_ui_controls(window.project.all_plot_settings[0])
    before = _saved_content(window)
    window.project.save_project(path)

    reopened = make_window()
    reopened._load_project_from_path(path)

    assert _different_keys(before, _saved_content(reopened)) == []


# 開く先のタブの行と列は、ファイルを開く前の状態でしかない。結果に影響してはいけない
_TAB_GRIDS = ((1, 1), (2, 1), (1, 2), (2, 2), (3, 3))
_FILE_GRIDS = ((1, 3), (2, 2), (3, 1), (2, 3))


def _write_grid_project(path, rows, cols, **attributes):
    project = ProjectModel()
    project.layout_rows, project.layout_cols = rows, cols
    project.all_plot_settings = [{"title": f"T{i}"} for i in range(rows * cols)]
    project.datasets = [
        Dataset(name=f"D{i}", df=pd.DataFrame({"x": [0.0, 1.0], "y": [0.0, 1.0]}),
                x_col_name="x", y_col_name="y", subplot_target=i)
        for i in range(rows * cols)
    ]
    project.dataset_group_tree = {"name": "", "children": [{"dataset": ds} for ds in project.datasets]}
    for name, value in attributes.items():
        setattr(project, name, value)
    project.save_project(path)


@pytest.mark.parametrize("tab_rows, tab_cols, file_rows, file_cols", [
    pytest.param(r, c, fr, fc, id=f"tab{r}x{c}-file{fr}x{fc}")
    for r, c in _TAB_GRIDS for fr, fc in _FILE_GRIDS
])
def test_the_grid_of_the_tab_does_not_change_the_opened_file(make_window, tmp_path, tab_rows, tab_cols,
                                                             file_rows, file_cols):
    path = str(tmp_path / "grid.gra")
    _write_grid_project(path, file_rows, file_cols)
    count = file_rows * file_cols
    window = make_window()
    _set_grid(window, tab_rows, tab_cols)

    window._load_project_from_path(path)

    assert (window.subplot_rows_spinbox.value(), window.subplot_cols_spinbox.value()) == (file_rows, file_cols)
    assert [ds.subplot_target for ds in window.project.datasets] == list(range(count))
    assert [s["title"] for s in window.project.all_plot_settings] == [f"T{i}" for i in range(count)]
    assert len(window.canvas.all_axes) == count
    assert window.active_axis_combo.count() == count


@pytest.mark.parametrize("tab_shares", [(False, False), (True, False), (False, True), (True, True)])
@pytest.mark.parametrize("share_x, share_y", [(True, False), (False, True), (True, True), (False, False)])
def test_shared_axes_of_the_tab_do_not_change_the_opened_file(make_window, tmp_path, share_x, share_y, tab_shares):
    path = str(tmp_path / "shared.gra")
    _write_grid_project(path, 2, 2, share_x_axis=share_x, share_y_axis=share_y)
    window = make_window()
    window.share_x_checkbox.setChecked(tab_shares[0])
    window.share_y_checkbox.setChecked(tab_shares[1])

    window._load_project_from_path(path)

    assert (window.project.share_x_axis, window.project.share_y_axis) == (share_x, share_y)
    assert (window.share_x_checkbox.isChecked(), window.share_y_checkbox.isChecked()) == (share_x, share_y)


@pytest.mark.parametrize("tab_is_free, file_mode", [(True, "grid"), (False, "free"), (True, "free")])
def test_the_layout_mode_of_the_tab_does_not_change_the_opened_file(make_window, tmp_path, tab_is_free, file_mode):
    path = str(tmp_path / "mode.gra")
    _write_grid_project(path, 2, 2, layout_mode=file_mode)
    window = make_window()
    window.free_layout_checkbox.setChecked(tab_is_free)

    window._load_project_from_path(path)

    assert window.project.layout_mode == file_mode
    assert [s["title"] for s in window.project.all_plot_settings] == [f"T{i}" for i in range(4)]
    assert [ds.subplot_target for ds in window.project.datasets] == [0, 1, 2, 3]
    assert len(window.canvas.all_axes) == window.active_axis_combo.count() == 4
    assert window.subplot_rows_spinbox.isEnabled() == (file_mode == "grid")


def test_a_file_with_too_few_axis_settings_gets_the_missing_ones(make_window, tmp_path):
    path = str(tmp_path / "short.gra")
    _write_grid_project(path, 2, 2, all_plot_settings=[{"title": "T0"}])
    window = make_window()

    window._load_project_from_path(path)

    assert len(window.project.all_plot_settings) == len(window.canvas.all_axes) == 4
    assert [ds.subplot_target for ds in window.project.datasets] == [0, 1, 2, 3]


# --- どの軸にも、見える範囲に数字の付いた目盛が2つ以上ある ---

def _labelled_ticks(ax, name):
    ax.figure.canvas.draw()
    axis = getattr(ax, f"{name}axis")
    low, high = sorted(getattr(ax, f"get_{name}lim")())
    return [t for t, label in zip(axis.get_ticklocs(), axis.get_ticklabels()) if low <= t <= high and label.get_text()]


@pytest.mark.parametrize("log_settings", [
    pytest.param({}, id="linear"),
    pytest.param({"y_log": True}, id="semilog", marks=_broken("V-43")),
    pytest.param({"x_log": True, "y_log": True}, id="loglog", marks=_broken("V-43")),
])
def test_every_axis_shows_at_least_two_numbers(make_window, log_settings):
    window = make_window()
    _add(window, np.logspace(0, 3, 50), np.logspace(0, 4, 50))
    settings = window.project.all_plot_settings[0]
    settings.update(log_settings)
    window._apply_settings_to_ui_controls(settings)
    window.redraw()

    ax = window.canvas.all_axes[0]
    assert len(_labelled_ticks(ax, "x")) >= 2
    assert len(_labelled_ticks(ax, "y")) >= 2


# --- ピークのラベルは、描かれた自分の線の頂点の近くにある ---

@_broken("V-34")
def test_a_peak_label_sits_next_to_its_own_trace_in_a_stack(make_window, monkeypatch):
    window = make_window()
    traces = [_add(window, X, _peak(3 + 2 * i), name=f"S{i}", waterfall_enabled=True, waterfall_offset_y=2.0)
              for i in range(3)]
    window.redraw()
    monkeypatch.setattr(type(window.dataset_host), "current_dataset", lambda self: traces[2])
    monkeypatch.setattr(peak_operations, "_ask_settings", lambda op, dataset: {
        "peak_type": "上に凸 (Peaks)", "height": 0.5, "distance_x": 1.0, "prominence": None})

    window.peaks.add_peak_labels()

    label = window.project.all_plot_settings[0]["annotations"][-1]
    apex = float(window.canvas.data_to_display(traces[2], 7.0, 1.0)[1])
    axis_height = float(np.ptp(window.canvas.all_axes[0].get_ylim()))
    assert abs(label["xy"][1] - apex) < 0.2 * axis_height


# --- 書式を当てても、データは見えたままで、軸ラベルは自分のもの ---

@_broken("V-65")
def test_a_format_template_keeps_the_data_visible_and_the_labels(make_window, monkeypatch, tmp_path):
    template = str(tmp_path / "uvvis.graphica-style")
    source = make_window()
    _add(source, X * 30 + 300, _peak(5))
    settings = source.project.all_plot_settings[0]
    settings.update(x_autoscale=False, x_min=300.0, x_max=600.0, x_label="Wavelength / nm")
    source._apply_settings_to_ui_controls(settings)
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (template, ""))
    source._on_save_plot_template()

    target = make_window()
    _add(target, X * 20 + 25, _peak(5))
    settings = target.project.all_plot_settings[0]
    settings["x_label"] = "Temp / °C"
    target._apply_settings_to_ui_controls(settings)
    monkeypatch.setattr(dialog_dirs, "get_open_file_name", lambda *a, **k: (template, ""))
    target._on_load_plot_template()

    ax = target.canvas.all_axes[0]
    low, high = ax.get_xlim()
    drawn_x = ax.lines[0].get_xdata()
    assert np.mean((drawn_x >= low) & (drawn_x <= high)) > 0.9
    assert target.project.all_plot_settings[0]["x_label"] == "Temp / °C"


# --- 行の並びや X の単位を変えても、結果は対応する値になる ---

@_broken("V-31")
def test_peak_quantification_does_not_depend_on_the_row_order():
    settings = {"height": 0.5, "distance_x": 0.01, "prominence": None}
    ascending = calculate_peak_quantification(X, _peak(5), "上に凸 (Peaks)", settings)
    descending = calculate_peak_quantification(X[::-1], _peak(5)[::-1], "上に凸 (Peaks)", settings)
    for key in ("fwhm", "area", "centroid"):
        np.testing.assert_allclose(descending[key], ascending[key], rtol=1e-9, err_msg=key)


@pytest.mark.parametrize("seconds_per_unit", [1, 60, pytest.param(3600, marks=_broken("V-22"))])
def test_an_exponential_decay_is_found_in_any_time_unit(seconds_per_unit):
    label = next(m.menu_label for m in BUILTIN_FIT_MODELS if m.model_id == "exponential")
    result = calculate_curve_fit(X * seconds_per_unit, 3 * np.exp(-X / 2), label)
    np.testing.assert_allclose(result["popt"], [3, -0.5 / seconds_per_unit], rtol=1e-3)
