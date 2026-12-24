"""gui/datasets/peaks.py(ピーク検出と自動ラベル)のテスト。"""
import numpy as np
import pandas as pd
import pytest

import graphica.gui.datasets.operations.peaks as peaks_module
from graphica.core.dataset import Dataset
from graphica.gui.dialogs import PeakSettingsDialog
from tests.test_dataset_mixin import (
    _add_and_select_dataset, _make_isolated_plotter_app, _patch_info_capture, _patch_warning_capture,
)


def _patch_peak_dialog(monkeypatch, settings_dict):
    """PeakSettingsDialog.get_peak_settings (staticmethod) をフェイクに差し替える(None=キャンセル)"""
    monkeypatch.setattr(
        PeakSettingsDialog, "get_peak_settings",
        staticmethod(lambda *a, **k: settings_dict)
    )


# =============================================================================
# ピーク検出 (PeakController.find_peaks)
# =============================================================================

def _make_peaky_dataset(name="peaky"):
    x = np.linspace(0, 10, 100)
    y = np.sin(x) * 10
    df = pd.DataFrame({'x': x, 'y': y})
    return Dataset(name=name, df=df, x_col_name='x', y_col_name='y')


def test_find_peaks_no_current_dataset_does_nothing(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    before_count = len(window.project.datasets)
    window.peaks.find_peaks()
    assert len(window.project.datasets) == before_count


def test_find_peaks_too_few_points_warns(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    df = pd.DataFrame({'x': [0, 1], 'y': [0.0, 1.0]})
    ds = Dataset(name="d0", df=df, x_col_name='x', y_col_name='y')
    _add_and_select_dataset(window, ds)
    warnings = _patch_warning_capture(monkeypatch)

    window.peaks.find_peaks()

    assert len(warnings) == 1


def test_find_peaks_dialog_cancelled_adds_nothing(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(monkeypatch, None)
    before_count = len(window.project.datasets)

    window.peaks.find_peaks()

    assert len(window.project.datasets) == before_count


def test_find_peaks_calculation_error_warns(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "上に凸 (Peaks)", "height": 0.0, "distance_x": 1.0, "prominence": None}
    )

    def raiser(*a, **k):
        raise ValueError("bad settings")

    monkeypatch.setattr(peaks_module, "calculate_peak_quantification", raiser)
    warnings = _patch_warning_capture(monkeypatch)

    window.peaks.find_peaks()

    assert len(warnings) == 1


def test_find_peaks_no_peaks_found_shows_info(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "上に凸 (Peaks)", "height": 1000.0, "distance_x": 1.0, "prominence": None}
    )
    info_calls = _patch_info_capture(monkeypatch)
    before_count = len(window.project.datasets)

    window.peaks.find_peaks()

    assert len(info_calls) == 1
    assert len(window.project.datasets) == before_count


def test_find_peaks_success_upward_adds_dataset_with_expected_style(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "上に凸 (Peaks)", "height": 0.0, "distance_x": 1.0, "prominence": None}
    )
    before_count = len(window.project.datasets)

    window.peaks.find_peaks()

    assert len(window.project.datasets) == before_count + 1
    new_ds = window.project.datasets[-1]
    assert new_ds.marker == 'v'
    assert new_ds.color == 'red'
    assert len(new_ds.df) > 0
    assert window.peaks.result_dialog is not None


def test_find_peaks_result_table_includes_quantification_columns(tmp_path, monkeypatch):
    """項目C-411: 結果ダイアログのCSV用DataFrameにFWHM/面積/重心の列が追加されていること。"""
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "上に凸 (Peaks)", "height": 0.0, "distance_x": 1.0, "prominence": None}
    )

    window.peaks.find_peaks()

    csv_data = window.peaks.result_dialog.csv_data
    assert list(csv_data.columns) == ['X座標', 'Y座標', 'FWHM', '面積', '重心X']
    assert len(csv_data) > 0
    assert (csv_data['FWHM'] > 0).all()
    assert (csv_data['面積'] > 0).all()


def test_find_peaks_success_downward_uses_valley_style(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "下に凸 (Valleys)", "height": 0.0, "distance_x": 1.0, "prominence": None}
    )

    window.peaks.find_peaks()

    new_ds = window.project.datasets[-1]
    assert new_ds.marker == '^'
    assert new_ds.color == 'blue'


