"""派生データセットの由来(Dataset.provenance)。core/methods_text.py がここから「方法」文を作る。"""
from datetime import datetime, timezone
from typing import Any, Sequence

from graphica.core.data_fingerprint import source_fingerprint


def build_provenance(operation: str, params: dict[str, Any], source_datasets: list[Any],
                     columns: Sequence[str] = ('x', 'y'),
                     fingerprints: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """
    Args:
        operation (str): 操作の名前(methods_text の説明の引き当てに使う)。
        params (dict): 操作の設定。pickle と JSON の両方で往復できるよう素の Python 型だけにする。
        source_datasets (list[Dataset]): 元になったデータセット(複数なら合成)。
        columns (Sequence[str]): 計算に使った列(data_fingerprint.source_fingerprint を参照)。
        fingerprints (list[dict]): 計算を始めたときに取った指紋。計算の間にデータが変わりうるときに渡す。
    """
    return {
        'operation': operation,
        'params': params,
        'source_dataset_ids': [ds.dataset_id for ds in source_datasets],
        'source_dataset_names': [ds.name for ds in source_datasets],
        'source_fingerprints': (fingerprints if fingerprints is not None
                                else [source_fingerprint(ds, columns) for ds in source_datasets]),
        'timestamp': datetime.now(timezone.utc).isoformat(),
    }
