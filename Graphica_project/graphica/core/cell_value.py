"""表のセルに打った文字を、列の型に合う値にする。"""
import re
from typing import Any

import numpy as np
import pandas as pd

from graphica.core.i18n import tr

_TRUE_WORDS = ("true", "1", "yes")
_FALSE_WORDS = ("false", "0", "no")

_MISSING_WORDS = ("nan", "nat")

# 年の無い "7" や "3.5" も、pandas は日付として読む
_DATE_PATTERN = re.compile(r"\d{4}.*\D.*\d|\d.*\D.*\d{4}")
# 月と日のどちらが先か決められないことがある書き方
_YEAR_LAST_PATTERN = re.compile(r"(?<![\d:])(\d{1,2})[/.\- ](\d{1,2})[/.\- ]\d{4}(?!\d)")
# 単位の無い "7" や "1,234" は、ナノ秒と読まれる
_DURATION_PATTERN = re.compile(r"\d\s*[A-Za-zµμ]|\d:\d")


def _number(text: str) -> float | int:
    if "_" in text:  # Python は "1_000" を 1000 と読む
        raise ValueError(text)
    try:
        return int(text)
    except ValueError:
        value = float(text)
    # "1e3" や "2.0" は、整数の列に入れても列の型を変えない
    return int(value) if value.is_integer() and abs(value) < 2 ** 53 else value


def _is_number(text: str) -> bool:
    try:
        _number(text)
    except ValueError:
        return False
    return True


def _whole_column_fits_float(column: pd.Series) -> bool:
    """小数の列に変えても、どの整数も変わらない(2**53 を超えると変わることがある)。"""
    values = column.dropna()
    return all(int(float(value)) == int(value) for value in values[values.abs() > 2 ** 53])


def _cell_number(text: str, column: pd.Series) -> Any:
    try:
        value = _number(text)
    except ValueError:
        raise ValueError(tr("「{text}」を数値として読めません。").format(text=text)) from None
    if pd.api.types.is_float_dtype(column.dtype):
        return float(value)
    limits = np.iinfo(getattr(column.dtype, "numpy_dtype", column.dtype))
    if isinstance(value, int) and limits.min <= value <= limits.max:
        return value
    _require_float_column(column)
    return float(value)


def _require_float_column(column: pd.Series) -> None:
    if not _whole_column_fits_float(column):
        raise ValueError(tr("桁の多い整数がある列なので、小数や空欄を入れると、ほかの行の値が変わってしまいます。"))


def _cell_date(text: str, column: pd.Series) -> pd.Timestamp:
    year_last = _YEAR_LAST_PATTERN.search(text)
    if year_last and year_last[1] != year_last[2] and int(year_last[1]) <= 12 and int(year_last[2]) <= 12:
        raise ValueError(tr("「{text}」は、月と日のどちらが先かを決められません。2026-01-31 のように、年を先に入れてください。").format(
            text=text))
    try:
        if not _DATE_PATTERN.search(text) or _is_number(text):
            raise ValueError(text)
        value = pd.Timestamp(text)
        zone = getattr(column.dtype, "tz", None)
        if zone is not None and value.tzinfo is None:
            value = value.tz_localize(zone)
        elif (zone is None) != (value.tzinfo is None):
            raise ValueError(text)
    except (ValueError, OverflowError):
        raise ValueError(tr("「{text}」を日付として読めません。2026-01-31 や 2026-01-31 12:30 のように入れてください。").format(
            text=text)) from None
    return value


def _cell_duration(text: str) -> pd.Timedelta:
    try:
        if not _DURATION_PATTERN.search(text) or _is_number(text):
            raise ValueError(text)
        return pd.Timedelta(text)
    except (ValueError, OverflowError):
        raise ValueError(tr("「{text}」を時間の長さとして読めません。0 days 00:01:30 や 90s のように入れてください。").format(
            text=text)) from None


def parse_cell_text(text: str, column: pd.Series) -> Any:
    """column のセルに入れる値。型に合わなければ、理由を書いた ValueError。"""
    dtype = column.dtype
    types = pd.api.types
    if text == "":
        if types.is_integer_dtype(dtype) and not types.is_extension_array_dtype(dtype):
            _require_float_column(column)
        return np.nan
    stripped = text.strip()
    # 空欄のある真偽の列や、数値だけの列も、object 型になっていることがある
    contents = types.infer_dtype(column, skipna=True) if dtype == object else ""
    if types.is_bool_dtype(dtype) or contents == "boolean":
        word = stripped.lower()
        if word not in _TRUE_WORDS + _FALSE_WORDS:
            raise ValueError(tr("「{text}」を入れられません。この列には True か False を入れてください。").format(text=text))
        return word in _TRUE_WORDS
    if types.is_integer_dtype(dtype) or types.is_float_dtype(dtype):
        return _cell_number(stripped, column)
    if (types.is_datetime64_any_dtype(dtype) or types.is_timedelta64_dtype(dtype)) and stripped.lower() in _MISSING_WORDS:
        return pd.NaT
    if types.is_datetime64_any_dtype(dtype):
        return _cell_date(stripped, column)
    if types.is_timedelta64_dtype(dtype):
        return _cell_duration(stripped)
    if isinstance(dtype, pd.CategoricalDtype):
        for category in dtype.categories:
            if str(category) == text:
                return category
        raise ValueError(tr("「{text}」は、この列で使える値にありません。").format(text=text))
    if contents in ("integer", "floating", "mixed-integer-float", "mixed-integer") and _is_number(stripped):
        return _number(stripped)
    return text
