"""フィットの結果が、答えとして使えないときの判定と、その理由の文。

判定は「計算は終わったが、答えになっていない」ものだけ。良し悪しの採点はしない。
"""
from typing import Any, Callable, Mapping, Sequence

import numpy as np
from scipy.special import fdtrc

from graphica.core.i18n import tr
from graphica.core.sweeps import rising_sweeps

WORSE_THAN_MEAN = 'worse_than_mean'
STUCK_AT_START = 'stuck_at_start'
SAME_AS_MEAN = 'same_as_mean'
# 後ろに「:係数名,係数名」が付く
AT_LIMIT = 'at_limit'
UNDECIDED = 'undecided'
CANCELLING = 'cancelling'
MIXED_SWEEPS = 'mixed_sweeps'

# 保存した R² の丸めの誤差は、負とみなさない
_R_SQUARED_TOLERANCE = 1e-9
# 残差に残った傾き(係数を動かしたときの曲線の変化と残差の相関)。解では 0 になり、単位に左右されない
_REMAINING_SLOPE = 1e-2
# 行きと帰りの違いが、残差のこの割合を超え、データ全体のばらつきのこの割合も超えたら知らせる
_SWEEPS_IN_RESIDUALS = 0.3
_SWEEPS_IN_DATA = 0.01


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


def compare_with_mean(x: Any, y: Any, residuals: Any, n_free: int, sigma: Any = None, loss: str = 'linear',
                      only_linear: bool = True) -> str | None:
    """平均値の横線よりも合っていないか、ほとんど変わらないか。フィットが小さくしようとした量そのもので比べる。

    重み付きや外れ値に強いフィットは、正しくても R² が負になることがあるので、R² では決めない。
    """
    y, residuals = np.asarray(y, dtype=float), np.asarray(residuals, dtype=float)
    if not np.isfinite(residuals).all():
        return WORSE_THAN_MEAN
    weights = np.ones_like(y) if sigma is None else 1 / np.square(np.asarray(sigma, dtype=float))
    if not np.isfinite(weights).all() or weights.sum() <= 0:
        return None
    level = np.average(y, weights=weights) if loss == 'linear' else np.median(y)
    flat = float(np.sum(loss_values(weights * (y - level) ** 2, loss)[0]))
    fitted = float(np.sum(loss_values(weights * residuals ** 2, loss)[0]))
    # 完全に平らなデータでは、どちらも丸めの誤差だけになる
    rounding = (np.finfo(float).eps * 100 * np.abs(y).max()) ** 2 * weights.sum()
    if fitted > flat * (1 + _R_SQUARED_TOLERANCE) + rounding:
        return WORSE_THAN_MEAN
    if loss != 'linear':
        # 外れ値が両方の大部分を占めるので、除いて比べる
        size = np.sqrt(weights) * np.abs(residuals)
        kept = size <= 7.5 * np.median(size) + np.sqrt(rounding)
        x, y, residuals, weights = np.asarray(x)[kept], y[kept], residuals[kept], weights[kept]
        flat = float(np.sum(weights * (y - np.average(y, weights=weights)) ** 2))
        fitted = float(np.sum(weights * residuals ** 2))
    if flat <= rounding or fitted < 0.5 * flat:
        return None
    # 平らなデータに偶然でも起きる程度の差しかないか、データに形が残っているのに、ほとんど説明していない
    # 位置や幅を選べる式は、平らなデータの偶然の山にも合うので、もっとはっきりした差を求める
    chance = 0.05 if only_linear else 1e-3
    spare, gained = len(y) - n_free, max(n_free - 1, 1)
    if spare > 0 and fdtrc(gained, spare, max(flat - fitted, 0) / gained / (fitted / spare)) > chance:
        return SAME_AS_MEAN
    ordered = residuals[np.argsort(x, kind='stable')]
    has_shape = len(ordered) >= 20 and np.sum(np.diff(ordered) ** 2) < 0.5 * np.sum(ordered ** 2)
    return SAME_AS_MEAN if has_shape and fitted > 0.8 * flat else None


