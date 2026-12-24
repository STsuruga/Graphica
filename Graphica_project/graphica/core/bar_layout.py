"""棒グラフの幅と、同じ X に重なる複数の棒を横に並べるための位置。"""
from typing import Any

import numpy as np
import pandas as pd

# matplotlib の棒の既定の幅。隣の棒との間隔に対する割合としても使う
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


def _distinct(positions: list[np.ndarray]) -> list[np.ndarray]:
    """重なりを除いた X。0.1 + 0.2 と 0.3 のような計算の誤差は、同じ X とみなす(別の X だと棒の幅が 0 になる)。"""
    unique = [np.unique(p[~pd.isna(p)]) for p in positions]
    every = np.concatenate(unique)
    step = (float(np.ptp(every)) if len(every) else 0.0) * 1e-9 or 1.0
    return [np.unique(np.round(x / step)) * step for x in unique]


def _total_width(values: np.ndarray, from_spacing: bool) -> float:
    """1か所に立つ棒の、全部を合わせた幅。values は重なりを除いた数値の X(小さい順)。"""
    if len(values) < 2:
        return BAR_WIDTH
    gap = float(np.diff(values).min())
    # 隣の X の棒と重ならないように
    narrow = min(1.0, gap)
    if not from_spacing:
        return BAR_WIDTH * narrow
    if values[0] > 0:
        # 対数の軸では、0 をまたぐ棒は消える
        gap = max(min(gap, 2 * float(values[0])), narrow)
    return BAR_WIDTH * gap


def single_bar_width(dataset: Any, is_category_x: bool) -> float:
    """ほかの棒と並べない棒の幅。"""
    if is_category_x or not dataset.bar_width_from_spacing:
        return BAR_WIDTH
    return _total_width(_distinct([_positions(dataset, False)])[0], True)


def as_new_bar(dataset: Any, old_values: dict[str, Any],
               new_values: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """属性の変更(元の値, 新しい値)で棒グラフになるなら、幅を X の間隔に合わせる指定も加える。"""
    if (new_values.get('plot_type') != 'Bar' or old_values.get('plot_type') == 'Bar'
            or 'bar_width_from_spacing' in new_values):
        return old_values, new_values
    return ({**old_values, 'bar_width_from_spacing': dataset.bar_width_from_spacing},
            {**new_values, 'bar_width_from_spacing': True})


def side_by_side_bars(datasets: Any, is_category_x: bool) -> dict[str, tuple[float, float]]:
    """1つのサブプロットに見えているデータセットのうち、並べる棒の {dataset_id: (X のずらし, 幅)}。

    X の値が1つでも重なる棒どうしを、渡された順に左から並べる。重ならない棒と、
    ウォーターフォールでずらした棒は今までの位置のまま(戻り値に入れない)。
    """
    bars = [ds for ds in datasets if ds.plot_type == 'Bar' and not ds.waterfall_enabled]
    if len(bars) < 2:
        return {}
    positions = [_positions(ds, is_category_x) for ds in bars]
    unique = [np.unique(p[~pd.isna(p)]) for p in positions] if is_category_x else _distinct(positions)
    values, counts = np.unique(np.concatenate(unique), return_counts=True)
    shared = values[counts > 1]
    grouped = [ds for ds, x in zip(bars, unique, strict=True) if np.isin(x, shared).any()]
    if not grouped:
        return {}
    # 1本でも前の版の棒があれば、保存したときの幅のまま
    from_spacing = all(ds.bar_width_from_spacing for ds in grouped)
    total = BAR_WIDTH if is_category_x else _total_width(values, from_spacing)
    width = total / len(grouped)
    return {ds.dataset_id: ((i + 0.5) * width - total / 2, width) for i, ds in enumerate(grouped)}
