"""係数について1次の式(直線・多項式)の最小二乗を、反復せずに解く。

反復計算は出発点からの相対的な変化で止まるので、X や Y の単位しだいで、解の手前で「収束」する。
"""
from typing import Any

import numpy as np
from scipy.optimize import lsq_linear


def solve_linear_least_squares(columns: Any, y: Any, sigma: Any = None, lower: Any = None,
                               upper: Any = None, absolute_sigma: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """y ≈ Σ 係数 * columns[i] の係数と共分散。

    共分散の決まりは scipy の curve_fit と同じ: absolute_sigma なら sigma を誤差の大きさとして使い、
    そうでなければ(sigma が無いときも)残差のばらつきから見積もる。
    決められないとき(点の数が係数の数以下、列が独立でない)は inf。範囲の端に当たった係数の誤差も、範囲が無いものとして出す。
    """
    matrix = np.column_stack([np.asarray(column, dtype=float) for column in columns])
    target = np.asarray(y, dtype=float)
    from_residuals = sigma is None or not absolute_sigma
    if sigma is not None:
        weights = 1.0 / np.asarray(sigma, dtype=float)
        matrix, target = matrix * weights[:, None], target * weights
    n_points, n_params = matrix.shape

    # x と x**3 のように桁の違う列をそのまま解くと、小さい列が丸めの誤差に埋もれる
    norms = np.linalg.norm(matrix, axis=0)
    norms[norms == 0] = 1.0
    scaled = matrix / norms

    u, singular, vt = np.linalg.svd(scaled, full_matrices=False)
    independent = singular > singular[0] * np.finfo(float).eps * max(n_points, n_params)
    inverse = np.where(independent, 1.0 / np.where(independent, singular, 1.0), 0.0)

    def solve(values: np.ndarray) -> np.ndarray:
        return np.asarray(vt.T @ (inverse * (u.T @ values)))

    solution = solve(target)
    # 1回目の丸めの誤差を、残差をもう一度解いて減らす
    solution = solution + solve(target - scaled @ solution)
    params = solution / norms

    if lower is not None and upper is not None:
        lower, upper = np.asarray(lower, dtype=float), np.asarray(upper, dtype=float)
        if np.any(lower >= upper):
            raise ValueError("Each lower bound must be strictly less than each upper bound.")
        if np.any(params < lower) or np.any(params > upper):
            bounded = lsq_linear(scaled, target, bounds=(lower * norms, upper * norms), method='bvls')
            solution = bounded.x
            params = np.clip(solution / norms, lower, upper)

    if not independent.all() or (from_residuals and n_points <= n_params):
        return params, np.full((n_params, n_params), np.inf)
    covariance = (vt.T * inverse ** 2) @ vt / np.outer(norms, norms)
    if from_residuals:
        covariance = covariance * (np.sum((target - scaled @ solution) ** 2) / (n_points - n_params))
    return params, covariance
