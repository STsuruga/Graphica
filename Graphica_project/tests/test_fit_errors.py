"""Y誤差を重みに使うフィット: 使えない誤差は止める、大きさと比、χ²、信頼帯・予測帯の幅。"""
import numpy as np
import pandas as pd
import pytest

import graphica.gui.datasets.operations.fitting as fitting
from graphica.core.analysis import calculate_confidence_band, calculate_curve_fit, calculate_multi_peak_fit
from graphica.core.dataset import Dataset
from graphica.core.fit_models import BUILTIN_FIT_MODELS

LABELS = {m.model_id: m.menu_label for m in BUILTIN_FIT_MODELS}
FUNCTIONS = {m.model_id: m.func for m in BUILTIN_FIT_MODELS}
TRUE = {"linear": (2.0, 1.0), "gaussian": (3.0, 5.0, 1.0, .5)}
X = np.linspace(0, 10, 60)
SIGMA = np.where(X < 5, .02, .5)


def _data(model_id, sigma, seed=0):
    return FUNCTIONS[model_id](X, *TRUE[model_id]) + np.random.default_rng(seed).normal(0, 1, len(X)) * sigma


def _band(fit, kind, **options):
    return calculate_confidence_band(
        fit["x_fit"], fit["fit_func"], fit["popt"], fit["pcov"], fit["residuals"], band_type=kind,
        x_data=fit["x_data_used"], sigma=fit.get("sigma_used"), absolute_sigma=fit.get("sigma_kind") != "relative",
        **options)


def _summary(fit, weighted=True):
    source = Dataset(name="s", df=pd.DataFrame({"x": X, "y": X}), x_col_name="x", y_col_name="y")
    result = fitting.build_fit_result_dict(LABELS["linear"], None, fit, weighted, None, source)
    return result, fitting.format_fit_result_text(result)


@pytest.mark.parametrize("bad", [0, -1, np.nan, np.inf])
def test_errors_that_cannot_be_weights_stop_the_fit(bad):
    sigma = SIGMA.copy()
    sigma[3] = bad
    for fit in (lambda: calculate_curve_fit(X, _data("linear", SIGMA), LABELS["linear"], sigma=sigma),
                lambda: calculate_curve_fit(X, _data("gaussian", SIGMA), LABELS["gaussian"], sigma=sigma),
                lambda: calculate_multi_peak_fit(X, _data("gaussian", SIGMA), "gaussian",
                                                 [{"center": 5, "height": 3, "width": 2}], sigma=sigma)):
        with pytest.raises(ValueError, match=r"0・負・空の点が 1 個.*X = 0\.508475"):
            fit()


def test_bad_errors_outside_the_fitted_points_do_not_matter():
    y, sigma = _data("linear", SIGMA), SIGMA.copy()
    sigma[:3], sigma[30], y[30] = 0, np.nan, np.nan
    fit = calculate_curve_fit(X, y, LABELS["linear"], sigma=sigma, x_range=(1, 10))
    assert len(fit["residuals"]) == np.sum(X >= 1) - 1


def test_errors_that_are_not_numbers():
    with pytest.raises(ValueError, match="数値でない"):
        calculate_curve_fit(X, X, LABELS["linear"], sigma=np.array(["a"] * len(X), dtype=object))


@pytest.mark.parametrize("loss", ["linear", "huber"])
@pytest.mark.parametrize("model_id", list(TRUE))
def test_the_size_of_the_errors_matters_only_when_it_is_used(model_id, loss):
    """比だけを使うときは、誤差を全部 10 倍しても結果が同じ。大きさを使うときは、係数の誤差が 10 倍になる。"""
    y = _data(model_id, SIGMA)
    def fit(factor, absolute):
        return calculate_curve_fit(X, y, LABELS[model_id], sigma=SIGMA * factor, absolute_sigma=absolute)
    np.testing.assert_allclose(fit(1, False)["popt"], fit(1, True)["popt"], rtol=1e-6)
    np.testing.assert_allclose(fit(10, False)["perr"], fit(1, False)["perr"], rtol=1e-5)
    np.testing.assert_allclose(fit(10, True)["perr"], 10 * fit(1, True)["perr"], rtol=1e-5)


