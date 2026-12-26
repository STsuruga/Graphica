"""ほかのソフトに頼まれてグラフを描く役(--render-worker)との約束。1行に1つの JSON(UTF-8)でやりとりする。

約束の文書と見本は docs/render_protocol/。形を変えるときは、文書と見本も一緒に変える。
"""
import json
import math
import os
from dataclasses import dataclass
from typing import Any

WORKER_FLAG = "--render-worker"
TOKEN_ENV = "GRAPHICA_RENDER_TOKEN"

# 大きい番号は、今までの相手が動かなくなる変更のときだけ上げる。項目を足すだけなら小さい番号
PROTOCOL_VERSION = (1, 0)
OUTPUT_FORMATS = ("png", "pdf", "svg")
FEATURES = (*(f"render.{fmt}" for fmt in OUTPUT_FORMATS), "render.font", "frames")

BAD_REQUEST = "bad_request"
PROJECT_TOO_NEW = "project_too_new"
PROJECT_BROKEN = "project_broken"
PLUGIN_MISSING = "plugin_missing"
FONT_MISSING = "font_missing"
RENDER_FAILED = "render_failed"

DEFAULT_DPI = 300
MAX_FONT_PT = 1000
_PROJECT_EXTENSIONS = (".gra", ".graphica")


class RenderError(Exception):
    """描けなかった理由。code は約束の文書にある種類、output はその形式を書くときに失敗したときだけ。"""

    def __init__(self, code: str, message: str, output: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.output = output


class BadRequest(RenderError):
    """頼みの形が違う。id が読めなければ None。"""

    def __init__(self, message: str, request_id: int | None = None) -> None:
        super().__init__(BAD_REQUEST, message)
        self.request_id = request_id


@dataclass(frozen=True)
class RenderRequest:
    id: int
    project: str
    size_mm: tuple[float, float]
    outputs: tuple[tuple[str, str], ...]  # (形式, 書き出し先)。書いてあった順
    dpi: float = DEFAULT_DPI
    transparent: bool = False
    svg_text_as_path: bool = False
    crop_outside_frame: bool = False
    font_pt: float | None = None
    font: str | None = None


def encode(message: dict[str, Any]) -> bytes:
    return (json.dumps(message, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def parse_request(line: bytes) -> RenderRequest:
    """1行の頼みを読む。知らない項目は無視し、知っている項目の形が違えば BadRequest にする(黙って別の絵にしない)。"""
    try:
        raw = json.loads(line.decode("utf-8"))
    except (ValueError, RecursionError):
        raise BadRequest("JSON として読めません") from None
    if not isinstance(raw, dict):
        raise BadRequest("JSON のオブジェクトではありません")
    request_id = raw.get("id")
    if isinstance(request_id, bool) or not isinstance(request_id, int):
        raise BadRequest("id が整数ではありません")
    try:
        return _render_request(raw, request_id)
    except BadRequest as error:
        error.request_id = request_id
        raise


def _render_request(raw: dict[str, Any], request_id: int) -> RenderRequest:
    if raw.get("type") != "render":
        raise BadRequest(f"知らない種類の頼みです: {raw.get('type')!r}")
    project = _absolute_path(raw.get("project"), "project")
    if os.path.splitext(project)[1].lower() not in _PROJECT_EXTENSIONS:
        raise BadRequest("project は .gra か .graphica のファイルにしてください")
    size = raw.get("size_mm")
    if not isinstance(size, list) or len(size) != 2:
        raise BadRequest("size_mm は [幅, 高さ] にしてください")
    font_pt = raw.get("font_pt")
    if font_pt is not None and _positive(font_pt, "font_pt") > MAX_FONT_PT:
        raise BadRequest(f"font_pt は {MAX_FONT_PT} 以下にしてください")
    font = raw.get("font")
    if font is not None and (not isinstance(font, str) or not font.strip()):
        raise BadRequest("font は書体の名前にしてください")
    return RenderRequest(
        id=request_id,
        project=project,
        size_mm=(_positive(size[0], "size_mm"), _positive(size[1], "size_mm")),
        outputs=_outputs(raw.get("outputs"), project),
        dpi=_positive(raw.get("dpi", DEFAULT_DPI), "dpi"),
        transparent=_flag(raw, "transparent"),
        svg_text_as_path=_flag(raw, "svg_text_as_path"),
        crop_outside_frame=_flag(raw, "crop_outside_frame"),
        font_pt=None if font_pt is None else float(font_pt),
        font=None if font is None else font.strip(),
    )


def _outputs(value: Any, project: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, dict) or not value:
        raise BadRequest("outputs は {形式: 書き出し先} にしてください")
    outputs = []
    used = {_same_file_key(project)}
    for fmt, target in value.items():
        if fmt not in OUTPUT_FORMATS:
            raise BadRequest(f"知らない形式です: {fmt!r}")
        target = _absolute_path(target, f"outputs の {fmt}")
        # 書き出しでプロジェクトを消さない
        if os.path.splitext(target)[1].lower() in _PROJECT_EXTENSIONS:
            raise BadRequest("プロジェクトのファイルには書き出せません")
        key = _same_file_key(target)
        if key in used:
            raise BadRequest("書き出し先が、ほかのファイルと同じです")
        used.add(key)
        outputs.append((fmt, target))
    return tuple(outputs)


def _same_file_key(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def _absolute_path(value: Any, name: str) -> str:
    if not isinstance(value, str) or "\0" in value or not os.path.isabs(value):
        raise BadRequest(f"{name} はファイルの場所を省かずに書いてください")
    return value


def _positive(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < math.inf:
        raise BadRequest(f"{name} は 0 より大きい数にしてください")
    return float(value)


def _flag(raw: dict[str, Any], name: str) -> bool:
    value = raw.get(name, False)
    if not isinstance(value, bool):
        raise BadRequest(f"{name} は true か false にしてください")
    return value
