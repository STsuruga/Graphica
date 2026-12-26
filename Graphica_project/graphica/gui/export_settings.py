"""書き出しの経路で共有するもの。matplotlib の rcParams は、書き出しの経路すべてがこれを使うこと。"""
import io
import math
import re
from contextlib import ExitStack, contextmanager
from typing import NamedTuple

import matplotlib as mpl
import numpy as np
from matplotlib.backends.backend_pdf import Op, PdfFile, PdfPages
from matplotlib.cbook import STEP_LOOKUP_MAP
from matplotlib.collections import LineCollection, PathCollection, PolyCollection, QuadMesh
from matplotlib.colors import to_rgba_array
from matplotlib.contour import ContourSet
from matplotlib.legend import Legend
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon, Rectangle
from matplotlib.path import Path
from matplotlib.transforms import Bbox
from PIL import Image

from graphica.core.i18n import tr

# 枠を切り落とすのはベクター形式だけ(ラスタは枠の外を描かないので同じ)
CROPPABLE_FORMATS = ('svg', 'pdf', 'eps', 'ps')

# 絵のように縮めて書き出せる形式(拡張子が無いときは PNG になる)
SCALABLE_FORMATS = ('png', 'pdf', 'svg', 'tif', 'tiff', 'jpg', 'jpeg', 'eps', '')
# 透過を持てない形式(透過のまま渡すと、暗い配色の明るい文字が白い背景に消える)
_OPAQUE_FORMATS = ('jpg', 'jpeg')
# 画像の保存の設定。JPEG は文字と細い線がにじまないように色を間引かず、TIFF は劣化しない圧縮をかける
_PIL_OPTIONS = {
    'jpg': {'quality': 95, 'subsampling': 0}, 'jpeg': {'quality': 95, 'subsampling': 0},
    'tif': {'compression': 'tiff_lzw'}, 'tiff': {'compression': 'tiff_lzw'},
}
# これより下げると小さな文字が描けない(FreeType が文字の大きさ 1 画素未満を拒む。4pt の文字で 10 dpi 程度が下限)
MIN_TEXT_DPI = 20.0
# 配置を測るときの画素数の上限
_LAYOUT_MAX_PIXELS = 4000 * 4000

# これより小さいはみ出し(インチ)は無視する
_OVERFLOW_TOLERANCE_IN = 1e-3
_FRAME_MAX_PASSES = 8
# はみ出しに合わせて図を縮める下限(元の大きさに対する割合)
_FRAME_MIN_SCALE = 0.3
# 2D マップのマスの境目を覆う縁の太さ(ポイント)
_MESH_SEAM_WIDTH = 0.4


def export_rc_params(fmt, svg_text_as_path=False):
    """mpl.rc_context() に渡す辞書。

    SVG は文字をテキストのまま残すか、パスにするか。PDF はフォントを TrueType(Type 42)で埋め込む
    (既定の Type 3 だとベクター編集ソフトで文字を編集できない)。EPS は Type 42 だと matplotlib が字形の名前を
    取り違えて日本語などが消えるので、Type 3 にする。ラスタは何もしない。
    fmt の先頭のドットと大文字小文字は無視する。
    """
    fmt = (fmt or '').lower().lstrip('.')
    if fmt == 'svg':
        return {'svg.fonttype': 'path' if svg_text_as_path else 'none'}
    if fmt == 'pdf':
        return {'pdf.fonttype': 42}
    if fmt in ('ps', 'eps'):
        return {'ps.fonttype': 3}
    return {}


def is_croppable_format(fmt):
    return (fmt or '').lower().lstrip('.') in CROPPABLE_FORMATS


def _overflow(figure):
    """図の外にはみ出している幅(左, 下, 右, 上。インチ)。"""
    width, height = figure.get_size_inches()
    box = figure.get_tightbbox()
    if box is None or not np.all(np.isfinite(box.extents)):
        return 0.0, 0.0, 0.0, 0.0
    sides = (-box.x0, -box.y0, box.x1 - width, box.y1 - height)
    return tuple(float(side) if side > _OVERFLOW_TOLERANCE_IN else 0.0 for side in sides)


