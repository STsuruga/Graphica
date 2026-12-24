"""AI の依頼を1つのタブに対して行う。値を読む・見た目を変える・図を画像にする。許可と通信は server.py。

戻り値は JSON にできる素の値だけ。使えない依頼は AiRequestError(AI が読むので英語)。
"""
import base64
import io

import numpy as np
import pandas as pd
from matplotlib.mathtext import MathTextParser

from graphica.ai.look_settings import DATASET_FIELDS, GRAPH_FIELDS, parse_settings, shown_settings
from graphica.core.axis_settings import axis_setting
from graphica.core.commands import ChangeLookCommand
from graphica.gui.mathtext_preview import has_mathtext
from graphica.gui.panels.axis_settings import _resolve_font_family_for_matplotlib

# 返事が大きすぎると AI が読み切れない
MAX_DATASETS = 200
MAX_COLUMNS = 50
IMAGE_LONG_SIDE_PX = 1200

_TEXT_KEYS = {f.key for f in GRAPH_FIELDS + DATASET_FIELDS if f.kind == "text"}
_FONT_KEYS = {f.key for f in GRAPH_FIELDS if f.kind == "font"}


class AiRequestError(Exception):
    """依頼を行えない理由。AI にそのまま返す。"""


def overview(tab, tab_count, image_allowed):
    datasets = tab.project.datasets
    result = {
        "tab_id": tab.document_id,
        "project": tab.document_title(),
        "open_tabs": tab_count,
        "graphs": [_graph_overview(tab, index) for index in range(len(tab.project.all_plot_settings))],
        "datasets": [_dataset_overview(ds) for ds in datasets[:MAX_DATASETS]],
        "graph_image_allowed_without_asking": image_allowed,
    }
    if len(datasets) > MAX_DATASETS:
        result["datasets_not_listed"] = len(datasets) - MAX_DATASETS
    return result


def _graph_overview(tab, index):
    settings = tab.project.all_plot_settings[index]
    graph = {"graph": index + 1}
    graph.update({key: axis_setting(settings, key) for key in ("title", "x_label", "y_label")})
    if index < len(tab.canvas.all_axes):
        ax = tab.canvas.all_axes[index]
        graph["x_range_shown"] = [float(v) for v in ax.get_xlim()]
        graph["y_range_shown"] = [float(v) for v in ax.get_ylim()]
    return graph


def _dataset_overview(ds):
    columns = [str(c) for c in ds.df.columns]
    info = {
        "dataset_id": ds.dataset_id, "name": ds.name, "graph": ds.subplot_target + 1, "visible": bool(ds.visible),
        "plot_type": ds.plot_type, "is_2d_map": ds.data_kind == "2d_grid", "secondary_y_axis": bool(ds.use_secondary_y),
        "points": len(ds.visible_df), "columns": columns[:MAX_COLUMNS],
        "x": _column_overview(ds, ds.x_col_name), "y": _column_overview(ds, ds.y_col_name),
    }
    if len(columns) > MAX_COLUMNS:
        info["columns_not_listed"] = len(columns) - MAX_COLUMNS
    return info


def _column_overview(ds, column):
    info = {"column": str(column)}
    if column not in ds.df.columns:
        return info
    values = ds.visible_df[column]
    if pd.api.types.is_datetime64_any_dtype(values):
        values = values.dropna()
        if len(values):
            info.update(min=str(values.min()), max=str(values.max()))
    elif pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_complex_dtype(values):
        numbers = values.to_numpy(dtype=float, na_value=np.nan)
        numbers = numbers[np.isfinite(numbers)]
        if len(numbers):
            info.update(min=float(numbers.min()), max=float(numbers.max()))
    return info


def look(tab, graph=None):
    settings_list = tab.project.all_plot_settings
    indices = range(len(settings_list)) if graph is None else [_graph_index(tab, graph)]
    datasets = [ds for ds in tab.project.datasets if graph is None or ds.subplot_target == graph - 1]
    return {
        "graphs": [{"graph": i + 1, "settings": shown_settings(
            GRAPH_FIELDS, lambda key, settings=settings_list[i]: axis_setting(settings, key))} for i in indices],
        "datasets": [{"dataset_id": ds.dataset_id, "name": ds.name, "graph": ds.subplot_target + 1,
                      "settings": shown_settings(DATASET_FIELDS, lambda key, ds=ds: getattr(ds, key))}
                     for ds in datasets[:MAX_DATASETS]],
    }


def _graph_index(tab, graph):
    if isinstance(graph, bool) or not isinstance(graph, int) or not 1 <= graph <= len(tab.project.all_plot_settings):
        raise AiRequestError(f"graph must be a number from 1 to {len(tab.project.all_plot_settings)}")
    return graph - 1


