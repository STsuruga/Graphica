"""文字の列を日付として読む。1つの列は、月が先か日が先かのどちらか1つの書式で読む。

pandas は値ごとに書式を推測するので、03/04/2025 を3月4日、同じ列の 13/04/2025 を4月13日と読む。
"""
import dataclasses
import warnings
from typing import Any

import pandas as pd

from graphica.core.i18n import tr

# 決められない列の読み方(Dataset.source_read_settings に保存する値)
MONTH_FIRST = "month_first"
DAY_FIRST = "day_first"

# 年が最後にある、数字だけの日付。年が先のものは、いつも 年・月・日 の順
_YEAR_LAST_PATTERN = r"(?<![\d:])(\d{1,2})([/.\- ])(\d{1,2})\2(\d{4})(?!\d)"


@dataclasses.dataclass
class DateReading:
    values: Any  # 読めない値は NaT
    undecided: str = ""  # どちらの順番でも読める列の、値の例
    mixed: tuple[str, ...] = ()  # どちらの順番でも読めない列の、値の例


def _parse(text: Any) -> Any:
    with warnings.catch_warnings():
        # 書式を推測できない警告と、タイムゾーンが混ざった列の将来の仕様変更の警告
        warnings.simplefilter("ignore", UserWarning)
        warnings.simplefilter("ignore", FutureWarning)
        return pd.to_datetime(text, errors="coerce", format="mixed")


def read_dates(text: Any, order: str = MONTH_FIRST) -> DateReading:
    """text は空欄を除いた文字の Series。order は、値からは順番を決められない列にだけ使う。"""
    parts = text.str.extract(_YEAR_LAST_PATTERN).dropna()
    if parts.empty:
        return DateReading(_parse(text))
    first, second = parts[0].astype(int), parts[2].astype(int)
    day_first, month_first = text.loc[parts.index][first > 12], text.loc[parts.index][second > 12]
    undecided = ""
    mixed: tuple[str, ...] = ()
    if len(day_first) and len(month_first):
        mixed = (day_first.iloc[0], month_first.iloc[0])
    elif len(day_first):
        order = DAY_FIRST
    elif len(month_first):
        order = MONTH_FIRST
    else:
        differs = (first != second) & (first > 0) & (second > 0)
        undecided = text.loc[parts.index][differs].iloc[0] if differs.any() else ""
    year_month_day = r"\4-\1-\3" if order == MONTH_FIRST else r"\4-\3-\1"
    return DateReading(_parse(text.str.replace(_YEAR_LAST_PATTERN, year_month_day, n=1, regex=True)), undecided, mixed)


def as_dates(values: Any, order: str = MONTH_FIRST) -> tuple[Any, DateReading]:
    """利用者が「日付」を選んだ列の変換。20250304 のような数値の列も読む。"""
    text = values.dropna()
    if pd.api.types.is_numeric_dtype(text.dtype):
        # 数値のまま渡すと、1970年からのナノ秒と読まれる
        text = text[text % 1 == 0].astype("int64")
    text = text.astype(str).str.strip()
    reading = read_dates(text[text != ""], order)
    return reading.values.reindex(values.index), reading


def undecided_note(column: str, example: str, order: str) -> str:
    date = read_dates(pd.Series([example]), order).values.iloc[0]
    return tr("「{column}」の日付は、月と日のどちらが先かを決められません。いまは「{example}」を {month}月{day}日 と読んでいます。\n"
              "違うときは「日付の順番」を変えてください。").format(column=column, example=example, month=date.month, day=date.day)


def mixed_note(column: str, examples: tuple[str, ...]) -> str:
    return tr("「{column}」には、日が先の日付と月が先の日付が混ざっています(「{first}」と「{second}」)。"
              "1つの書式で読めないので、文字のままにしました。").format(column=column, first=examples[0], second=examples[1])
