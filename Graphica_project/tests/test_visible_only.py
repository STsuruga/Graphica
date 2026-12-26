"""非表示のデータセットを取り除いた写し。ファイルに書いて読み直した図を、取り除く前の図と画素で比べる。"""
import copy

import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.gui.canvas import _HeadlessRenderCanvas
from graphica.gui.visible_only import without_hidden_datasets
from graphica.models.project import ProjectModel

X = np.linspace(0.5, 10, 60)


def _dataset(name, y=None, x=X, visible=True, **attributes):
    y = np.sin(x) if y is None else y
    return Dataset(name=name, df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y",
                   visible=visible, **attributes)


def _project(datasets, settings=None, **attributes):
    project = ProjectModel()
    project.datasets = datasets
    project.dataset_group_tree = {'name': '', 'children': [{'dataset': ds} for ds in datasets]}
    project.all_plot_settings = settings or [{}]
    for name, value in attributes.items():
        setattr(project, name, value)
    return project


def _picture(project):
    canvas = _HeadlessRenderCanvas(width=6, height=4.5, dpi=80)
    canvas.redraw_project(project)
    canvas.draw()
    assert not canvas.draw_problems
    return np.asarray(canvas.buffer_rgba()).copy()


def _reopened(project, tmp_path):
    path = str(tmp_path / "copy.gra")
    project.write_copy(path)
    opened = ProjectModel()
    opened.load_project(path)
    opened.settle_layout()
    return opened


def _stack(*visible, **attributes):
    """奥ほど高い山の積み重ね。隠した段が一番高い・低いときに、自動の範囲が変わりやすい。"""
    options = {'waterfall_enabled': True, 'waterfall_offset_x': 0.4, 'waterfall_offset_y': 0.7, **attributes}
    return [_dataset(f"段{i}", y=(1 + 0.5 * i) * np.exp(-(X - 3 - i) ** 2) - 0.1 * i, visible=shown,
                     color=f"C{i}", **options) for i, shown in enumerate(visible)]


def _with_absolute(datasets):
    datasets[2].waterfall_offset_mode = 'absolute'
    return datasets


def _with_empty_data(datasets):
    datasets[1].df = datasets[1].df.iloc[:0]
    datasets[2].df = datasets[2].df.assign(y=np.nan)
    return datasets


LOG_AND_FIXED = {'y_log': True, 'y_autoscale': False, 'y_min': 0.1, 'y_max': 10}
STACKS = {
    "手前": lambda: _project(_stack(False, True, True)),
    "真ん中": lambda: _project(_stack(True, False, True, False, True)),
    "奥": lambda: _project(_stack(True, True, False)),
    "続けて2本": lambda: _project(_stack(True, False, False, True)),
    "奥ほど縮む": lambda: _project(_stack(
        False, True, False, True, waterfall_depth_shrink_enabled=True, waterfall_depth_shrink_ratio=0.15)),
    "背景で隠さない": lambda: _project(_stack(True, False, True, waterfall_occlusion_enabled=False)),
    "そのままずらす系列が混ざる": lambda: _project(_with_absolute(_stack(False, True, True, True))),
    "点の無い段と欠損値だけの段": lambda: _project(_with_empty_data(_stack(True, False, False, True))),
    "上下の余白あり": lambda: _project(_stack(True, False, True), [{'y_autoscale_margin': True}]),
    "手動の範囲と対数": lambda: _project(_stack(True, False, True), [LOG_AND_FIXED]),
    "第2Y軸": lambda: _project(_stack(True, False, True) + _stack(False, True, use_secondary_y=True)),
}


def _bars():
    x = np.arange(1.0, 5.0)
    return [_dataset(name, y=x * k, x=x, plot_type='Bar', bar_width_from_spacing=True, visible=k != 2, color=color)
            for k, (name, color) in enumerate((("a", "C0"), ("b", "C1"), ("c", "C2")), start=1)]


def _map(visible):
    x, y = (axis.ravel() for axis in np.meshgrid(np.arange(8.0), np.arange(6.0)))
    return Dataset(name="地図", df=pd.DataFrame({"x": x, "y": y, "z": x * y}), x_col_name="x", y_col_name="y",
                   z_col_name="z", data_kind='2d_grid', visible=visible)


