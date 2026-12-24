"""直線と多項式のフィットの係数と標準誤差を、分数で解いた厳密な解と比べる(有効数字 4 桁以上)。"""
import numpy as np
import pytest

from graphica.core.analysis import calculate_curve_fit
from graphica.core.fit_models import BUILTIN_FIT_MODELS
from tests.exact_least_squares import polynomial_fit

RTOL = 1e-4
_LABELS = {m.model_id: m.menu_label for m in BUILTIN_FIT_MODELS}
# 係数の名前 -> x の何乗に掛かるか
POWERS = {
    "linear": {"a": 1, "b": 0},
    "poly2": {"a": 2, "b": 1, "c": 0},
    "poly3": {"a": 3, "b": 2, "c": 1, "d": 0},
}
_TRUE = {"linear": (2.0, 1.0), "poly2": (0.5, -3.0, 2.0), "poly3": (0.25, -2.0, 2.0, 1.0)}


def _data(model_id, x):
    y = sum(c * x ** p for c, p in zip(_TRUE[model_id], POWERS[model_id].values()))
    return y + np.random.default_rng(3).normal(0, 0.05 * np.ptp(y), len(x))


def _assert_matches_the_exact_solution(model_id, x, y, *, used=None, sigma=None, fixed=None, **options):
    fixed = fixed or {}
    powers = POWERS[model_id]
    free = [name for name in powers if name not in fixed]
    used = np.ones(len(x), dtype=bool) if used is None else used
    params, errors = polynomial_fit(
        x[used], y[used], [powers[n] for n in free],
        sigma=sigma[used] if sigma is not None else None, fixed={powers[n]: v for n, v in fixed.items()})

    result = calculate_curve_fit(x, y, _LABELS[model_id], sigma=sigma, fixed_params=fixed, **options)

    index = [result["param_names"].index(name) for name in free]
    np.testing.assert_allclose(result["popt"][index], params, rtol=RTOL)
    np.testing.assert_allclose(result["perr"][index], errors, rtol=RTOL)
    for name, value in fixed.items():
        assert result["popt"][result["param_names"].index(name)] == value
        assert result["perr"][result["param_names"].index(name)] == 0


@pytest.fixture(params=list(POWERS))
def model_id(request):
    return request.param


@pytest.fixture
def x():
    return np.linspace(0.5, 9.5, 25)


def test_plain(model_id, x):
    _assert_matches_the_exact_solution(model_id, x, _data(model_id, x))


def test_an_x_far_from_zero(model_id):
    # 波数や温度のように 0 から離れた X。係数どうしの打ち消し合いが大きい
    x = np.linspace(273.0, 373.0, 21)
    _assert_matches_the_exact_solution(model_id, x, 1e-3 * x ** 2 + np.random.default_rng(4).normal(0, 0.1, len(x)))


def test_weights(model_id, x):
    _assert_matches_the_exact_solution(model_id, x, _data(model_id, x), sigma=0.1 + 0.05 * x)


def test_a_fixed_intercept(model_id, x):
    _assert_matches_the_exact_solution(model_id, x, _data(model_id, x), fixed={list(POWERS[model_id])[-1]: 0.0})


def test_a_range(model_id, x):
    _assert_matches_the_exact_solution(model_id, x, _data(model_id, x), x_range=(2.0, 8.0), used=(x >= 2) & (x <= 8))


def test_everything_at_once(model_id, x):
    _assert_matches_the_exact_solution(
        model_id, x, _data(model_id, x), sigma=0.1 + 0.05 * x, x_range=(2.0, 8.0), used=(x >= 2) & (x <= 8),
        fixed={list(POWERS[model_id])[0]: 0.3})
