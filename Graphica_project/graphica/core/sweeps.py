"""行の並びを、X が行って帰る所(サイクリックボルタンメトリーなど)で区切る。

X だけで並べ替えると、行きと帰りの点が交互に混ざって、どちらでもない線になる。
"""
from typing import Any

import numpy as np

# X の範囲に対してこの割合より小さい後戻りは、測定の揺れとみなす
_MIN_RETURN = 0.02
# 1区間の平均がこの点数より少なければ、往復ではなく、並びがばらばらなデータとみなす
_MIN_POINTS_PER_SWEEP = 10


def rising_sweeps(x: Any) -> list[np.ndarray]:
    """区間ごとの行番号(それぞれ X の小さい順)を、行の順に返す。

    昇順・降順・ばらばらのデータは1区間。X が NaN や無限大の行は、どの区間にも入れない。
    """
    x = np.asarray(x, dtype=float)
    rows = np.flatnonzero(np.isfinite(x))
    values = x[rows]
    steps = np.diff(values)
    if len(rows) == 0:
        return []
    if np.all(steps >= 0):
        return [rows]
    starts = [0] if np.all(steps <= 0) else _sweep_starts(values)
    if len(rows) < _MIN_POINTS_PER_SWEEP * len(starts):
        starts = [0]
    return [rows[start:end][np.argsort(values[start:end], kind='stable')]
            for start, end in zip(starts, [*starts[1:], len(rows)])]


def _sweep_starts(values: np.ndarray) -> list[int]:
    """各区間の最初の位置。折り返しの点は前の区間に入れ、同じ X が続くときは2点目から次の区間にする。"""
    tolerance = _MIN_RETURN * float(np.ptp(values))
    starts, farthest, direction = [0], 0, 0
    items = values.tolist()
    for i, value in enumerate(items):
        ahead = value - items[farthest]
        if direction == 0:
            if abs(ahead) > tolerance:
                direction, farthest = (1 if ahead > 0 else -1), i
        elif ahead * direction > 0:
            farthest = i
        elif -ahead * direction > tolerance:
            # 1点だけの区間は、離れた値から測り直した所(0〜10 の後にまた 0 から)なので、次の区間の始まりにする
            if farthest != starts[-1] or farthest == 0:
                starts.append(farthest + 1)
            direction, farthest = -direction, i
    return starts
