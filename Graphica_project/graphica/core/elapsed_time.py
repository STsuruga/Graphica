"""日時の X を、計算に使える経過時間の数に直す。"""
from typing import Any, NamedTuple

import numpy as np
import pandas as pd

# (名前, 長さ)。長い順
_UNITS = (
    ("日", np.timedelta64(1, 'D')), ("時間", np.timedelta64(1, 'h')), ("分", np.timedelta64(1, 'm')),
    ("秒", np.timedelta64(1, 's')), ("ミリ秒", np.timedelta64(1, 'ms')),
)


class ElapsedTime(NamedTuple):
    values: np.ndarray
    start: np.datetime64
    unit_name: str
    unit: np.timedelta64

    def times(self, values: Any) -> np.ndarray:
        """経過時間を日時に戻す。"""
        nanoseconds = np.asarray(values, dtype=float) * (self.unit / np.timedelta64(1, 'ns'))
        times: np.ndarray = self.start + np.round(nanoseconds).astype('timedelta64[ns]')
        return times


def elapsed_time(x: Any) -> ElapsedTime | None:
    """最初の時刻からの経過時間。単位は、点の間隔の中央値より短い最大のもの。日時の列でなければ None。欠けた時刻は NaN。"""
    if not pd.api.types.is_datetime64_any_dtype(x):
        return None
    times = np.asarray(x, dtype='datetime64[ns]')
    known = np.sort(times[~np.isnat(times)])
    if len(known) == 0:
        return None
    steps = np.diff(known)
    steps = steps[steps > np.timedelta64(0)]
    step = np.median(steps) if len(steps) else np.timedelta64(1, 'D')
    name, unit = next((entry for entry in _UNITS if entry[1] <= step), _UNITS[-1])
    return ElapsedTime((times - known[0]) / unit, known[0], name, unit)


def time_texts(times: Any) -> list[str]:
    """並べて読める、いちばん短い書き方にそろえる(全部が0時なら日付だけ、同じ日なら時刻だけ)。"""
    index = pd.DatetimeIndex(times)
    if (index == index.normalize()).all():
        return list(index.strftime('%Y-%m-%d'))
    if (index.microsecond != 0).any():
        clock = [f"{time:%H:%M:%S}.{time.microsecond // 1000:03d}" for time in index]
    else:
        clock = list(index.strftime('%H:%M:%S' if (index.second != 0).any() else '%H:%M'))
    if index.normalize().nunique() == 1:
        return clock
    return [f"{day} {time}" for day, time in zip(index.strftime('%Y-%m-%d'), clock, strict=True)]
