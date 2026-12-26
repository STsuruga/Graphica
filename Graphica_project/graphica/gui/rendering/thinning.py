"""点の多い線の間引き。見えている範囲に合わせて選び直すので、拡大すると元の点で描かれる。

範囲は、描いた後に見た目の設定やマウスで決まる。そこで、描くときは全体を間引いておき、
キャンバスの draw() の直前(refine_thinned_series)に、足りなければそのデータセットだけ描き直す。
"""
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from graphica.core.analysis import calculate_lttb_downsample
from graphica.gui.rendering import common
from matplotlib.artist import Artist


@dataclass
class ThinnedSeries:
    """間引いて描いたデータセットの、描き直しに要るもの。"""
    dataset: Any
    target_ax: Any
    axis_index: int
    waterfall: Any
    whole: np.ndarray           # 全体を間引いた添字
    x: np.ndarray               # 描いた X(ウォーターフォールのずらしの後)の全点
    shown: np.ndarray           # いま描いている添字
    artists: list = field(default_factory=list)
    containers: list = field(default_factory=list)


def thin_whole(x, y):
    return calculate_lttb_downsample(x, y, common.LTTB_DOWNSAMPLE_TARGET_POINTS)


def with_detail(y, whole, detail):
    """whole のうち detail(始め, 終わり, 点数)の区間だけを、細かく選び直した添字にする。"""
    first, last, n_out = detail
    inside = first + _lowest_and_highest(np.asarray(y[first:last], dtype=float), n_out)
    return np.concatenate([whole[whole < first], inside, whole[whole >= last]])