@pytest.mark.parametrize("model_id", list(TRUE))
def test_chi_squared(model_id):
    y = _data(model_id, SIGMA)
    fit = calculate_curve_fit(X, y, LABELS[model_id], sigma=SIGMA)
    assert fit["degrees_of_freedom"] == len(X) - len(TRUE[model_id])
    assert fit["chi_squared"] == pytest.approx(np.sum((fit["residuals"] / SIGMA) ** 2))
    relative = calculate_curve_fit(X, y, LABELS[model_id], sigma=SIGMA, absolute_sigma=False)
    ratio = np.sqrt(fit["chi_squared"] / fit["degrees_of_freedom"])
    np.testing.assert_allclose(relative["perr"], fit["perr"] * ratio, rtol=1e-4)
    fixed = calculate_curve_fit(X, y, LABELS[model_id], sigma=SIGMA, fixed_params={"a": TRUE[model_id][0]})
    assert fixed["degrees_of_freedom"] == fit["degrees_of_freedom"] + 1


def test_the_result_says_how_the_errors_were_used():
    y = _data("linear", SIGMA)
    result, text = _summary(calculate_curve_fit(X, y, LABELS["linear"], sigma=SIGMA))
    assert result["sigma_kind"] == "absolute" and "sigma_used" not in result
    assert "大きさをそのまま使う" in text and "χ² = " in text and "自由度 58" in text
    result, text = _summary(calculate_curve_fit(X, y, LABELS["linear"], sigma=SIGMA, absolute_sigma=False))
    assert result["sigma_kind"] == "relative" and "比だけを使い" in text
    result, text = _summary(calculate_curve_fit(X, y, LABELS["linear"]), weighted=False)
    assert "sigma_kind" not in result and "χ²" not in text


def test_results_saved_by_older_versions_keep_their_text():
    old = {"fit_type": LABELS["linear"], "param_names": ["a"], "params": [1.0], "param_errors": [.1],
           "r_squared": .9, "weighted": True}
    assert "(Y誤差列を重みとして使用)" in fitting.format_fit_result_text(old)


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("weighting", ["none", "absolute", "relative"])
@pytest.mark.parametrize("model_id", list(TRUE))
def test_the_bands_hold_what_they_promise(model_id, weighting):
    """信頼帯は真の曲線を、予測帯は新しい測定値を、95% 含む。誤差の小さい側と大きい側の両方で確かめる。"""
    sigma = np.full(len(X), .1) if weighting == "none" else SIGMA
    curve_inside, points_inside = [], []
    for seed in range(300):
        options = {} if weighting == "none" else {"sigma": sigma, "absolute_sigma": weighting == "absolute"}
        fit = calculate_curve_fit(X, _data(model_id, sigma, seed), LABELS[model_id], **options)
        places = X[[10, 20, 40, 50]]
        truth = FUNCTIONS[model_id](places, *TRUE[model_id])
        new = truth + np.random.default_rng(seed + 1000).normal(0, 1, 4) * sigma[[10, 20, 40, 50]]
        for inside, kind, values in ((curve_inside, "confidence", truth), (points_inside, "prediction", new)):
            band = calculate_confidence_band(
                places, fit["fit_func"], fit["popt"], fit["pcov"], fit["residuals"], band_type=kind,
                x_data=X, sigma=options.get("sigma"), absolute_sigma=weighting == "absolute")
            inside.append((band["y_lower"] <= values) & (values <= band["y_upper"]))
    for inside in (curve_inside, points_inside):
        shares = np.mean(inside, axis=0)
        assert np.all((shares > .90) & (shares < .99)), shares


@pytest.mark.parametrize("kind", ["confidence", "prediction"])
def test_the_bands_do_not_depend_on_the_units(kind):
    y = _data("gaussian", .1)
    def width(x_scale, y_scale):
        band = _band(calculate_curve_fit(X * x_scale, y * y_scale, LABELS["gaussian"]), kind)
        return (band["y_upper"] - band["y_lower"]) / y_scale
    for scales in ((1e-6, 1), (1e-9, 1e6), (1e6, 1e-9)):
        np.testing.assert_allclose(width(*scales), width(1, 1), rtol=1e-4)


def test_fixed_coefficients_are_not_counted_as_fitted():
    x, y = X[:4], np.array([1.0, 1.5, 1.6, 2.1])
    fixed = calculate_curve_fit(x, y, LABELS["linear"], fixed_params={"b": 1.0})
    band = _band(fixed, "confidence")
    slope_error = np.sqrt(np.sum(fixed["residuals"] ** 2) / 3 / np.sum(x ** 2))
    t_value = 3.182446305284263   # 自由度 3 の両側 95%
    np.testing.assert_allclose((band["y_upper"] - band["y_lower"]) / 2, t_value * slope_error * fixed["x_fit"], rtol=1e-6)
