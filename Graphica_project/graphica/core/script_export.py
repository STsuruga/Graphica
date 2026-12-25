"""プロジェクトを matplotlib だけで動くスクリプトにする。GUI には依存しない。

再現するのはデータ、組み込みの種類、2D マップ、色・線・マーカー、タイトル・軸ラベル・範囲・対数軸・凡例・グリッド・
第2Y軸まで。データの見え方が画面と変わるもの(誤差・注釈・プラグインの種類など)が図にあれば、黙って省かずに
UnsupportedInScript で断る。文字のフォントや目盛の間隔のような細部だけは、違うまま出す(スクリプトの先頭に書く)。
"""

import numpy as np
import pandas as pd

from graphica.core.axis_settings import Y_AUTOSCALE_MARGIN, axis_inverted, axis_setting, manual_axis_range
from graphica.core.bar_layout import BAR_WIDTH, side_by_side_bars, single_bar_width
from graphica.core.dataset import COLOR_BY_COLUMN_PLOT_TYPE, legend_text
from graphica.core.i18n import tr
from graphica.core.marker_style import (
    MARKER_EDGE_COLOR, line_marker_kwargs, mapped_scatter_marker_kwargs, scatter_marker_kwargs)
from graphica.core.unit_conversion import X_AXIS_UNIT_NONE
from typing import TYPE_CHECKING, Any
if TYPE_CHECKING:
    from graphica.core.dataset import Dataset
    from graphica.models.project import ProjectModel


def _to_native(value: Any) -> Any:
    """numpy 2 では np.float64 の repr が "np.float64(1.5)" になるので、Python の型にしてから repr する。"""
    if hasattr(value, 'item'):
        try:
            return value.item()
        except (ValueError, TypeError):
            return value
    return value


def _format_array_literal(values: Any) -> str:
    """数値のリストのリテラル。NaN と無限大は repr すると未定義の nan / inf になるので float('nan') と書く。"""
    parts = []
    for v in values:
        v = _to_native(v)
        if isinstance(v, float) and not np.isfinite(v):
            parts.append(f"float('{v}')")
        else:
            parts.append(repr(v))
    return "[" + ", ".join(parts) + "]"


# 出力できる種類。Density Scatter は scipy が要り、プラグインの種類はスクリプトに持ち出せない
_SUPPORTED_PLOT_TYPES = ('Line', 'Scatter', 'Line+Scatter', 'Area', 'Bar', 'Step',
                       COLOR_BY_COLUMN_PLOT_TYPE)


class UnsupportedInScript(ValueError):
    """図に、スクリプトでは再現できないものがある。reasons は画面に出す説明の一覧。"""

    def __init__(self, reasons: list[str]) -> None:
        super().__init__("\n".join(reasons))
        self.reasons = reasons


def _unsupported_in_dataset(ds: "Dataset") -> list[str]:
    if ds.data_kind == '2d_grid':
        return []
    has_errors = ds.x_err_data is not None or ds.y_err_data is not None
    has_band = bool(ds.fit_band_display) and {'y_lower', 'y_upper'} <= set(ds.df.columns)
    has_missing = bool(pd.isna(ds.x_data).any() or pd.isna(ds.y_data).any())
    checks = [
        (ds.plot_type not in _SUPPORTED_PLOT_TYPES, tr("グラフの種類") + f" ({ds.plot_type})"),
        (has_errors, tr("誤差")),
        (ds.gradient_enabled and ds.plot_type in ('Line', 'Line+Scatter', 'Area'), tr("グラデーション")),
        (ds.waterfall_enabled, tr("ウォーターフォール")),
        (ds.smoothing and ds.plot_type in ('Line', 'Line+Scatter'), tr("見た目だけなめらかに")),
        (has_band, tr("フィットの帯")),
        (ds.show_point_labels, tr("点のラベル")),
        (ds.nan_policy != 'gap' and has_missing, tr("欠損値の補い方")),
    ]
    return [name for found, name in checks if found]


