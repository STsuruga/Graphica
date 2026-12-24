"""組み込みのフィットの総当たり: 単位(X と Y の大きさ)、下向きのピーク、2成分指数の減衰。

「正しい」は、残差の分散が、足したノイズの分散と同じ程度まで減ったこと。真の値から作ったデータで判定し、
アプリの今の結果は使わない。まだ合わないものには、直す項目の番号を付けた xfail(strict) を置く。
数を測り直すときは `python tests/test_fit_scales.py`。
"""
import warnings

import numpy as np
import pytest

from graphica.core import fit_models as fm
from graphica.core.analysis import calculate_curve_fit

_LABELS = {m.model_id: m.menu_label for m in fm.BUILTIN_FIT_MODELS}
_FUNCTIONS = {m.model_id: m.func for m in fm.BUILTIN_FIT_MODELS}

TRUE_PARAMS = {
    "linear": (2, 1),
    "poly2": (1, -3, 2),
    "poly3": (1, -4, 2, 1),
    "two_exponentials": (3, -3, 2, -.4, .1),
    "exponential": (3, -1),
    "logarithmic": (2, 1),
    "power": (2, .7),
    "gaussian": (3, 2, .3, .5),
    "lorentzian": (3, 2, .2, .5),
    "pseudo_voigt": (3, 2, .5, .4, .5),
    "voigt": (1.5, 2, .2, .1, .3),
    "boltzmann_sigmoid": (3, .5, 2, .3),
    "sigmoid": (3, 3, 2),
    "hill": (3, 1.5, 2),
}
X_SCALES = (1e-6, 1e-3, 1, 1e3, 1e6)
Y_SCALES = (1e-9, 1e-3, 1, 1e3, 1e6)
SCALE_CASES = [(m, sx, sy) for m in TRUE_PARAMS for sx in X_SCALES for sy in Y_SCALES]

DIP_CASES = ("gaussian", "lorentzian", "pseudo_voigt", "voigt")
KNOWN_DIP_FAILURES = {"lorentzian", "pseudo_voigt", "voigt"}

DECAY_CASES = [(k1, ratio, weight) for k1 in (3, 6, 12, 25) for ratio in (3, 8, 20) for weight in (.3, .7)]

_X = np.linspace(.02, 4, 200)


