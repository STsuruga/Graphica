"""ピーク・積分・前処理の値を、式で分かる正解と比べる。

期待値は、アプリの今の出力から作らない。
"""
import re

import numpy as np
import pandas as pd
import pytest

from graphica.core.analysis import (
    calculate_baseline_als, calculate_cross_correlation_alignment, calculate_curve_fit, calculate_interval_integral,
    calculate_interval_integral_of_each_sweep, calculate_peak_quantification, calculate_savgol,
)
from graphica.core.dataset import Dataset
from graphica.core.fit_quality import fit_problems
from graphica.core.grid_data import compute_z_grid
from graphica.core.local_polynomial import fit_in_windows
from graphica.gui.canvas import MplCanvas
from graphica.gui.dialogs import (
    BaselineCorrectionDialog, CumulativeIntegralDialog, IntervalIntegralDialog, PeakSettingsDialog, SavGolDialog,
)
from tests.test_dataset_mixin import _add_and_select_dataset, _make_isolated_plotter_app, _patch_warning_capture

PEAKS = "上に凸 (Peaks)"
FWHM = 2 * np.sqrt(2 * np.log(2))  # 半値全幅 / σ
AREA = np.sqrt(2 * np.pi)          # 面積 / (高さ × σ)
# サイクリックボルタンメトリーのような、行って帰る X
SWEEP = np.concatenate([np.linspace(-1, 1, 501), np.linspace(1, -1, 501)])
OUT, BACK = slice(0, 501), slice(501, None)


def _gauss(x, center, height=1.0, sigma=0.5):
    return height * np.exp(-(x - center) ** 2 / (2 * sigma ** 2))


def _quantify(x, y, **settings):
    return calculate_peak_quantification(x, y, PEAKS, {"height": None, "distance_x": 0.01, "prominence": None, **settings})


# --- ピークの幅・面積・重心 (V-31) ---

@pytest.mark.parametrize("order", ["descending", "shuffled"])
def test_peak_values_do_not_depend_on_the_order_of_the_rows(order):
    x = np.linspace(0, 10, 1001)
    rows = np.arange(1001)[::-1] if order == "descending" else np.random.default_rng(0).permutation(1001)
    result = _quantify(x[rows], _gauss(x, 5, 3, 0.4)[rows], prominence=0.5)
    np.testing.assert_allclose(result["peak_x"], [5])
    np.testing.assert_allclose(result["fwhm"], [0.4 * FWHM], rtol=1e-3)
    np.testing.assert_allclose(result["area"], [3 * 0.4 * AREA], rtol=1e-3)
    np.testing.assert_allclose(result["centroid"], [5], rtol=1e-3)


def test_peaks_of_a_sweep_that_comes_back_are_measured_on_both_ways():
    y = np.concatenate([_gauss(SWEEP[OUT], 0.2, 1, 0.1), _gauss(SWEEP[BACK], -0.1, 2, 0.1)])
    result = _quantify(SWEEP, y, prominence=0.3)
    np.testing.assert_allclose(result["peak_x"], [0.2, -0.1], atol=1e-9)
    np.testing.assert_allclose(result["fwhm"], [0.1 * FWHM] * 2, rtol=1e-2)
    np.testing.assert_allclose(result["area"], [0.1 * AREA, 0.2 * AREA], rtol=1e-2)
    np.testing.assert_allclose(result["centroid"], [0.2, -0.1], atol=1e-3)


# --- 重なったピークの面積 (V-32) ---

HEIGHTS, SIGMA = np.array([10.0, 6.0, 8.0]), 0.5


def _three_peaks(spacing, noise=0.0):
    x = np.linspace(0, 20, 2001)
    y = sum(_gauss(x, 10 + (i - 1) * spacing, h, SIGMA) for i, h in enumerate(HEIGHTS))
    return x, y + np.random.default_rng(1).normal(0, noise, len(x))


@pytest.mark.parametrize("noise", [0.0, 0.1])
@pytest.mark.parametrize("spacing, tolerance", [(4.0, 0.05), (2.5, 0.05), (2.0, 0.10)])
def test_the_area_of_a_peak_does_not_include_its_neighbours(spacing, tolerance, noise):
    result = _quantify(*_three_peaks(spacing, noise), prominence=1.0, distance_x=1.0)
    np.testing.assert_allclose(result["area"], HEIGHTS * SIGMA * AREA, rtol=tolerance)


# --- ピーク検出の既定の設定 (V-33) ---

NMR = [1.20, 1.22, 1.25, 2.30, 2.33, 3.70, 3.72, 7.20, 7.25, 7.40]