def unsupported_in_script(project: "ProjectModel") -> list[str]:
    """図にあって、スクリプトでは画面と同じに描けないもの。空ならそのまま出力できる。"""
    settings_list = project.all_plot_settings or [{}]
    count = _subplot_count(project, settings_list)
    reasons = []
    for ds in project.datasets:
        if ds.visible and ds.subplot_target < count:
            names = _unsupported_in_dataset(ds)
            if names:
                reasons.append(f"「{ds.name}」: " + "、".join(names))
    if any(axis_setting(settings, 'annotations') for settings in settings_list[:count]):
        reasons.append(tr("注釈"))
    if any(_has_unit_axis(settings) for settings in settings_list[:count]):
        reasons.append(tr("単位を変換した上側の X 軸"))
    if project.panel_labels_enabled:
        reasons.append(tr("パネルのラベル (a), (b), …"))
    return reasons


def _has_unit_axis(settings: dict[str, Any]) -> bool:
    source = axis_setting(settings, 'x_secondary_axis_source_unit')
    target = axis_setting(settings, 'x_secondary_axis_target_unit')
    return X_AXIS_UNIT_NONE not in (source, target) and source != target


def _subplot_count(project: "ProjectModel", settings_list: list[dict[str, Any]]) -> int:
    if project.layout_mode == 'free':
        return len(settings_list)
    return (project.layout_rows or 1) * (project.layout_cols or 1)


def _x_kind(datasets: list["Dataset"]) -> str:
    """サブプロットの X の種類。画面(record_x_axis_kind)と同じ決め方。"""
    columns = [ds.df[ds.x_col_name] for ds in datasets if ds.data_kind != '2d_grid']
    if any(pd.api.types.is_datetime64_any_dtype(column) for column in columns):
        return 'date'
    return 'number' if all(pd.api.types.is_numeric_dtype(column) for column in columns) else 'category'


def _x_literal(ds: "Dataset", kind: str) -> str:
    if kind == 'category':
        return f"np.array({[str(value) for value in ds.x_data]!r})"
    if pd.api.types.is_datetime64_any_dtype(ds.x_data):
        times = np.datetime_as_string(np.asarray(ds.x_data, dtype='datetime64[ns]')).tolist()
        return f"np.array({times!r}, dtype='datetime64[ns]')"
    return f"np.array({_format_array_literal(list(ds.x_data))})"


def _kwargs_text(kwargs: dict[str, Any]) -> str:
    return "".join(f", {key}={_to_native(value)!r}" for key, value in kwargs.items())


def _single_color_scatter(ax_var: str, ds: "Dataset") -> str:
    style = scatter_marker_kwargs(ds)
    # 線だけの形で枠線の色を指定すると color が変わる(描画の _markers と同じ)
    color = style.pop('color', ds.color)
    return (f"{ax_var}.scatter(x, y, marker={ds.marker!r}, s={ds.markersize!r} ** 2, "
            f"color={color!r}, alpha={ds.alpha!r}, label={legend_text(ds)!r}{_kwargs_text(style)})")


def _emit_bars(lines: list[str], ax_var: str, ds: "Dataset", kwargs: str, slot: tuple[float, float]) -> None:
    """棒を描く。slot は (X のずらし, 幅)。"""
    offset, width = slot
    lines.append(f"bars = {ax_var}.bar(x, y, {float(width)!r}, {kwargs})")
    if offset:
        lines.append("for bar in bars:")
        lines.append(f"    bar.set_x(bar.get_x() + {float(offset)!r})")
        lines.append(f"    {ax_var}.update_datalim(bar.get_bbox().get_points())")


