"""描き終えた図の上に重ねる「この系列だけ」の絵。一覧の行に触れたときに使う(gui/shell/series_highlight.py)。

図は描き直さず、もう描いてある部品を透明な絵に1回だけ描く。画面を待たせないよう、かかる時間を先に見積もり、
予算を超えそうなら描かない。点の多い散布図は、この絵の中だけ点を間引く。
"""
import copy
import logging
import math
from dataclasses import dataclass

import numpy as np
from matplotlib.collections import LineCollection, PathCollection, PolyCollection
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.text import Text

from graphica.gui.rendering.common import drawn_artists

logger = logging.getLogger(__name__)

BUDGET_MS = 50.0
# 散布図・マーカーの点の上限(1系列)と、まとめて浮かせるときの全系列の合計
MAX_POINTS = 5000
MAX_TOTAL_POINTS = 8000
# 点ごとに色が違うと1点ずつ描かれるので遅い
MAX_MAPPED_POINTS = 1500
# 点のラベルは1つずつ文字を並べるので遅い。多いときは浮かせない(線や点は浮かせる)
MAX_LABELS = 10
# これより多い棒は、1つの部品にまとめて描く
MAX_SINGLE_BARS = 60

# 1つあたりの時間(µs)の実測。線は点の数より、画面の上を通る長さで決まる
_PER_VERTEX = 0.2
_PER_STROKE_PIXEL = 0.126
_PER_STROKE_AREA = 0.009
_PER_MARKER = 5.0
_PER_MAPPED_MARKER = 24.0
_PER_SEGMENT = 22.0
_PER_FILL_VERTEX = 1.0
_PER_BAR = 33.0
_PER_SINGLE_BAR = 180.0
_PER_LABEL = 2000.0
_PER_OTHER = 5000.0
_PER_MEGAPIXEL = 4000.0
# これより点の多い線は、長さを測るだけでも時間がかかる。必ず予算を超える
_MAX_MEASURED_VERTICES = 200_000


@dataclass
class SeriesPicture:
    """left と top は、キャンバスの左上から数えた画面のピクセル(拡大率をかけた後)。"""
    pixels: np.ndarray
    left: int
    top: int


