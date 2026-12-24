"""外れ値に強いフィットの、外れ値とみなす大きさと、係数の誤差。

大きさを決まった値にすると、Y の単位しだいで、まったく効かなかったり、ほとんどの点を外れ値とみなしたりする。
"""
from typing import Any

import numpy as np

from graphica.core.fit_quality import loss_values

# 残差のばらつき(標準偏差に直したもの)の何倍から外れ値とみなすか。外れ値が無いとき、最小二乗の 95% の精度になる値
CUTOFF_IN_SPREADS = 1.345


def spread_of(residuals: Any, n_free: int = 0) -> float:
    """外れ値に左右されないばらつき(正規分布なら標準偏差)。"""
    residuals = np.asarray(residuals, dtype=float)
    spare = len(residuals) - n_free
    correction = np.sqrt(len(residuals) / spare) if spare > 0 else 1.0
    return float(1.4826 * np.median(np.abs(residuals)) * correction)


def noise_of(x: Any, y: Any) -> float:
    """式を当てる前の、ばらつきの見積もり。両隣の平均との差を使う。"""
    if len(y) < 5:
        return spread_of(y - np.median(y))
    ordered = np.asarray(y, dtype=float)[np.argsort(x, kind='stable')]
    return spread_of(ordered[1:-1] - (ordered[:-2] + ordered[2:]) / 2) / np.sqrt(1.5)


def robust_covariance(jacobian: Any, residuals: Any, loss: str, known_spread: float | None = None) -> np.ndarray:
    """係数の共分散(Huber の漸近式)。residuals は、外れ値とみなす大きさを 1 としたもの。jacobian も同じ単位。

    点の誤差の大きさが分かっているときは、残差から見積もったばらつき(誤差の何倍か)を known_spread に渡して打ち消す。
    """
    n_points, n_free = jacobian.shape
    if n_points <= n_free or not np.isfinite(jacobian).all():
        return np.full((n_free, n_free), np.inf)
    norms = np.linalg.norm(jacobian, axis=0)
    if not norms.all():
        return np.full((n_free, n_free), np.inf)
    _u, singular, vt = np.linalg.svd(jacobian / norms, full_matrices=False)
    if singular[-1] <= singular[0] * np.finfo(float).eps * n_points:
        return np.full((n_free, n_free), np.inf)
    inverse = (vt.T / singular ** 2) @ vt / np.outer(norms, norms)

    squares = residuals ** 2
    pull = residuals * loss_values(squares, loss)[1]
    slope = (squares <= 1).astype(float) if loss == 'huber' else (1 + squares) ** -1.5
    share = float(slope.mean())
    if share <= 0:
        return np.full((n_free, n_free), np.inf)
    correction = 1 + n_free / n_points * float(slope.var()) / share ** 2
    factor = correction ** 2 * float(np.sum(pull ** 2)) / (n_points - n_free) / share ** 2
    return np.asarray(inverse * factor / (1.0 if known_spread is None else known_spread ** 2))