def _output_size(size, raster_dpi):
    """書き出す大きさ(インチ)。raster_dpi を渡すと画素の端数を丸める。"""
    if not raster_dpi:
        return size
    # Agg は画素数を切り捨てるので、わずかに足しておく
    return tuple((round(v * raster_dpi) + 0.01) / raster_dpi for v in size)


@contextmanager
def exact_output_frame(figure, raster_dpi=None):
    """図の大きさぴったりに書き出すための savefig の bbox_inches を渡す(抜けたら図を元の大きさに戻す)。

    bbox_inches='tight' は余白を詰めるので、指定した大きさより数ミリ小さくなる。ここでは余白を残し、枠の外に置いた凡例や
    自由配置の軸ラベルのようにはみ出すものがあるときだけ、図を縮めて全体が指定した大きさに入るようにする。
    とても小さい図で縮めても収まらないときは、切り落とさずに大きくする。raster_dpi を渡すと画素の端数を丸める。
    """
    figure.draw_without_rendering()
    original = tuple(float(v) for v in figure.get_size_inches())
    target = _output_size(original, raster_dpi)
    refit = getattr(figure.canvas, '_fit_layout', None)
    resized = False
    try:
        for _ in range(_FRAME_MAX_PASSES):
            left, bottom, right, top = _overflow(figure)
            width, height = figure.get_size_inches()
            spare_x = target[0] - (width + left + right)
            spare_y = target[1] - (height + bottom + top)
            if spare_x >= -_OVERFLOW_TOLERANCE_IN and spare_y >= -_OVERFLOW_TOLERANCE_IN:
                break
            new_size = (width + min(spare_x, 0.0), height + min(spare_y, 0.0))
            if any(new < full * _FRAME_MIN_SCALE for new, full in zip(new_size, target)):
                break
            # forward=False: 画面のウィジェットの大きさは変えない
            figure.set_size_inches(*new_size, forward=False)
            resized = True
            if refit is not None:
                refit()
            figure.draw_without_rendering()
        left, bottom, right, top = _overflow(figure)
        width, height = figure.get_size_inches()
        spare_x = max(target[0] - (width + left + right), 0.0)
        spare_y = max(target[1] - (height + bottom + top), 0.0)
        x0, y0 = -left - spare_x / 2, -bottom - spare_y / 2
        yield Bbox.from_bounds(x0, y0, max(target[0], width + left + right), max(target[1], height + bottom + top))
    finally:
        if resized:
            figure.set_size_inches(*original, forward=False)
            if refit is not None:
                refit()


@contextmanager
def mesh_seams_covered(figure, enabled=True, keeps_alpha=True):
    """2D マップのマスの境目に、ベクター形式でだけ見える白い細い線が出ないようにする(抜けたら元に戻す)。

    隣り合う塗りの縁を表示側がぼかすので、すき間から下地が透ける。マスを同じ色の細い縁で覆う。
    半透明だと縁が重なって濃くなるので、そのときはその部分だけ画像にする。半透明を持てない形式(keeps_alpha=False)は
    画像にすると透明な所まで塗られるので、いつも縁で覆う。
    """
    if not enabled:
        yield
        return
    with ExitStack() as restore:
        for mesh in figure.findobj(lambda a: isinstance(a, QuadMesh) or (isinstance(a, ContourSet) and a.filled)):
            alpha = mesh.get_alpha()
            if not keeps_alpha or alpha is None or np.all(np.asarray(alpha) == 1):
                # 色は描くときに 'face' から決まるので、元の指定そのものを戻す
                restore.callback(mesh.set_edgecolor, mesh._original_edgecolor)
                restore.callback(mesh.set_linewidth, mesh.get_linewidth())
                mesh.set_edgecolor('face')
                mesh.set_linewidth(_MESH_SEAM_WIDTH)
            else:
                restore.callback(mesh.set_rasterized, mesh.get_rasterized())
                mesh.set_rasterized(True)
        yield


def is_scalable_format(fmt):
    return (fmt or '').lower().lstrip('.') in SCALABLE_FORMATS


class SavedLayout(NamedTuple):
    """書き出したものの大きさ (幅, 高さ) と、軸ごとの枠 (左, 上, 幅, 高さ)。どれもインチで、枠は左上から。"""
    size: tuple
    frames: dict
    # 図を縮めて収めた。元に戻したとき、余白がわずかに変わることがある
    refitted: bool