def change_look(tab, graphs, datasets, description):
    """全部の値を確かめてから、Undo 1回分として当てる。何も変わらなければ積まずに False。"""
    problems = []
    axis_changes, dataset_changes = {}, []
    for entry in _entries(graphs, "graphs"):
        try:
            index = _graph_index(tab, entry.get("graph"))
            if index in axis_changes:
                raise AiRequestError("listed twice")
            axis_changes[index] = _graph_changes(tab, index, entry.get("settings"))
        except (AiRequestError, ValueError) as e:
            problems.append(f"graph {entry.get('graph')}: {e}")
    by_id = {ds.dataset_id: ds for ds in tab.project.datasets}
    seen = set()
    for entry in _entries(datasets, "datasets"):
        dataset_id = entry.get("dataset_id")
        ds = by_id.get(dataset_id) if isinstance(dataset_id, str) else None
        try:
            if ds is None:
                raise AiRequestError("no such dataset")
            if dataset_id in seen:
                raise AiRequestError("listed twice")
            seen.add(dataset_id)
            new = parse_settings(DATASET_FIELDS, entry.get("settings"), lambda key, ds=ds: getattr(ds, key))
            _check_texts_and_fonts(new)
            dataset_changes.append((ds, new))
        except (AiRequestError, ValueError) as e:
            problems.append(f"dataset {dataset_id}: {e}")
    if problems:
        raise AiRequestError("Nothing was changed. " + " / ".join(problems))
    if not axis_changes and not dataset_changes:
        raise AiRequestError("Give graphs or datasets with the settings to change.")

    settings_list = tab.project.all_plot_settings
    axes = [(i, *_only_changed(new, lambda key, i=i: axis_setting(settings_list[i], key)))
            for i, new in axis_changes.items()]
    dss = [(ds, *_only_changed(new, lambda key, ds=ds: getattr(ds, key))) for ds, new in dataset_changes]
    axes = [change for change in axes if change[2]]
    dss = [change for change in dss if change[2]]
    if not axes and not dss:
        return False
    tab.undo_stack.push(ChangeLookCommand(
        tab.project, axes, dss,
        on_applied=lambda: tab.refresh_after_look_change([ds for ds, _old, _new in dss], [i for i, _old, _new in axes]),
        description=description))
    return True


def _entries(value, name):
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(entry, dict) for entry in value):
        raise AiRequestError(f"{name} must be a list of objects")
    return value


def _only_changed(new, current):
    """(元の値, 新しい値)。今と同じ値は除く。"""
    changed = {key: value for key, value in new.items() if current(key) != value}
    return {key: current(key) for key in changed}, changed


def _graph_changes(tab, index, given):
    settings = tab.project.all_plot_settings[index]
    new = parse_settings(GRAPH_FIELDS, given, lambda key: axis_setting(settings, key))
    _check_texts_and_fonts(new)
    for axis in ("x", "y", "y2"):
        _complete_range(tab, index, settings, new, axis)
        # 間隔だけ渡されたら、その間隔を使う方式にする(画面では方式を選ばないと間隔の欄を触れない)
        if f"{axis}_major_tick_interval" in new:
            if new[f"{axis}_major_tick_interval"] <= 0:
                raise ValueError(f"{axis}_major_tick_interval: must be greater than 0")
            new.setdefault(f"{axis}_major_tick_mode", 1)
    if "minor_tick_length" in new and new["minor_tick_length"] < 0:
        new["minor_tick_length"] = -1
    if "legend_loc" in new:
        # ドラッグした位置が残っていると、選んだ場所より優先される
        new["legend_position"] = None
    return new


def _complete_range(tab, index, settings, new, axis):
    """最小か最大を渡されたら手動の範囲にする。片方だけなら、もう片方は今見えている範囲から補う。"""
    low_key, high_key, auto_key = f"{axis}_min", f"{axis}_max", f"{axis}_autoscale"
    if low_key not in new and high_key not in new:
        return
    if new.setdefault(auto_key, False):
        raise ValueError(f"{auto_key}: must not be true together with {low_key} or {high_key}")
    if axis_setting(settings, auto_key):
        axes = tab.canvas.all_secondary_axes if axis == "y2" else tab.canvas.all_axes
        ax = axes[index] if index < len(axes) else None
        if ax is not None:
            low, high = sorted(ax.get_xlim() if axis == "x" else ax.get_ylim())
            new.setdefault(low_key, float(low))
            new.setdefault(high_key, float(high))
    if new.get(low_key, axis_setting(settings, low_key)) == new.get(high_key, axis_setting(settings, high_key)):
        raise ValueError(f"{low_key} and {high_key} must be different")


def _check_texts_and_fonts(new):
    for key, value in new.items():
        if key in _TEXT_KEYS and has_mathtext(value):
            # 読めない数式は描画の途中で例外になる
            try:
                MathTextParser("path").parse(value)
            except ValueError as e:
                raise ValueError(f"{key}: matplotlib cannot read this mathtext") from e
        if key in _FONT_KEYS:
            for family in value.get("family", [])[:1]:
                if not _resolve_font_family_for_matplotlib(family)[2]:
                    raise ValueError(f"{key}: font '{family}' is not installed")


def graph_image(tab):
    """画面の図そのままの PNG(base64)。長い辺を IMAGE_LONG_SIDE_PX にそろえる。"""
    figure = tab.canvas.fig
    dpi = IMAGE_LONG_SIDE_PX / max(figure.get_size_inches())
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=dpi)
    return base64.b64encode(buffer.getvalue()).decode("ascii")