def _lowest_and_highest(y, n_out):
    """y を等分した区間ごとに、最も低い点と高い点を選ぶ(欠けた値があればそれも残し、線の切れ目を保つ)。

    LTTB は1点ずつ順に決めるので遅く、拡大・移動のたびには使えない。
    """
    size = -(-len(y) * 2 // n_out)
    if size <= 2:
        return np.arange(len(y))
    starts = np.arange(0, len(y), size)
    blocks = np.full((len(starts), size), np.nan)
    blocks.ravel()[:len(y)] = y
    missing = np.isnan(blocks)
    columns = [np.where(missing, np.inf, blocks).argmin(axis=1), np.where(missing, -np.inf, blocks).argmax(axis=1)]
    if np.isnan(y).any():
        columns.append(missing.argmax(axis=1))
    chosen = np.unique(np.concatenate([starts + column for column in columns] + [[0, len(y) - 1]]))
    return chosen[chosen < len(y)]


def _points_between(x, low, high):
    """low〜high を描くのに要る点の区間。枠の縁まで線が届くよう、両外の1点ずつを含む。"""
    first, last = np.searchsorted(x, [low, high], side='left')
    return max(int(first) - 1, 0), min(int(last) + 1, len(x))


def _detail_for_view(series, low, high):
    """見えている範囲に点が足りなければ、細かく描く区間を返す。足りていれば None。"""
    first, last = _points_between(series.x, low, high)
    in_view = last - first
    shown_first, shown_last = np.searchsorted(series.shown, [first, last])
    shown_in_view = int(shown_last - shown_first)
    draws_all = in_view <= common.LTTB_DOWNSAMPLE_THRESHOLD
    enough = in_view if draws_all else common.LTTB_DOWNSAMPLE_TARGET_POINTS * 2 // 3
    if shown_in_view >= enough:
        return None
    # 少し動かすたびに選び直さないよう、左右に1画面ずつ広く取る
    width = high - low
    wide_first, wide_last = _points_between(series.x, low - width, high + width)
    in_wide = wide_last - wide_first
    if in_wide <= common.LTTB_DOWNSAMPLE_THRESHOLD:
        return wide_first, wide_last, in_wide
    if draws_all:
        return first, last, in_view
    if in_wide > 4 * in_view:
        return first, last, common.LTTB_DOWNSAMPLE_TARGET_POINTS
    return wide_first, wide_last, common.LTTB_DOWNSAMPLE_TARGET_POINTS * in_wide // in_view


def _is_complete_in_view(series, low, high):
    first, last = _points_between(series.x, low, high)
    shown_first, shown_last = np.searchsorted(series.shown, [first, last])
    return shown_last - shown_first == last - first


def refine_thinned_series(canvas):
    """間引いた線を、いまの表示範囲に合わせて選び直す。描く直前に呼ぶ。"""
    for dataset_id, series in list(canvas.thinned_series.items()):
        ax = series.target_ax
        low, high = sorted(ax.get_xlim())
        # 日時の X は、軸の単位(日数)にしてから範囲と比べる
        series.x = np.asarray(ax.convert_xunits(series.x), dtype=float)
        detail = _detail_for_view(series, low, high)
        if detail is not None:
            _redraw(canvas, series, detail)
            series = canvas.thinned_series[dataset_id]
            series.x = np.asarray(ax.convert_xunits(series.x), dtype=float)
        if _is_complete_in_view(series, low, high):
            canvas.thinned_dataset_ids.discard(dataset_id)
        else:
            canvas.thinned_dataset_ids.add(dataset_id)


def _redraw(canvas, series, detail):
    """1つのデータセットだけを描き直す。表示範囲・重なりの順・クリックの設定は変えない。"""
    ax, ds = series.target_ax, series.dataset
    pickers = [artist.get_picker() for artist in series.artists]
    # 重なりの順は、軸の中の並びで決まる
    position = min((ax._children.index(a) for a in series.artists if a in ax._children), default=len(ax._children))
    for artist in series.artists:
        if artist in ax._children:
            artist.remove()
    ax.containers[:] = [c for c in ax.containers if not any(c is old for old in series.containers)]

    limits_follow_data = ax.get_autoscalex_on(), ax.get_autoscaley_on()
    ax.get_xlim(), ax.get_ylim()    # 保留中の自動の範囲を先に確定させる
    ax.set_autoscalex_on(False)
    ax.set_autoscaley_on(False)
    try:
        draw_recorded(canvas, ax, series.axis_index, ds, series.waterfall, False, False,
                      detail=detail, whole=series.whole)
        ax.get_xlim(), ax.get_ylim()    # 描いたことで予約された自動の範囲を、止めているうちに流す
    finally:
        ax.set_autoscalex_on(limits_follow_data[0])
        ax.set_autoscaley_on(limits_follow_data[1])

    new = canvas.thinned_series[ds.dataset_id].artists
    if new:
        del ax._children[-len(new):]
        ax._children[position:position] = new
    for artist, picker in zip(new, pickers, strict=False):
        # Line2D.set_picker は None を受け取れない
        artist.set_picker(picker) if picker is not None else Artist.set_picker(artist, None)


def draw_recorded(canvas, target_ax, axis_index, ds, waterfall, is_category_x, full_resolution, **thinning):
    """1D のデータセットを描き、間引いたなら、描いた部品を後で入れ替えられるように控える。"""
    children, containers = len(target_ax._children), len(target_ax.containers)
    canvas._draw_1d_dataset(target_ax, axis_index, ds, waterfall, is_category_x, full_resolution, **thinning)
    common.mark_drawn_artists(target_ax._children[children:], ds.dataset_id)
    series = canvas.thinned_series.get(ds.dataset_id)
    if series is not None:
        series.target_ax, series.axis_index, series.waterfall = target_ax, axis_index, waterfall
        series.artists = target_ax._children[children:]
        series.containers = target_ax.containers[containers:]


def forget_axis(canvas, axis_index):
    """軸を描き直す・消すときに、その軸の控えを捨てる(もう無いデータセットの分も残さない)。"""
    for dataset_id in [i for i, s in canvas.thinned_series.items() if s.axis_index == axis_index]:
        del canvas.thinned_series[dataset_id]
        canvas.thinned_dataset_ids.discard(dataset_id)
        canvas.downsample_index_map.pop(dataset_id, None)
