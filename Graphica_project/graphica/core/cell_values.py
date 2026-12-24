"""表のセルのうち、JSON に無い種類の値(日付・時刻・経過時間・欠測)を、文字列と「種類の印」に分けて保存する。

印は {種類の名前: [行の位置, ...]}。文字列だけを読む古い版でも、値は読める文字として表示される。
種類の名前は保存ファイルに入るので、一度決めたら変えない。
"""
import datetime
from typing import Any, Callable, Iterable

import numpy as np
import pandas as pd


def _timedelta_to_text(value: datetime.timedelta) -> str:
    # pandas の経過時間は約 292 年までなので、日・秒・マイクロ秒のまま残す
    return f"{value.days}d {value.seconds}s {value.microseconds}us"


def _timedelta_from_text(text: str) -> datetime.timedelta:
    days, seconds, microseconds = text.split()
    return datetime.timedelta(days=int(days[:-1]), seconds=int(seconds[:-1]), microseconds=int(microseconds[:-2]))


# Timestamp は datetime の、Timedelta は timedelta の派生型なので、型の完全一致で引く
_CODECS: dict[type, tuple[str, Callable[[Any], Any], Callable[[Any], Any]]] = {
    pd.Timestamp: ("timestamp", lambda v: v.isoformat(), pd.Timestamp),
    datetime.datetime: ("datetime", lambda v: v.isoformat(), datetime.datetime.fromisoformat),
    datetime.date: ("date", lambda v: v.isoformat(), datetime.date.fromisoformat),
    datetime.time: ("time", lambda v: v.isoformat(), datetime.time.fromisoformat),
    pd.Timedelta: ("pandas_timedelta", lambda v: v.isoformat(), pd.Timedelta),
    datetime.timedelta: ("timedelta", _timedelta_to_text, _timedelta_from_text),
    np.datetime64: ("timestamp", lambda v: pd.Timestamp(v).isoformat(), pd.Timestamp),
    np.timedelta64: ("pandas_timedelta", lambda v: pd.Timedelta(v).isoformat(), pd.Timedelta),
    type(pd.NaT): ("nat", lambda v: None, lambda v: pd.NaT),
    type(pd.NA): ("na", lambda v: None, lambda v: pd.NA),
}
_DECODERS = {name: decode for name, _encode, decode in _CODECS.values()}
_JSON_TYPES = (str, int, float, type(None), list, tuple, dict, np.integer, np.floating, np.bool_, np.ndarray)


def encode_cells(values: Iterable[Any]) -> tuple[list[Any], dict[str, list[int]]]:
    """JSON にできる値のリストと、種類の印を返す。保存できない種類の値があれば TypeError。"""
    encoded = list(values)
    special = {t for t in set(map(type, encoded)) if t in _CODECS or not issubclass(t, _JSON_TYPES)}
    marks: dict[str, list[int]] = {}
    if not special:
        return encoded, marks
    for position, value in enumerate(encoded):
        if type(value) not in special:
            continue
        codec = _CODECS.get(type(value))
        if codec is None:
            raise TypeError(type(value).__name__)
        name, encode, _decode = codec
        encoded[position] = encode(value)
        marks.setdefault(name, []).append(position)
    return encoded, marks


def decode_cells(values: list[Any], marks: dict[str, list[int]]) -> list[Any]:
    """encode_cells() の逆。知らない種類の印は、文字列のまま残す。"""
    decoded = list(values)
    for name, positions in marks.items():
        decode = _DECODERS.get(name)
        if decode is None:
            continue
        for position in positions:
            decoded[position] = decode(decoded[position])
    return decoded