def _fit(x, y, model_id, **options):
    """失敗は例外のこともある。その場合は None。"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return calculate_curve_fit(x, y, _LABELS[model_id], **options)
        except (RuntimeError, ValueError):
            return None


def _reaches_the_noise(result, noise, allowance):
    # 発散したフィットの残差は inf を含む
    return (result is not None and bool(np.isfinite(result["residuals"]).all())
            and bool(np.var(result["residuals"]) <= allowance * noise ** 2))


def scale_case_is_correct(model_id, x_scale, y_scale):
    clean = _FUNCTIONS[model_id](_X, *TRUE_PARAMS[model_id])
    noise = .01 * np.ptp(clean)
    y = (clean + np.random.default_rng(1).normal(0, noise, len(_X))) * y_scale
    return _reaches_the_noise(_fit(_X * x_scale, y, model_id), noise * y_scale, 1.3)


# 範囲・重み・外れ値に強い方法を付けると、計算の方法が変わる
OPTION_CASES = [(option, m) for option in ("not negative", "bounds", "weights", "robust") for m in TRUE_PARAMS]
# 最初の係数の単位(X と Y の何乗か)。書いていないものは Y と同じ
_FIRST_PARAM_UNITS = {"linear": (-1, 1), "poly2": (-2, 1), "poly3": (-3, 1), "power": (-.7, 1), "voigt": (1, 1)}


def option_failures(option, model_id):
    """単位の 25 通りのうち、合わなかったもの。"""
    clean = _FUNCTIONS[model_id](_X, *TRUE_PARAMS[model_id])
    noise = .01 * np.ptp(clean)
    data = clean + np.random.default_rng(1).normal(0, noise, len(_X))
    failures = []
    for x_scale in X_SCALES:
        for y_scale in Y_SCALES:
            options = {"sigma": np.full(len(_X), noise * y_scale)}
            if option in ("not negative", "bounds"):
                x_power, y_power = _FIRST_PARAM_UNITS.get(model_id, (0, 1))
                highest = 5 * TRUE_PARAMS[model_id][0] * x_scale ** x_power * y_scale ** y_power
                limits = (0, np.inf) if option == "not negative" else (0, highest)
                options = {"bounds": {fm._BUILTIN_BY_ID[model_id].param_names[0]: limits}}
            elif option == "robust":
                options["loss"] = "soft_l1"
            if not _reaches_the_noise(_fit(_X * x_scale, data * y_scale, model_id, **options), noise * y_scale, 1.3):
                failures.append((x_scale, y_scale))
    return failures


def dip_is_correct(model_id):
    clean = -_FUNCTIONS[model_id](_X, *TRUE_PARAMS[model_id])
    noise = .01 * np.ptp(clean)
    y = clean + np.random.default_rng(1).normal(0, noise, len(_X))
    return _reaches_the_noise(_fit(_X, y, model_id), noise, 1.3)


def decay_outcomes():
    """2成分指数の減衰の条件ごとに 'correct' / 'silently wrong'(R² は 0.9 を超える)/ 'wrong'。"""
    rng = np.random.default_rng(0)
    # 計画のときの測定と同じ乱数列にするため、先に使っていた 16 個を捨てる
    rng.normal(size=16)
    x = np.linspace(0, 1, 300)
    outcomes = {}
    for k1, ratio, weight in DECAY_CASES:
        y = (weight * np.exp(-k1 * x) + (1 - weight) * np.exp(-k1 / ratio * x)) + rng.normal(0, .005, len(x))
        result = _fit(x, y, "two_exponentials")
        if _reaches_the_noise(result, .005, 1.15):
            outcomes[k1, ratio, weight] = "correct"
        elif result is not None and result["r_squared"] > .9:
            outcomes[k1, ratio, weight] = "silently wrong"
        else:
            outcomes[k1, ratio, weight] = "wrong"
    return outcomes


@pytest.mark.parametrize("model_id, x_scale, y_scale", [
    pytest.param(*case, id="{}-x{:g}-y{:g}".format(*case)) for case in SCALE_CASES
])
def test_a_fit_does_not_depend_on_the_units(model_id, x_scale, y_scale):
    assert scale_case_is_correct(model_id, x_scale, y_scale)


@pytest.mark.parametrize("option, model_id", OPTION_CASES)
def test_a_fit_with_options_does_not_depend_on_the_units(option, model_id):
    assert option_failures(option, model_id) == []


@pytest.mark.parametrize("option", ["plain", "bounds", "robust"])
def test_a_custom_formula_does_not_depend_on_the_units(option):
    """初期値の大きさから、係数ごとの大きさを決める。"""
    data = 3 * np.exp(-_X / .8) + .5 + np.random.default_rng(1).normal(0, .03, len(_X))
    for x_scale in X_SCALES:
        for y_scale in Y_SCALES:
            options = {"bounds": {"t": (0, np.inf)}} if option == "bounds" else {}
            if option == "robust":
                options = {"loss": "soft_l1", "sigma": np.full(len(_X), .03 * y_scale)}
            result = calculate_curve_fit(
                _X * x_scale, data * y_scale, "カスタム数式...", custom_formula="a*exp(-x/t)+c",
                p0_overrides={"a": 6 * y_scale, "t": 2 * x_scale, "c": y_scale}, **options)
            assert _reaches_the_noise(result, .03 * y_scale, 1.3), (x_scale, y_scale)


def test_the_answer_and_its_errors_scale_with_the_units():
    x, clean = _X, _FUNCTIONS["gaussian"](_X, *TRUE_PARAMS["gaussian"])
    y = clean + np.random.default_rng(1).normal(0, .03, len(_X))
    options = {"bounds": {"c": (0, 10)}}, {"sigma": np.full(len(_X), .03)}, {"fixed_params": {"d": .5}}, {}
    for option in options:
        base = calculate_curve_fit(x, y, _LABELS["gaussian"], **option)
        moved_option = {}
        if "bounds" in option:
            moved_option = {"bounds": {"c": (0, 10e-6)}}
        elif "sigma" in option:
            moved_option = {"sigma": option["sigma"] * 1e6}
        elif "fixed_params" in option:
            moved_option = {"fixed_params": {"d": .5e6}}
        moved = calculate_curve_fit(x * 1e-6, y * 1e6, _LABELS["gaussian"], **moved_option)
        units = np.array([1e6, 1e-6, 1e-6, 1e6])
        np.testing.assert_allclose(moved["popt"], base["popt"] * units, rtol=1e-6)
        np.testing.assert_allclose(moved["perr"], base["perr"] * units, rtol=1e-4)


def test_a_coefficient_stays_inside_its_range_after_returning_to_the_units():
    y = _FUNCTIONS["gaussian"](_X, *TRUE_PARAMS["gaussian"])
    limits = {"a": (0.1, 2.3), "c": (.37, 7.1)}
    result = calculate_curve_fit(_X, y, _LABELS["gaussian"], bounds=limits)
    for name, value in zip(result["param_names"], result["popt"]):
        low, high = limits.get(name, (-np.inf, np.inf))
        assert low <= value <= high


@pytest.mark.parametrize("model_id", [
    pytest.param(m, marks=[pytest.mark.xfail(strict=True, reason="V-22")] if m in KNOWN_DIP_FAILURES else [])
    for m in DIP_CASES
])
def test_a_dip_is_fitted_like_a_peak(model_id):
    assert dip_is_correct(model_id)


# 条件ごとの当たり外れは計算の最後の桁で変わるので、数だけを見る
@pytest.mark.xfail(strict=True, reason="V-22, V-23")
def test_two_component_decays_are_found():
    assert list(decay_outcomes().values()).count("correct") >= 23


@pytest.mark.xfail(strict=True, reason="V-22, V-23, V-24")
def test_no_two_component_decay_is_silently_wrong():
    assert [case for case, outcome in decay_outcomes().items() if outcome == "silently wrong"] == []


def _print_table():
    for model_id in TRUE_PARAMS:
        rows = ["".join("o" if scale_case_is_correct(model_id, sx, sy) else "x" for sy in Y_SCALES) for sx in X_SCALES]
        print(f"{model_id:18s}", " ".join(rows))
    print("単位", sum(scale_case_is_correct(*case) for case in SCALE_CASES), "/", len(SCALE_CASES))
    print("下向きのピーク", sum(dip_is_correct(m) for m in DIP_CASES), "/", len(DIP_CASES))
    outcomes = list(decay_outcomes().values())
    print("2成分指数の減衰", outcomes.count("correct"), "/", len(outcomes), "、黙った誤り", outcomes.count("silently wrong"))


if __name__ == "__main__":
    _print_table()