def _saved_layout(figure, frame, asked, scale):
    """exact_output_frame() の中で呼ぶ。asked は元の図の大きさ。"""
    width, height = figure.get_size_inches()
    frames = {}
    for ax in figure.axes:
        box = ax.get_position()
        frames[ax] = tuple(float(v) * scale for v in (
            box.x0 * width - frame.x0, frame.y1 - box.y1 * height, box.width * width, box.height * height))
    # 画素の端数の丸めは、大きさの違いに数えない(収まらなかったときだけ、枠が元の大きさより大きい)
    size = tuple(float(side if drawn <= target + _OVERFLOW_TOLERANCE_IN else drawn) * scale
                 for side, target, drawn in zip(asked[0], asked[1], (frame.width, frame.height)))
    return SavedLayout(size, frames, (width, height) != asked[0])


def save_figure(figure, target, fmt, *, dpi, transparent, svg_text_as_path=False, crop_outside_frame=False, scale=1.0):
    """図の大きさどおりに書き出す。保存・コピー・一括書き出しは、形式によらずすべてここを通る。

    scale を渡すと、文字と線も含めて絵のように伸び縮みさせ、図の大きさの scale 倍で書き出す(SCALABLE_FORMATS だけ)。
    返すのは書き出したものの配置(SavedLayout)。
    """
    is_vector = is_croppable_format(fmt)
    fmt = (fmt or '').lower().lstrip('.') or None
    if scale != 1 and not is_scalable_format(fmt):
        raise ValueError(tr("この形式では、文字も一緒に縮めて書き出せません。"))
    render_dpi = dpi * scale
    # 文字が描けない解像度になるときは、整数倍で描いてから縮める
    oversample = 1 if scale == 1 else max(1, math.ceil(MIN_TEXT_DPI / render_dpi))
    render_dpi *= oversample
    wanted = [round(side * dpi * scale) for side in figure.get_size_inches()]
    asked = tuple(float(side) for side in figure.get_size_inches())
    save_kwargs = {'transparent': transparent and fmt not in _OPAQUE_FORMATS}
    pil_options = _PIL_OPTIONS.get(fmt, {})
    if not is_vector:
        save_kwargs['dpi'] = render_dpi
    with mpl.rc_context(export_rc_params(fmt, svg_text_as_path)), \
            exact_output_frame(figure, None if is_vector else render_dpi) as frame, \
            outside_frame_cropped(figure, crop_outside_frame and is_vector), \
            mesh_seams_covered(figure, is_vector, keeps_alpha=fmt not in ('eps', 'ps')):
        save_kwargs['bbox_inches'] = frame
        if scale == 1:
            if pil_options:
                save_kwargs['pil_kwargs'] = dict(pil_options)
            figure.savefig(target, format=fmt, **save_kwargs)
        elif fmt == 'pdf':
            with _ScaledPdfPages(target, scale) as pages:
                pages.savefig(figure, **save_kwargs)
        elif fmt in ('svg', 'eps'):
            buffer = io.BytesIO()
            figure.savefig(buffer, format=fmt, **save_kwargs)
            scaled = _scaled_svg if fmt == 'svg' else _scaled_eps
            _write_bytes(target, scaled(buffer.getvalue(), scale))
        elif oversample == 1:
            # 画素は縮めた後のもの、ファイルに書く解像度は元の値(貼り付けた大きさがこれで決まる)
            figure.savefig(target, format=fmt, pil_kwargs={**pil_options, 'dpi': (dpi, dpi)}, **save_kwargs)
        else:
            buffer = io.BytesIO()
            figure.savefig(buffer, format='png', **save_kwargs)
            _shrink_image(buffer, target, fmt, oversample, wanted, {**pil_options, 'dpi': (dpi, dpi)})
        return _saved_layout(figure, frame, (asked, _output_size(asked, None if is_vector else render_dpi)), scale)


