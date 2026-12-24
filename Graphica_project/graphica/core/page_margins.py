"""用紙の余白と、名前を付けた余白の登録簿。「用紙に置いて確認」の窓だけで使い、書き出しやプロジェクトには関係しない。"""
import json
from typing import Any, NamedTuple

from graphica.core.i18n import tr

# 並び順が一覧の表示順なので、辞書ではなく JSON の配列で保存する。
PAGE_MARGINS_SETTINGS_KEY = "page_margins_json"

MAX_NAME_LENGTH = 60
MAX_MARGIN_MM = 500.0
# 残りがこれより小さくなる余白は、本文の範囲として扱わない
MIN_BODY_MM = 5.0


class PageMargins(NamedTuple):
    """ミリメートル。"""
    top: float = 0.0
    bottom: float = 0.0
    left: float = 0.0
    right: float = 0.0


class MarginPreset(NamedTuple):
    name: str
    margins: PageMargins


class PageMarginError(ValueError):
    """メッセージはそのまま利用者に表示する。"""


def body_area(page: tuple[float, float], margins: PageMargins) -> tuple[float, float, float, float] | None:
    """本文の範囲(左, 上, 幅, 高さ)。余白が無いか、用紙に収まらなければ None。"""
    if not any(margins):
        return None
    width = page[0] - margins.left - margins.right
    height = page[1] - margins.top - margins.bottom
    if min(width, height) < MIN_BODY_MM:
        return None
    return margins.left, margins.top, width, height


def normalize_name(value: Any) -> str:
    name = value.strip() if isinstance(value, str) else ""
    if not name:
        raise PageMarginError(tr("登録名を入力してください。"))
    if len(name) > MAX_NAME_LENGTH:
        raise PageMarginError(tr("登録名が長すぎます({count}文字まで)。").format(count=MAX_NAME_LENGTH))
    return name


def _margin(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PageMarginError(f"余白が数値ではありません: {value!r}")
    # 数でない値(NaN)も、ここで外れる
    if not 0 <= value <= MAX_MARGIN_MM:
        raise PageMarginError(f"余白が範囲の外です: {value!r}")
    # 欄が小数1桁なので、それより細かい値は欄の値と一致しなくなる
    return round(float(value), 1)


def parse_presets(raw: Any) -> list[MarginPreset]:
    """保存した値を読む。壊れた項目は、その項目だけ捨てる。"""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    presets: list[MarginPreset] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            preset = MarginPreset(normalize_name(item.get("name")),
                                  PageMargins(*(_margin(item.get(side)) for side in PageMargins._fields)))
        except PageMarginError:
            continue
        if find_preset(presets, preset.name) == -1:
            presets.append(preset)
    return presets


def dump_presets(presets: list[MarginPreset]) -> str:
    return json.dumps([{"name": preset.name, **preset.margins._asdict()} for preset in presets], ensure_ascii=False)


def find_preset(presets: list[MarginPreset], name: str) -> int:
    return next((index for index, preset in enumerate(presets) if preset.name == name), -1)


# 編集関数はどれも、引数のリストを変えずに新しいリストを返す。


def put_preset(presets: list[MarginPreset], name: Any, margins: PageMargins) -> list[MarginPreset]:
    """登録する。同じ名前があれば、その場所で上書きする。"""
    preset = MarginPreset(normalize_name(name), PageMargins(*map(_margin, margins)))
    index = find_preset(presets, preset.name)
    if index == -1:
        return [*presets, preset]
    return [*presets[:index], preset, *presets[index + 1:]]


def rename_preset(presets: list[MarginPreset], index: int, name: Any) -> list[MarginPreset]:
    name = normalize_name(name)
    if find_preset(presets, name) not in (-1, index):
        raise PageMarginError(tr("「{name}」は既に登録されています。").format(name=name))
    return [*presets[:index], presets[index]._replace(name=name), *presets[index + 1:]]


def remove_preset(presets: list[MarginPreset], index: int) -> list[MarginPreset]:
    return [*presets[:index], *presets[index + 1:]]
