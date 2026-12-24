"""計算の後に元のデータが変わった結果(フィットや派生データ)に、一覧で印を付ける。"""
from graphica.core.data_fingerprint import changed_source_text, changed_sources
from graphica.gui.dataset_style_icon import make_dataset_style_icon
from graphica.gui.shell.bottom_panel import refresh_bottom_panel


def refresh_changed_source_marks(app):
    """描き直すたびに呼ぶ。データを変える操作は、どれも最後に描き直すので、操作ごとに呼ばなくてよい。"""
    datasets = app.project.datasets
    changed = {ds.dataset_id: names for ds in datasets if ds.provenance and (names := changed_sources(ds, datasets))}
    before, app.changed_source_names = app.changed_source_names, changed
    for dataset in datasets:
        if dataset.dataset_id not in changed and dataset.dataset_id not in before:
            continue
        item = app._get_dataset_tree_item(dataset)
        if item is not None:
            names = changed.get(dataset.dataset_id)
            item.setIcon(0, make_dataset_style_icon(dataset, warning=bool(names)))
            item.setToolTip(0, changed_source_text(names))
    if changed != before:
        refresh_bottom_panel(app, app.property_panel.shown_dataset())
