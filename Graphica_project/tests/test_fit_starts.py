"""組み込みのフィットの出発点。真の値から作ったデータで、真の値から始めたときと同じ答えに着くかを見る。"""
import numpy as np
import pytest

from graphica.core import fit_models as fm
from graphica.core.analysis import calculate_curve_fit, calculate_multi_peak_fit
from graphica.core.fit_starts import linear_params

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


@pytest.mark.parametrize("name", ["gaussian", "lorentzian", "pseudo_voigt", "pseudo_voigt_fwhm", "voigt"])
@pytest.mark.parametrize("sign", [1, -1])
def test_a_peak_of_a_few_points_is_found_in_a_large_table(name, sign):
    x = np.linspace(0, 1000, 50_000)
    params = {"gaussian": (5, 412.3, .15, 1), "lorentzian": (5, 412.3, .15, 1),
              "pseudo_voigt": (5, 412.3, .3, .5, 1),
              "pseudo_voigt_fwhm": (5, 412.3, .3, .5, 1), "voigt": (2, 412.3, .1, .05, 1)}[name]
    y = sign * MODELS[name].func(x, *params)
    noise = .01 * np.ptp(y)
    result = calculate_curve_fit(x, y + np.random.default_rng(1).normal(0, noise, len(x)), MODELS[name].menu_label)
    assert np.std(result["residuals"]) < 1.02 * noise
    assert result["popt"][1] == pytest.approx(412.3, abs=.01)


# (式, 真の値)。初期値は入れない
FORMULAS = [
    ("a*exp(-((x-b)/w)**2)+d", {"a": 3, "b": 1.7, "w": .1, "d": 1}),
    ("a/(1+((x-b)/w)**2)+m*x+d", {"a": -3, "b": 2.7, "w": .1, "m": .5, "d": 1}),
    ("a*sin(b*x+p)", {"a": 2, "b": 9, "p": .7}),
    ("a*exp(-k*x)*cos(w*x)", {"a": 2, "k": .5, "w": 12}),
    ("vmax*x/(km+x)", {"vmax": 4, "km": .6}),
    ("a1*exp(-x/t1)+a2*exp(-x/t2)", {"a1": 2, "t1": .2, "a2": 1, "t2": 2}),
    ("a/(1+exp((x-b)/w))", {"a": 3, "b": 2.2, "w": .08}),
]
X = np.linspace(.02, 4, 200)


def _formula_data(formula, params, noise=.01):
    clean = fm.build_custom_fit_func(formula, list(params))(X, *params.values())
    return clean + np.random.default_rng(2).normal(0, noise * np.ptp(clean), len(X)), noise * np.ptp(clean)


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("x_scale", [1e-6, 1, 1e4])
@pytest.mark.parametrize("formula, params", FORMULAS, ids=[formula for formula, _ in FORMULAS])
def test_a_custom_formula_is_fitted_without_initial_values(formula, params, x_scale):
    y, noise = _formula_data(formula, params)
    result = calculate_curve_fit(X * x_scale, y, "カスタム数式...", custom_formula=formula)
    assert np.std(result["residuals"]) < 1.1 * noise


@pytest.mark.parametrize("formula, names, expected", [
    ("a*x+b", "ab", "ab"),
    ("a*exp(-x/t)+c", "atc", "ac"),
    ("a*b*x+c", "abc", "ac"),
    ("(a+b*x)/c", "abc", "ab"),
    ("-a*x**n", "an", "a"),
    ("sin(a*x)+b", "ab", "b"),
    ("a**2*x+b", "ab", "b"),
])
def test_coefficients_that_enter_linearly(formula, names, expected):
    assert "".join(linear_params(formula, list(names))) == expected


@pytest.mark.filterwarnings("ignore")
def test_the_initial_values_of_the_user_decide_which_answer_is_found():
    """2つのピークのうち、利用者が中心を入れた小さいほうに合わせる。"""
    y = 5 * np.exp(-((X - 1) / .1) ** 2) + 2 * np.exp(-((X - 3) / .1) ** 2)
    for label, formula in ((MODELS["gaussian"].menu_label, None), ("カスタム数式...", "a*exp(-((x-b)/c)**2)")):
        result = calculate_curve_fit(X, y, label, custom_formula=formula,
                                     p0_overrides={"a": 2.0, "b": 3.0, "c": .1})
        assert result["popt"][1] == pytest.approx(3, abs=.05)


@pytest.mark.filterwarnings("ignore")
def test_fixed_values_and_ranges_hold_for_every_start():
    y, _ = _formula_data(*FORMULAS[0])
    result = calculate_curve_fit(X, y, "カスタム数式...", custom_formula=FORMULAS[0][0],
                                 fixed_params={"d": 1.2}, bounds={"b": (1.0, 1.6), "w": (0, 1)})
    values = dict(zip(result["param_names"], result["popt"]))
    assert values["d"] == 1.2 and 1.0 <= values["b"] <= 1.6 and 0 <= values["w"] <= 1


def _two_peaks():
    x = np.linspace(0, 10, 300)
    y = 4 * np.exp(-((x - 4) ** 2) / (2 * .2 ** 2)) + 2 * np.exp(-((x - 5.5) ** 2) / (2 * .4 ** 2)) + 1
    return x, y + np.random.default_rng(0).normal(0, .02, len(x))


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("width", [.05, .5, 5.0])
def test_overlapping_peaks_are_found_from_a_poor_width(width):
    x, y = _two_peaks()
    guesses = [{"center": 5.4, "height": 1, "width": width}, {"center": 4.1, "height": 1, "width": width}]
    result = calculate_multi_peak_fit(x, y, "gaussian", guesses)
    assert np.std(result["residuals"]) < .0205
    # 成分の順は、置いた順のまま
    assert result["components"][0]["params"][1] == pytest.approx(5.5, abs=.05)
    assert result["components"][1]["params"][1] == pytest.approx(4, abs=.05)


@pytest.mark.filterwarnings("ignore")
def test_a_component_is_not_turned_upside_down_for_a_better_match():
    x = np.linspace(0, 10, 200)
    y = 5 * np.exp(-((x - 5) ** 2) / 4) + 1 + np.random.default_rng(0).normal(0, .05, len(x))
    y[95:105] -= 1.5
    guesses = [{"center": 4.0, "height": 4, "width": 2}, {"center": 5.0, "height": 4, "width": 1}, {"center": 6.0, "height": 4, "width": 2}]
    result = calculate_multi_peak_fit(x, y, "gaussian", guesses)
    assert [component["params"][0] > 0 for component in result["components"]] == [True] * 3