def settle_layout(figure, dpi):
    """余白と、位置が自動の凡例を、dpi で描いたときの配置に固定する。

    どちらも画素で測った文字の幅で決まるので、描く解像度が変わるとずれ、凡例は別の隅へ移ることもある。
    """
    # 大きな図をそのままの解像度で測ると、その分の画像のメモリを取ってしまう
    dpi = min(dpi, max(MIN_TEXT_DPI, math.sqrt(_LAYOUT_MAX_PIXELS / math.prod(figure.get_size_inches()))))
    original = figure.dpi
    figure.dpi = dpi
    try:
        refit = getattr(figure.canvas, '_fit_layout', None)
        if refit is not None:
            refit()
        figure.draw_without_rendering()
        for ax in _all_axes(figure):
            legend = ax.get_legend()
            if legend is not None and legend._loc == 0:
                box = legend.get_window_extent().transformed(ax.transAxes.inverted())
                legend.set_loc((box.x0, box.y0))
    finally:
        figure.dpi = original


def _write_bytes(target, data):
    if hasattr(target, 'write'):
        target.write(data)
        return
    with open(target, 'wb') as f:
        f.write(data)


def _shrink_image(source, target, fmt, factor, wanted, pil_options):
    """wanted は指定どおりの画素数。中身が収まらずに図が大きくなったときは、描いた画像の大きさに合わせる。"""
    source.seek(0)
    with Image.open(source) as image:
        size = [exact if abs(side / factor - exact) <= 1 else round(side / factor)
                for side, exact in zip(image.size, wanted)]
        size = [max(1, side) for side in size]
        image = image.resize(size, Image.Resampling.LANCZOS)
        if fmt in _OPAQUE_FORMATS:
            image = image.convert('RGB')
        image.save(target, format={'jpg': 'JPEG', 'tif': 'TIFF'}.get(fmt, fmt or 'PNG'), **pil_options)


def _scaled_svg(data, scale):
    """先頭の <svg> の width と height だけを書き換える(viewBox が元のままなので、中身も同じ割合で伸び縮みする)。"""
    start = data.index(b'<svg')
    end = data.index(b'>', start)
    head, count = re.subn(rb'(\s(?:width|height)=")([\d.]+)(pt")',
                          lambda m: m[1] + f'{float(m[2]) * scale:.6f}'.encode() + m[3], data[start:end])
    if count != 2:
        raise ValueError("SVG の大きさを書き換えられませんでした。")
    return data[:start] + head + data[end:]


def _scaled_eps(data, scale):
    """用紙の大きさ(BoundingBox)を書き換え、中身の描き始めに拡大の命令を入れる。"""
    data = data.replace(b'\r\n', b'\n')

    def scaled_box(match):
        x0, y0, x1, y1 = (float(value) * scale for value in match[1].split())
        whole = f'{math.floor(x0)} {math.floor(y0)} {math.ceil(x1)} {math.ceil(y1)}'
        exact = f'{x0:.6f} {y0:.6f} {x1:.6f} {y1:.6f}'
        return f'%%BoundingBox: {whole}\n%%HiResBoundingBox: {exact}\n'.encode()

    data, boxes = re.subn(rb'%%BoundingBox: [^\n]*\n%%HiResBoundingBox: ([^\n]*)\n', scaled_box, data, count=1)
    data, starts = re.subn(rb'(%%EndProlog\nmpldict begin\n)',
                           lambda m: m[1] + f'{scale:.8f} {scale:.8f} scale\n'.encode(), data, count=1)
    if not boxes or not starts:
        raise ValueError("EPS の大きさを書き換えられませんでした。")
    return data


class _ScaledPdfFile(PdfFile):
    """用紙と中身を scale 倍にする PDF。描く側(RendererPdf)は元の大きさのまま。"""

    def __init__(self, filename, scale, metadata=None):
        self._scale = scale
        super().__init__(filename, metadata=metadata)

    def newPage(self, width, height):
        super().newPage(width * self._scale, height * self._scale)
        self.width, self.height = width, height
        self.output(self._scale, 0, 0, self._scale, 0, 0, Op.concat_matrix)

    def beginStream(self, id, len, extra=None, png=None):
        # 網掛けの模様はページの座標に置かれ、上の行列が効かない
        if extra is not None and 'PatternType' in extra:
            extra = {**extra, 'Matrix': [value * self._scale for value in extra['Matrix']]}
        super().beginStream(id, len, extra, png)


class _ScaledPdfPages(PdfPages):
    def __init__(self, filename, scale):
        super().__init__(filename)
        self._scale = scale

    def _ensure_file(self):
        if self._file is None:
            self._file = _ScaledPdfFile(self._filename, self._scale, metadata=self._metadata)
        return self._file


