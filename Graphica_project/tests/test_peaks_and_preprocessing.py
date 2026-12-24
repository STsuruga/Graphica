"""ピーク・積分・前処理の値を、式で分かる正解と比べる。

期待値は、アプリの今の出力から作らない。まだ合わないものには、直す項目の番号を付けた xfail(strict) を置く。
"""
import numpy as np
import pandas as pd
import pytest

from graphica.core.analysis import (
    calculate_baseline_polynomial, calculate_baseline_rubberband, calculate_cross_correlation_alignment,
    calculate_interval_integral, calculate_peak_quantification, calculate_savgol,
)
from graphica.core.dataset import Dataset
from graphica.core.grid_data import compute_z_grid
from graphica.gui.dialogs import BaselineCorrectionDialog, PeakSettingsDialog
from tests.test_dataset_mixin import _add_and_select_dataset, _make_isolated_plotter_app

PEAKS = "上に凸 (Peaks)"
FWHM = 2 * np.sqrt(2 * np.log(2))  # 半値全幅 / σ
AREA = np.sqrt(2 * np.pi)          # 面積 / (高さ × σ)
# サイクリックボルタンメトリーのような、行って帰る X
SWEEP = np.concatenate([np.linspace(-1, 1, 501), np.linspace(1, -1, 501)])
OUT, BACK = slice(0, 501), slice(501, None)


def _broken(reason):
    return pytest.mark.xfail(strict=True, reason=reason)


def _gauss(x, center, height=1.0, sigma=0.5):
    return height * np.exp(-(x - center) ** 2 / (2 * sigma ** 2))


def _quantify(x, y, **settings):
    return calculate_peak_quantification(x, y, PEAKS, {"height": None, "distance_x": 0.01, "prominence": None, **settings})


# --- ピークの幅・面積・重心 (V-31) ---

@_broken("V-31")
@pytest.mark.parametrize("order", ["descending", "shuffled"])
def test_peak_values_do_not_depend_on_the_order_of_the_rows(order):
    x = np.linspace(0, 10, 1001)
    rows = np.arange(1001)[::-1] if order == "descending" else np.random.default_rng(0).permutation(1001)
    result = _quantify(x[rows], _gauss(x, 5, 3, 0.4)[rows], prominence=0.5)
    np.testing.assert_allclose(result["peak_x"], [5])
    np.testing.assert_allclose(result["fwhm"], [0.4 * FWHM], rtol=1e-3)
    np.testing.assert_allclose(result["area"], [3 * 0.4 * AREA], rtol=1e-3)
    np.testing.assert_allclose(result["centroid"], [5], rtol=1e-3)


@_broken("V-31")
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


@_broken("V-32")
@pytest.mark.parametrize("noise", [0.0, 0.1])
@pytest.mark.parametrize("spacing, tolerance", [(4.0, 0.05), (2.5, 0.05), (2.0, 0.10)])
def test_the_area_of_a_peak_does_not_include_its_neighbours(spacing, tolerance, noise):
    result = _quantify(*_three_peaks(spacing, noise), prominence=1.0, distance_x=1.0)
    np.testing.assert_allclose(result["area"], HEIGHTS * SIGMA * AREA, rtol=tolerance)


# --- ピーク検出の既定の設定 (V-33) ---

NMR = [1.20, 1.22, 1.25, 2.30, 2.33, 3.70, 3.72, 7.20, 7.25, 7.40]


