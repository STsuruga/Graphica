"""保存済みのプロジェクトを、画面を出さずに描いてファイルに書く(窓の無い描く役の中身)。

描く経路と書き出す経路は、画面からの書き出しと同じもの(redraw_project と save_figure)を使う。
"""
import io
import logging
import math
import warnings
from collections import OrderedDict
from typing import NamedTuple

from matplotlib import _text_helpers
from matplotlib.font_manager import fontManager, get_font
from matplotlib.mathtext import MathTextParser

from graphica.core import render_protocol
from graphica.core.atomic_write import write_bytes_atomically
from graphica.core.render_protocol import RenderError
from graphica.gui.canvas import _HeadlessRenderCanvas
from graphica.gui.export_settings import save_figure
from graphica.gui.export_size import MAX_RASTER_SIDE_PX, output_pixel_size
from graphica.gui.font_names import installed_font
from graphica.gui.rendering import common
from graphica.gui.rendering.text_override import TextOverride
from graphica.models.project import ProjectModel, ProjectTooNewError

logger = logging.getLogger(__name__)

MM_PER_INCH = 25.4

# 頼んだ側に知らせること(warnings の code)。描くときに分かるものは rendering/common.py にある
SIZE_CHANGED = 'size_changed'
GLYPH_MISSING = 'glyph_missing'
LAYOUT_NOT_FITTED = 'layout_not_fitted'

# matplotlib が、どの書体にも無い文字の代わりに使うもの
_LAST_RESORT_FAMILY = 'Last Resort'
_MATH_DUMMY_CHARACTER = 0xA4


class RenderedOutput(NamedTuple):
    format: str
    size_mm: list
    frames_mm: list
    fonts: list
    warnings: list


def render_request(request):
    """頼みのとおりに描き、1つ書き終えるたびに RenderedOutput を返すジェネレーター。描けなければ RenderError。"""
    override = _text_override(request)
    _check_pixels(request)
    project = load_project(request.project)
    canvas, notes = _draw(project, request, override)
    fonts, missing = _fonts_in(canvas.fig)
    if missing:
        notes.append((GLYPH_MISSING, "どの書体にも無い文字があります: " + "".join(missing)))
    for fmt, target in request.outputs:
        try:
            layout = _save(canvas.fig, fmt, target, request)
        except Exception as error:  # プラグインが描いたものは、書き出すときにも何でも起こす
            logger.exception("書き出せませんでした: %s", target)
            raise RenderError(render_protocol.RENDER_FAILED, f"書き出せませんでした: {error}", fmt) from error
        yield _rendered_output(canvas, fmt, layout, request, fonts, notes)
        if layout.refitted and (fmt, target) != request.outputs[-1]:
            canvas, _notes = _draw(project, request, override)


def load_project(path):
    project = ProjectModel()
    try:
        project.load_project(path)
        project.settle_layout()
    except ProjectTooNewError as error:
        raise RenderError(render_protocol.PROJECT_TOO_NEW, str(error)) from error
    except Exception as error:  # 壊れ方によって、どんな例外にもなる
        logger.warning("プロジェクトを読めませんでした: %s", path, exc_info=True)
        raise RenderError(
            render_protocol.PROJECT_BROKEN, f"プロジェクトを読めませんでした: {type(error).__name__}: {error}") from error
    if not project.all_plot_settings or (project.layout_mode != 'free' and project.layout_rows * project.layout_cols <= 0):
        raise RenderError(render_protocol.PROJECT_BROKEN, "プロジェクトに、描くグラフがありません")
    return project


def _text_override(request):
    if request.font is None:
        return None if request.font_pt is None else TextOverride(size=request.font_pt)
    font = installed_font(request.font)
    if font is None:
        raise RenderError(render_protocol.FONT_MISSING, f"書体「{request.font}」は、この PC にありません")
    family, stretch = font
    return TextOverride(size=request.font_pt, family=family, stretch=stretch)


def _size_in_inches(request):
    return tuple(side / MM_PER_INCH for side in request.size_mm)


def _check_pixels(request):
    # PDF と SVG でも、余白を測るときに同じ解像度の画像のメモリを使う
    if max(output_pixel_size(*_size_in_inches(request), request.dpi)) > MAX_RASTER_SIDE_PX:
        raise RenderError(render_protocol.BAD_REQUEST, f"大きすぎます(1辺 {MAX_RASTER_SIDE_PX} 画素まで)")