@contextmanager
def outside_frame_cropped(figure, enabled=True):
    """プロット枠の外にはみ出す部分を削って書き出す(抜けたら元に戻す。画面の図にも使う)。

    ベクター形式は枠の外もデータを持ち、クリッピングマスクで隠している。PowerPoint の「図形に変換」などは
    マスクを捨てるので、枠の外の線や点が出てしまう。線は枠の縁で切り、点は枠の外のものを除き、塗りと棒は
    枠の形に切り取って、マスクも使わない。削り方が決められないもの(2D マップなど)はマスクのまま残す。
    """
    if not enabled:
        yield
        return
    figure.draw_without_rendering()
    with ExitStack() as restore:
        for ax in list(_all_axes(figure)):
            _freeze_limits(ax, restore)
            box = ax.bbox
            for artist in list(ax.get_children()):
                if not artist.get_clip_on() or not _clipped_by_frame(artist, ax):
                    continue
                cropper = _cropper_for(artist)
                if cropper is None:
                    continue
                cropper(artist, ax, box, restore)
                artist.set_clip_on(False)
                restore.callback(artist.set_clip_on, True)
        yield


def _all_axes(figure):
    """図の軸と、その中の拡大図(child_axes)。"""
    stack = list(figure.axes)
    while stack:
        ax = stack.pop()
        yield ax
        stack.extend(getattr(ax, 'child_axes', []))


def _clipped_by_frame(artist, ax):
    """枠(軸の背景)で切り抜かれているか。別の形で切り抜いているもの(グラデーションの塗りなど)は触らない。"""
    clip_path = artist.get_clip_path()
    return clip_path is None or getattr(clip_path, '_patch', None) is ax.patch


def _freeze_limits(ax, restore):
    """データを削ると自動の範囲が変わるので、今の範囲で止めておく。"""
    x_auto, y_auto = ax.get_autoscalex_on(), ax.get_autoscaley_on()
    ax.set_xlim(ax.get_xlim())
    ax.set_ylim(ax.get_ylim())
    restore.callback(ax.set_autoscaley_on, y_auto)
    restore.callback(ax.set_autoscalex_on, x_auto)


def _box(box):
    return Bbox([[box.x0, box.y0], [box.x1, box.y1]])


def _inside(points, box):
    return ((points[:, 0] >= box.x0) & (points[:, 0] <= box.x1)
            & (points[:, 1] >= box.y0) & (points[:, 1] <= box.y1))


def _clip_segment(start, end, box):
    """線分を枠で切る(Liang–Barsky)。枠の中に何も残らなければ None。"""
    x0, y0 = start
    dx, dy = end[0] - x0, end[1] - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - box.x0), (dx, box.x1 - x0), (-dy, y0 - box.y0), (dy, box.y1 - y0)):
        if p == 0:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return None
    return (np.array([x0 + t0 * dx, y0 + t0 * dy]), np.array([x0 + t1 * dx, y0 + t1 * dy]))


def _clip_polyline(points, box):
    """折れ線を枠で切った区間のリスト(画面の座標)。縁との交点まで残す。"""
    pieces, current = [], []

    def close():
        if len(current) > 1:
            pieces.append(list(current))
        current.clear()

    for start, end in zip(points[:-1], points[1:]):
        clipped = None
        if np.isfinite(start).all() and np.isfinite(end).all():
            clipped = _clip_segment(start, end, box)
        if clipped is None:
            close()
            continue
        a, b = clipped
        if not (current and np.allclose(current[-1], a)):
            close()
            current.append(a)
        current.append(b)
        if not np.allclose(b, end):
            close()
    close()
    return pieces


def _pieces_to_xy(pieces, inverse):
    """区間を NaN で区切った1本のデータ(元の座標)に戻す。"""
    rows = []
    for piece in pieces:
        if rows:
            rows.append([np.nan, np.nan])
        rows.extend(piece)
    if not rows:
        return np.empty(0), np.empty(0)
    data = np.array(rows, dtype=float)
    finite = np.isfinite(data).all(axis=1)
    data[finite] = inverse.transform(data[finite])
    return data[:, 0], data[:, 1]