def _emit_dataset_plot_call(lines: list[str], ax_var: str, ds: "Dataset", mappable_var: str | None = None,
                            bar_slot: tuple[float, float] = (0.0, BAR_WIDTH)) -> bool:
    """1次元の系列を描く呼び出しを書く。カラーバー用の mappable を mappable_var に入れたら True。"""
    kwargs = f"color={ds.color!r}, alpha={ds.alpha!r}, label={legend_text(ds)!r}"
    plot_type = ds.plot_type

    if plot_type == COLOR_BY_COLUMN_PLOT_TYPE:
        z_values = ds.z_data
        if z_values is None or len(z_values) != len(ds.x_data):
            lines.append(
                "# Z列が未設定/長さ不一致のため、単色のScatterとして出力しています"
            )
            lines.append(_single_color_scatter(ax_var, ds))
            return False
        style, hollow = mapped_scatter_marker_kwargs(ds)
        artist_var = mappable_var or ("markers" if hollow else None)
        assign = f"{artist_var} = " if artist_var else ""
        lines.append(
            f"{assign}{ax_var}.scatter(x, y, c=z, cmap={ds.colormap!r}, "
            f"vmin={_to_native(ds.vmin)!r}, vmax={_to_native(ds.vmax)!r}, "
            f"marker={ds.marker!r}, s={ds.markersize!r} ** 2, "
            f"alpha={ds.alpha!r}, label={legend_text(ds)!r}{_kwargs_text(style)})"
        )
        if hollow:
            # c と facecolors を一緒に渡すと c が勝つので、描いたあとに塗りを消す
            lines.append(f"{artist_var}.set_facecolor('none')")
            if ds.marker_edge != MARKER_EDGE_COLOR:
                lines.append(f"{artist_var}.set_edgecolor(None)")
        return bool(mappable_var)

    if plot_type == 'Line':
        lines.append(f"{ax_var}.plot(x, y, linestyle={ds.linestyle!r}, linewidth={ds.linewidth!r}, {kwargs})")
    elif plot_type == 'Scatter':
        lines.append(_single_color_scatter(ax_var, ds))
    elif plot_type == 'Line+Scatter':
        lines.append(
            f"{ax_var}.plot(x, y, linestyle={ds.linestyle!r}, linewidth={ds.linewidth!r}, "
            f"marker={ds.marker!r}, markersize={ds.markersize!r}, {kwargs}{_kwargs_text(line_marker_kwargs(ds))})"
        )
    elif plot_type == 'Area':
        lines.append(f"area = {ax_var}.fill_between(x, y, 0, color={ds.color!r}, alpha={ds.alpha!r} * 0.4, label={legend_text(ds)!r})")
        lines.append("area.sticky_edges.y.append(0)")
        lines.append(f"{ax_var}.plot(x, y, linestyle={ds.linestyle!r}, linewidth={ds.linewidth!r}, color={ds.color!r}, alpha={ds.alpha!r})")
    elif plot_type == 'Bar':
        _emit_bars(lines, ax_var, ds, kwargs, bar_slot)
    elif plot_type == 'Step':
        lines.append(f"{ax_var}.plot(x, y, drawstyle='steps-post', linestyle={ds.linestyle!r}, linewidth={ds.linewidth!r}, {kwargs})")
    return False


_VALID_MAP_DISPLAY_MODES = ('heatmap', 'contour', 'contour_filled', 'heatmap_contour')


def _emit_2d_dataset_plot_call(lines: list[str], ax_var: str, mesh_var: str, ds: "Dataset") -> bool:
    """2D マップを pcolormesh / contour / contourf で書く。Dataset.z_grid の格子をそのまま埋め込む。

    カラーバーの対象(塗りのあるモード)を mesh_var に作れたら True。線だけの contour や格子が作れないときは False。
    """
    grid = ds.z_grid
    if grid is None:
        lines.append(
            f"# {ds.name!r} は2Dグリッドデータですが、有効なグリッドを構築できなかったため出力をスキップしています"
        )
        return False
    x_grid, y_grid, z_grid = grid['x_grid'], grid['y_grid'], grid['z_grid']
    lines.append(f"x = np.array({_format_array_literal(list(x_grid))})")
    lines.append(f"y = np.array({_format_array_literal(list(y_grid))})")
    z_rows = ", ".join(_format_array_literal(list(row)) for row in z_grid)
    lines.append(f"z = np.array([{z_rows}])")

    mode = ds.map_display_mode if ds.map_display_mode in _VALID_MAP_DISPLAY_MODES else 'heatmap'
    # 省略すると、塗りの等高線の色の範囲がデータではなく区切りの値から決まり、画面と変わる
    has_values = bool(np.any(~np.isnan(z_grid)))
    vmin = ds.vmin if ds.vmin is not None or not has_values else np.nanmin(z_grid)
    vmax = ds.vmax if ds.vmax is not None or not has_values else np.nanmax(z_grid)
    vmin_kw = f", vmin={_to_native(vmin)!r}" if vmin is not None else ""
    vmax_kw = f", vmax={_to_native(vmax)!r}" if vmax is not None else ""
    has_mappable = False

    if mode in ('heatmap', 'heatmap_contour'):
        lines.append(
            f"{mesh_var} = {ax_var}.pcolormesh(x, y, z, cmap={ds.colormap!r}, "
            f"alpha={ds.alpha!r}, shading='auto'{vmin_kw}{vmax_kw})"
        )
        has_mappable = True
    elif mode == 'contour_filled':
        lines.append(
            f"{mesh_var} = {ax_var}.contourf(x, y, z, levels={ds.contour_levels!r}, "
            f"cmap={ds.colormap!r}, alpha={ds.alpha!r}{vmin_kw}{vmax_kw})"
        )
        has_mappable = True
    if mode in ('contour', 'heatmap_contour'):
        lines.append(
            f"contours = {ax_var}.contour(x, y, z, levels={ds.contour_levels!r}, colors={ds.color!r}, "
            f"alpha={ds.alpha!r}, linewidths={ds.linewidth!r})"
        )
        lines.append("contours.sticky_edges.y.extend([y.min(), y.max()])")
    return has_mappable


