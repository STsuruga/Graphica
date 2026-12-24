"""データの中身の控え。控えを取ったときから、どこが変わったかを見分ける。

列の計算などは Undo のコマンドを通らずに df を書き換えるので、編集の記録ではなく中身を比べる。
"""
import hashlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from graphica.core.row_matching import comparable

# float で区別できる整数の上限
_LARGEST_EXACT_INTEGER = 2 ** 53


def column_digest(series: Any) -> str:
    """列の値のハッシュ。整数か小数か、保存して読み戻したかでは変わらない。"""
    kind, values = comparable(series)
    if kind == "number":
        if pd.api.types.is_integer_dtype(series.dtype) and (np.abs(values) > _LARGEST_EXACT_INTEGER).any():
            kind, values = "text", series.map(str).to_numpy(dtype=object)
        else:
            values = values + 0.0  # -0.0 と 0.0 は同じ値
            values[np.isnan(values)] = np.nan
    if kind == "text":
        content = "\x00".join(values).encode("utf-8", "surrogatepass")
    else:
        content = values.astype("<f8" if kind == "number" else "<i8").tobytes()
    return hashlib.sha256(f"{kind}:{len(values)}:".encode() + content).hexdigest()[:16]


def _is_numbered_from_zero(index: Any) -> bool:
    return bool(index.equals(pd.RangeIndex(len(index))))


def content_of(df: Any) -> dict[str, Any]:
    """中身の控え。JSON にそのまま入る。"""
    content = {"rows": len(df), "columns": {str(name): column_digest(df[name]) for name in df.columns}}
    if not _is_numbered_from_zero(df.index):
        # プラグインの読み込みなど。行の番号から元の行の位置が分からない
        content["row_labels"] = column_digest(df.index.to_series())
    return content


@dataclass
class LostEdits:
    """読み直した表に替えると失われるもの。"""

    added_columns: list[str] = field(default_factory=list)
    # {列名: 直したセルの数。数えられなければ None}
    changed_columns: dict[str, int | None] = field(default_factory=dict)
    deleted_columns: list[str] = field(default_factory=list)
    added_rows: int = 0
    deleted_rows: int = 0
    # 行の増減とファイルの変更が重なって、直したセルがあるか分からない
    cells_unknown: bool = False
    # 控えが無く、ファイルと値の違う列。直したのか、ファイルが変わったのか分からない
    unexplained_columns: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return any(vars(self).values())


def _different_cells(old: Any, new: Any) -> int | None:
    """同じ位置の値が違う数。種類の違う列は数えられない。"""
    (old_kind, old_values), (new_kind, new_values) = comparable(old), comparable(new)
    if old_kind != new_kind:
        return None
    same = old_values == new_values
    if old_kind == "number":
        same = same | (np.isnan(old_values) & np.isnan(new_values))
    return int(np.count_nonzero(~same))


def _rows_in_file(df: Any, content: dict[str, Any] | None, new_rows: int) -> Any:
    """df の各行が、ファイルの何行目だったか。後から足した行は -1。"""
    if content and "row_labels" in content:
        if column_digest(df.index.to_series()) == content["row_labels"]:
            return np.arange(len(df))
        return np.where(np.arange(len(df)) < content["rows"], np.arange(len(df)), -1)
    if not pd.api.types.is_integer_dtype(df.index.dtype):
        return np.arange(len(df))
    labels = df.index.to_numpy()
    return np.where((labels >= 0) & (labels < (content["rows"] if content else max(new_rows, len(df)))), labels, -1)


def find_lost_edits(df: Any, content: dict[str, Any] | None, original_names: dict[str, str], new_df: Any) -> LostEdits:
    """df を new_df に替えると失われる編集。

    content はファイルから読んだときの控え、original_names は {今の列名: 控えの列名}(同じ名前なら省く)。
    ファイルの側だけが変わったものは含めない。
    """
    if content is None:
        return _find_differences(df, new_df)
    lost = LostEdits()
    rows = _rows_in_file(df, content, len(new_df))
    kept = rows >= 0
    lost.added_rows = int(np.count_nonzero(~kept))
    lost.deleted_rows = content["rows"] - int(np.count_nonzero(kept))
    renamed_from = set(original_names.values())
    current_names = {original: name for name, original in original_names.items()}
    for name in df.columns:
        original = original_names.get(name, None if name in renamed_from else name)
        digest = content["columns"].get(original)
        if name not in new_df.columns:
            # 触っていない列がファイルから無くなっただけなら、編集ではない
            if digest is None or lost.added_rows or lost.deleted_rows or column_digest(df[name]) != digest:
                lost.added_columns.append(name)
        elif digest is None:
            # 足した列と同じ名前の列が、ファイルにもできた
            if column_digest(df[name]) != column_digest(new_df[name]):
                lost.added_columns.append(name)
        elif column_digest(new_df[name]) == digest:
            count = _different_cells(df.loc[kept, name], new_df[name].iloc[rows[kept]])
            if count != 0:
                lost.changed_columns[name] = count
        elif lost.added_rows or lost.deleted_rows:
            lost.cells_unknown = True
        elif column_digest(df[name]) not in (digest, column_digest(new_df[name])):
            lost.changed_columns[name] = None
    for original in content["columns"]:
        name = current_names.get(original, original)
        if name not in df.columns and name in new_df.columns:
            lost.deleted_columns.append(name)
    return lost


def _find_differences(df: Any, new_df: Any) -> LostEdits:
    """控えの無いデータ。編集かもしれない違いを、すべて挙げる。ファイルの末尾に行が増えただけなら何も挙げない。"""
    lost = LostEdits()
    rows = _rows_in_file(df, None, len(new_df))
    if len(rows) and rows.max() >= len(df):
        lost.deleted_rows = int(rows.max()) + 1 - len(df)  # 途中の行を消すと、行の番号が飛ぶ
    in_file = (rows >= 0) & (rows < len(new_df))
    for name in df.columns:
        if name not in new_df.columns:
            lost.added_columns.append(name)
        elif not in_file.all() or _different_cells(df[name], new_df[name].iloc[rows]) != 0:
            lost.unexplained_columns.append(name)
    return lost