def _visible_style(value):
    return value not in ('None', 'none', '', ' ', None)


def _crop_line(line, ax, box, restore):
    restore.callback(line.set_data, line.get_xdata(orig=True), line.get_ydata(orig=True))
    restore.callback(line.set_drawstyle, line.get_drawstyle())
    transform = line.get_transform()
    xy = np.asarray(line.get_xydata(), dtype=float).reshape(-1, 2)
    has_line = _visible_style(line.get_linestyle())
    marker = line.get_marker()
    inside_points = xy[_inside(transform.transform(xy), box)]
    if not has_line:
        line.set_data(inside_points[:, 0], inside_points[:, 1])
        return
    drawn = xy
    drawstyle = line.get_drawstyle()
    if drawstyle != 'default' and drawstyle in STEP_LOOKUP_MAP:
        drawn = np.asarray(STEP_LOOKUP_MAP[drawstyle](xy[:, 0], xy[:, 1]), dtype=float).T
    line.set_drawstyle('default')
    line.set_data(*_pieces_to_xy(_clip_polyline(transform.transform(drawn), box), transform.inverted()))
    if _visible_style(marker):
        # 線を縁で切ると交点が増えるので、点は枠の中のものだけを別の線で描く
        restore.callback(line.set_marker, marker)
        markers = Line2D(inside_points[:, 0], inside_points[:, 1])
        markers.update_from(line)
        line.set_marker('None')
        markers.set_linestyle('None')
        markers.set_marker(marker)
        markers.set_transform(transform)
        markers.set_clip_on(False)
        ax.add_line(markers)
        restore.callback(markers.remove)


def _crop_scatter(collection, ax, box, restore):
    offsets = np.asarray(collection.get_offsets(), dtype=float).reshape(-1, 2)
    count = len(offsets)
    if not count:
        return
    keep = _inside(collection.get_offset_transform().transform(offsets), box)
    if keep.all():
        return
    restore.callback(collection.set_offsets, offsets)
    collection.set_offsets(offsets[keep])
    array = collection.get_array()
    if array is not None and np.size(array) == count:
        restore.callback(collection.set_array, array)
        collection.set_array(np.asarray(array)[keep])
    else:
        for getter, setter in ((collection.get_facecolor, collection.set_facecolor),
                               (collection.get_edgecolor, collection.set_edgecolor)):
            colors = getter()
            if len(colors) == count:
                restore.callback(setter, colors)
                setter(colors[keep])
    sizes = collection.get_sizes()
    if len(sizes) == count:
        restore.callback(collection.set_sizes, sizes)
        collection.set_sizes(sizes[keep])


def _crop_polygons(collection, ax, box, restore):
    transform = collection.get_transform()
    inverse = transform.inverted()
    paths = list(collection.get_paths())
    cropped = []
    for path in paths:
        clipped = transform.transform_path(path).clip_to_bbox(_box(box))
        # 消えた多角形も空のまま残す(色の並びと数を合わせる)
        cropped.append(inverse.transform_path(clipped) if len(clipped.vertices) else Path(np.empty((0, 2))))
    # PolyCollection は Path ではなく頂点と命令の並びで受け取る
    restore.callback(_set_polygon_paths, collection, paths)
    _set_polygon_paths(collection, cropped)


def _set_polygon_paths(collection, paths):
    verts = [path.vertices for path in paths]
    codes = [path.codes if path.codes is not None else _polyline_codes(len(path.vertices)) for path in paths]
    collection.set_verts_and_codes(verts, codes)


def _polyline_codes(count):
    codes = np.full(count, Path.LINETO, dtype=Path.code_type)
    if count:
        codes[0] = Path.MOVETO
    return codes


