"""同じ X に重なる複数の棒グラフを、横に並べるための位置と幅。"""
from typing import Any

import numpy as np
import pandas as pd

# matplotlib の棒の既定の幅。1系列だけの棒と同じ幅の中に並べる
BAR_WIDTH = 0.8


def _positions(dataset: Any, is_category_x: bool) -> np.ndarray:
    """重なりを調べるための X。日時は軸の単位と同じ日数に、カテゴリは文字列にする。"""
    x = dataset.x_data
    if is_category_x:
        return np.array([str(value) for value in x])
    if pd.api.types.is_datetime64_any_dtype(x):
        days: np.ndarray = (pd.DatetimeIndex(x) - pd.Timestamp(0)) / pd.Timedelta(days=1)
        return np.asarray(days, dtype=float)
    return np.asarray(x, dtype=float)


def side_by_side_bars(datasets: Any, is_category_x: bool) -> dict[str, tuple[float, float]]:
    """1つのサブプロットに見えているデータセットのうち、並べる棒の {dataset_id: (X のずらし, 幅)}。

    X の値が1つでも重なる棒どうしを、渡された順に左から並べる。重ならない棒と、
    ウォーターフォールでずらした棒は今までの位置のまま(戻り値に入れない)。
    """
    bars = [ds for ds in datasets if ds.plot_type == 'Bar' and not ds.waterfall_enabled]
    if len(bars) < 2:
        return {}
    positions = [_positions(ds, is_category_x) for ds in bars]
    unique = [np.unique(p[~pd.isna(p)]) for p in positions]
    if not is_category_x:
        # 0.1 + 0.2 と 0.3 のような計算の誤差は、同じ X とみなす(別の X だと棒の幅が 0 になる)
        every = np.concatenate(unique)
        step = (float(np.ptp(every)) if len(every) else 0.0) * 1e-9 or 1.0
        unique = [np.unique(np.round(x / step)) * step for x in unique]
    values, counts = np.unique(np.concatenate(unique), return_counts=True)
    shared = values[counts > 1]
    grouped = [ds for ds, x in zip(bars, unique, strict=True) if np.isin(x, shared).any()]
    if not grouped:
        return {}
    total = BAR_WIDTH
    if not is_category_x and len(values) > 1:
        # 隣の X の棒と重ならないように
        total *= min(1.0, float(np.diff(values).min()))
    width = total / len(grouped)
    return {ds.dataset_id: ((i + 0.5) * width - total / 2, width) for i, ds in enumerate(grouped)}
