"""特性テストの記録器: 今の挙動を JSON に落とし、golden/ の基準と比べる。

基準を作り直すのは scripts/update_characterization.py(環境変数 GRAPHICA_UPDATE_GOLDEN=1)だけ。
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import os
import platform
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
UPDATE_ENV = "GRAPHICA_UPDATE_GOLDEN"
# 画素の比較に失敗したときの PNG と差分画像。リポジトリを重くしないよう一時フォルダに置く。
ARTIFACT_DIR = Path(tempfile.gettempdir()) / "graphica-characterization"

# 画素はこの版の組み合わせでしか一致しない(ENVIRONMENT.md)。
PIXEL_ENVIRONMENT = {
    "os": "Windows",
    "PySide6": "6.11.2",
    "matplotlib": "3.11.2",
    "numpy": "2.3.1",
}

# OS 間で最後の桁が揺れる計算結果を同じ値として扱うための有効桁数。
FLOAT_DIGITS = 10
# 基準を作った機械と CPU が違うときの許容差(相対)。配列では要素の最大の大きさに対する絶対差としても使う。
NUMERIC_REL_TOL = 1e-9
# 範囲制約つき・頑健な損失のフィット(least_squares)は ftol=xtol=1e-8 で止まるので、計算経路の違いがその大きさで
# 結果に残る(OpenBLAS の核を変えて測ると最大 1.2e-8)。
OPTIMIZER_REL_TOL = 1e-6
# 余白の自動調整(tight_layout)が決める軸の位置。文字の幅から繰り返し求めるので、GitHub のランナーの CPU によって
# 相対 1e-8 ほど揺れる(rendering の annotations/axes[0]/position が 0.724759333 と 0.7247593268 で行き来した)
LAYOUT_REL_TOL = 1e-6
LAYOUT_KEYS = frozenset({"position"})
# 基準を作った機械と CPU が違うときの画素の許容差。どちらも満たすときだけ同じとみなす。GitHub の Windows ランナーのうち
# AMD の Zen 5(Family 26)だけ、同じ機械でも実行ごとに、最大 2 階調・画素の 0.033% まで揺れる
PIXEL_LEVEL_TOL = 4
PIXEL_RATIO_TOL = 0.002
ARRAY_SAMPLE_SIZE = 16
MAX_DIFF_LINES = 40


def updating() -> bool:
    return os.environ.get(UPDATE_ENV) == "1"


def pinned_os_matches() -> bool:
    return platform.system() == PIXEL_ENVIRONMENT["os"]


def pixel_environment_matches() -> bool:
    import matplotlib
    import PySide6

    actual = {
        "os": platform.system(),
        "PySide6": PySide6.__version__,
        "matplotlib": matplotlib.__version__,
        "numpy": np.__version__,
    }
    return actual == PIXEL_ENVIRONMENT


def machine_fingerprint() -> dict[str, Any]:
    """数値の最後のビットを決めるもの。同じ版でも CPU が違えば numpy と OpenBLAS は別の計算経路を選ぶ。"""
    import scipy

    try:
        from numpy._core._multiarray_umath import __cpu_features__
        features = sorted(name for name, enabled in __cpu_features__.items() if enabled)
    except ImportError:
        features = []
    return {
        "processor": platform.processor(),
        "cpu_features": features,
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "OPENBLAS_CORETYPE": os.environ.get("OPENBLAS_CORETYPE", ""),
        "NPY_DISABLE_CPU_FEATURES": os.environ.get("NPY_DISABLE_CPU_FEATURES", ""),
    }


def machine_file() -> Path:
    return GOLDEN_DIR / "MACHINE.json"


def write_machine_fingerprint() -> None:
    machine_file().write_text(_dump(machine_fingerprint()), encoding="utf-8", newline="\n")


def numeric_machine_matches() -> bool:
    """基準を作った機械なら数値をビット単位で比べ、違えば許容差で比べる。"""
    path = machine_file()
    return path.exists() and json.loads(path.read_text(encoding="utf-8")) == machine_fingerprint()


# --- 正規化 ---

_TOKEN_PATH = re.compile(r"(<[A-Z]+>)([^\s'\"<>]*)")


class Normalizer:
    """一時パスや版の文字列など、実行ごと・環境ごとに変わる部分を置き換える。"""

    def __init__(self, replacements: dict[str, str] | None = None):
        from graphica.core.version import __version__

        self.replacements: dict[str, str] = {}
        for path in (tempfile.gettempdir(),):
            self.add_path(path, "<TMP>")
        self.replacements[__version__] = "<VERSION>"
        for text, token in (replacements or {}).items():
            self.replacements[text] = token

    def add_path(self, path: str | os.PathLike, token: str) -> None:
        text = str(path)
        variants = set()
        for base in (text, os.path.realpath(text)):
            # repr() の中のパスは \\ と二重になる
            variants |= {base, base.replace("\\", "/"), base.replace("\\", "\\\\")}
        for variant in variants:
            if variant:
                self.replacements[variant] = token

    def text(self, value: str) -> str:
        # 長いパスを折り返すための幅の無い文字が入っていると、一時パスを見つけられない
        value = value.replace("\\\u200b", "\\").replace("/\u200b", "/")
        # 長いものから置き換えないと、一時パスの中の短いパスが先に当たる
        for old in sorted(self.replacements, key=len, reverse=True):
            if old and old in value:
                value = value.replace(old, self.replacements[old])
        # 置き換えたパスの続きの区切りは OS によって \ と / が違うので / にそろえる
        return _TOKEN_PATH.sub(lambda m: m.group(1) + re.sub(r"\\+", "/", m.group(2)), value)

    def __call__(self, value: Any) -> Any:
        return to_jsonable(value, self)


def _float(value: float) -> Any:
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    rounded = float(f"{value:.{FLOAT_DIGITS}g}")
    return 0.0 if rounded == 0 else rounded


def to_jsonable(value: Any, normalizer: Normalizer | None = None) -> Any:
    """比べられる形(JSON に書けて、実行ごとに変わらない形)にする。"""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return _float(float(value))
    if isinstance(value, str):
        return normalizer.text(value) if normalizer else value
    if isinstance(value, bytes):
        return {"bytes_sha256": hashlib.sha256(value).hexdigest(), "len": len(value)}
    if isinstance(value, Path):
        return to_jsonable(str(value), normalizer)
    if isinstance(value, dict):
        return {str(to_jsonable(k, normalizer)): to_jsonable(v, normalizer) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v, normalizer) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted((to_jsonable(v, normalizer) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    if isinstance(value, np.ndarray):
        return array_summary(value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_jsonable(getattr(value, f.name), normalizer) for f in dataclasses.fields(value)}
    if hasattr(value, "name") and hasattr(value, "value") and type(value).__module__.startswith(("PySide6", "enum")):
        return f"{type(value).__name__}.{value.name}"
    return f"<{type(value).__name__}>"


def array_summary(values: Any) -> dict[str, Any]:
    """配列を「形・型・値のハッシュ」にする。値は有効桁で丸めてから数える。"""
    array = np.asarray(values)
    summary: dict[str, Any] = {"shape": list(array.shape), "dtype": str(array.dtype)}
    if array.dtype.kind in "fc":
        flat = array.astype(complex if array.dtype.kind == "c" else float).ravel()
        tokens = [json.dumps(_float(v)) if array.dtype.kind == "f" else json.dumps([_float(v.real), _float(v.imag)])
                  for v in flat]
        payload = "|".join(tokens)
    elif array.dtype.kind == "M":
        payload = "|".join(str(v) for v in array.ravel())
    elif array.dtype.kind == "O":
        payload = "|".join(json.dumps(to_jsonable(v)) for v in array.ravel())
    else:
        payload = "|".join(str(v) for v in array.ravel().tolist())
    summary["sha256"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    if array.dtype.kind == "f" and array.size:
        # ハッシュは許容差で比べられないので、別の CPU ではこちらで比べる
        flat = array.astype(float).ravel()
        finite = flat[np.isfinite(flat)]
        picks = np.unique(np.linspace(0, flat.size - 1, min(flat.size, ARRAY_SAMPLE_SIZE)).round().astype(int))
        summary["sample"] = [_float(v) for v in flat[picks]]
        summary["nan_count"] = int(np.isnan(flat).sum())
        if finite.size:
            summary["min"] = _float(finite.min())
            summary["max"] = _float(finite.max())
            summary["sum"] = _float(finite.sum())
    return summary


# --- 基準との比較 ---

def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        if not value:
            return {prefix or "/": {}}
        out: dict[str, Any] = {}
        for key, item in value.items():
            out.update(_flatten(item, f"{prefix}/{key}"))
        return out
    if isinstance(value, list):
        if not value:
            return {prefix or "/": []}
        out = {}
        for index, item in enumerate(value):
            out.update(_flatten(item, f"{prefix}[{index}]"))
        return out
    return {prefix or "/": value}


def diff_summary(expected: Any, actual: Any, limit: int = MAX_DIFF_LINES) -> str:
    """どこがどう違うかを、パスごとに 1 行で並べる。"""
    left, right = _flatten(expected), _flatten(actual)
    lines = []
    for key in sorted(set(left) | set(right)):
        if key not in right:
            lines.append(f"- {key}: {left[key]!r}")
        elif key not in left:
            lines.append(f"+ {key}: {right[key]!r}")
        elif left[key] != right[key]:
            lines.append(f"~ {key}: {left[key]!r} -> {right[key]!r}")
    if len(lines) > limit:
        lines = lines[:limit] + [f"... ほか {len(lines) - limit} 件"]
    return "\n".join(lines)


_HEX_FLOAT = re.compile(r"-?0x[0-9a-f]\.[0-9a-f]+p[+-]\d+")


def _number(value: Any) -> float | None:
    if isinstance(value, float):
        return value
    if isinstance(value, str) and _HEX_FLOAT.fullmatch(value):
        return float.fromhex(value)
    return None


def _last_digit(value: Any, number: float) -> float:
    # FLOAT_DIGITS 桁に丸めた値は、丸めの境目で最後の桁が 1 つ動くことがある。float.hex の文字列は丸めていない
    if isinstance(value, str) or number == 0:
        return 0.0
    return 10.0 ** (math.floor(math.log10(abs(number))) - (FLOAT_DIGITS - 1))


def _close(expected: Any, actual: Any, abs_tol: float, rel_tol: float) -> bool:
    left, right = _number(expected), _number(actual)
    if left is None or right is None:
        return expected == actual
    if not (math.isfinite(left) and math.isfinite(right)):
        return left == right
    allowed = rel_tol * max(abs(left), abs(right)) + abs_tol
    allowed += max(_last_digit(expected, left), _last_digit(actual, right))
    return abs(left - right) <= allowed


def _scale(values: list[Any]) -> float:
    numbers = [abs(n) for n in map(_number, values) if n is not None and math.isfinite(n)]
    return max(numbers, default=0.0)


def _tolerant_diff(expected: Any, actual: Any, path: str, lines: list[str], rel_tol: float,
                   abs_tol: float = 0.0) -> None:
    if isinstance(expected, dict) and isinstance(actual, dict):
        array = "sample" in expected and "sha256" in expected
        scale = _scale([expected.get("min"), expected.get("max")]) if array else 0.0
        size = math.prod(expected.get("shape") or [1]) if array else 1
        for key in sorted(set(expected) | set(actual)):
            if key not in actual:
                lines.append(f"- {path}/{key}: {expected[key]!r}")
            elif key not in expected:
                lines.append(f"+ {path}/{key}: {actual[key]!r}")
            elif not (array and key == "sha256"):
                key_rel_tol = max(rel_tol, LAYOUT_REL_TOL) if key in LAYOUT_KEYS else rel_tol
                tol = key_rel_tol * scale * (size if key == "sum" else 1)
                _tolerant_diff(expected[key], actual[key], f"{path}/{key}", lines, key_rel_tol, tol)
        return
    if isinstance(expected, list) and isinstance(actual, list):
        tol = max(abs_tol, rel_tol * _scale(expected))
        for index in range(max(len(expected), len(actual))):
            if index >= len(actual):
                lines.append(f"- {path}[{index}]: {expected[index]!r}")
            elif index >= len(expected):
                lines.append(f"+ {path}[{index}]: {actual[index]!r}")
            else:
                _tolerant_diff(expected[index], actual[index], f"{path}[{index}]", lines, rel_tol, tol)
        return
    if type(expected) is not type(actual) and not (_number(expected) is not None and _number(actual) is not None):
        lines.append(f"~ {path or '/'}: {expected!r} -> {actual!r}")
    elif not _close(expected, actual, abs_tol, rel_tol):
        lines.append(f"~ {path or '/'}: {expected!r} -> {actual!r}")


def tolerant_diff_summary(expected: Any, actual: Any, rel_tol: float = NUMERIC_REL_TOL,
                          limit: int = MAX_DIFF_LINES) -> str:
    """基準を作った機械と CPU が違うときの比較。数値は rel_tol の範囲なら同じとみなす。"""
    lines: list[str] = []
    _tolerant_diff(expected, actual, "", lines, rel_tol)
    if len(lines) > limit:
        lines = lines[:limit] + [f"... ほか {len(lines) - limit} 件"]
    return "\n".join(lines)


def golden_path(name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_\-/.]+", name) or ".." in name:
        raise ValueError(f"基準の名前に使えない文字がある: {name!r}")
    return GOLDEN_DIR / f"{name}.json"


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def check(name: str, value: Any, normalizer: Normalizer | None = None, rel_tol: float = NUMERIC_REL_TOL) -> None:
    """value(正規化済みでなくてよい)を基準 golden/<name>.json と比べる。rel_tol は別の機械でだけ使う。"""
    actual = to_jsonable(value, normalizer or Normalizer())
    # 一度 JSON を往復させ、キーの型などを基準と同じ形にそろえる
    actual = json.loads(_dump(actual))
    path = golden_path(name)
    if updating():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_dump(actual), encoding="utf-8", newline="\n")
        return
    if not path.exists():
        raise AssertionError(f"基準 {path.name} が無い。scripts/update_characterization.py で作る")
    expected = json.loads(path.read_text(encoding="utf-8"))
    if expected == actual:
        return
    if numeric_machine_matches():
        raise AssertionError(f"特性テスト {name} が基準と違う:\n{diff_summary(expected, actual)}")
    differences = tolerant_diff_summary(expected, actual, rel_tol)
    if differences:
        raise AssertionError(
            f"特性テスト {name} が基準と違う(基準を作った機械と違うので許容差で比べた):\n{differences}")


# --- 画素 ---

def rgba_of_figure(figure) -> np.ndarray:
    if not hasattr(figure.canvas, "buffer_rgba"):
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        FigureCanvasAgg(figure)
    figure.canvas.draw()
    return np.asarray(figure.canvas.buffer_rgba()).copy()


def pixel_hash(rgba: np.ndarray) -> str:
    rgba = np.ascontiguousarray(rgba)
    header = f"{rgba.shape}|{rgba.dtype}|".encode()
    return hashlib.sha256(header + rgba.tobytes()).hexdigest()


def _write_png(path: Path, rgba: np.ndarray) -> None:
    import matplotlib.image as mpimg

    path.parent.mkdir(parents=True, exist_ok=True)
    mpimg.imsave(path, rgba)


def _write_diff(path: Path, expected: np.ndarray, actual: np.ndarray) -> None:
    if expected.shape != actual.shape:
        return
    changed = np.any(expected != actual, axis=-1)
    diff = np.zeros_like(actual)
    diff[..., 3] = 255
    diff[..., :3] = (actual[..., :3] // 4)
    diff[changed] = (255, 0, 255, 255)
    _write_png(path, diff)


def golden_image(name: str, key: str) -> Path:
    return GOLDEN_DIR / f"{name}.images" / f"{key}.png"


def _read_png(path: Path) -> np.ndarray:
    import matplotlib.image as mpimg

    rgba = (mpimg.imread(path) * 255).round().astype(np.uint8)
    if rgba.shape[-1] == 3:
        rgba = np.dstack([rgba, np.full(rgba.shape[:2], 255, dtype=np.uint8)])
    return rgba


def _pixel_difference(before: np.ndarray, after: np.ndarray) -> tuple[int, float]:
    """(いちばん大きい階調の差, 違う画素の割合)。"""
    difference = np.abs(before.astype(int) - after.astype(int)).max(axis=2)
    return int(difference.max()), float((difference > 0).mean())


def check_pixels(name: str, images: dict[str, np.ndarray]) -> None:
    """画素を golden/ の基準と比べる。ピンした環境でないときは何もしない。

    基準を作った機械ではハッシュで完全一致を求め、ほかの機械では基準の画像との差が許容差に収まればよい。
    """
    if not pixel_environment_matches():
        return
    hashes = {key: pixel_hash(rgba) for key, rgba in images.items()}
    path = golden_path(f"{name}.pixels")
    if updating():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_dump(hashes), encoding="utf-8", newline="\n")
        for key, rgba in images.items():
            _write_png(golden_image(name, key), rgba)
        return
    if not path.exists():
        raise AssertionError(f"画素の基準 {path.name} が無い。scripts/update_characterization.py で作る")
    expected = json.loads(path.read_text(encoding="utf-8"))
    exact = numeric_machine_matches()
    out_dir = ARTIFACT_DIR / name
    notes = []
    for key in sorted(k for k in set(expected) | set(hashes) if expected.get(k) != hashes.get(k)):
        if key not in images:
            notes.append(f"- {key}: 描かれなくなった")
            continue
        detail = ""
        if key in expected:
            before = _read_png(golden_image(name, key))
            if pixel_hash(before) != expected[key]:
                raise AssertionError(f"基準の画像 {name}/{key} がハッシュと合わない。scripts/update_characterization.py で作り直す")
            if before.shape != images[key].shape:
                detail = f": 大きさ {before.shape[:2]} -> {images[key].shape[:2]}"
            else:
                level, ratio = _pixel_difference(before, images[key])
                if not exact and level <= PIXEL_LEVEL_TOL and ratio <= PIXEL_RATIO_TOL:
                    continue
                detail = f": 最大の差 {level} 階調、違う画素 {ratio:.3%}"
                _write_diff(out_dir / f"{key}.diff.png", before, images[key])
        _write_png(out_dir / f"{key}.actual.png", images[key])
        notes.append(f"~ {key}{detail}" if key in expected else f"+ {key}: 基準に無い")
    if notes:
        raise AssertionError(f"特性テスト {name} の画素が基準と違う(画像は {out_dir}):\n" + "\n".join(notes))


# --- 記録する対象ごとの要約 ---

def color_hex(color: Any) -> Any:
    from matplotlib.colors import to_hex

    try:
        return to_hex(color, keep_alpha=True)
    except (ValueError, TypeError):
        return to_jsonable(color)


def signal_receivers(obj) -> dict[str, int]:
    """接続先が 1 つ以上ある信号ごとの接続数(組み立ての配線が変わっていないことを見る)。"""
    from PySide6.QtCore import SIGNAL, QMetaMethod

    counts: dict[str, int] = {}
    meta = obj.metaObject()
    for index in range(meta.methodCount()):
        method = meta.method(index)
        if method.methodType() != QMetaMethod.MethodType.Signal:
            continue
        signature = bytes(method.methodSignature()).decode()
        # PySide は Python の包みを持つオブジェクトの destroyed に自分で接続するので、数えると参照の有無で揺れる
        if signature.startswith("destroyed("):
            continue
        count = obj.receivers(SIGNAL(signature))
        if count:
            counts[signature] = count
    return counts


# スクロールバーの入れ物と表の角のボタンは Qt の内部の部品で、表示されたことがあるかどうかで状態が揺れる
_QT_INTERNAL_NAMES = {"qt_scrollarea_vcontainer", "qt_scrollarea_hcontainer"}


def _is_qt_internal(widget) -> bool:
    from PySide6.QtWidgets import QTableView

    if widget.objectName() in _QT_INTERNAL_NAMES:
        return True
    return type(widget).__name__ == "QAbstractButton" and isinstance(widget.parent(), QTableView)


def widget_tree(widget, root=None, signals: bool = False) -> dict[str, Any]:
    """ウィジェットの木。子は Qt の子の順(= 作られた順)に並べる。"""
    from PySide6.QtWidgets import (
        QAbstractButton,
        QAbstractSpinBox,
        QComboBox,
        QGroupBox,
        QLabel,
        QLineEdit,
        QWidget,
    )

    root = root or widget
    node: dict[str, Any] = {"class": type(widget).__name__}
    if widget.objectName():
        node["name"] = widget.objectName()
    if isinstance(widget, (QAbstractButton, QLabel, QLineEdit)):
        node["text"] = widget.text()
    if isinstance(widget, QAbstractButton) and widget.isCheckable():
        node["checked"] = widget.isChecked()
    if isinstance(widget, QGroupBox):
        node["title"] = widget.title()
        if widget.isCheckable():
            node["checked"] = widget.isChecked()
    if isinstance(widget, QComboBox):
        node["items"] = [widget.itemText(i) for i in range(widget.count())]
        node["current"] = widget.currentIndex()
    if isinstance(widget, QAbstractSpinBox):
        node["value"] = widget.text()
    if widget.windowTitle() and widget.isWindow():
        node["window_title"] = widget.windowTitle()
    node["visible"] = widget.isVisibleTo(root) if widget is not root else not widget.isHidden()
    node["enabled"] = widget.isEnabled()
    if widget.toolTip():
        node["tooltip"] = widget.toolTip()
    if signals:
        receivers = signal_receivers(widget)
        if receivers:
            node["receivers"] = receivers
    children = [widget_tree(child, root, signals) for child in widget.children()
                if isinstance(child, QWidget) and not _is_qt_internal(child)]
    if children:
        node["children"] = children
    return node


def menu_tree(menu, signals: bool = False) -> list[dict[str, Any]]:
    items = []
    for action in menu.actions():
        if action.isSeparator():
            items.append({"separator": True})
            continue
        item: dict[str, Any] = {"text": action.text()}
        if action.shortcut().toString():
            item["shortcut"] = action.shortcut().toString()
        if action.isCheckable():
            item["checked"] = action.isChecked()
        if not action.isEnabled():
            item["enabled"] = False
        if not action.isVisible():
            item["visible"] = False
        if action.toolTip() and action.toolTip() != action.text().replace("&", ""):
            item["tooltip"] = action.toolTip()
        if signals:
            receivers = signal_receivers(action)
            if receivers:
                item["receivers"] = receivers
        if action.menu() is not None:
            item["submenu"] = menu_tree(action.menu(), signals)
        items.append(item)
    return items


def artist_style(artist) -> dict[str, Any]:
    state: dict[str, Any] = {"class": type(artist).__name__}
    for getter in ("get_label", "get_color", "get_linestyle", "get_linewidth", "get_marker", "get_markersize",
                   "get_alpha", "get_zorder", "get_visible"):
        if hasattr(artist, getter):
            try:
                value = getattr(artist, getter)()
            except (TypeError, ValueError, AttributeError):
                continue
            state[getter[4:]] = color_hex(value) if getter == "get_color" else to_jsonable(value)
    return state


def axes_state(ax) -> dict[str, Any]:
    """描画後の軸の状態。figure.canvas.draw() のあとに呼ぶ(目盛りの文字はその時に決まる)。"""
    state: dict[str, Any] = {
        "position": to_jsonable(list(ax.get_position().bounds)),
        "title": [ax.get_title(loc) for loc in ("left", "center", "right")],
        "xlabel": ax.get_xlabel(),
        "ylabel": ax.get_ylabel(),
        "xlim": to_jsonable(list(ax.get_xlim())),
        "ylim": to_jsonable(list(ax.get_ylim())),
        "xscale": ax.get_xscale(),
        "yscale": ax.get_yscale(),
        "xticks": [t.get_text() for t in ax.get_xticklabels()],
        "yticks": [t.get_text() for t in ax.get_yticklabels()],
        "facecolor": color_hex(ax.get_facecolor()),
        "visible": ax.get_visible(),
        "spines": {k: s.get_visible() for k, s in ax.spines.items()},
    }
    lines = []
    for line in ax.get_lines():
        entry = artist_style(line)
        entry["x"] = array_summary(line.get_xdata())
        entry["y"] = array_summary(line.get_ydata())
        lines.append(entry)
    state["lines"] = lines
    collections = []
    for collection in ax.collections:
        entry = {
            "class": type(collection).__name__,
            "label": collection.get_label(),
            "visible": collection.get_visible(),
            "zorder": to_jsonable(collection.get_zorder()),
            "alpha": to_jsonable(collection.get_alpha()),
            "facecolors": [color_hex(c) for c in collection.get_facecolors()[:8]],
            "edgecolors": [color_hex(c) for c in collection.get_edgecolors()[:8]],
            "paths": len(collection.get_paths()),
            "offsets": array_summary(np.asarray(collection.get_offsets())),
        }
        array = collection.get_array()
        if array is not None:
            entry["array"] = array_summary(np.ma.filled(np.asarray(array, dtype=float), np.nan))
        collections.append(entry)
    state["collections"] = collections
    state["patches"] = [artist_style(p) for p in ax.patches]
    state["images"] = [
        {"class": type(im).__name__, "array": array_summary(np.ma.filled(im.get_array(), np.nan)),
         "cmap": im.get_cmap().name, "clim": to_jsonable(list(im.get_clim()))}
        for im in ax.images
    ]
    state["texts"] = [{"text": t.get_text(), "position": to_jsonable(list(t.get_position()))} for t in ax.texts]
    legend = ax.get_legend()
    state["legend"] = None if legend is None else {
        "texts": [t.get_text() for t in legend.get_texts()],
        "visible": legend.get_visible(),
        "loc": to_jsonable(getattr(legend, "_loc", None)),
    }
    return state


def dataset_summary(dataset) -> dict[str, Any]:
    """データセットの要約: 列・値のハッシュ・スタイル(df 以外のフィールドすべて)。"""
    df = dataset.df
    summary: dict[str, Any] = {
        "columns": [str(c) for c in df.columns],
        "dtypes": [str(t) for t in df.dtypes],
        "shape": list(df.shape),
        "index": array_summary(np.asarray(df.index)),
        "values": {str(c): array_summary(df[c].to_numpy()) for c in df.columns},
    }
    for field in dataclasses.fields(dataset):
        if field.name == "df":
            continue
        summary[field.name] = to_jsonable(getattr(dataset, field.name))
    return summary


def environment_line() -> str:
    import matplotlib
    import PySide6

    return (f"{platform.platform()} / Python {sys.version.split()[0]} / PySide6 {PySide6.__version__} / "
            f"matplotlib {matplotlib.__version__} / numpy {np.__version__}")


def window_contents(window) -> dict[str, Any]:
    """結果の表示に使われた窓の中身(題・文字・表・一覧)。操作のあとに開いた非モーダルの窓の記録用。"""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QAbstractButton,
        QGroupBox,
        QLabel,
        QLineEdit,
        QListWidget,
        QPlainTextEdit,
        QTableView,
        QTextEdit,
    )

    texts: list[Any] = []

    def table(view):
        model = view.model()
        headers = [str(model.headerData(c, Qt.Orientation.Horizontal)) for c in range(model.columnCount())]
        rows = [[str(model.index(r, c).data()) for c in range(model.columnCount())] for r in range(model.rowCount())]
        return {"table": headers, "rows": rows}

    def walk(widget):
        if _is_qt_internal(widget):
            return
        if isinstance(widget, (QTextEdit, QPlainTextEdit)):
            texts.append({"text": widget.toPlainText()})
            return
        if isinstance(widget, QTableView):
            texts.append(table(widget))
            return
        if isinstance(widget, QListWidget):
            texts.append({"list": [widget.item(i).text() for i in range(widget.count())]})
            return
        if isinstance(widget, (QLabel, QLineEdit, QAbstractButton)) and widget.text():
            texts.append(widget.text())
        if isinstance(widget, QGroupBox) and widget.title():
            texts.append(widget.title())
        for child in widget.children():
            if hasattr(child, "isWidgetType") and child.isWidgetType():
                walk(child)

    walk(window)
    return {"class": type(window).__name__, "title": window.windowTitle(), "contents": texts}