@pytest.mark.parametrize("x, centers, sigma", [
    pytest.param(np.linspace(0, 10, 20001), NMR, 0.003, id="ppm"),
    pytest.param(np.linspace(-0.5, 0.5, 1001), [-0.2, 0.1, 0.3], 0.03, id="V"),
    pytest.param(np.linspace(300, 310, 20001), [302.1, 302.6, 303.1, 303.6, 305], 0.01, id="m/z"),
    pytest.param(np.linspace(200, 800, 601), [300, 340, 500], 8, id="nm"),
    pytest.param(np.linspace(0, 1e-6, 1001), [2e-7, 5e-7], 2e-8, id="m"),
])
def test_the_default_settings_find_every_peak(tmp_path, monkeypatch, x, centers, sigma):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    y = sum(_gauss(x, center, 1, sigma) for center in centers)
    _add_and_select_dataset(window, Dataset(name="d", df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y"))
    monkeypatch.setattr(PeakSettingsDialog, "exec", lambda self: PeakSettingsDialog.DialogCode.Accepted)
    window.peaks.find_peaks()
    np.testing.assert_allclose(np.sort(window.project.datasets[-1].x_data), centers, atol=2 * (x[1] - x[0]))


# --- 区間の積分 (V-35) ---

@pytest.mark.parametrize("method", ["trapezoid", "simpson"])
@pytest.mark.parametrize("function, x_range, expected", [
    (np.ones_like, (2.4, 7.6), 5.2),
    (lambda x: x, (2.4, 7.6), 26.0),
    (np.ones_like, (2.2, 2.8), 0.6),
])
def test_an_integral_covers_the_whole_range(method, function, x_range, expected):
    x = np.arange(11.0)
    result = calculate_interval_integral(x, function(x), x_range, method=method)
    np.testing.assert_allclose(result["integral"], expected)


# --- 行って帰るデータの平滑化とベースライン (V-36) ---

def _run(tmp_path, monkeypatch, dialog, operation, x, y, choose):
    """画面の操作を、設定の窓を choose(窓) で埋めて行い、足されたデータセットを返す。"""
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    _add_and_select_dataset(window, Dataset(name="d", df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y"))
    monkeypatch.setattr(dialog, "exec", lambda self: choose(self) or dialog.DialogCode.Accepted)
    getattr(window.processing, operation)()
    return window.project.datasets[1:]


@pytest.mark.parametrize("mode, expected", [
    (SavGolDialog.MODE_SMOOTH, [1 + SWEEP[OUT], -2 + SWEEP[BACK] ** 2]),
    (SavGolDialog.MODE_DERIV1, [np.ones(501), 2 * SWEEP[BACK]]),
])
def test_smoothing_keeps_the_two_ways_apart(tmp_path, monkeypatch, mode, expected):
    y = np.concatenate([1 + SWEEP[OUT], -2 + SWEEP[BACK] ** 2])
    result, = _run(tmp_path, monkeypatch, SavGolDialog, "savgol_smooth", SWEEP, y,
                   lambda dialog: dialog.mode_combo.setCurrentText(mode))
    np.testing.assert_allclose(result.x_data, SWEEP)
    np.testing.assert_allclose(result.y_data, np.concatenate(expected), atol=1e-9)


def _baseline_choice(method, degree=1, anchors="-1, 0, 1"):
    def choose(dialog):
        dialog.method_combo.setCurrentText(method)
        dialog.poly_degree_spinbox.setValue(degree)
        dialog.manual_anchor_edit.setPlainText(anchors)
        dialog.add_baseline_checkbox.setChecked(True)
    return choose


@pytest.mark.parametrize("method", BaselineCorrectionDialog.METHODS)
def test_each_way_gets_its_own_baseline(tmp_path, monkeypatch, method):
    background = np.concatenate([1 + 0.2 * SWEEP[OUT], -1 + 0.2 * SWEEP[BACK]])
    corrected, baseline = _run(tmp_path, monkeypatch, BaselineCorrectionDialog, "baseline_correction",
                               SWEEP, background, _baseline_choice(method))
    np.testing.assert_allclose(baseline.x_data, SWEEP)
    np.testing.assert_allclose(baseline.y_data, background, atol=1e-5)
    np.testing.assert_allclose(corrected.y_data, 0, atol=1e-5)


@pytest.mark.parametrize("method", [BaselineCorrectionDialog.METHOD_ALS, BaselineCorrectionDialog.METHOD_POLYNOMIAL,
                                    BaselineCorrectionDialog.METHOD_RUBBERBAND])
@pytest.mark.parametrize("sign", [1, -1])
def test_the_returning_peak_of_a_voltammogram_is_kept(tmp_path, monkeypatch, method, sign):
    background = np.concatenate([2 + 1.5 * SWEEP[OUT], -2 + 1.5 * SWEEP[BACK]])
    peaks = np.concatenate([_gauss(SWEEP[OUT], 0.2, 8, 0.05), -_gauss(SWEEP[BACK], 0.1, 7, 0.05)])
    corrected, _baseline = _run(tmp_path, monkeypatch, BaselineCorrectionDialog, "baseline_correction",
                                SWEEP, sign * (background + peaks), _baseline_choice(method))
    np.testing.assert_allclose(corrected.y_data, sign * peaks, atol=0.35)


def test_the_message_says_which_part_of_a_sweep_failed(tmp_path, monkeypatch):
    x = np.concatenate([np.linspace(0, 1, 300), np.linspace(1, -1, 501)])
    warnings = _patch_warning_capture(monkeypatch)
    manual = next(method for method in BaselineCorrectionDialog.METHODS if "手動" in method)
    added = _run(tmp_path, monkeypatch, BaselineCorrectionDialog, "baseline_correction", x, x, _baseline_choice(manual))
    assert added == []
    assert "1 番目の部分" in str(warnings) and "アンカー点" in str(warnings)


@pytest.mark.parametrize("method", ["cubic_spline", "moving_average", "median", "gaussian"])
def test_a_smoothed_line_follows_the_sweep(method):
    x = SWEEP + np.concatenate([np.zeros(501), np.full(501, 1e-4)])  # 行きと帰りで X が少しずれていても混ぜない
    y = np.concatenate([1 + SWEEP[OUT], -2 + SWEEP[BACK] ** 2])
    dataset = Dataset(name="d", df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y",
                      smoothing=True, smoothing_method=method)
    canvas = MplCanvas()
    canvas.redraw_all([dataset], 1, 1, [{}])
    drawn_x, drawn_y = dataset.artist.get_data()
    turn = int(np.argmax(drawn_x))
    assert np.all(np.diff(drawn_x[:turn + 1]) >= 0) and np.all(np.diff(drawn_x[turn + 1:]) <= 0)
    inside = slice(20, -20)
    np.testing.assert_allclose(drawn_y[:turn][inside], 1 + drawn_x[:turn][inside], atol=1e-2)
    np.testing.assert_allclose(drawn_y[turn + 2:][inside], -2 + drawn_x[turn + 2:][inside] ** 2, atol=1e-2)


# --- 行って帰るデータの積分・位置合わせ・フィット (V-38) ---

TWO_LEVELS = np.concatenate([np.full(501, 3.0), np.full(501, -1.0)])


def _integrate(tmp_path, monkeypatch, x, y, low, high, method):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    _add_and_select_dataset(window, Dataset(name="d", df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y"))

    def choose(dialog):
        dialog.method_combo.setCurrentText(method)
        dialog.range_min_spinbox.setValue(low)
        dialog.range_max_spinbox.setValue(high)
        return dialog.DialogCode.Accepted
    monkeypatch.setattr(IntervalIntegralDialog, "exec", choose)
    window.processing.interval_integral()
    return window.processing.integral_result_dialog


@pytest.mark.parametrize("method", IntervalIntegralDialog.METHODS)
def test_each_way_of_a_sweep_is_integrated_separately(tmp_path, monkeypatch, method):
    result = _integrate(tmp_path, monkeypatch, SWEEP, TWO_LEVELS, -0.5, 0.501, method)
    text = result.text_edit.toPlainText()
    values = [float(value) for value in re.findall(r"積分値 = +(\S+)", text)]
    np.testing.assert_allclose(values, [3 * 1.001, -1.001], rtol=1e-6)
    assert "1: X -1 → 1" in text and "2: X 1 → -1" in text
    assert list(result.csv_data["折り返し"].unique()) == [1, 2]


def test_a_part_that_does_not_reach_the_range_is_not_integrated(tmp_path, monkeypatch):
    # 0 から始まる CV: 0 → 1 → -1 → 0
    x = np.concatenate([np.linspace(0, 1, 251), np.linspace(1, -1, 501), np.linspace(-1, 0, 251)])
    text = _integrate(tmp_path, monkeypatch, x, np.ones(len(x)), -0.5, 0.5, "Simpson則").text_edit.toPlainText()
    assert text.count("計算していません") == 2 and len(re.findall("積分値 =", text)) == 1


def test_no_part_reaches_the_whole_range():
    x = np.concatenate([np.linspace(0, 0.6, 50), np.linspace(0.6, 0.3, 50), np.linspace(0.3, 1, 50)])
    with pytest.raises(ValueError, match="全部を通っている部分"):
        calculate_interval_integral_of_each_sweep(x, x, (0.1, 0.9))


@pytest.mark.parametrize("method", CumulativeIntegralDialog.METHODS)
def test_the_cumulative_integral_keeps_the_two_ways_apart(tmp_path, monkeypatch, method):
    result, = _run(tmp_path, monkeypatch, CumulativeIntegralDialog, "cumulative_integral", SWEEP, TWO_LEVELS,
                   lambda dialog: dialog.method_combo.setCurrentText(method))
    np.testing.assert_allclose(result.x_data, SWEEP)
    np.testing.assert_allclose(result.y_data, TWO_LEVELS * (SWEEP + 1), atol=1e-9)


def _voltammogram(x, turn):
    return np.concatenate([2 + _gauss(x[:turn], 0.2, 8, 0.06), -2 - _gauss(x[turn:], 0.1, 7, 0.06)])


@pytest.mark.parametrize("points", [501, 350])
def test_sweeps_are_aligned_way_by_way(points):
    other = np.concatenate([np.linspace(-0.9, 1, points), np.linspace(1, -0.9, points)])
    result = calculate_cross_correlation_alignment(SWEEP, _voltammogram(SWEEP, 501), other, _voltammogram(other + 0.05, points))
    assert result["shift"] == pytest.approx(0.05, abs=0.001)


def test_a_single_scan_is_aligned_with_the_same_way_of_a_sweep():
    down = np.linspace(1, -1, 401)
    result = calculate_cross_correlation_alignment(SWEEP, _voltammogram(SWEEP, 501), down, -_gauss(down + 0.05, 0.1, 7, 0.06))
    assert result["shift"] == pytest.approx(0.05, abs=0.001)


@pytest.mark.parametrize("back_shift, warned", [(0.0, False), (0.02, False), (-4.0, True)])
def test_a_fit_through_two_different_ways_is_reported(back_shift, warned):
    noise = np.random.default_rng(0).normal(0, 0.05, len(SWEEP))
    y = 3 * SWEEP + 2 + np.where(np.arange(len(SWEEP)) < 501, 0, back_shift) + noise
    fit = calculate_curve_fit(SWEEP, y, "線形 (y = ax + b)")
    assert ("mixed_sweeps" in fit["problems"]) == warned
    assert any("往復" in reason for reason in fit_problems(fit)) == warned


# --- 残りの処理 (V-37) ---

@pytest.mark.parametrize("deriv, truth", [(0, lambda x: x ** 2), (1, lambda x: 2 * x), (2, lambda x: np.full_like(x, 2))])
def test_smoothing_and_derivatives_use_the_real_spacing(deriv, truth):
    x = np.concatenate([np.linspace(0, 5, 400), np.linspace(5.1, 10, 50)])
    _x, result = calculate_savgol(x, x ** 2, 7, 2, deriv)
    np.testing.assert_allclose(result, truth(x), atol=1e-6)


@pytest.mark.parametrize("deriv", [0, 1, 2])
def test_the_two_ways_of_smoothing_agree_on_even_spacing(deriv):
    x, y = np.linspace(3, 9, 300), np.random.default_rng(0).normal(size=300)
    _x, usual = calculate_savgol(x, y, 21, 3, deriv)
    np.testing.assert_allclose(fit_in_windows(x, y, 21, 3, deriv), usual, atol=1e-10 * np.max(np.abs(usual)))


def test_smoothing_with_repeated_x():
    x = np.repeat(np.arange(30.0), 4)
    _x, smooth = calculate_savgol(x, 2 * x, 5, 2)
    np.testing.assert_allclose(smooth, 2 * x, atol=1e-9)
    with pytest.raises(ValueError, match="X が同じ点"):
        calculate_savgol(x, 2 * x, 3, 1, 1)


@pytest.mark.parametrize("offset", [0, 5, 100])
def test_alignment_ignores_a_constant_offset(offset):
    a, b = np.linspace(0, 10, 1001), np.linspace(2, 12, 501)
    result = calculate_cross_correlation_alignment(a, _gauss(a, 4) + offset, b, _gauss(b, 4.5) + offset)
    assert result["shift"] == pytest.approx(-0.5, abs=0.002)


def _spectrum(x):
    return 3 + _gauss(x, 2, 5, 0.3) + _gauss(x, 4, 8, 0.3) + _gauss(x, 4.9, 3, 0.3) + _gauss(x, 7.5, 10, 0.2)


@pytest.mark.parametrize("measured", [(0, 10), (1, 9), (3, 6), (0.5, 3)])
def test_alignment_with_another_measured_range(measured):
    a, b = np.linspace(0, 10, 1001), np.linspace(*measured, 333)
    result = calculate_cross_correlation_alignment(a, _spectrum(a), b, 2 * _spectrum(b + 0.373))
    assert result["shift"] == pytest.approx(0.373, abs=0.005)


def test_alignment_is_finer_than_the_points():
    x = np.linspace(0, 10, 101)
    result = calculate_cross_correlation_alignment(x, _gauss(x, 5), x, _gauss(x, 5.037))
    assert result["shift"] == pytest.approx(-0.037, abs=0.002)


def test_a_flat_line_cannot_be_aligned():
    x = np.linspace(0, 10, 101)
    with pytest.raises(ValueError, match="一定"):
        calculate_cross_correlation_alignment(x, _gauss(x, 5), x, np.full(101, 3.0))


@pytest.mark.parametrize("points", [200, 1000, 5000, 50000])
def test_the_default_baseline_does_not_eat_the_peak_of_finer_data(tmp_path, monkeypatch, points):
    x = np.linspace(0, 100, points)
    corrected, = _run(tmp_path, monkeypatch, BaselineCorrectionDialog, "baseline_correction",
                      x, 5 + 0.05 * x + _gauss(x, 50, 10, 3), lambda dialog: None)
    np.testing.assert_allclose(corrected.y_data, _gauss(x, 50, 10, 3), atol=0.2)


def test_a_smoother_baseline_is_solved_the_same_way():
    x = np.linspace(0, 100, 1000)
    y = 5 + 0.05 * x + _gauss(x, 50, 10, 3)
    _x, below, _corrected = calculate_baseline_als(x, y, lam=0.999e9)
    _x, above, _corrected = calculate_baseline_als(x, y, lam=1.001e9)
    np.testing.assert_allclose(above, below, atol=1e-3)


def _map_columns(columns, rows):
    x, y = np.meshgrid(np.arange(float(columns)), np.arange(float(rows)))
    return x.ravel(), y.ravel(), np.random.default_rng(0).uniform(0, 200, x.size)


def _map_drawn_after_switching_on(tmp_path, monkeypatch, frame):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    _add_and_select_dataset(window, Dataset(name="d", df=frame, x_col_name="x", y_col_name="y"))
    window.data_2d_checkbox.setChecked(True)
    return window, window.project.datasets[0]


@pytest.mark.parametrize("columns, rows", [(21, 11), (30, 17)])
@pytest.mark.parametrize("missing", ["empty cell", "no row"])
def test_one_missing_point_leaves_the_rest_of_a_map_alone(tmp_path, monkeypatch, columns, rows, missing):
    x, y, z = _map_columns(columns, rows)
    z[5] = np.nan
    frame = pd.DataFrame({"x": x, "y": y, "z": z})
    window, dataset = _map_drawn_after_switching_on(tmp_path, monkeypatch, frame.dropna() if missing == "no row" else frame)
    np.testing.assert_array_equal(dataset.z_grid["z_grid"], z.reshape(rows, columns))
    window.undo_stack.undo()
    assert (dataset.data_kind, dataset.grid_keep_gaps) == ("1d", False)


def test_scattered_points_are_still_interpolated(tmp_path, monkeypatch):
    x, y, z = np.random.default_rng(0).uniform(0, 1, (3, 200))
    _window, dataset = _map_drawn_after_switching_on(tmp_path, monkeypatch, pd.DataFrame({"x": x, "y": y, "z": z}))
    assert not dataset.z_grid["is_regular"]


def test_a_saved_map_with_a_missing_point_keeps_its_look():
    x, y, z = _map_columns(21, 11)
    z[5] = np.nan
    saved = Dataset(name="d", df=pd.DataFrame({"x": x, "y": y, "z": z}), x_col_name="x", y_col_name="y",
                    z_col_name="z", data_kind="2d_grid").to_dict()
    del saved["grid_keep_gaps"]
    grid = Dataset.from_dict(saved).z_grid
    np.testing.assert_array_equal(grid["z_grid"], compute_z_grid(x, y, z)["z_grid"])
    assert not grid["is_regular"]
