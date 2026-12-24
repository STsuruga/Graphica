"""フィット曲線を描くための点。"""
from typing import Any, Callable

import numpy as np

EVEN_POINTS = 200
MAX_DATA_POINTS = 1000
MAX_POINTS = 5000
MAX_ROUNDS = 14
# 折れ線と曲線の差を、曲線の高さのこの割合の 1/4 ほどまで許す
BEND_LIMIT = 2e-3


def _merge(*groups: Any) -> np.ndarray:
    """並べて1つにする。丸めの差しかない点は1つにまとめ、両端は残す。"""
    x = np.unique(np.concatenate(groups))
    keep = np.append(True, np.diff(x) > 1e-12 * (x[-1] - x[0]))
    keep[-1] = True
    return np.asarray(x[keep])


def _thin(values: np.ndarray, count: int) -> np.ndarray:
    if len(values) <= count:
        return values
    return values[np.round(np.linspace(0, len(values) - 1, count)).astype(int)]


def curve_points(func: Callable[[Any], Any], x_data: Any) -> tuple[np.ndarray, np.ndarray]:
    """曲線の (x, y)。等間隔の点とデータの点に、曲がりの大きい所の点を足す。

    func には、いつも全部の点を小さい順に渡す(点の一部だけでは計算できない関数があるため)。
    """
    def evaluate(x: np.ndarray) -> np.ndarray:
        # X によらない式は、数を1つだけ返すことがある
        return np.asarray(func(x) * np.ones(len(x)))

    data = np.unique(np.asarray(x_data, dtype=float))
    low, high = float(data[0]), float(data[-1])
    even = np.linspace(low, high, EVEN_POINTS)
    if not high > low:
        return even, evaluate(even)
    groups = [even, _thin(data, MAX_DATA_POINTS)]
    if low > 0 and high > 100 * low:
        # 対数の X 軸でも折れて見えないように
        groups.append(np.clip(np.geomspace(low, high, EVEN_POINTS), low, high))
    x = _merge(*groups)
    y = evaluate(x)

    if len(data) > MAX_DATA_POINTS:
        # 間引いたデータの点に、曲線の細い所が入っていれば戻す
        with np.errstate(all='ignore'):
            on_data = evaluate(data)
            missed = np.abs(on_data - np.interp(data, x, y)) > BEND_LIMIT * _height(y, on_data)
        x = _merge(x, _thin(data[missed], MAX_POINTS // 3))
        y = evaluate(x)

    for _round in range(MAX_ROUNDS):
        with np.errstate(all='ignore'):
            share = (x[1:-1] - x[:-2]) / (x[2:] - x[:-2])
            bend = np.abs(y[1:-1] - (y[:-2] + share * (y[2:] - y[:-2])))
            bent = np.append(np.append(False, bend > BEND_LIMIT * _height(y)), False)
        split = np.flatnonzero(bent[:-1] | bent[1:])
        if not len(split) or len(x) + len(split) > MAX_POINTS:
            break
        finer = _merge(x, (x[split] + x[split + 1]) / 2)
        if len(finer) == len(x):
            break
        x, y = finer, evaluate(finer)
    return x, y


def _height(*curves: Any) -> float:
    values = np.concatenate(curves)
    values = values[np.isfinite(values)]
    return float(np.ptp(values)) if len(values) else np.inf
