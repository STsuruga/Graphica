"""データの中身の指紋。計算に使ったデータが、その後に変わったかどうかを見分ける。

編集したことを記録するのではなく中身を比べるので、元に戻せば「変わっていない」に戻る。
"""
from hashlib import blake2b
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

from graphica.core.i18n import tr

# 計算の仕方を変えたら上げる。版の違う指紋は比べない(古いファイルに、変わったという印を付けないため)
_VERSION = '1:'
_ROLE_COLUMNS = {'x': 'x_col_name', 'y': 'y_col_name', 'z': 'z_col_name',
                 'x_err': 'x_err_col_name', 'y_err': 'y_err_col_name'}
_NAMED = 'column:'


def _bytes_of(values: pd.Series) -> bytes:
    """保存と読み直しで型が少し変わっても(整数と小数など)、同じ値なら同じになる並び。"""
    if pd.api.types.is_datetime64_dtype(values.dtype):
        return values.to_numpy().astype('datetime64[ns]').astype('int64').tobytes()
    if pd.api.types.is_numeric_dtype(values.dtype) and not pd.api.types.is_complex_dtype(values.dtype):
        numbers = values.to_numpy(dtype=float, na_value=np.nan)
        # 欠測のビットの違いと -0.0 をそろえる
        return np.where(np.isnan(numbers), np.nan, numbers + 0.0).tobytes()
    return '\x1f'.join('' if missing else _cell_text(cell)
                       for cell, missing in zip(values, values.isna())).encode('utf-8', 'surrogatepass')


def _cell_text(cell: Any) -> str:
    if isinstance(cell, (int, float, np.number)):
        return repr(float(cell))
    return str(cell)


def data_fingerprint(df: pd.DataFrame, columns: Iterable[Any] | None = None) -> str:
    """df の値の指紋。columns を渡すと、その列だけ(渡した順)。列の名前と行の番号は含まない。"""
    digest = blake2b(digest_size=12)
    for column in (df.columns if columns is None else columns):
        data = _bytes_of(df[column])
        digest.update(len(data).to_bytes(8, 'little'))
        digest.update(data)
    return _VERSION + digest.hexdigest()


def _column_fingerprint(dataset: Any, column: Any) -> str | None:
    """除外した行を除いた1列の指紋。描き直すたびに調べるので、データの版が同じ間は覚えておく。"""
    df = dataset.visible_df
    if column is None or column not in df.columns:
        return None
    version = dataset.__dict__.get('_version', 0)
    cached_version, cache = dataset.__dict__.get('_fingerprint_cache', (None, {}))
    if cached_version != version:
        cache = {}
        dataset.__dict__['_fingerprint_cache'] = (version, cache)
    if column not in cache:
        cache[column] = data_fingerprint(df, [column])
    return cache[column]


def named_column(column: Any) -> str:
    """source_fingerprint の columns に、X や Y の役でない列を渡すときの書き方。"""
    return f"{_NAMED}{column}"


def source_fingerprint(dataset: Any, columns: Sequence[str] = ('x', 'y')) -> dict[str, str]:
    """計算に使った列の指紋。columns は 'x'・'y'・'z'・'x_err'・'y_err' か named_column()。

    名前でなく役で覚えるので、列の名前を変えても変わったことにならない。
    """
    prints = {role: _column_fingerprint(dataset, _column_name(dataset, role)) for role in columns}
    return {role: found for role, found in prints.items() if found is not None}


def _column_name(dataset: Any, role: str) -> Any:
    if role.startswith(_NAMED):
        return role[len(_NAMED):]
    return getattr(dataset, _ROLE_COLUMNS[role])


def source_has_changed(provenance: dict[str, Any], index: int, source: Any) -> bool:
    """provenance の index 番目の元データ source が、計算の後に変わったか。指紋の無い古い結果は False。"""
    saved = provenance.get('source_fingerprints') or []
    prints = saved[index] if index < len(saved) else None
    for role, before in (prints or {}).items():
        if not before.startswith(_VERSION) or (role not in _ROLE_COLUMNS and not role.startswith(_NAMED)):
            continue
        if _column_fingerprint(source, _column_name(source, role)) == before:
            continue
        # 名前で覚えた列は、名前が変わっただけかもしれない
        if role.startswith(_NAMED) and any(_column_fingerprint(source, column) == before for column in source.df.columns):
            continue
        return True
    return False


def changed_sources(dataset: Any, datasets: Iterable[Any]) -> list[str]:
    """dataset を作った計算の後に変わった元データの名前。元の元まで辿る。無ければ空。"""
    by_id = {other.dataset_id: other for other in datasets}
    names: list[str] = []
    visited: set[str] = set()
    waiting = [dataset]
    while waiting:
        current = waiting.pop(0)
        if current is None or not current.provenance or current.dataset_id in visited:
            continue
        visited.add(current.dataset_id)
        for index, source_id in enumerate(current.provenance.get('source_dataset_ids') or []):
            source = by_id.get(source_id)
            if source is None:
                continue
            if source_has_changed(current.provenance, index, source) and source.name not in names:
                names.append(source.name)
            waiting.append(source)
    return names


def changed_source_text(names: Sequence[str] | None) -> str:
    """changed_sources の結果を説明する文。空なら空。"""
    if not names:
        return ""
    return tr("計算した後に、元のデータが変わりました: {names}").format(names=", ".join(names))