@pytest.mark.parametrize("x, centers, sigma", [
    pytest.param(np.linspace(0, 10, 20001), NMR, 0.003, id="ppm", marks=_broken("V-33")),
    pytest.param(np.linspace(-0.5, 0.5, 1001), [-0.2, 0.1, 0.3], 0.03, id="V", marks=_broken("V-33")),
    pytest.param(np.linspace(300, 310, 20001), [302.1, 302.6, 303.1, 303.6, 305], 0.01, id="m/z",
                 marks=_broken("V-33")),
    pytest.param(np.linspace(200, 800, 601), [300, 340, 500], 8, id="nm"),
    pytest.param(np.linspace(0, 1e-6, 1001), [2e-7, 5e-7], 2e-8, id="m", marks=_broken("V-33")),
])
def test_the_default_settings_find_every_peak(tmp_path, monkeypatch, x, centers, sigma):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    y = sum(_gauss(x, center, 1, sigma) for center in centers)
    _add_and_select_dataset(window, Dataset(name="d", df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y"))
    monkeypatch.setattr(PeakSettingsDialog, "exec", lambda self: PeakSettingsDialog.DialogCode.Accepted)
    window.peaks.find_peaks()
    np.testing.assert_allclose(np.sort(window.project.datasets[-1].x_data), centers, atol=2 * (x[1] - x[0]))


# --- 区間の積分 (V-35) ---

@_broken("V-35")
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

@_broken("V-36")
def test_smoothing_keeps_the_two_ways_apart():
    y = np.concatenate([1 + SWEEP[OUT], -2 + SWEEP[BACK] ** 2])
    x, smooth = calculate_savgol(SWEEP, y, 11, 2)
    np.testing.assert_allclose(x, SWEEP)
    np.testing.assert_allclose(smooth, y, atol=1e-9)


@_broken("V-36")
@pytest.mark.parametrize("baseline", [lambda x, y: calculate_baseline_polynomial(x, y, 1), calculate_baseline_rubberband],
                         ids=["polynomial", "rubberband"])
def test_each_way_gets_its_own_baseline(baseline):
    background = np.concatenate([1 + 0.2 * SWEEP[OUT], -1 + 0.2 * SWEEP[BACK]])
    x, found, corrected = baseline(SWEEP, background)
    np.testing.assert_allclose(x, SWEEP)
    np.testing.assert_allclose(found, background, atol=1e-9)
    np.testing.assert_allclose(corrected, 0, atol=1e-9)


# --- 残りの処理 (V-37) ---

@_broken("V-37")
@pytest.mark.parametrize("deriv, truth", [(0, lambda x: x ** 2), (1, lambda x: 2 * x), (2, lambda x: np.full_like(x, 2))])
def test_smoothing_and_derivatives_use_the_real_spacing(deriv, truth):
    x = np.concatenate([np.linspace(0, 5, 400), np.linspace(5.1, 10, 50)])
    _x, result = calculate_savgol(x, x ** 2, 7, 2, deriv)
    np.testing.assert_allclose(result, truth(x), atol=1e-6)


@pytest.mark.parametrize("offset", [0, pytest.param(5, marks=_broken("V-37")), pytest.param(100, marks=_broken("V-37"))])
def test_alignment_ignores_a_constant_offset(offset):
    a, b = np.linspace(0, 10, 1001), np.linspace(2, 12, 501)
    result = calculate_cross_correlation_alignment(a, _gauss(a, 4) + offset, b, _gauss(b, 4.5) + offset)
    assert result["shift"] == pytest.approx(-0.5, abs=0.02)


@pytest.mark.parametrize("points", [200, pytest.param(1000, marks=_broken("V-37")),
                                    pytest.param(5000, marks=_broken("V-37"))])
def test_the_default_baseline_does_not_eat_the_peak_of_finer_data(tmp_path, monkeypatch, points):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    x = np.linspace(0, 100, points)
    df = pd.DataFrame({"x": x, "y": 5 + 0.05 * x + _gauss(x, 50, 10, 3)})
    _add_and_select_dataset(window, Dataset(name="d", df=df, x_col_name="x", y_col_name="y"))
    monkeypatch.setattr(BaselineCorrectionDialog, "exec", lambda self: BaselineCorrectionDialog.DialogCode.Accepted)
    window.processing.baseline_correction()
    corrected = window.project.datasets[-1].y_data
    np.testing.assert_allclose(corrected, _gauss(x, 50, 10, 3), atol=0.2)


@_broken("V-37")
@pytest.mark.parametrize("columns, rows", [(21, 11), (30, 17)])
def test_one_missing_point_leaves_the_rest_of_a_map_alone(columns, rows):
    x, y = np.meshgrid(np.arange(float(columns)), np.arange(float(rows)))
    z = np.random.default_rng(0).uniform(0, 200, x.shape)
    z[0, 0] = np.nan
    grid = compute_z_grid(x.ravel(), y.ravel(), z.ravel())
    np.testing.assert_array_equal(grid["z_grid"], z)