def _draw(project, request, override):
    """描いた図と、頼んだ側に知らせること。データを描けなかったときは RenderError。"""
    width, height = _size_in_inches(request)
    canvas = _HeadlessRenderCanvas(width=width, height=height, dpi=request.dpi)
    canvas.text_override = override
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            canvas.redraw_project(project, full_resolution=True)
    except Exception as error:  # 描けない理由を頼んだ側に返す。どんな例外でも、次の頼みは受ける
        logger.exception("描けませんでした: %s", request.project)
        raise RenderError(
            render_protocol.RENDER_FAILED, f"描けませんでした: {type(error).__name__}: {error}") from error
    # プラグインが無いことを先に知らせる(ほかの失敗は、その結果かもしれない)
    for kind, code in ((common.PLUGIN_MISSING, render_protocol.PLUGIN_MISSING),
                       (common.NOT_DRAWN, render_protocol.RENDER_FAILED)):
        messages = [message for found, message in canvas.draw_problems if found == kind]
        if messages:
            raise RenderError(code, "\n".join(messages))
    notes = list(canvas.draw_problems)
    if any('Tight layout not applied' in str(warning.message) for warning in caught):
        notes.append((LAYOUT_NOT_FITTED, "図が小さく、余白を文字に合わせて取れませんでした"))
    return canvas, notes


def _save(figure, fmt, target, request):
    buffer = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        layout = save_figure(
            figure, buffer, fmt, dpi=request.dpi, transparent=request.transparent,
            svg_text_as_path=request.svg_text_as_path, crop_outside_frame=request.crop_outside_frame)
    write_bytes_atomically(target, buffer.getvalue())
    return layout


def _rendered_output(canvas, fmt, layout, request, fonts, notes):
    notes = list(notes)
    size = [asked if math.isclose(side * MM_PER_INCH, asked) else round(side * MM_PER_INCH, 3)
            for side, asked in zip(layout.size, request.size_mm)]
    if size != list(request.size_mm):
        notes.append((SIZE_CHANGED, "頼んだ大きさに収まらないので、大きくしました"))
    frames = [[round(side * MM_PER_INCH, 3) for side in layout.frames[ax]] for ax in canvas.all_axes]
    return RenderedOutput(fmt, size, frames, fonts, [{'code': code, 'message': message} for code, message in notes])


def _drawn_texts(figure):
    """図に出る文字 (文字列, 書体, 数式か) の一覧。描く手順をそのまま動かし、文字を描く命令だけを受け取る。"""
    texts = []

    def draw_text(gc, x, y, s, prop, angle, ismath=False, mtext=None):
        texts.append((s, prop.copy(), ismath))

    renderer = figure.canvas.get_renderer()
    with renderer._draw_disabled(), warnings.catch_warnings():
        warnings.simplefilter('ignore')
        renderer.draw_text = draw_text
        figure.draw(renderer)
    return texts


def _fonts_in(figure):
    """(使った書体の名前, どの書体にも無かった文字)。どちらも出てきた順で、重複は無い。"""
    fonts, missing = OrderedDict(), OrderedDict()
    seen = set()
    for text, prop, is_math in _drawn_texts(figure):
        key = (text, prop, is_math)
        if key in seen:
            continue
        seen.add(key)
        for family, character in (_math_glyphs if is_math else _plain_glyphs)(text, prop):
            if character is None:
                fonts[family] = None
            else:
                missing[character] = None
    return list(fonts), list(missing)


def _plain_glyphs(text, prop):
    """(書体の名前, 無かった文字か None) の並び。"""
    font = get_font(fontManager._find_fonts_by_props(prop))
    for item in _text_helpers.layout(text, font):
        family = item.ft_object.family_name
        yield family, item.char if family.startswith(_LAST_RESORT_FAMILY) else None


def _math_glyphs(text, prop):
    for font, _size, code, *_position in MathTextParser('path').parse(text, 72, prop).glyphs:
        replaced = code == _MATH_DUMMY_CHARACTER and chr(code) not in text
        yield font.family_name, '□' if replaced else None