def _emit_range_and_direction(lines: list[str], ax_var: str, settings: dict[str, Any], axis_key: str,
                              is_category_x: bool = False, shared: bool = False) -> None:
    """画面と同じ判定(manual_axis_range / axis_inverted)で範囲と向きを書く。shared はサブプロットで共有する軸。"""
    which = 'x' if axis_key == 'x' else 'y'
    manual = manual_axis_range(settings, axis_key)
    if (which == 'x' and is_category_x) or axis_setting(settings, f'{axis_key}_autoscale'):
        lines.append(f"{ax_var}.autoscale(enable=True, axis={which!r}, tight=True)")
        if which == 'y' and axis_setting(settings, 'y_autoscale_margin'):
            lines.append(f"{ax_var}.set_ymargin({Y_AUTOSCALE_MARGIN!r})")
    elif manual is not None:
        lines.append(f"{ax_var}.set_{which}lim({manual[0]!r}, {manual[1]!r})")
    if shared:
        # invert_xaxis() は今の向きを逆にするので、共有した軸に2回書くと元に戻る
        lines.append(f"{ax_var}.{which}axis.set_inverted({axis_inverted(settings, axis_key)!r})")
    elif axis_inverted(settings, axis_key):
        lines.append(f"{ax_var}.invert_{which}axis()")


def _emit_secondary_y_calls(lines: list[str], ax_var: str, settings: dict[str, Any]) -> None:
    """第 2 Y 軸のラベル・対数・範囲・反転(画面と同じ設定を使う)。"""
    if axis_setting(settings, 'y2_label'):
        lines.append(f"{ax_var}.set_ylabel({axis_setting(settings, 'y2_label')!r})")
    if axis_setting(settings, 'y2_log'):
        lines.append(f"{ax_var}.set_yscale('log')")
    _emit_range_and_direction(lines, ax_var, settings, 'y2')
    ticks_visible = axis_setting(settings, 'y2_ticks_visible')
    labels_visible = axis_setting(settings, 'y2_tick_labels_visible')
    if not (ticks_visible and labels_visible):
        lines.append(f"{ax_var}.tick_params(axis='y', which='both', right={ticks_visible!r}, labelright={labels_visible!r})")


def _emit_legend(lines: list[str], ax_var: str, settings: dict[str, Any], secondary_var: str | None) -> None:
    """第2Y軸の系列も1つの凡例にまとめ、並びと位置も画面に合わせる。"""
    arguments = []
    order = axis_setting(settings, 'legend_order')
    if secondary_var or order:
        lines.append(f"handles, labels = {ax_var}.get_legend_handles_labels()")
        if secondary_var:
            lines.append(f"more_handles, more_labels = {secondary_var}.get_legend_handles_labels()")
            lines.append("handles, labels = handles + more_handles, labels + more_labels")
        if order:
            lines.append(f"order = {list(order)!r}")
            lines.append("places = sorted(range(len(labels)), "
                         "key=lambda i: order.index(labels[i]) if labels[i] in order else len(order))")
            lines.append("handles, labels = [handles[i] for i in places], [labels[i] for i in places]")
        arguments += ["handles", "labels"]
    location = axis_setting(settings, 'legend_position') or axis_setting(settings, 'legend_loc')
    if location != 'best':
        arguments.append(f"loc={location if isinstance(location, (str, int)) else tuple(location)!r}")
    if axis_setting(settings, 'legend_columns') != 1:
        arguments.append(f"ncols={int(axis_setting(settings, 'legend_columns'))}")
    if not axis_setting(settings, 'legend_frame_visible'):
        arguments.append("frameon=False")
    lines.append(f"{ax_var}.legend({', '.join(arguments)})")


