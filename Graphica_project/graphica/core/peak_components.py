"""多峰分離の成分ごとの量(高さ・半値全幅・面積・面積比)と、その誤差。

保存した係数と共分散だけから計算するので、前の版の結果からも求められる。
"""
from typing import Any, Callable, Mapping

import numpy as np

QUANTITIES = ('center', 'height', 'fwhm', 'area', 'area_percent')
_GAUSSIAN_FWHM = 2 * np.sqrt(2 * np.log(2))
_GAUSSIAN_AREA_PER_WIDTH = np.sqrt(np.pi / (4 * np.log(2)))


def _numeric_fwhm(shape: Callable[[float], Any], guess: float) -> float:
    """中心から片側へ下がる対称な形の半値全幅。半分まで下がらなければ nan。"""
    half = float(shape(0.0)) / 2
    if not np.isfinite(half) or half == 0 or not np.isfinite(guess) or guess <= 0:
        return np.nan
    low, high = 0.0, guess
    for _step in range(60):
        if float(shape(high)) / half < 1:
            break
        low, high = high, 2 * high
    else:
        return np.nan
    for _step in range(100):
        middle = (low + high) / 2
        low, high = (middle, high) if float(shape(middle)) / half >= 1 else (low, middle)
    return low + high


def _shape_quantities(component_type: str, params: Any, func: Callable[..., Any]) -> tuple[float, float, float]:
    """1つの成分の (高さ, 半値全幅, 面積)。"""
    a, b, width = (float(value) for value in params[:3])
    size = abs(width)
    if component_type == 'gaussian':
        return a, _GAUSSIAN_FWHM * size, a * size * np.sqrt(2 * np.pi)
    if component_type == 'lorentzian':
        return a, 2 * size, a * size * np.pi

    last = float(params[3])
    if component_type in ('pseudo_voigt_fwhm', 'pseudo_voigt'):
        if component_type == 'pseudo_voigt_fwhm':
            fwhm, lorentzian_area = size, np.pi / 2
        else:
            fwhm, lorentzian_area = _numeric_fwhm(lambda x: func(x, a, 0.0, width, last), size), np.pi
        return a, fwhm, a * size * (last * lorentzian_area + (1 - last) * _GAUSSIAN_AREA_PER_WIDTH)
    # フォークト。sigma と gamma が両方とも負なら、向きが逆の同じ形になる。片方だけ負の形は、山にならない
    if width * last < 0 and abs(last) > 1e-3 * size:
        return np.nan, np.nan, np.nan
    guess = _GAUSSIAN_FWHM * size + 2 * abs(last)
    return float(func(0.0, a, 0.0, width, last)), _numeric_fwhm(lambda x: func(x, a, 0.0, width, last), guess), \
        a * np.sign(width)


def _all_quantities(component_type: str, params: np.ndarray, n_components: int, func: Callable[..., Any]) -> np.ndarray:
    """形は (成分, QUANTITIES)。面積の向きがそろわないときは、面積比に意味が無いので nan。"""
    rows = params.reshape(n_components, -1)
    shapes = np.array([_shape_quantities(component_type, row, func) for row in rows])
    areas = shapes[:, 2]
    same_side = np.all(areas > 0) or np.all(areas < 0)
    percent = 100 * areas / areas.sum() if same_side else np.full(n_components, np.nan)
    return np.column_stack([rows[:, 1], shapes, percent])


def component_quantities(fit_result: Mapping[str, Any]) -> list[dict[str, tuple[float | None, float | None]]]:
    """成分ごとの {量の名前: (値, 標準誤差)}。求まらないものは None。多峰分離の結果でなければ空。"""
    from graphica.core.analysis import _MULTI_PEAK_COMPONENT_TYPES

    component_type = str(fit_result.get('component_type'))
    n_components = int(fit_result.get('n_components') or 0)
    info = _MULTI_PEAK_COMPONENT_TYPES.get(component_type)
    if info is None or n_components < 1:
        return []
    n_params = n_components * len(info['param_names'])
    params = np.asarray(fit_result.get('params', []), dtype=float)[:n_params]
    if len(params) != n_params:
        return []
    covariance = np.asarray(fit_result.get('covariance') or [], dtype=float)
    with np.errstate(all='ignore'):
        values = _all_quantities(component_type, params, n_components, info['func'])
        errors = np.full(values.shape, np.nan)
        if covariance.ndim == 2 and min(covariance.shape) >= n_params:
            covariance = covariance[:n_params, :n_params]
            spread = np.sqrt(np.diag(covariance))
            gradient = np.zeros((*values.shape, n_params))
            for i in np.flatnonzero(spread):
                step = max(1e-6 * abs(params[i]), 1e-4 * spread[i] if np.isfinite(spread[i]) else 0.0)
                above, below = params.copy(), params.copy()
                above[i] += step
                below[i] -= step
                gradient[..., i] = (_all_quantities(component_type, above, n_components, info['func'])
                                    - _all_quantities(component_type, below, n_components, info['func'])
                                    ) / (above[i] - below[i])
            errors = np.sqrt(np.einsum('cqi,ij,cqj->cq', gradient, covariance, gradient))

    def plain(value: float) -> float | None:
        return float(value) if np.isfinite(value) else None

    return [{name: (plain(values[c, q]), plain(errors[c, q])) for q, name in enumerate(QUANTITIES)}
            for c in range(n_components)]


def component_curves(fit_result: Mapping[str, Any], x: Any) -> tuple[list[np.ndarray], np.ndarray]:
    """x での (成分ごとの曲線, ベースライン)。成分の曲線にベースラインは入っていない。"""
    from graphica.core.analysis import _MULTI_PEAK_COMPONENT_TYPES, _constant_baseline, _linear_baseline

    info = _MULTI_PEAK_COMPONENT_TYPES[str(fit_result['component_type'])]
    x = np.asarray(x, dtype=float)
    n_components, size = int(fit_result['n_components']), len(info['param_names'])
    params = [float(value) for value in fit_result['params']]
    curves = [np.asarray(info['func'](x, *params[i * size:(i + 1) * size])) for i in range(n_components)]
    rest = params[n_components * size:]
    baselines: dict[str, Callable[..., Any]] = {'constant': _constant_baseline, 'linear': _linear_baseline}
    baseline = baselines.get(str(fit_result.get('baseline_type')))
    return curves, np.zeros(len(x)) if baseline is None else np.asarray(baseline(x, *rest))
