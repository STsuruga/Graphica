"""外れ値に強いフィット: Y の単位に左右されず、外れ値を抑え、係数の誤差が正しい。"""
import numpy as np
import pandas as pd
import pytest

import graphica.gui.datasets.operations.fitting as fitting
from graphica.core.analysis import calculate_confidence_band, calculate_curve_fit
from graphica.core.dataset import Dataset
from graphica.core.fit_models import BUILTIN_FIT_MODELS

LABELS = {m.model_id: m.menu_label for m in BUILTIN_FIT_MODELS}
FUNCTIONS = {m.model_id: m.func for m in BUILTIN_FIT_MODELS}
UNITS = {m.model_id: m.units for m in BUILTIN_FIT_MODELS}
TRUE = {"linear": (2.0, 1.0), "gaussian": (3.0, 5.0, 1.0, .5), "exponential": (3.0, -.4)}
X = np.linspace(0, 10, 60)
NOISE = .05
ROBUST = ["soft_l1", "huber"]
pytestmark = pytest.mark.filterwarnings("ignore")


def _data(model_id, seed=0, outliers=4):
    rng = np.random.default_rng(seed)
    y = FUNCTIONS[model_id](X, *TRUE[model_id]) + rng.normal(0, NOISE, len(X))
    places = rng.choice(len(X), outliers, replace=False)
    y[places] += rng.choice([-1, 1], outliers) * rng.uniform(1, 4, outliers)
    return y


@pytest.mark.parametrize("loss", ROBUST)
@pytest.mark.parametrize("model_id", list(TRUE))
def test_the_answer_does_not_depend_on_the_unit_of_y(model_id, loss):
    y = _data(model_id)
    base = calculate_curve_fit(X, y, LABELS[model_id], loss=loss)
    for size in (1e-9, 1e-3, 1e6):
        fit = calculate_curve_fit(X, y * size, LABELS[model_id], loss=loss)
        factors = np.array([size if y_power == 1 else 1 for _x, y_power in UNITS[model_id]])
        np.testing.assert_allclose(fit["popt"], base["popt"] * factors, rtol=1e-5)
        np.testing.assert_allclose(fit["perr"], base["perr"] * factors, rtol=1e-4)
        assert fit["outlier_cutoff"] == pytest.approx(base["outlier_cutoff"] * size, rel=1e-4)


@pytest.mark.parametrize("loss", ROBUST)
@pytest.mark.parametrize("model_id", list(TRUE))
def test_outliers_hardly_move_the_curve_and_the_errors_are_right(model_id, loss):
    truth = np.array(TRUE[model_id])
    clean = FUNCTIONS[model_id](X, *truth)
    misses, inside = [], []
    for seed in range(60):
        fit = calculate_curve_fit(X, _data(model_id, seed), LABELS[model_id], loss=loss)
        misses.append(np.sqrt(np.mean((FUNCTIONS[model_id](X, *fit["popt"]) - clean) ** 2)))
        inside.append(np.abs(fit["popt"] - truth) < 1.96 * fit["perr"])
    # 外れ値が無いときの最小二乗は、ノイズの約 0.2 倍
    assert np.median(misses) < .4 * NOISE
    assert .85 < np.mean(inside) <= 1


@pytest.mark.parametrize("loss", ROBUST)
def test_clean_data_give_nearly_the_least_squares_answer(loss):
    y = _data("gaussian", outliers=0)
    plain = calculate_curve_fit(X, y, LABELS["gaussian"])
    robust = calculate_curve_fit(X, y, LABELS["gaussian"], loss=loss)
    assert np.all(np.abs(robust["popt"] - plain["popt"]) < plain["perr"])
    np.testing.assert_allclose(robust["perr"], plain["perr"], rtol=.3)
    assert robust["problems"] == []


@pytest.mark.parametrize("loss", ROBUST)
def test_exact_data_with_outliers(loss):
    y = 2 * X + 1
    y[[5, 20]] = 1e3
    fit = calculate_curve_fit(X, y, LABELS["linear"], loss=loss)
    np.testing.assert_allclose(fit["popt"], [2, 1], rtol=1e-6)
    assert fit["problems"] == []


@pytest.mark.parametrize("loss", ROBUST)
def test_flat_and_tiny_tables(loss):
    np.testing.assert_allclose(calculate_curve_fit(X, np.zeros(60), LABELS["linear"], loss=loss)["popt"], 0, atol=1e-9)
    np.testing.assert_allclose(calculate_curve_fit(X, np.full(60, 1e7), LABELS["linear"], loss=loss)["popt"], [0, 1e7], atol=1)
    np.testing.assert_allclose(calculate_curve_fit(X[:2], np.array([1., 3.]), LABELS["linear"], loss=loss)["popt"],
                               np.polyfit(X[:2], [1, 3], 1), rtol=1e-5)
    fit = calculate_curve_fit(X[:4], np.array([1., 2., 3.1, 9.]), LABELS["linear"], loss=loss)
    assert np.isfinite(fit["popt"]).all() and np.isfinite(fit["perr"]).all()


@pytest.mark.parametrize("loss", ROBUST)
def test_with_y_errors_the_size_counts_only_when_it_is_used(loss):
    y, sigma = _data("gaussian"), np.full(60, NOISE)
    def fit(factor, absolute):
        return calculate_curve_fit(X, y, LABELS["gaussian"], loss=loss, sigma=sigma * factor, absolute_sigma=absolute)
    np.testing.assert_allclose(fit(10, True)["popt"], fit(1, True)["popt"], rtol=1e-5)
    np.testing.assert_allclose(fit(10, True)["perr"], 10 * fit(1, True)["perr"], rtol=1e-4)
    np.testing.assert_allclose(fit(10, False)["perr"], fit(1, False)["perr"], rtol=1e-4)
    # 誤差の大きさが正しければ、どちらもほぼ同じ
    np.testing.assert_allclose(fit(1, True)["perr"], fit(1, False)["perr"], rtol=.4)


@pytest.mark.parametrize("loss", ROBUST)
def test_fixed_values_and_ranges(loss):
    fit = calculate_curve_fit(X, _data("gaussian"), LABELS["gaussian"], loss=loss, fixed_params={"d": .5},
                              bounds={"a": (0, 2.5)})
    assert fit["popt"][3] == .5 and fit["perr"][3] == 0
    assert fit["popt"][0] == pytest.approx(2.5, rel=1e-4) and "at_limit:a" in fit["problems"]


def test_the_prediction_band_leaves_the_outliers_out():
    fit = calculate_curve_fit(X, _data("linear"), LABELS["linear"], loss="huber")
    band = calculate_confidence_band(X, fit["fit_func"], fit["popt"], fit["pcov"], fit["residuals"],
                                     band_type="prediction", outlier_cutoff=fit["outlier_cutoff"])
    assert np.mean((band["y_upper"] - band["y_lower"]) / 2) == pytest.approx(2 * NOISE, rel=.3)


def test_the_result_says_what_counts_as_an_outlier():
    source = Dataset(name="s", df=pd.DataFrame({"x": X, "y": X}), x_col_name="x", y_col_name="y")
    fit = calculate_curve_fit(X, _data("linear"), LABELS["linear"], loss="huber")
    result = fitting.build_fit_result_dict(LABELS["linear"], None, fit, False, None, source, loss="huber")
    assert f"残差が {fit['outlier_cutoff']:.3g} を超える点" in fitting.format_fit_result_text(result)
    # 前の版の結果
    del result["outlier_cutoff"]
    assert "(ロバストフィット: huber)" in fitting.format_fit_result_text(result)
