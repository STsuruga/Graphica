"""直線と多項式のフィットの係数と標準誤差を、分数で解いた厳密な解と比べる(有効数字 9 桁以上)。"""
import numpy as np
import pytest

from graphica.core.analysis import calculate_curve_fit
from graphica.core.fit_models import BUILTIN_FIT_MODELS
from tests.exact_least_squares import polynomial_fit

RTOL = 1e-9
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


def _assert_matches_the_exact_solution(model_id, x, y, *, used=None, sigma=None, fixed=None, rtol=RTOL, **options):
    fixed = fixed or {}
    powers = POWERS[model_id]
    free = [name for name in powers if name not in fixed]
    used = np.ones(len(x), dtype=bool) if used is None else used
    params, errors = polynomial_fit(
        x[used], y[used], [powers[n] for n in free],
        sigma=sigma[used] if sigma is not None else None, fixed={powers[n]: v for n, v in fixed.items()})

    result = calculate_curve_fit(x, y, _LABELS[model_id], sigma=sigma, fixed_params=fixed, **options)

    index = [result["param_names"].index(name) for name in free]
    np.testing.assert_allclose(result["popt"][index], params, rtol=rtol)
    np.testing.assert_allclose(result["perr"][index], errors, rtol=rtol)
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


@pytest.mark.parametrize("y_scale", [1e-12, 1, 1e12])
@pytest.mark.parametrize("x_scale", [1e-9, 1e-3, 1, 1e6])
def test_any_unit(model_id, x, x_scale, y_scale):
    _assert_matches_the_exact_solution(model_id, x * x_scale, _data(model_id, x) * y_scale)


def test_the_starting_point_does_not_matter(model_id, x):
    name = list(POWERS[model_id])[0]
    _assert_matches_the_exact_solution(model_id, x, _data(model_id, x), p0_overrides={name: 1e12})


def test_large_integers(model_id):
    x = np.arange(1, 11) * 1_000_000
    y = np.arange(1, 11) ** 2 + np.tile([1, -1], 5)
    _assert_matches_the_exact_solution(model_id, x, y)
    result = calculate_curve_fit(x, y, _LABELS[model_id])
    np.testing.assert_allclose(result["residuals"], calculate_curve_fit(x * 1.0, y, _LABELS[model_id])["residuals"])


def _fitted(model_id, x, y, **options):
    result = calculate_curve_fit(x, y, _LABELS[model_id], **options)
    return dict(zip(result["param_names"], result["popt"])), result


def test_a_range_that_holds_the_solution_changes_nothing(model_id, x):
    y = _data(model_id, x)
    free, _ = _fitted(model_id, x, y)
    limited, _ = _fitted(model_id, x, y, bounds={name: (v - 1, v + 1) for name, v in free.items()})
    assert limited == free


@pytest.mark.parametrize("weighted", [False, True])
def test_a_coefficient_at_the_end_of_its_range(model_id, x, weighted):
    """端で止まった係数は、その値に固定したときと同じ。"""
    y, sigma = _data(model_id, x), 0.1 + 0.05 * x if weighted else None
    free, _ = _fitted(model_id, x, y, sigma=sigma)
    name = list(POWERS[model_id])[0]
    limit = free[name] * 0.5
    others = [n for n in POWERS[model_id] if n != name]
    expected, _errors = polynomial_fit(x, y, [POWERS[model_id][n] for n in others], sigma=sigma,
                                       fixed={POWERS[model_id][name]: limit})

    limited, result = _fitted(model_id, x, y, sigma=sigma, bounds={name: (-abs(limit) * 9, limit)})

    assert limited[name] == limit
    np.testing.assert_allclose([limited[n] for n in others], expected, rtol=RTOL)
    assert np.isfinite(result["perr"]).all()


def test_a_range_together_with_a_fixed_coefficient(x):
    y = _data("poly3", x)
    expected, _errors = polynomial_fit(x, y, [2, 1], fixed={3: 0.1, 0: 1.0})
    limited, _ = _fitted("poly3", x, y, fixed_params={"d": 1.0}, bounds={"a": (-1.0, 0.1)})
    assert (limited["a"], limited["d"]) == (0.1, 1.0)
    np.testing.assert_allclose([limited["b"], limited["c"]], expected, rtol=RTOL)


def test_errors_are_infinite_when_the_points_do_not_decide_the_coefficients(model_id, x):
    n = len(POWERS[model_id])
    for xs, ys in ((np.ones(8), np.arange(8.0)), (x[:n], x[:n] ** 2)):
        assert np.isinf(calculate_curve_fit(xs, ys, _LABELS[model_id])["perr"]).all()


def test_an_infinite_value_is_refused(model_id, x):
    y = _data(model_id, x)
    y[3] = np.inf
    with pytest.raises(ValueError):
        calculate_curve_fit(x, y, _LABELS[model_id])


def test_a_range_must_have_a_width(model_id, x):
    with pytest.raises(ValueError):
        calculate_curve_fit(x, _data(model_id, x), _LABELS[model_id], bounds={"a": (1.0, 1.0)})
