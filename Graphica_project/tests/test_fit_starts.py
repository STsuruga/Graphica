"""組み込みのフィットの出発点。真の値から作ったデータで、真の値から始めたときと同じ答えに着くかを見る。"""
import numpy as np
import pytest

from graphica.core import fit_models as fm
from graphica.core.analysis import calculate_curve_fit

MODELS = {m.model_id: m for m in fm.BUILTIN_FIT_MODELS}
NONLINEAR = [m.model_id for m in fm.BUILTIN_FIT_MODELS if m.basis is None]

# (モデル, 真の値, X の範囲, 点の数)
CASES = {
    "narrow gaussian": ("gaussian", (40, 71.3, .6, 5), (0, 100), 400),
    "narrow gaussian far from zero": ("gaussian", (4, 6562.8, .4, 1), (6500, 6600), 400),
    "shallow dip": ("gaussian", (-.2, 1700, 8, 98), (1000, 2000), 500),
    "lorentzian dip": ("lorentzian", (-30, 1.2, .05, 100), (0, 3), 300),
    "negative peak": ("pseudo_voigt", (-3, 2, .5, .4, -10), (0, 4), 200),
    "voigt dip": ("voigt", (-1.5, 2, .2, .1, .3), (0, 4), 200),
    "fast decay": ("exponential", (5, -40), (0, 1), 200),
    "growth": ("exponential", (.01, 8), (0, 1), 200),
    "negative decay": ("exponential", (-5, -3), (0, 1), 200),
    "decay in seconds": ("exponential", (5, -1 / 3600), (0, 14400), 200),
    "decay that starts late": ("exponential", (5 * np.exp(3 * 100), -3), (100, 102), 200),
    "inverse square": ("power", (7, -2), (.1, 10), 200),
    "falling sigmoid": ("sigmoid", (3, -.2, 300), (0, 600), 200),
    "steep sigmoid": ("sigmoid", (3, 40, 2), (0, 4), 200),
    "negative sigmoid": ("sigmoid", (-3, 5, 2), (0, 4), 200),
    "steep boltzmann": ("boltzmann_sigmoid", (3, .5, 55, .4), (0, 100), 200),
    "unsaturated hill": ("hill", (10, 80, 1), (0, 40), 60),
    "cooperative hill": ("hill", (3, 1.5, 6), (0, 4), 100),
    "two decays": ("two_exponentials", (.6, -2, .4, -25, .1), (0, 1), 300),
    "decay and rise": ("two_exponentials", (3, -.5, -3, -8, 0), (0, 5), 300),
}


def _data(name, noise=.005):
    model_id, params, (low, high), count = CASES[name]
    x = np.linspace(low, high, count)
    clean = MODELS[model_id].func(x, *params)
    return model_id, x, clean + np.random.default_rng(3).normal(0, noise * np.ptp(clean), count)


def _misfit(result):
    return float(np.sum(result["residuals"] ** 2))


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("name", list(CASES))
def test_the_answer_is_as_good_as_starting_from_the_truth(name):
    model_id, x, y = _data(name)
    label, names = MODELS[model_id].menu_label, MODELS[model_id].param_names
    truth = {key: float(value) for key, value in zip(names, CASES[name][1])}
    from_truth = calculate_curve_fit(x, y, label, p0_overrides=truth)
    assert _misfit(calculate_curve_fit(x, y, label)) <= _misfit(from_truth) * 1.001


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("name", ["shallow dip", "two decays", "falling sigmoid", "unsaturated hill"])
def test_the_answer_does_not_depend_on_the_row_order_and_is_repeatable(name):
    model_id, x, y = _data(name)
    label = MODELS[model_id].menu_label
    first = calculate_curve_fit(x, y, label)["popt"]
    assert np.array_equal(calculate_curve_fit(x, y, label)["popt"], first)
    order = np.random.default_rng(0).permutation(len(x))
    np.testing.assert_allclose(calculate_curve_fit(x[order], y[order], label)["popt"], first, rtol=1e-4)
    np.testing.assert_allclose(calculate_curve_fit(x[::-1], y[::-1], label)["popt"], first, rtol=1e-4)


@pytest.mark.filterwarnings("error")
@pytest.mark.parametrize("model_id", NONLINEAR)
@pytest.mark.parametrize("x, y", [
    (np.linspace(1, 2, 20), np.full(20, 5.0)),
    (np.linspace(1, 2, 20), np.zeros(20)),
    (np.full(20, 3.0), np.arange(20.0)),
    (np.linspace(1, 2, 5), np.array([1.0, 2, 3, 2, 1])),
    (np.geomspace(1e-300, 1, 20), np.arange(20.0)),
], ids=["flat", "zero", "one x", "few points", "huge range"])
def test_starts_are_usable_numbers_for_degenerate_data(model_id, x, y):
    """渡されるのは、大きさをそろえたデータ(絶対値が 2 くらいまで)。"""
    for start in MODELS[model_id].starts(x, y):
        assert len(start) == len(MODELS[model_id].param_names)
        assert np.isfinite(start).all()


def test_a_large_table_is_thinned_only_for_choosing_the_start():
    x = np.linspace(0, 1, 100_000)
    y = MODELS["two_exponentials"].func(x, .6, -2, .4, -25, .1)
    result = calculate_curve_fit(x, y, MODELS["two_exponentials"].menu_label)
    assert len(result["residuals"]) == len(x)
    np.testing.assert_allclose(result["popt"], (.6, -2, .4, -25, .1), rtol=1e-6)


@pytest.mark.parametrize("name", ["gaussian", "lorentzian", "pseudo_voigt", "voigt"])
@pytest.mark.parametrize("sign", [1, -1])
def test_a_peak_of_a_few_points_is_found_in_a_large_table(name, sign):
    x = np.linspace(0, 1000, 50_000)
    params = {"gaussian": (5, 412.3, .15, 1), "lorentzian": (5, 412.3, .15, 1),
              "pseudo_voigt": (5, 412.3, .3, .5, 1), "voigt": (2, 412.3, .1, .05, 1)}[name]
    y = sign * MODELS[name].func(x, *params)
    noise = .01 * np.ptp(y)
    result = calculate_curve_fit(x, y + np.random.default_rng(1).normal(0, noise, len(x)), MODELS[name].menu_label)
    assert np.std(result["residuals"]) < 1.02 * noise
    assert result["popt"][1] == pytest.approx(412.3, abs=.01)