def _overlays():
    hidden, shown = _dataset("隠した", y=X * 3, visible=False), _dataset("残す")
    annotations = [
        *({'type': 'stat', 'dataset_id': ds.dataset_id, 'stat': stat, 'xy': [0.05, 0.95 - 0.08 * i]}
          for i, (ds, stat) in enumerate([(hidden, 'mean'), (hidden, 'r_squared'), (shown, 'max')])),
        {'type': 'stat', 'dataset_id': '前に消したもの', 'stat': 'min', 'xy': [0.05, 0.7]},
        {'type': 'inset', 'corner': '右上', 'zoom_x_range': [2, 4]},
        {'type': 'text', 'text': "文字", 'xy': [4, 0]},
        {'type': 'vspan', 'range': [6, 7]},
    ]
    return _project([hidden, shown], [{'annotations': annotations}])


OTHERS = {
    "線": lambda: _project([_dataset("大きい", y=X * 10, visible=False), _dataset("残す")]),
    "カテゴリの X 軸": lambda: _project([
        _dataset("隠した", y=[1.0, 2.0, 3.0], x=["丙", "乙", "甲"], plot_type='Bar', visible=False),
        _dataset("残す", y=[3.0, 2.0], x=["甲", "丁"], plot_type='Bar')]),
    "隠したものだけが文字の X 軸": lambda: _project([
        _dataset("隠した", y=[1.0, 2.0], x=["甲", "乙"], visible=False), _dataset("残す")]),
    "隠したものだけが日時の X 軸": lambda: _project([
        _dataset("隠した", y=[1.0, 2.0], x=pd.to_datetime(["2026-01-01", "2026-02-01"]), visible=False), _dataset("残す")]),
    "第2Y軸だけを隠す": lambda: _project([_dataset("残す"), _dataset("隠した", y=X * 9, visible=False, use_secondary_y=True)]),
    "第2Y軸だけを残す": lambda: _project([_dataset("隠した", visible=False), _dataset("残す", y=X * 9, use_secondary_y=True)]),
    "並べた棒": lambda: _project(_bars()),
    "地図を隠す": lambda: _project([_map(False), _dataset("残す")]),
    "地図を残す": lambda: _project([_map(True), _dataset("隠した", visible=False)]),
    "データが無くなるサブプロット": lambda: _project(
        [_dataset("残す"), _dataset("隠した", y=X * 5, visible=False, subplot_target=1), *(_stack(False, True))],
        [{}, {'title': "空"}], layout_cols=2, panel_labels_enabled=True),
    "軸を束ねる": lambda: _project(
        [_dataset("残す"), _dataset("隠した", y=X * 5, visible=False, subplot_target=1)],
        [{}, {}], layout_rows=2, share_x_axis=True, share_y_axis=True),
    "自由配置": lambda: _project(
        [_dataset("残す"), _dataset("隠した", visible=False, subplot_target=1)],
        [{'free_rect': [0.1, 0.1, 0.35, 0.8]}, {'free_rect': [0.55, 0.1, 0.35, 0.8]}], layout_mode='free'),
    "凡例の順序": lambda: _project(
        [_dataset("a"), _dataset("b", y=np.cos(X), visible=False), _dataset("c", y=X / 10), _dataset("d", y=-X / 10)],
        [{'legend_order': ["d", "b", "a"]}]),
    "注釈": _overlays,
}


@pytest.mark.parametrize("make", [*STACKS.values(), *OTHERS.values()], ids=[*STACKS, *OTHERS])
@pytest.mark.filterwarnings("ignore:All-NaN")
def test_the_picture_stays_the_same(make, tmp_path):
    project = make()
    copied = _reopened(without_hidden_datasets(project), tmp_path)
    assert [ds.name for ds in copied.datasets] == [ds.name for ds in project.datasets if ds.visible]
    assert np.array_equal(_picture(copied), _picture(project))


