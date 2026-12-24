"""文字のまま読まれた数値の列を見つけて、数値にする。

「1,234」のコンマは桁区切りとも小数点とも読めるので、書き方は利用者に選んでもらう。
"""
import dataclasses
import re
from typing import Any

import pandas as pd

from graphica.core.i18n import tr

# 数値の書き方(Dataset.source_read_settings に保存する値)
COMMA_THOUSANDS = "comma_thousands"  # 1,234.5
COMMA_DECIMAL = "comma_decimal"  # 1.234,5

_START = r"(?=[+-]?[.,]?\d)[+-]?"
_EXPONENT = r"(?:[eE][+-]?\d+)?"
_SPACES = r" \u00a0\u202f'"
_PLAIN = rf"{_START}\d*\.?\d*{_EXPONENT}"


def _pattern(thousands: str, decimal: str) -> str:
    groups = rf"[1-9]\d{{0,2}}(?:{thousands}\d{{3}})+|[1-9]\d{{0,2}}(?:[{_SPACES}]\d{{3}})+|\d*"
    return rf"{_START}(?:{groups})(?:{decimal}\d*)?{_EXPONENT}"


_PATTERNS = {COMMA_THOUSANDS: _pattern(",", r"\."), COMMA_DECIMAL: _pattern(r"\.", ",")}
# 全角の数字と記号、マイナス記号(U+2212 など)
_SAME_CHARACTERS = {**{ord("\uff10") + digit: str(digit) for digit in range(10)},
                    0xFF0E: ".", 0xFF0C: ",", 0xFF0B: "+", 0xFF0D: "-", 0x2212: "-", 0x2013: "-"}

# 列の中身を見分けるときに、先に見る行数
_HEAD_ROWS = 1000

PLAIN = "plain"  # どの値もふつうの数値
STYLED = "styled"  # どの値も数値で、桁区切りや小数点コンマがある
PARTLY = "partly"  # 半分より多くが数値


@dataclasses.dataclass
class NumberText:
    """文字の列の中の数値の様子。"""
    kind: str
    styles: tuple[str, ...]  # 数値の値がすべて読める書き方
    example: str  # 桁区切りや小数点コンマのある値。無ければ空
    unreadable: int = 0
    unreadable_example: str = ""


def _clean(values: Any) -> Any:
    text = values.dropna().astype(str).str.strip().str.translate(_SAME_CHARACTERS)
    return text[text != ""]


def _matches(text: Any) -> tuple[Any, dict[str, Any]]:
    plain = text.str.fullmatch(_PLAIN)
    return plain, {style: text.str.fullmatch(pattern) for style, pattern in _PATTERNS.items()}


def is_number_text(text: str) -> bool:
    """「1,234」や「0,50」を含む、数値の書き方の文字か。"""
    return any(re.fullmatch(pattern, text.strip().translate(_SAME_CHARACTERS)) for pattern in _PATTERNS.values())


def inspect(values: Any) -> NumberText | None:
    """文字の列に数値が入っていれば、その様子。数値の列や、数値の少ない列なら None。"""
    if values.dtype != object:
        return None
    text = _clean(values)
    if text.empty:
        return None
    if len(text) > _HEAD_ROWS:
        plain, by_style = _matches(text.iloc[:_HEAD_ROWS])
        if (plain | by_style[COMMA_THOUSANDS] | by_style[COMMA_DECIMAL]).mean() <= 0.5:
            return None
    plain, by_style = _matches(text)
    numeric = plain | by_style[COMMA_THOUSANDS] | by_style[COMMA_DECIMAL]
    if numeric.mean() <= 0.5:
        return None
    # 「1.234」は、小数点が点の列にも、桁区切りが点の列にもある
    styled = text[numeric & ~plain]
    styles = tuple(style for style, matched in by_style.items() if len(styled) and matched[numeric].all())
    unreadable = text[~numeric]
    kind = PARTLY if len(unreadable) else STYLED if len(styled) else PLAIN
    with_comma = styled[styled.str.contains(",", regex=False)]
    example = "" if not len(styled) else with_comma.iloc[0] if len(with_comma) else styled.iloc[0]
    return NumberText(kind, styles, example, len(unreadable),
                      unreadable.iloc[0] if len(unreadable) else "")


def is_number_column(values: Any) -> bool:
    found = inspect(values)
    return found is not None and found.kind == STYLED


def as_numbers(values: Any, style: str | None = None) -> Any:
    """数値の Series。読めない値は NaN。style が無ければ、1つの書き方でしか読めない列だけ、その書き方で読む。"""
    if values.dtype != object:
        return pd.to_numeric(values, errors="coerce")
    text = _clean(values)
    found = inspect(values)
    if found is not None and found.example:
        if style not in found.styles:
            style = found.styles[0] if len(found.styles) == 1 else None
    else:
        style = None
    if style is not None:
        text = text.where(text.str.fullmatch(_PATTERNS[style]))
        thousands, decimal = (",", ".") if style == COMMA_THOUSANDS else (".", ",")
        text = text.str.replace(rf"[{thousands}{_SPACES}]", "", regex=True).str.replace(decimal, ".", regex=False)
    return pd.to_numeric(text, errors="coerce").reindex(values.index)


def convert_columns(df: Any, style: str | None) -> Any:
    """選んだ書き方で、すべての値が読める文字の列を数値にする。"""
    if style is None:
        return df
    for index, column in enumerate(df.columns):
        found = inspect(df.iloc[:, index])
        if found is not None and found.kind == STYLED and style in found.styles:
            df[column] = as_numbers(df.iloc[:, index], style)
    return df


def note(column: str, found: NumberText) -> str:
    if found.kind == PARTLY:
        text = tr("「{column}」には数値でない値が {count} 個あり(「{example}」など)、列全体が文字のままです。\n"
                  "「列の型を確認...」で「数値」にすると、その値は空欄になります。")
        return text.format(column=column, count=found.unreadable, example=found.unreadable_example)
    if found.kind == PLAIN or not found.styles:
        text = tr("「{column}」の数値は、文字のままです。「列の型を確認...」で「数値」にできます。")
    elif len(found.styles) > 1 and "," in found.example:
        text = tr("「{column}」の数値は、文字のままです。「{example}」のコンマが桁区切りか小数点かを決められません。\n"
                  "「数値の書き方」で選んでください。")
    else:
        text = tr("「{column}」の数値(「{example}」など)は、文字のままです。「数値の書き方」を選ぶと数値になります。")
    return text.format(column=column, example=found.example)