def test_find_peaks_replaces_previous_result_dialog(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "上に凸 (Peaks)", "height": 0.0, "distance_x": 1.0, "prominence": None}
    )

    window.peaks.find_peaks()
    first = window.peaks.result_dialog
    window.peaks.find_peaks()
    second = window.peaks.result_dialog

    assert second is not first
    second.close()


# =============================================================================
# ピーク位置への自動ラベル (PeakController.add_peak_labels)
# =============================================================================

def test_add_smart_peak_labels_no_current_dataset_does_nothing(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    window.peaks.add_peak_labels()  # 例外にならないこと
    assert window.undo_stack.count() == 0


def test_add_smart_peak_labels_too_few_points_warns(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    df = pd.DataFrame({'x': [0, 1], 'y': [0.0, 1.0]})
    ds = Dataset(name="d0", df=df, x_col_name='x', y_col_name='y')
    _add_and_select_dataset(window, ds)
    warnings = _patch_warning_capture(monkeypatch)

    window.peaks.add_peak_labels()

    assert len(warnings) == 1


def test_add_smart_peak_labels_dialog_cancelled_adds_nothing(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(monkeypatch, None)

    window.peaks.add_peak_labels()

    assert window.project.all_plot_settings[ds.subplot_target].get('annotations', []) == []


def test_add_smart_peak_labels_calculation_error_warns(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "上に凸 (Peaks)", "height": 0.0, "distance_x": 1.0, "prominence": None}
    )

    def raiser(*a, **k):
        raise ValueError("bad settings")

    monkeypatch.setattr(peaks_module, "calculate_peaks", raiser)
    warnings = _patch_warning_capture(monkeypatch)

    window.peaks.add_peak_labels()

    assert len(warnings) == 1


def test_add_smart_peak_labels_no_peaks_found_shows_info(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "上に凸 (Peaks)", "height": 1000.0, "distance_x": 1.0, "prominence": None}
    )
    info_calls = _patch_info_capture(monkeypatch)

    window.peaks.add_peak_labels()

    assert len(info_calls) == 1
    assert window.project.all_plot_settings[ds.subplot_target].get('annotations', []) == []


def test_add_smart_peak_labels_adds_one_annotation_per_peak(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "上に凸 (Peaks)", "height": 0.0, "distance_x": 1.0, "prominence": None}
    )

    window.peaks.add_peak_labels()

    annotations = window.project.all_plot_settings[ds.subplot_target]['annotations']
    assert len(annotations) > 0
    assert all(a['type'] == 'text' for a in annotations)
    # sin(x)*10のピークはX昇順に単調増加するはずで、テキストはX値の文字列表現
    x_values = [float(a['text']) for a in annotations]
    assert x_values == sorted(x_values)


