"""フィットの結果が、答えとして使えないときの判定と、その理由の文。

判定は「計算は終わったが、答えになっていない」ものだけ。良し悪しの採点はしない。
"""
from typing import Any, Callable, Mapping

import numpy as np

from graphica.core.i18n import tr

WORSE_THAN_MEAN = 'worse_than_mean'
STUCK_AT_START = 'stuck_at_start'

# 保存した R² の丸めの誤差は、負とみなさない
_R_SQUARED_TOLERANCE = 1e-9
# 残差に残った傾き(係数を動かしたときの曲線の変化と残差の相関)。解では 0 になり、単位に左右されない
_REMAINING_SLOPE = 1e-2


def loss_values(z: Any, loss: str) -> tuple[Any, Any]:
    """scipy の least_squares と同じ損失の値と傾き(z は残差の2乗)。"""
    if loss == 'soft_l1':
        return 2 * (np.sqrt(1 + z) - 1), 1 / np.sqrt(1 + z)
    if loss == 'huber':
        large = np.sqrt(np.maximum(z, 1.0))
        return np.where(z <= 1, z, 2 * large - 1), 1 / large
    return z, np.ones_like(z)


def is_already_good(x: Any, y: Any, residuals: Any) -> bool:
    """残差がノイズだけに見えるか(X の順に並べたとき、隣どうしが似ていない)。"""
    if len(residuals) < 20 or not np.isfinite(residuals).all():
        return False
    ordered = np.asarray(residuals, dtype=float)[np.argsort(x, kind='stable')]
    total = np.sum(ordered ** 2)
    if total <= 1e-24 * np.sum(np.square(y)):
        return True
    return bool(total < 0.1 * np.sum((y - np.mean(y)) ** 2) and np.sum(np.diff(ordered) ** 2) > 1.5 * total)


def is_worse_than_mean(y: Any, residuals: Any, sigma: Any = None, loss: str = 'linear') -> bool:
    """平均値の横線よりも合っていないか。フィットが小さくしようとした量そのもので比べる。

    重み付きや外れ値に強いフィットは、正しくても R² が負になることがあるので、R² では決めない。
    """
    y, residuals = np.asarray(y, dtype=float), np.asarray(residuals, dtype=float)
    if not np.isfinite(residuals).all():
        return True
    weights = np.ones_like(y) if sigma is None else 1 / np.square(np.asarray(sigma, dtype=float))
    if not np.isfinite(weights).all() or weights.sum() <= 0:
        return False
    level = np.average(y, weights=weights) if loss == 'linear' else np.median(y)
    flat, _slope = loss_values(weights * (y - level) ** 2, loss)
    fitted, _slope = loss_values(weights * residuals ** 2, loss)
    # 完全に平らなデータでは、どちらも丸めの誤差だけになる
    rounding = (np.finfo(float).eps * 100 * np.abs(y).max()) ** 2 * weights.sum()
    return bool(fitted.sum() > flat.sum() * (1 + _R_SQUARED_TOLERANCE) + rounding)


def is_stuck_at_start(func: Callable[..., Any], x: Any, residuals: Any, start: Any, params: Any,
                      sigma: Any = None, loss: str = 'linear', at_limit: Any = None) -> bool:
    """出発点から動かず、しかもそこが答えでないか。正解から始めて動かなかったものは含めない。"""
    start, params = np.asarray(start, dtype=float), np.asarray(params, dtype=float)
    if np.any(np.abs(params - start) > 1e-6 * np.abs(start)):
        return False
    scale = np.ones_like(residuals) if sigma is None else 1 / np.asarray(sigma, dtype=float)
    scaled = residuals * scale
    scaled = scaled * loss_values(scaled ** 2, loss)[1]
    base = np.asarray(func(x, *params), dtype=float)
    for i, value in enumerate(params):
        if at_limit is not None and at_limit[i]:
            continue
        moved = params.copy()
        moved[i] += 1e-7 * abs(value) or 1e-7
        change = (np.asarray(func(x, *moved), dtype=float) - base) * scale
        size = np.linalg.norm(change) * np.linalg.norm(scaled)
        if np.isfinite(size) and size > 0 and abs(change @ scaled) / size > _REMAINING_SLOPE:
            return True
    return False


def fit_problems(fit_result: Mapping[str, Any]) -> list[str]:
    """保存したフィット結果(Dataset.fit_result)が答えとして使えない理由。問題が無ければ空。"""
    codes = list(fit_result.get('problems') or [])
    r_squared = fit_result.get('r_squared')
    plain = not fit_result.get('weighted') and fit_result.get('loss', 'linear') == 'linear'
    # 判定を保存していなかった版の結果
    if WORSE_THAN_MEAN not in codes and plain and r_squared is not None and not r_squared >= -_R_SQUARED_TOLERANCE:
        codes.append(WORSE_THAN_MEAN)

    reasons = []
    if WORSE_THAN_MEAN in codes:
        reasons.append(tr("平均値の横線を引くよりも、データに合っていません。初期値か式を見直してください。"))
    if STUCK_AT_START in codes:
        reasons.append(tr("計算が初期値からほとんど動かずに止まりました。この値は答えではありません。初期値を変えてみてください。"))
    errors = fit_result.get('param_errors')
    if errors and not all(error is None or np.isfinite(error) for error in errors):
        n_free = len(errors) - len(fit_result.get('fixed_params') or {})
        if len(fit_result.get('residuals') or []) == n_free:
            reasons.append(tr("データの点の数が係数の数と同じなので、誤差を見積もれません。"))
        else:
            reasons.append(tr("係数を1つに決められません(誤差が無限大です)。データの範囲か式を見直してください。"))
    return reasons