def _crop_segments(collection, ax, box, restore):
    transform = collection.get_transform()
    inverse = transform.inverted()
    segments = collection.get_segments()
    count = len(segments)
    new_segments, source = [], []
    for index, segment in enumerate(segments):
        for piece in _clip_polyline(transform.transform(np.asarray(segment, dtype=float).reshape(-1, 2)), box):
            new_segments.append(inverse.transform(np.array(piece)))
            source.append(index)
    source = np.array(source, dtype=int)
    array = collection.get_array()
    colors = collection.get_color()
    widths = collection.get_linewidth()
    restore.callback(collection.set_segments, segments)
    collection.set_segments(new_segments)
    # 区間ごとの色(グラデーションの線など)は、切って増えた区間にも元の区間の色を付ける
    if array is not None and np.size(array) == count:
        restore.callback(collection.set_array, array)
        collection.set_array(np.asarray(array)[source])
    elif len(colors) == count:
        restore.callback(collection.set_color, colors)
        collection.set_color(colors[source])
    if len(widths) == count:
        restore.callback(collection.set_linewidth, widths)
        collection.set_linewidth(np.asarray(widths)[source])


def _crop_rectangle(rect, ax, box, restore):
    transform = rect.get_transform()
    corners = transform.transform(rect.get_path().vertices[:4])
    x0, x1 = max(corners[:, 0].min(), box.x0), min(corners[:, 0].max(), box.x1)
    y0, y1 = max(corners[:, 1].min(), box.y0), min(corners[:, 1].max(), box.y1)
    xy, width, height, visible = rect.get_xy(), rect.get_width(), rect.get_height(), rect.get_visible()

    def put_back():
        rect.set_xy(xy)
        rect.set_width(width)
        rect.set_height(height)
        rect.set_visible(visible)
    restore.callback(put_back)
    if x0 >= x1 or y0 >= y1:
        rect.set_visible(False)
        return
    # 棒は (左下, 幅, 高さ) をデータの座標で持つ。軸が反転していても、枠の中の長方形は同じ
    (dx0, dy0), (dx1, dy1) = rect.get_data_transform().inverted().transform([[x0, y0], [x1, y1]])
    rect.set_xy((min(dx0, dx1), min(dy0, dy1)))
    rect.set_width(abs(dx1 - dx0))
    rect.set_height(abs(dy1 - dy0))


def _crop_polygon_patch(polygon, ax, box, restore):
    clipped = polygon.get_transform().transform_path(polygon.get_path()).clip_to_bbox(_box(box))
    xy, visible = polygon.get_xy(), polygon.get_visible()

    def put_back():
        polygon.set_xy(xy)
        polygon.set_visible(visible)
    restore.callback(put_back)
    if len(clipped.vertices) < 3:
        polygon.set_visible(False)
        return
    polygon.set_xy(polygon.get_data_transform().inverted().transform(clipped.vertices))


# 種類ごとの削り方。いちばん近い種類のものを使う(LineCollection は PolyCollection より前)
_CROPPERS = (
    (Line2D, _crop_line),
    (PathCollection, _crop_scatter),
    (LineCollection, _crop_segments),
    (PolyCollection, _crop_polygons),
    (Rectangle, _crop_rectangle),
    (Polygon, _crop_polygon_patch),
)


def _cropper_for(artist):
    return next((crop for kind, crop in _CROPPERS if isinstance(artist, kind)), None)


def has_translucent_parts(figure):
    """半透明の線・塗り・文字があるか。凡例の枠(ほぼ不透明)は、どの図にもあって見た目が変わらないので数えない。"""
    stack = [figure]
    while stack:
        artist = stack.pop()
        if not artist.get_visible():
            continue
        if isinstance(artist, Legend):
            stack.extend(child for child in artist.get_children() if child is not artist.get_frame())
            continue
        if _is_translucent(artist):
            return True
        stack.extend(artist.get_children())
    return False


def _is_translucent(artist):
    alphas = [artist.get_alpha()]
    for name in ('get_facecolor', 'get_edgecolor', 'get_color', 'get_markerfacecolor', 'get_markeredgecolor'):
        getter = getattr(artist, name, None)
        if getter is None:
            continue
        try:
            alphas.append(to_rgba_array(getter())[:, 3])
        except (TypeError, ValueError):
            # 'auto' など、色ではない指定
            continue
    return any(np.any((np.asarray(alpha) > 0) & (np.asarray(alpha) < 1)) for alpha in alphas if alpha is not None)


def project_has_raster_gradient_fill(project):
    """グラデーションの塗り(imshow で描くのでベクター形式でもラスタになる)を使う系列があるか。"""
    return any(
        ds.plot_type == 'Area' and ds.gradient_enabled and ds.gradient_target in ('fill', 'both')
        for ds in project.datasets
    )