def _emit_appearance_calls(lines: list[str], ax_var: str, settings: dict[str, Any], mesh_var: str | None = None,
                           is_category_x: bool = False, shared_axes: tuple[str, ...] = ()) -> None:
    if axis_setting(settings, 'title'):
        lines.append(f"{ax_var}.set_title({settings['title']!r})")
    if axis_setting(settings, 'x_label') and axis_setting(settings, 'x_label_visible'):
        lines.append(f"{ax_var}.set_xlabel({settings['x_label']!r})")
    if axis_setting(settings, 'y_label') and axis_setting(settings, 'y_label_visible'):
        lines.append(f"{ax_var}.set_ylabel({settings['y_label']!r})")
    if axis_setting(settings, 'x_log') and not is_category_x:
        lines.append(f"{ax_var}.set_xscale('log')")
    if axis_setting(settings, 'y_log'):
        lines.append(f"{ax_var}.set_yscale('log')")
    _emit_range_and_direction(lines, ax_var, settings, 'x', is_category_x, shared='x' in shared_axes)
    _emit_range_and_direction(lines, ax_var, settings, 'y', shared='y' in shared_axes)
    if axis_setting(settings, 'grid_visible'):
        lines.append(f"{ax_var}.grid(True)")

    if mesh_var is not None and axis_setting(settings, 'colorbar_enabled'):
        position = axis_setting(settings, 'colorbar_position')
        if position not in ('right', 'left', 'top', 'bottom'):
            position = 'right'
        fraction = axis_setting(settings, 'colorbar_width_fraction')
        lines.append(
            f"cbar = fig.colorbar({mesh_var}, ax={ax_var}, location={position!r}, "
            f"fraction={fraction!r}, pad=0.04)"
        )
        if axis_setting(settings, 'colorbar_label'):
            lines.append(f"cbar.set_label({settings['colorbar_label']!r})")


