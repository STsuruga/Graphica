"""AI が読み書きできる見た目の設定の表。操作の入力の形(JSON Schema)・値の検査・今の値の読み出しをここから作る。

キーは軸の設定(core/axis_settings.py)と Dataset の属性の名前。範囲は画面の欄の範囲に合わせる
(欄より広いと、次に欄を触ったときに値が丸められる)。
"""
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
MAX_TEXT_LENGTH = 500
FONT_SIZE_RANGE = (1, 200)


@dataclass(frozen=True)
class LookField:
    key: str
    kind: str  # "bool" / "number" / "integer" / "text" / "color" / "choice" / "font"
    note: str = ""
    minimum: float | None = None
    maximum: float | None = None
    # AI に見せる名前 → 保存する値
    choices: Mapping[str, Any] = field(default_factory=dict)
    # 保存されている値の表記ゆれ → AI に見せる名前
    aliases: Mapping[str, str] = field(default_factory=dict)

    def schema(self) -> dict[str, Any]:
        schema: dict[str, Any]
        if self.kind == "bool":
            schema = {"type": "boolean"}
        elif self.kind in ("number", "integer"):
            schema = {"type": self.kind}
            if self.minimum is not None:
                schema["minimum"] = self.minimum
            if self.maximum is not None:
                schema["maximum"] = self.maximum
        elif self.kind == "color":
            schema = {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"}
        elif self.kind == "choice":
            schema = {"type": "string", "enum": list(self.choices)}
        elif self.kind == "font":
            schema = {"type": "object", "additionalProperties": False, "properties": {
                "family": {"type": "string"},
                "size": {"type": "integer", "minimum": FONT_SIZE_RANGE[0], "maximum": FONT_SIZE_RANGE[1]},
                "bold": {"type": "boolean"}, "italic": {"type": "boolean"}}}
        else:
            schema = {"type": "string", "maxLength": MAX_TEXT_LENGTH}
        if self.note:
            schema["description"] = self.note
        return schema

    def parse(self, value: Any, current: Any = None) -> Any:
        """AI が渡した値を保存する値にする。使えない値は ValueError。current はフォントの、変えない項目の引き継ぎに使う。"""
        if self.kind == "bool":
            if not isinstance(value, bool):
                raise ValueError("must be true or false")
            return value
        if self.kind in ("number", "integer"):
            return self._parse_number(value, self.kind == "integer")
        if self.kind == "color":
            if not isinstance(value, str) or not _COLOR.fullmatch(value):
                raise ValueError("must be a color like #1f77b4")
            return value.lower()
        if self.kind == "choice":
            if not isinstance(value, str) or value not in self.choices:
                raise ValueError("must be one of " + ", ".join(self.choices))
            return self.choices[value]
        if self.kind == "font":
            return self._parse_font(value, current)
        if not isinstance(value, str) or len(value) > MAX_TEXT_LENGTH:
            raise ValueError(f"must be text of at most {MAX_TEXT_LENGTH} characters")
        return value

    def _parse_number(self, value: Any, whole: bool) -> Any:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("must be a number")
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise ValueError("must be a finite number")
        if whole and value != int(value):
            raise ValueError("must be a whole number")
        if (self.minimum is not None and value < self.minimum) or (self.maximum is not None and value > self.maximum):
            low = "" if self.minimum is None else f"{self.minimum} <= "
            high = "" if self.maximum is None else f" <= {self.maximum}"
            raise ValueError(f"must be {low}value{high}")
        return int(value) if whole else float(value)

    def _parse_font(self, value: Any, current: Any) -> dict[str, Any]:
        if not isinstance(value, dict) or not value or set(value) - {"family", "size", "bold", "italic"}:
            raise ValueError("must have only family, size, bold, italic")
        font = dict(current or {})
        if "family" in value:
            family = value["family"]
            if not isinstance(family, str) or not family.strip() or len(family) > MAX_TEXT_LENGTH:
                raise ValueError("family must be a font name")
            font["family"] = [family.strip()]
            font.pop("stretch", None)
        if "size" in value:
            low, high = FONT_SIZE_RANGE
            font["size"] = LookField("size", "integer", minimum=low, maximum=high).parse(value["size"])
        for name, key, on in (("bold", "weight", "bold"), ("italic", "style", "italic")):
            if name in value:
                if not isinstance(value[name], bool):
                    raise ValueError(f"{name} must be true or false")
                font[key] = on if value[name] else "normal"
        return font

    def show(self, stored: Any) -> Any:
        """保存されている値を AI に見せる値にする。表に無い値(プラグインの種類など)はそのままの文字で見せる。"""
        if self.kind == "choice":
            for name, value in self.choices.items():
                if value == stored and type(value) is type(stored):
                    return name
            return self.aliases.get(str(stored), str(stored))
        if self.kind == "font":
            font = stored or {}
            family = font.get("family")
            if isinstance(family, (list, tuple)):
                family = family[0] if family else None
            return {"family": family, "size": font.get("size"), "bold": font.get("weight") == "bold",
                    "italic": font.get("style") == "italic"}
        if self.kind == "number" and isinstance(stored, (int, float)) and not math.isfinite(stored):
            return None
        return stored


def _same(*names: str) -> dict[str, Any]:
    return {name: name for name in names}


_DIRECTIONS = _same("out", "in", "inout")
_LINESTYLES = _same("solid", "dashed", "dotted", "dashdot")
_LINESTYLE_ALIASES = {"-": "solid", "--": "dashed", ":": "dotted", "-.": "dashdot"}
_GRID_LINESTYLES = {"solid": "-", "dashed": "--", "dotted": ":", "dashdot": "-."}
_TICK_MODES = {"auto": 0, "interval": 1}
_TICK_FORMATS = {"auto": 0, "scientific_offset": 1, "scientific_per_tick": 2, "decimal": 3}


def _bool(key: str, note: str = "") -> LookField:
    return LookField(key, "bool", note)


def _number(key: str, low: float | None, high: float | None, note: str = "") -> LookField:
    return LookField(key, "number", note, low, high)


def _axis_range(axis: str) -> tuple[LookField, ...]:
    return (
        _bool(f"{axis}_autoscale"),
        LookField(f"{axis}_min", "number", "Setting min or max turns autoscale off."),
        LookField(f"{axis}_max", "number"),
        _bool(f"{axis}_log"),
        _bool(f"{axis}_invert"),
        LookField(f"{axis}_major_tick_mode", "choice", choices=_TICK_MODES),
        _number(f"{axis}_major_tick_interval", 0, None, "Used when the major tick mode is interval."),
        _bool(f"{axis}_minor_ticks_visible"),
        _number(f"{axis}_minor_tick_interval", 0, None),
        _bool(f"{axis}_ticks_visible"),
        _bool(f"{axis}_tick_labels_visible"),
    )


def _axis_format(axis: str) -> tuple[LookField, ...]:
    return (
        LookField(f"{axis}_tick_format_mode", "choice", "Number format of the tick labels.", choices=_TICK_FORMATS),
        LookField(f"{axis}_tick_decimals", "integer", "-1 is automatic.", -1, 10),
    )


def _grid(axis: str, which: str) -> tuple[LookField, ...]:
    name = f"{axis}_{which}_grid"
    return (
        LookField(f"{name}_linestyle", "choice", choices=_GRID_LINESTYLES),
        _number(f"{name}_width", 0.1, 10),
        _number(f"{name}_alpha", 0, 1),
    )


GRAPH_FIELDS: tuple[LookField, ...] = (
    LookField("title", "text", "matplotlib mathtext such as $cm^{-1}$ is allowed in titles and labels."),
    LookField("x_label", "text"),
    LookField("y_label", "text"),
    LookField("y2_label", "text", "Label of the secondary (right) Y axis."),
    _bool("x_label_visible"),
    _bool("y_label_visible"),
    *_axis_range("x"), *_axis_format("x"),
    *_axis_range("y"), *_axis_format("y"),
    *_axis_range("y2"),
    _bool("legend_visible"),
    LookField("legend_loc", "choice", choices=_same(
        "best", "upper right", "upper left", "lower left", "lower right", "center")),
    LookField("legend_columns", "integer", "", 1, 10),
    _bool("legend_frame_visible"),
    LookField("legend_font", "font"),
    LookField("legend_color", "color"),
    _bool("grid_visible"),
    _bool("minor_grid_visible"),
    *_grid("x", "major"), *_grid("x", "minor"), *_grid("y", "major"), *_grid("y", "minor"),
    LookField("major_tick_direction", "choice", choices=_DIRECTIONS),
    LookField("minor_tick_direction", "choice", choices=_DIRECTIONS),
    LookField("major_tick_direction_y2", "choice", choices=_DIRECTIONS),
    LookField("minor_tick_direction_y2", "choice", choices=_DIRECTIONS),
    LookField("tick_font", "font", "Font of the tick labels."),
    LookField("tick_color", "color"),
    _number("tick_width", 0.1, 10),
    _number("major_tick_length", 0, 20),
    _number("minor_tick_length", -1, 20, "-1 is automatic."),
    LookField("axis_label_font", "font", "Font of the title and the axis labels."),
    LookField("axis_label_color", "color"),
    _number("spine_width", 0, 99.99, "Width of the frame lines."),
    LookField("spine_color", "color"),
    _bool("colorbar_enabled"),
    LookField("colorbar_position", "choice", choices=_same("right", "left", "top", "bottom")),
    _number("colorbar_width_fraction", 0.01, 0.5),
    LookField("colorbar_label", "text"),
)

DATASET_FIELDS: tuple[LookField, ...] = (
    LookField("plot_type", "choice", choices=_same(
        "Line", "Scatter", "Line+Scatter", "Area", "Bar", "Step", "Density Scatter")),
    LookField("color", "color"),
    LookField("linestyle", "choice", choices=_LINESTYLES, aliases=_LINESTYLE_ALIASES),
    _number("linewidth", 0, 99.99),
    _number("alpha", 0, 1, "Opacity."),
    LookField("marker", "choice", choices={
        "circle": "o", "square": "s", "triangle_up": "^", "triangle_down": "v", "diamond": "D", "triangle_left": "<",
        "triangle_right": ">", "pentagon": "p", "hexagon": "h", "star": "*", "plus": "+", "cross": "x", "point": ".",
        "none": None}),
    _number("markersize", 0, 99.99),
    LookField("marker_fill", "choice", "color uses marker_face_color.", choices=_same("solid", "hollow", "color")),
    LookField("marker_face_color", "color"),
    LookField("marker_edge", "choice", "color uses marker_edge_color.", choices=_same("same", "color")),
    LookField("marker_edge_color", "color"),
    _number("marker_edge_width", 0, 10),
    LookField("legend_label", "text", "Text in the legend. Empty means the dataset name."),
    _bool("hide_from_legend"),
    LookField("error_display", "choice", choices=_same("bar", "band", "both")),
    LookField("colormap", "choice", "For 2D maps and color-by-value plots.", choices=_same(
        "viridis", "plasma", "inferno", "magma", "cividis", "coolwarm", "RdBu", "seismic", "jet", "turbo", "gray",
        "Blues", "Greens", "Reds", "YlOrRd")),
)


def settings_schema(fields: tuple[LookField, ...]) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False, "minProperties": 1,
            "properties": {f.key: f.schema() for f in fields}}


def parse_settings(fields: tuple[LookField, ...], given: Any, current: Callable[[str], Any]) -> dict[str, Any]:
    """渡された設定を {キー: 保存する値} にする。1つでも使えなければ、全部の理由を並べて ValueError(一部だけ当てない)。"""
    if not isinstance(given, dict) or not given:
        raise ValueError("settings must be a non-empty object")
    by_key = {f.key: f for f in fields}
    parsed, problems = {}, []
    for key, value in given.items():
        if key not in by_key:
            problems.append(f"{key}: unknown setting")
            continue
        try:
            parsed[key] = by_key[key].parse(value, current(key))
        except ValueError as e:
            problems.append(f"{key}: {e}")
    if problems:
        raise ValueError("; ".join(problems))
    return parsed


def shown_settings(fields: tuple[LookField, ...], stored: Callable[[str], Any]) -> dict[str, Any]:
    return {f.key: f.show(stored(f.key)) for f in fields}