def picture_of(canvas, datasets, renderer):
    """datasets だけを描いた透明な絵。描くものが無いか、時間がかかりそうなら None。renderer は図と同じ大きさ。"""
    by_axes = [(ax, artists) for ax in _drawn_axes(canvas) if (artists := _artists_of(ax, datasets))]
    if not by_axes:
        return None
    # 第2 Y 軸の線も同じ場所の拡大図に隠れるので、拡大図は軸ごとではなくまとめて扱う
    insets = [inset for ax in canvas.all_axes for inset in _inset_lines(ax, datasets)]
    limit = min(MAX_POINTS, MAX_TOTAL_POINTS // max(1, len(datasets)))
    cost = renderer.width * renderer.height / 1e6 * _PER_MEGAPIXEL
    cost += sum(_cost(line) for _inset_ax, lines in insets for line in lines)
    lightened = []
    for ax, artists in by_axes:
        for artist in _lighten(ax, artists, limit):
            cost += _cost(artist)
            if cost > BUDGET_MS * 1000:
                return None
            lightened.append(artist)

    renderer.clear()
    pixels = np.asarray(renderer.buffer_rgba())
    for artist in sorted(lightened, key=lambda a: a.get_zorder()):
        artist.draw(renderer)
    # 拡大図は線より手前にあるので、その場所の線を消してから、拡大図の中の線を描く
    for inset_ax, lines in insets:
        _erase(pixels, inset_ax.bbox)
        for line in lines:
            line.draw(renderer)
    left, top, right, bottom = _pixel_box([ax.bbox for ax, _artists in by_axes], pixels.shape)
    return SeriesPicture(pixels[top:bottom, left:right].copy(), left, top)


def _drawn_axes(canvas):
    return [ax for ax in [*canvas.all_axes, *canvas.all_secondary_axes] if ax is not None]


def _artists_of(ax, datasets):
    return [artist for dataset in datasets for artist in drawn_artists(ax, dataset.dataset_id)]


def _inset_lines(ax, datasets):
    """軸の中の拡大図と、その中の datasets の線。[(拡大図の軸, 線のリスト), ...]"""
    wanted = {dataset.dataset_id for dataset in datasets}
    found = []
    for child in ax.child_axes:
        lines = getattr(child, 'series_lines', None)
        if lines is not None:
            found.append((child, [line for dataset_id, line in lines if dataset_id in wanted]))
    return found


def _pixel_box(boxes, shape):
    height, width = shape[:2]
    left = max(0, math.floor(min(box.x0 for box in boxes)) - 1)
    right = min(width, math.ceil(max(box.x1 for box in boxes)) + 1)
    top = max(0, math.floor(height - max(box.y1 for box in boxes)) - 1)
    bottom = min(height, math.ceil(height - min(box.y0 for box in boxes)) + 1)
    return left, top, right, bottom


def _erase(pixels, box):
    left, top, right, bottom = _pixel_box([box], pixels.shape)
    pixels[top:bottom, left:right] = 0


# --- 絵の中だけの間引き ---

def _lighten(ax, artists, limit):
    """重い部品を、間引いた写しに替える。元の部品は変えない。"""
    labels = [a for a in artists if isinstance(a, Text)]
    if len(labels) > MAX_LABELS:
        artists = [a for a in artists if not isinstance(a, Text)]
    bars = [a for a in artists if type(a) is Rectangle]
    if len(bars) > MAX_SINGLE_BARS:
        artists = [a for a in artists if type(a) is not Rectangle] + [_joined_bars(ax, bars)]
    return [_with_fewer_points(ax, artist, limit) for artist in artists]


def _with_fewer_points(ax, artist, limit):
    if isinstance(artist, PathCollection):
        offsets = artist.get_offsets()
        if _is_mapped(artist, len(offsets)):
            limit = min(limit, MAX_MAPPED_POINTS)
        if len(offsets) > limit:
            in_data = artist.get_offset_transform() is ax.transData
            return _collection_with(artist, _points_to_keep(ax, np.asarray(offsets), limit, in_data), len(offsets))
    elif isinstance(artist, Line2D) and _has_markers(artist) and artist.get_markevery() is None:
        points = artist.get_xydata()
        if len(points) > limit:
            keep = np.zeros(len(points), dtype=bool)
            keep[_points_to_keep(ax, points, limit, artist.get_transform() is ax.transData)] = True
            artist = copy.copy(artist)
            artist.set_markevery(keep)
    return artist


def _points_to_keep(ax, points, limit, in_data):
    """残す点の添字。見えている点から、毎回同じになるように無作為に選ぶ(等間隔に選ぶと、周期のあるデータの形が変わる)。"""
    rows = np.arange(len(points))
    if in_data:
        (x0, x1), (y0, y1) = sorted(ax.get_xlim()), sorted(ax.get_ylim())
        x, y = points[:, 0], points[:, 1]
        rows = np.flatnonzero((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1))
    if len(rows) > limit:
        rows = np.sort(np.random.default_rng(0).choice(rows, limit, replace=False))
    return rows


# 点ごとに値を持てる、matplotlib の散布図の属性
_PER_POINT_ATTRIBUTES = ('_offsets', '_A', '_alpha', '_sizes', '_transforms', '_facecolors', '_edgecolors',
                         '_original_facecolor', '_original_edgecolor', '_linewidths', '_us_lw', '_linestyles',
                         '_us_linestyles', '_antialiaseds')


def _collection_with(collection, rows, count):
    lighter = copy.copy(collection)
    for name in _PER_POINT_ATTRIBUTES:
        values = getattr(lighter, name, None)
        if isinstance(values, np.ndarray) and values.ndim and len(values) == count:
            setattr(lighter, name, values[rows])
        elif isinstance(values, (list, tuple)) and len(values) == count:
            setattr(lighter, name, [values[row] for row in rows])
    return lighter


def _joined_bars(ax, bars):
    corners = np.array([bar.get_bbox().get_points() for bar in bars])
    (x0, y0), (x1, y1) = corners[:, 0].T, corners[:, 1].T
    outlines = np.stack([np.column_stack(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], axis=1)
    joined = PolyCollection(
        outlines, transform=ax.transData, zorder=bars[0].get_zorder(),
        facecolors=[bar.get_facecolor() for bar in bars], edgecolors=[bar.get_edgecolor() for bar in bars],
        linewidths=[bar.get_linewidth() for bar in bars])
    joined.set_figure(ax.get_figure(root=True))
    joined.set_clip_box(ax.bbox)
    return joined


# --- かかる時間の見積もり(µs) ---

def _is_mapped(collection, count):
    colors = collection.get_facecolor()
    return collection.get_array() is not None or (count > 1 and len(colors) == count)


def _has_markers(line):
    return line.get_marker() not in (None, 'None', 'none', '', ' ')


def _stroke_cost(transform, segments, linewidth, dpi):
    """segments は (…, 点, 2)。枠の外は描かれないので、見積もりを増やさないよう枠の大きさで頭打ちにする。"""
    points = transform.transform(np.asarray(segments, dtype=float).reshape(-1, 2)).reshape(np.shape(segments))
    steps = np.diff(np.clip(np.nan_to_num(points, nan=0.0), -1e4, 1e4), axis=-2)
    length = float(np.hypot(steps[..., 0], steps[..., 1]).sum())
    return length * (_PER_STROKE_PIXEL + _PER_STROKE_AREA * linewidth * dpi / 72)


def _cost(artist):
    if isinstance(artist, Text):
        return _PER_LABEL
    if isinstance(artist, PathCollection):
        count = len(artist.get_offsets())
        return count * (_PER_MAPPED_MARKER if _is_mapped(artist, count) else _PER_MARKER)
    if isinstance(artist, Line2D):
        return _line_cost(artist)
    if isinstance(artist, LineCollection):
        segments = artist.get_segments()
        if len(segments) > _MAX_MEASURED_VERTICES or len({len(s) for s in segments}) > 1:
            return len(segments) * 2 * _PER_SEGMENT
        if not segments:
            return 0.0
        width = float(np.max(artist.get_linewidth()))
        return len(segments) * _PER_SEGMENT + _stroke_cost(
            artist.get_transform(), np.array(segments), width, artist.get_figure(root=True).dpi)
    if isinstance(artist, PolyCollection):
        paths = artist.get_paths()
        return len(paths) * _PER_BAR + sum(len(path.vertices) for path in paths) * _PER_FILL_VERTEX
    if isinstance(artist, Rectangle):
        return _PER_SINGLE_BAR
    return _PER_OTHER


def _line_cost(line):
    points = line.get_xydata()
    if len(points) > _MAX_MEASURED_VERTICES:
        return math.inf
    cost = len(points) * _PER_VERTEX
    if line.get_linestyle() not in ('None', 'none', '', ' ') and line.get_linewidth() > 0:
        cost += _stroke_cost(line.get_transform(), points, line.get_linewidth(), line.get_figure(root=True).dpi)
    if _has_markers(line):
        every = line.get_markevery()
        shown = int(np.count_nonzero(every)) if isinstance(every, np.ndarray) else len(points)
        cost += shown * _PER_MARKER
    return cost