def generate_python_script(project: "ProjectModel", view_limits: dict[int, dict[str, Any]] | None = None) -> str:
    """スクリプトのソースを返す。データは np.array としてスクリプトに埋め込む(1ファイルで再現できるが、点が多いと大きくなる)。

    view_limits は、画面でマウスで変えた表示範囲 {サブプロットの番号: {'x' / 'y' / 'y2': (始め, 終わり)}}。
    画面と同じに描けないものがあれば UnsupportedInScript を投げる。
    """
    reasons = unsupported_in_script(project)
    if reasons:
        raise UnsupportedInScript(reasons)
    lines = [
        '"""',
        'Graphicaから書き出されたスタンドアロンのPythonスクリプト。',
        'matplotlib/numpyのみで実行できます(Graphica本体は不要です)。',
        '',
        'データ・範囲・色・線・マーカーは、Graphicaの画面と同じです。文字のフォントと色、',
        '目盛の間隔と書式、枠線、グリッド線の種類、余白は、matplotlibの既定のままです。',
        '"""',
        'import numpy as np',
        'import matplotlib.pyplot as plt',
        '',
    ]

    all_plot_settings = project.all_plot_settings or [{}]
    layout_mode = getattr(project, 'layout_mode', 'grid')

    if layout_mode == 'free':
        subplot_count = len(all_plot_settings)
        lines.append('fig = plt.figure(figsize=(10, 8))')
        lines.append('axes = []')
        for settings in all_plot_settings:
            rect = axis_setting(settings, 'free_rect') or (0.1, 0.1, 0.8, 0.8)
            lines.append(f'axes.append(fig.add_axes({tuple(rect)!r}))')
    else:
        rows = getattr(project, 'layout_rows', 1) or 1
        cols = getattr(project, 'layout_cols', 1) or 1
        subplot_count = rows * cols
        shared = ''.join(f', {name}=True' for name, on in (('sharex', project.share_x_axis),
                                                          ('sharey', project.share_y_axis)) if on)
        lines.append(f'fig, axes_grid = plt.subplots({rows}, {cols}, figsize=({6 * cols}, {4 * rows}){shared})')
        lines.append('axes = list(np.atleast_1d(axes_grid).flatten())')
    lines.append('')

    # 2D マップは背景として先に描く(画面と同じ)
    visible_datasets = sorted((ds for ds in project.datasets if ds.visible and ds.subplot_target < subplot_count),
                              key=lambda ds: ds.data_kind != '2d_grid')
    by_axis = {i: [ds for ds in visible_datasets if ds.subplot_target == i] for i in range(subplot_count)}
    x_kinds = {i: _x_kind(datasets) for i, datasets in by_axis.items()}
    bar_slots = {i: side_by_side_bars([ds for ds in datasets if ds.data_kind != '2d_grid'], x_kinds[i] == 'category')
                 for i, datasets in by_axis.items()}
    secondary_axis_indices = sorted({
        ds.subplot_target for ds in visible_datasets
        if ds.use_secondary_y and ds.data_kind != '2d_grid'
    })
    for idx in secondary_axis_indices:
        lines.append(f'ax{idx}_secondary = axes[{idx}].twinx()')
    if secondary_axis_indices:
        lines.append('')

    mesh_var_by_axis: dict[int, str | None] = {}
    # 1つの軸にカラーバーは1つなので、2D マップがある軸では2D マップを優先する(画面と同じ)。
    # 系列の順に書くので、先にこの集合を作らないと順序次第で画面と食い違う
    axes_with_2d = {
        d.subplot_target for d in visible_datasets if d.data_kind == '2d_grid'
    }
    for ds in visible_datasets:
        ax_var = (
            f'ax{ds.subplot_target}_secondary'
            if (ds.use_secondary_y and ds.subplot_target in secondary_axis_indices)
            else f'axes[{ds.subplot_target}]'
        )
        lines.append(f'# --- {ds.name} ---')
        if ds.data_kind == '2d_grid':
            mesh_var = f'mesh{ds.subplot_target}'
            if _emit_2d_dataset_plot_call(lines, ax_var, mesh_var, ds):
                mesh_var_by_axis[ds.subplot_target] = mesh_var
        else:
            lines.append(f'x = {_x_literal(ds, x_kinds[ds.subplot_target])}')
            lines.append(f'y = np.array({_format_array_literal(list(ds.y_data))})')
            # visible_df 経由なので、マスクした行があっても点と色がずれない
            if ds.plot_type == COLOR_BY_COLUMN_PLOT_TYPE:
                z_values = ds.z_data
                if z_values is not None and len(z_values) == len(ds.x_data):
                    lines.append(f'z = np.array({_format_array_literal(list(z_values))})')
            # 2D マップがある軸ではカラーバーを譲る(mesh{N} を上書きしないよう変数名も分ける)
            wants_colorbar = ds.subplot_target not in axes_with_2d
            scatter_mesh_var = f'scatter_mesh{ds.subplot_target}' if wants_colorbar else None
            slot = (bar_slots[ds.subplot_target].get(ds.dataset_id)
                    or (0.0, single_bar_width(ds, x_kinds[ds.subplot_target] == 'category')))
            if _emit_dataset_plot_call(lines, ax_var, ds, mappable_var=scatter_mesh_var, bar_slot=slot):
                mesh_var_by_axis[ds.subplot_target] = scatter_mesh_var
        lines.append('')

    for i, settings in enumerate(all_plot_settings[:subplot_count]):
        secondary_var = f'ax{i}_secondary' if i in secondary_axis_indices else None
        _emit_appearance_calls(lines, f'axes[{i}]', settings, mesh_var_by_axis.get(i), x_kinds[i] == 'category',
                               project.shared_axes())
        if secondary_var:
            if x_kinds[i] == 'category' or axis_setting(settings, 'x_autoscale'):
                # X は2つの軸で共通なので、余白を片方だけ 0 にしても残る
                lines.append(f"{secondary_var}.set_xmargin(0)")
            _emit_secondary_y_calls(lines, secondary_var, settings)
        if axis_setting(settings, 'legend_visible') and any(
                ds.data_kind != '2d_grid' and not ds.hide_from_legend for ds in by_axis[i]):
            _emit_legend(lines, f'axes[{i}]', settings, secondary_var)
        for axis_key, limits in (view_limits or {}).get(i, {}).items():
            target = secondary_var if axis_key == 'y2' else f'axes[{i}]'
            if target:
                low, high = (float(value) for value in limits)
                lines.append(f"{target}.set_{'x' if axis_key == 'x' else 'y'}lim({low!r}, {high!r})")
    lines.append('')

    lines.append('plt.tight_layout()')
    lines.append('plt.show()')
    lines.append('')

    return '\n'.join(lines)
