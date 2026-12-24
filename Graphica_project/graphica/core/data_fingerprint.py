"""データの中身の指紋。計算に使ったデータが、その後に変わったかどうかを見分ける。

編集したことを記録するのではなく中身を比べるので、元に戻せば「変わっていない」に戻る。
"""
from typing import Any, Iterable, Sequence

from graphica.core.data_content import column_digest
from graphica.core.i18n import tr

# 計算の仕方を変えたら上げる。版の違う指紋は比べない(古いファイルに、変わったという印を付けないため)
_VERSION = '1:'
_ROLE_COLUMNS = {'x': 'x_col_name', 'y': 'y_col_name', 'z': 'z_col_name',
                 'x_err': 'x_err_col_name', 'y_err': 'y_err_col_name'}
_NAMED = 'column:'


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
        cache[column] = _VERSION + column_digest(df[column])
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
