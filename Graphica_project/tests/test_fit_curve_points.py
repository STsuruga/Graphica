"""フィット曲線の点: 細いピークでも、描いた線が式の曲線からずれない。"""
import numpy as np
import pytest

from graphica.core.analysis import calculate_confidence_band, calculate_curve_fit, calculate_multi_peak_fit
from graphica.core.fit_curve import MAX_POINTS, curve_points
from graphica.core.fit_models import BUILTIN_FIT_MODELS

MODELS = {m.model_id: m for m in BUILTIN_FIT_MODELS}


def _largest_gap(func, params, x_fit, y_fit):
    """描いた折れ線と式の曲線の差の最大。曲線の高さに対する割合。"""
    x = np.linspace(x_fit[0], x_fit[-1], 400_001)
    y = func(x, *params)
    return np.max(np.abs(np.interp(x, x_fit, y_fit) - y)) / np.ptp(y)


@pytest.mark.parametrize("model_id, params", [
    ("gaussian", (3, 41.37, .02, .5)), ("lorentzian", (3, 41.37, .02, .5)), ("voigt", (.2, 41.37, .02, .01, .3)),
    ("pseudo_voigt_fwhm", (3, 41.37, .05, .4, .5)), ("boltzmann_sigmoid", (3, .5, 41.37, .01)),
])
def test_a_narrow_shape_in_a_wide_range_is_drawn_as_it_is(model_id, params):
    # 200 点を等間隔に取ると、間隔 0.5 の間にピークが丸ごと入る
    x = np.linspace(0, 100, 20_001)
    model = MODELS[model_id]
    fit = calculate_curve_fit(x, model.func(x, *params), model.menu_label)
    assert _largest_gap(model.func, params, fit["x_fit"], fit["y_fit"]) < 2e-3
    assert len(fit["x_fit"]) <= MAX_POINTS


def test_the_sum_of_narrow_peaks_too():
    x = np.linspace(0, 100, 20_001)
    def func(x, *p):
        return p[0] * np.exp(-(x - p[1]) ** 2 / (2 * p[2] ** 2)) + p[3] * np.exp(-(x - p[4]) ** 2 / (2 * p[5] ** 2))
    params = (3, 20.13, .03, 2, 70.77, .02)
    fit = calculate_multi_peak_fit(x, func(x, *params), "gaussian", [
        {"center": 20.1, "height": 3, "width": .05}, {"center": 70.8, "height": 2, "width": .05}], baseline_type="none")
    assert _largest_gap(func, params, fit["x_fit"], fit["y_fit"]) < 2e-3


def test_the_curve_passes_through_the_data_points():
    x = np.array([0., .013, .5, 2.2, 7.77, 9.])
    fit = calculate_curve_fit(x, 2 * x + 1 + .01 * np.sin(9 * x), MODELS["linear"].menu_label)
    assert np.isin(x, fit["x_fit"]).all()
    assert np.all(np.diff(fit["x_fit"]) > 0)
    assert len(fit["x_fit"]) >= 200


def test_data_over_many_decades_have_points_in_every_decade():
    x = np.array([1e-4, 1e4])
    points, _y = curve_points(lambda x: x / (1 + x), x)
    per_decade = np.histogram(np.log10(points), bins=np.arange(-4, 5))[0]
    assert per_decade.min() >= 20


def test_a_few_points_of_a_long_table_are_not_missed():
    # 5万点のうち数点だけのピーク。細さで決まる大事な点は、間引きで落とさない
    x = np.linspace(0, 1000, 50_001)
    def func(x):
        return np.exp(-(x - 333.337) ** 2 / (2 * .02 ** 2))
    points, y = curve_points(func, x)
    assert y.max() > .999 and len(points) <= MAX_POINTS


def test_a_step_a_gap_and_a_single_x_do_not_break_it():
    points, y = curve_points(lambda x: np.where(x > 3.3, 1., 0.), np.linspace(0, 10, 11))
    assert len(points) < 300
    with np.errstate(all="ignore"):
        points, y = curve_points(lambda x: np.sqrt(x - 2), np.linspace(0, 10, 11))
    assert len(points) >= 200 and np.isnan(y[0])
    points, y = curve_points(lambda x: x * 0 + 1, np.array([2., 2., 2.]))
    assert points.min() == points.max() == 2


def test_a_formula_without_x():
    fit = calculate_curve_fit(np.arange(5.), np.array([1., 2, 1, 2, 1]), "カスタム数式...", custom_formula="c")
    assert len(fit["y_fit"]) == len(fit["x_fit"]) and np.ptp(fit["y_fit"]) == 0


def test_a_function_is_always_called_with_the_whole_sorted_curve():
    # 積分や畳み込みをするプラグインの関数は、点の一部だけでは正しく計算できない
    calls = []
    def func(x):
        calls.append(x)
        return np.exp(-(x - 5) ** 2 / 1e-3)
    points, _y = curve_points(func, np.linspace(0, 10, 500))
    assert len(calls) > 1
    assert all(np.all(np.diff(x) > 0) and x[0] == 0 and x[-1] == 10 for x in calls)
    np.testing.assert_array_equal(calls[-1], points)


def test_the_band_uses_the_same_points():
    x = np.linspace(0, 100, 5001)
    y = MODELS["gaussian"].func(x, 3, 41.37, .05, .5) + np.random.default_rng(0).normal(0, .01, len(x))
    fit = calculate_curve_fit(x, y, MODELS["gaussian"].menu_label)
    band = calculate_confidence_band(fit["x_fit"], fit["fit_func"], fit["popt"], fit["pcov"], fit["residuals"])
    assert len(band["y_lower"]) == len(fit["x_fit"])
    assert np.nanmax(band["y_center"]) == pytest.approx(3.5, abs=.03)