def mixes_sweeps(x: Any, y: Any, residuals: Any) -> bool:
    """X が往復するデータで、行きと帰りの値が違うのに、まとめて当てはめているか。x は行の順。"""
    x, y, residuals = (np.asarray(values, dtype=float) for values in (x, y, residuals))
    sweeps = rising_sweeps(x)
    if len(sweeps) < 2 or not np.isfinite(residuals).all():
        return False
    # 点が少ないのに細かく区切ると、ノイズだけでも違って見える
    n_bins = int(np.clip(len(x) // (10 * len(sweeps)), 1, 10))
    bins = np.minimum((x - x.min()) / np.ptp(x) * n_bins, n_bins - 1).astype(int)
    count, total = np.zeros((len(sweeps), n_bins)), np.zeros((len(sweeps), n_bins))
    for i, rows in enumerate(sweeps):
        count[i] = np.bincount(bins[rows], minlength=n_bins)
        total[i] = np.bincount(bins[rows], residuals[rows], minlength=n_bins)
    each = np.sum(total ** 2 / np.maximum(count, 1), axis=0)
    together = total.sum(axis=0) ** 2 / np.maximum(count.sum(axis=0), 1)
    difference = float(np.sum(each - together))
    return bool(difference > _SWEEPS_IN_RESIDUALS * np.sum(residuals ** 2)
                and difference > _SWEEPS_IN_DATA * np.sum((y - np.mean(y)) ** 2))


def params_at_limit(names: Sequence[str], params: Any, errors: Any, bounds: Mapping[str, Any] | None,
                    fixed: Mapping[str, float] | None) -> list[str]:
    """利用者が決めた範囲の端で止まった係数。"""
    found = []
    for name, value, error in zip(names, params, errors):
        if name in (fixed or {}) or name not in (bounds or {}):
            continue
        low, high = (float(limit) for limit in (bounds or {})[name])
        near = 2e-6 * (high - low if np.isfinite(high - low) else abs(value))
        if np.isfinite(error):
            near = max(near, 1e-3 * error)
        if value - low <= near or high - value <= near:
            found.append(name)
    return found


def undecided_params(func: Callable[..., Any], x: Any, y: Any, names: Sequence[str], params: Any, errors: Any) -> list[str]:
    """誤差が値より大きく、その分だけ動かすと曲線がデータの幅より大きく変わる係数。

    0 に近い切片や位置は、誤差が値より大きくても決まっている。曲線への効き目で見分ける。
    """
    params, height = np.asarray(params, dtype=float), np.ptp(y)
    found = []
    with np.errstate(all='ignore'):
        base = np.asarray(func(x, *params), dtype=float)
        for i, (value, error) in enumerate(zip(params, errors)):
            if not np.isfinite(error) or error <= abs(value):
                continue
            moved = params.copy()
            step = 1e-6 * abs(value) or 1e-6 * error
            moved[i] += step
            change = np.abs(np.asarray(func(x, *moved), dtype=float) - base) * (error / step)
            if np.isfinite(change).all() and change.size and change.max() > height:
                found.append(names[i])
    return found


def cancelling_params(func: Callable[..., Any], x: Any, y: Any, names: Sequence[str], params: Any,
                      linear: Sequence[str]) -> list[str]:
    """打ち消し合ってデータの大きさになっている、桁違いに大きな項の係数。linear は高さや底のように1次で効く係数。"""
    params, x = np.asarray(params, dtype=float), np.asarray(x, dtype=float)
    scaled_x = (x - x.mean()) / (np.ptp(x) or 1.0)
    # 直線や多項式の底は、X が 0 から遠いと正しくても打ち消し合う
    smooth = np.linalg.qr(np.vander(scaled_x, 4))[0]
    indices = [i for i, name in enumerate(names) if name in linear]
    rest = params.copy()
    rest[indices] = 0.0
    found = []
    with np.errstate(all='ignore'):
        base = np.asarray(func(x, *rest), dtype=float) * np.ones_like(x)
        for i in indices:
            alone = rest.copy()
            alone[i] = params[i]
            term = np.asarray(func(x, *alone), dtype=float) * np.ones_like(x) - base
            size = np.abs(term).max()
            if not np.isfinite(size) or size <= 100 * np.abs(y).max():
                continue
            if np.abs(term - smooth @ (smooth.T @ term)).max() > 1e-9 * size:
                found.append(names[i])
    return found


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


def reduced_chi_squared(fit_result: Mapping[str, Any]) -> float | None:
    """χ²/自由度。重み付きでないとき・自由度が 0 のとき・前の版の結果は None。"""
    if not fit_result.get('degrees_of_freedom') or fit_result.get('chi_squared') is None:
        return None
    return float(fit_result['chi_squared'] / fit_result['degrees_of_freedom'])


def _named(codes: Sequence[str], code: str) -> str:
    """「code:a,b」の係数名を、読む形にしたもの。無ければ空。"""
    return next((entry.partition(':')[2].replace(',', ', ') for entry in codes if entry.startswith(code + ':')), '')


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
    if SAME_AS_MEAN in codes:
        reasons.append(tr("平均値の横線とほとんど変わりません。データからは、この式の形をはっきり読み取れません。"))
    if MIXED_SWEEPS in codes:
        reasons.append(tr("X が往復するデータの行きと帰りを、1本の曲線にまとめて当てはめています。値が違うので、"
                          "行きだけ・帰りだけのデータに分けてから当てはめてください。"))
    if names := _named(codes, AT_LIMIT):
        reasons.append(tr("指定した範囲の端で止まった係数があります: {names}。範囲を広げると、答えが変わることがあります。")
                       .format(names=names))
    if names := _named(codes, UNDECIDED):
        reasons.append(tr("誤差が値より大きく、決まっていない係数があります: {names}。データの範囲を広げるか、係数の少ない式を試してください。")
                       .format(names=names))
    if names := _named(codes, CANCELLING):
        reasons.append(tr("データよりずっと大きな値どうしが打ち消し合っています: {names}。この係数の値は、意味のある大きさではありません。")
                       .format(names=names))
    errors = fit_result.get('param_errors')
    if errors and not all(error is None or np.isfinite(error) for error in errors):
        n_free = len(errors) - len(fit_result.get('fixed_params') or {})
        if len(fit_result.get('residuals') or []) == n_free:
            reasons.append(tr("データの点の数が係数の数と同じなので、誤差を見積もれません。"))
        else:
            reasons.append(tr("係数を1つに決められません(誤差が無限大です)。データの範囲か式を見直してください。"))
    return reasons
