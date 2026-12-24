"""X の間隔が不ぞろいなデータの Savitzky-Golay。窓ごとに、実際の X で多項式を当てはめる。"""
import numpy as np

# 間隔のばらつきがこの割合までなら等間隔とみなす(ファイルに書かれた X の丸めなど)
_EVEN_SPACING = 0.01
# 一度に扱う (窓の数)×(窓幅)。メモリを使いすぎないため
_BLOCK = 2_000_000
# 窓の中の X の種類が次数より少ないと、直交多項式の大きさが 0 になる。その判定
_VANISHED = 1e-20


def is_evenly_spaced(x: np.ndarray) -> bool:
    """x は昇順。"""
    steps = np.diff(x)
    if len(steps) == 0:
        return True
    typical = float(np.median(steps))
    return bool(np.all(np.abs(steps - typical) <= _EVEN_SPACING * typical))


def fit_in_windows(x: np.ndarray, y: np.ndarray, window: int, order: int, deriv: int) -> np.ndarray:
    """各点のまわりの window 点に order 次の多項式を当てはめ、その点での値(か微分)を返す。x は昇順。

    両端は、端の window 点に当てはめた1本の多項式で求める(savgol_filter の mode='interp' と同じ)。
    """
    n = len(x)
    starts = np.clip(np.arange(n) - window // 2, 0, n - window)
    block = max(1, _BLOCK // window)
    return np.concatenate([_fit_block(x, y, starts[i:i + block], np.arange(i, min(i + block, n)), window, order, deriv)
                           for i in range(0, n, block)])


def _fit_block(x: np.ndarray, y: np.ndarray, starts: np.ndarray, targets: np.ndarray,
               window: int, order: int, deriv: int) -> np.ndarray:
    rows = starts[:, None] + np.arange(window)
    width = np.maximum(x[rows[:, -1]] - x[rows[:, 0]], np.finfo(float).tiny)
    u = (x[rows] - x[targets][:, None]) / width[:, None]
    values = y[rows]

    # 窓の点の上で直交する多項式を1次ずつ作る。at[d] は、求める点での d 階微分
    before, now = np.zeros_like(u), np.ones_like(u)
    at_before = np.zeros((deriv + 1, len(targets)))
    at = np.zeros_like(at_before)
    at[0] = 1.0
    norm_before, norm = np.ones(len(targets)), np.full(len(targets), float(window))
    result = np.zeros(len(targets))
    for degree in range(order + 1):
        usable = norm > _VANISHED
        if degree <= deriv and not usable.all():
            raise ValueError("X が同じ点が多く、微分を求められません。窓幅を広げるか、先に「重複X値の平均化」をしてください。")
        result += np.where(usable, np.sum(values * now, axis=1) / np.where(usable, norm, 1.0), 0.0) * at[deriv]
        if degree == order:
            break
        safe = np.where(usable, norm, 1.0)
        shift = np.sum(u * now ** 2, axis=1) / safe
        ratio = norm / norm_before if degree else np.zeros(len(targets))
        following = (u - shift[:, None]) * now - ratio[:, None] * before
        at_following = -shift * at - ratio * at_before
        at_following[1:] += np.arange(1, deriv + 1)[:, None] * at[:-1]
        before, now, at_before, at = now, following, at, at_following
        norm_before, norm = safe, np.where(usable, np.sum(following ** 2, axis=1), 0.0)
    return result / width ** deriv
