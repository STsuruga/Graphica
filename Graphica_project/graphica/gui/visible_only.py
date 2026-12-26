"""非表示のデータセットを取り除いたプロジェクトを作る。図の見た目は、取り除く前と同じにする。"""
from graphica.core.axis_settings import axis_setting
from graphica.gui.rendering.common import stat_label_text, waterfall_slots, waterfall_y_range
from graphica.models.project import ProjectModel


def without_hidden_datasets(project):
    """project の、見えているデータセットだけの写し。project は変えない(中身は共有しているので、写しも書き換えないこと)。"""
    shown = ProjectModel()
    # QObject の中身ではなく、__init__ で決めた文書の値だけが vars() に入っている
    vars(shown).update(vars(project))
    shown.datasets = [ds for ds in project.datasets if ds.visible]
    shown.dataset_group_tree = _shown_tree(project.dataset_group_tree)
    by_id = {ds.dataset_id: ds for ds in project.datasets}
    shown.all_plot_settings = [
        {**settings, 'waterfall_gaps': _gaps(project.datasets, index, axis_setting(settings, 'waterfall_gaps')),
         'annotations': [_with_fixed_text(ann, by_id) for ann in axis_setting(settings, 'annotations')]}
        for index, settings in enumerate(project.all_plot_settings)]
    return shown


def _shown_tree(folder):
    """もとから空のフォルダは残し、非表示のものだけが入っていたフォルダは除く。"""
    children = []
    for child in folder.get('children', []):
        if 'dataset' in child:
            if child['dataset'].visible:
                children.append(child)
            continue
        kept = _shown_tree(child)
        if kept['children'] or not child.get('children'):
            children.append(kept)
    return {**folder, 'children': children}


def _gaps(datasets, axis_index, gaps):
    """取り除く段も空けておき(見えている段が繰り上がらない)、背景の下端と自動の Y 範囲が変わらないよう高さも残す。"""
    stack = [ds for ds in datasets
             if ds.subplot_target == axis_index and ds.data_kind != '2d_grid' and ds.waterfall_enabled]
    if not any(ds.visible for ds in stack):
        return gaps
    slots = waterfall_slots(stack, gaps)
    removed = [[slots[ds.dataset_id], *waterfall_y_range(ds, slots[ds.dataset_id])] for ds in stack if not ds.visible]
    return sorted([*gaps, *removed], key=lambda gap: gap[0])


def _with_fixed_text(ann, by_id):
    """統計値ラベルは、値を計算する元のデータが無くなるので、今の文字列を残す。"""
    dataset = by_id.get(ann.get('dataset_id'))
    if ann.get('type') != 'stat' or dataset is None or dataset.visible:
        return ann
    return {**ann, 'fixed_text': stat_label_text(ann, by_id)}