@pytest.mark.parametrize("name", ["手前", "真ん中", "奥ほど縮む"])
def test_just_dropping_the_traces_would_change_the_picture(name):
    """上の比べ方が、段の詰まりを見分けられること。"""
    project = STACKS[name]()
    before = _picture(project)
    project.datasets = [ds for ds in project.datasets if ds.visible]
    assert not np.array_equal(_picture(project), before)


def test_hiding_and_sending_again_from_the_copy(tmp_path):
    first = _reopened(without_hidden_datasets(_project(_stack(True, False, True, True, True))), tmp_path)
    first.datasets[1].visible = False
    second = _reopened(without_hidden_datasets(first), tmp_path)
    assert [ds.name for ds in second.datasets] == ["段0", "段3", "段4"]
    assert [gap[0] for gap in second.all_plot_settings[0]['waterfall_gaps']] == [1, 2]
    assert np.array_equal(_picture(second), _picture(first))


def test_a_stack_that_is_hidden_as_a_whole_leaves_no_gaps():
    shown = without_hidden_datasets(_project([*_stack(False, False), _dataset("残す")]))
    assert shown.all_plot_settings[0]['waterfall_gaps'] == []


def test_a_trace_added_to_the_copy_goes_behind_the_others(tmp_path):
    copied = _reopened(without_hidden_datasets(_project(_stack(False, True, False))), tmp_path)
    copied.datasets.append(_stack(True)[0])
    canvas = _HeadlessRenderCanvas()
    canvas.redraw_project(copied)
    assert [canvas.get_waterfall_transform(ds)['index'] for ds in copied.datasets] == [1, 3]


def test_nothing_of_the_project_is_changed_and_nothing_hidden_is_written(tmp_path):
    project = STACKS["真ん中"]()
    label = {'type': 'stat', 'dataset_id': project.datasets[1].dataset_id, 'stat': 'max', 'xy': [0.1, 0.9]}
    project.all_plot_settings = [{'annotations': [label]}]
    project.plugin_data = {'p': 1}
    settings, tree = copy.deepcopy(project.all_plot_settings), project.dataset_group_tree
    datasets, before = list(project.datasets), project.content_fingerprint()

    copied = _reopened(without_hidden_datasets(project), tmp_path)

    assert project.content_fingerprint() == before and project.current_filepath == ""
    assert project.datasets == datasets and project.all_plot_settings == settings and project.dataset_group_tree is tree
    assert copied.plugin_data == {'p': 1}
    hidden = {ds.dataset_id for ds in datasets if not ds.visible}
    assert hidden.isdisjoint(ds.dataset_id for ds in copied.datasets)
    text = (tmp_path / "copy.gra").read_text(encoding="utf-8")
    assert "段1" not in text and "段3" not in text and "段2" in text


def test_folders_keep_their_order_and_the_emptied_ones_go():
    a, b, c, d = (_dataset(name, visible=name in "ac") for name in "abcd")
    project = _project([a, b, c, d])
    project.dataset_group_tree = {'name': '', 'children': [
        {'name': "外", 'children': [{'dataset': b}, {'name': "中", 'children': [{'dataset': a}]}]},
        {'name': "隠したものだけ", 'children': [{'name': "その中", 'children': [{'dataset': d}]}]},
        {'name': "もとから空", 'children': []}, {'dataset': c}]}
    assert without_hidden_datasets(project).dataset_group_tree == {'name': '', 'children': [
        {'name': "外", 'children': [{'name': "中", 'children': [{'dataset': a}]}]},
        {'name': "もとから空", 'children': []}, {'dataset': c}]}


def test_a_result_whose_source_was_hidden_is_not_marked_as_changed(tmp_path):
    from graphica.core.data_fingerprint import changed_sources
    from graphica.core.provenance import build_provenance
    source, other = _dataset("元", visible=False), _dataset("別")
    fit = _dataset("Fit (元)", provenance=build_provenance('curve_fit', {}, [source, other]))
    project = _project([source, other, fit])
    copied = _reopened(without_hidden_datasets(project), tmp_path)
    assert changed_sources(copied.datasets[-1], copied.datasets) == []