def test_add_smart_peak_labels_is_undoable_as_single_macro(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_peaky_dataset()
    _add_and_select_dataset(window, ds)
    _patch_peak_dialog(
        monkeypatch,
        {"peak_type": "上に凸 (Peaks)", "height": 0.0, "distance_x": 1.0, "prominence": None}
    )
    before_count = window.undo_stack.count()

    window.peaks.add_peak_labels()

    assert len(window.project.all_plot_settings[ds.subplot_target]['annotations']) > 1
    assert window.undo_stack.count() == before_count + 1  # 1回のUndo単位にまとまる

    window.undo_stack.undo()
    assert window.project.all_plot_settings[ds.subplot_target].get('annotations', []) == []


# --- ラベルは、描かれた自分の線の頂点のすぐ上 (V-34) ---

_SETTINGS = {"peak_type": "上に凸 (Peaks)", "height": 0.5, "distance_x": 0.5, "prominence": None}
_X = np.linspace(100.0, 101.0, 501)


def _label_over_its_apex(tmp_path, monkeypatch, height=1.0, axis=None, settings=None, **attributes):
    """頂点が x=100.5・y=height のデータにラベルを付け、(ラベルの文字, 頂点から上への画面での離れ具合) を返す。"""
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    y = height * np.exp(-(_X - 100.5) ** 2 / 0.001)
    for name in ("手前", "自分"):
        # 第2Y軸のときは、左の軸の目盛を大きく変えておく
        scale = 0.01 if name == "手前" and "use_secondary_y" in attributes else 1
        ds = Dataset(name=name, df=pd.DataFrame({"x": _X, "y": (y + 1e-3 * height) * scale}), x_col_name="x", y_col_name="y")
        for key, value in (attributes if name == "自分" or "waterfall_enabled" in attributes else {}).items():
            setattr(ds, key, value)
        _add_and_select_dataset(window, ds)
    window.project.all_plot_settings[0].update(axis or {})
    window.redraw()
    _patch_peak_dialog(monkeypatch, {**_SETTINGS, "height": 0.5 * height, **(settings or {})})

    window.peaks.add_peak_labels()

    label, = window.project.all_plot_settings[0]["annotations"]
    canvas = window.canvas
    ax = canvas.all_axes[0]
    own = canvas.all_secondary_axes[0] if ds.use_secondary_y else ax
    apex = own.transData.transform(canvas.data_to_display(ds, 100.5, height * 1.001))
    x, y = ax.transData.transform(label["xy"])
    assert abs(x - apex[0]) < 1
    return label["text"], (y - apex[1]) / ax.bbox.height


@pytest.mark.parametrize("case", [
    {},
    {"waterfall_enabled": True, "waterfall_offset_x": 0.1, "waterfall_offset_y": 2.0},
    {"waterfall_enabled": True, "waterfall_offset_y": 2.0, "waterfall_depth_shrink_enabled": True},
    {"use_secondary_y": True, "height": 1000.0},
    {"axis": {"y_log": True}, "height": 1000.0},
    {"axis": {"y_invert": True}},
], ids=["plain", "stack", "shrunk stack", "second y axis", "log y", "inverted y"])
def test_a_peak_label_is_just_above_the_drawn_apex(tmp_path, monkeypatch, case):
    text, rise = _label_over_its_apex(tmp_path, monkeypatch, **case)
    assert text == "100.5"
    assert 0.02 < rise < 0.1


@pytest.mark.parametrize("digits, expected", [(None, "100.5"), (2, "100.50"), (4, "100.5000")])
def test_the_number_of_decimals_of_a_peak_label_can_be_chosen(tmp_path, monkeypatch, digits, expected):
    text, _rise = _label_over_its_apex(tmp_path, monkeypatch, settings={"label_decimals": digits})
    assert text == expected


def test_only_the_label_command_asks_for_decimals(qapp):
    dialog = PeakSettingsDialog(for_labels=True)
    assert dialog.get_settings()["label_decimals"] is None
    dialog.label_decimals_spinbox.setValue(4)
    assert dialog.get_settings()["label_decimals"] == 4
    assert "label_decimals" not in PeakSettingsDialog().get_settings()


def test_the_result_does_not_depend_on_the_direction_of_the_rows(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    x = np.linspace(4000, 400, 3601)
    df = pd.DataFrame({"x": x, "y": np.exp(-((x - 1700) / 20) ** 2 / 2)})
    _add_and_select_dataset(window, Dataset(name="IR", df=df, x_col_name="x", y_col_name="y"))
    _patch_peak_dialog(monkeypatch, {**_SETTINGS, "height": 0.5})

    window.peaks.find_peaks()

    row, = window.peaks.result_dialog.csv_data.to_dict("records")
    assert row["X座標"] == pytest.approx(1700)
    assert row["FWHM"] == pytest.approx(20 * 2.3548, rel=1e-3)
    assert row["面積"] == pytest.approx(20 * 2.5066, rel=1e-3)


@pytest.mark.parametrize("spacing, marks", [(6.0, 0), (2.2, 2)])
def test_overlapping_peaks_are_marked_and_point_to_the_multi_peak_fit(tmp_path, monkeypatch, spacing, marks):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    x = np.linspace(0, 20, 2001)
    df = pd.DataFrame({"x": x, "y": sum(np.exp(-((x - c) / 0.5) ** 2 / 2) for c in (8, 8 + spacing))})
    _add_and_select_dataset(window, Dataset(name="d", df=df, x_col_name="x", y_col_name="y"))
    _patch_peak_dialog(monkeypatch, _SETTINGS)

    window.peaks.find_peaks()

    dialog = window.peaks.result_dialog
    text = dialog.text_edit.toPlainText()
    assert ("多峰フィット" in text) == bool(marks)
    assert sum(line.startswith("*") and "\t" in line for line in text.splitlines()) == marks
    assert (dialog.csv_data["重なり"].tolist() == ["*", "*"]) if marks else ("重なり" not in dialog.csv_data)
