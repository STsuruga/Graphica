"""読み直した表の中から、前の表と同じ値の行を探す。"""
from typing import Any

import numpy as np
import pandas as pd


def comparable(column: Any) -> tuple[str, Any]:
    """(種類, 比べる値)。整数の列が小数の列に変わっても、同じ値なら同じとみなす。"""
    types = pd.api.types
    if types.is_numeric_dtype(column.dtype):
        return "number", pd.to_numeric(column, errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    if types.is_datetime64_any_dtype(column.dtype):
        dates = pd.to_datetime(column, utc=True)
        try:
            return "date", dates.astype("datetime64[ns, UTC]").astype("int64").to_numpy()
        except pd.errors.OutOfBoundsDatetime:
            # ns で表せない年(2262 年より後など)
            return "date", dates.astype("datetime64[s, UTC]").astype("int64").to_numpy()
    return "text", column.map(lambda value: "" if pd.isna(value) else str(value)).to_numpy(dtype=object)


def _row_keys(columns: list[Any]) -> list[tuple[int, int]]:
    """行の値のハッシュと、同じ値の行の中で何番目か。"""
    frame = pd.DataFrame(dict(enumerate(columns)))
    hashes = pd.util.hash_pandas_object(frame, index=False)
    return list(zip(hashes, hashes.groupby(hashes).cumcount()))


def find_same_rows(old_df: Any, old_labels: list[Any], new_df: Any, required: list[str]) -> list[Any]:
    """old_df の old_labels の行と、値がすべて同じ new_df の行の index ラベル。無くなった行の分は少なくなる。

    比べるのは、両方にあって種類も同じ列。required(X と Y の列)の種類が違えば、どの行も同じとはみなさない。
    """
    old_columns, new_columns = [], []
    for name in old_df.columns:
        if name not in new_df.columns:
            continue
        (old_kind, old_values), (new_kind, new_values) = comparable(old_df[name]), comparable(new_df[name])
        if old_kind == new_kind:
            old_columns.append(old_values)
            new_columns.append(new_values)
        elif name in required:
            return []
    if not old_columns:
        return []
    labels = set(old_labels)
    wanted = {key for key, label in zip(_row_keys(old_columns), old_df.index) if label in labels}
    return [label for key, label in zip(_row_keys(new_columns), new_df.index) if key in wanted]
