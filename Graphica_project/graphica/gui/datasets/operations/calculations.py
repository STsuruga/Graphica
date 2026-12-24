"""データセットから新しいデータセットを作る計算。最初に作るときと、同じ設定で計算し直すときの両方がここを通る。

計算は (元のデータセットのリスト, 来歴の params, X の格子) を受け取り、Dataset に渡す属性と、保存する params を返す。
できないときは、そのまま見せられる文の ValueError を投げる。Qt には触れない(裏のスレッドでも動く)。
"""
from typing import Any, Callable, NamedTuple

import numpy as np
import pandas as pd

from graphica.core.analysis import (
    calculate_average_duplicate_x, calculate_baseline_als, calculate_baseline_manual, calculate_baseline_polynomial,
    calculate_baseline_rubberband, calculate_cross_correlation_alignment, calculate_cumulative_integral,
    calculate_error_propagation, calculate_histogram, calculate_kde, calculate_resample_to_grid, calculate_savgol,
    split_dataframe_by_column)
from graphica.core.data_fingerprint import named_column
from graphica.core.grid_data import extract_slice
from graphica.core.provenance import build_provenance
from graphica.core.sweeps import for_each_sweep


def numbers(dataset, axis):
    """X か Y の列を数に直したもの。文字の列(カテゴリ軸)なら ValueError。"""
    values, column = (dataset.x_data, dataset.x_col_name) if axis == "x" else (dataset.y_data, dataset.y_col_name)
    try:
        return np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        if axis == "x":
            raise ValueError(f"X軸の列「{column}」が数値ではないため、この処理はできません"
                             "(文字の列はカテゴリ軸として表示だけできます)。") from None
        raise ValueError(f"Y軸の列「{column}」が数値ではないため、この処理はできません。") from None


def points(dataset):
    """X と Y を数に直し、どちらかが NaN の点を除いたもの。"""
    x, y = numbers(dataset, "x"), numbers(dataset, "y")
    valid = ~(np.isnan(x) | np.isnan(y))
    return x[valid], y[valid]


def _enough_points(dataset, at_least, text):
    x, y = points(dataset)
    if len(x) < at_least:
        raise ValueError(text)
    return x, y


def _xy(x, y):
    return {'df': pd.DataFrame({'x': x, 'y': y}), 'x_col_name': 'x', 'y_col_name': 'y'}


def errors_can_propagate(ds_a, ds_b):
    """誤差は A・B の両方に誤差列があるときだけ伝播させる(片方だけだと不完全で誤解を招く)。"""
    return ds_a.y_err_data is not None and ds_b.y_err_data is not None


def _arithmetic(sources, params, _grid):
    """B を A の X に線形補間してから計算する。"""
    ds_a, ds_b = sources
    operation = params['operation_symbol']
    xa, ya = numbers(ds_a, "x"), numbers(ds_a, "y")
    xb, yb = numbers(ds_b, "x"), numbers(ds_b, "y")

    # 誤差列は x_data/y_data と行が対応しているので、同じ絞り込みをそのまま掛けられる。
    propagate_errors = params['error_propagated']
    if propagate_errors:
        if not errors_can_propagate(ds_a, ds_b):
            raise ValueError("誤差の列が無くなったため、誤差を伝播できません。")
        err_a_full = np.asarray(ds_a.y_err_data, dtype=float)
        err_b_full = np.asarray(ds_b.y_err_data, dtype=float)

    valid_a = ~(np.isnan(xa) | np.isnan(ya))
    valid_b = ~(np.isnan(xb) | np.isnan(yb))
    xa, ya = xa[valid_a], ya[valid_a]
    xb, yb = xb[valid_b], yb[valid_b]
    if propagate_errors:
        err_a_full = err_a_full[valid_a]
        err_b_full = err_b_full[valid_b]

    if len(xa) == 0 or len(xb) == 0:
        raise ValueError("有効なデータ点がありません。")

    lo, hi = max(np.min(xa), np.min(xb)), min(np.max(xa), np.max(xb))
    if lo > hi:
        raise ValueError("2つのデータセットのX軸の範囲が重なっていないため演算できません。")

    mask = (xa >= lo) & (xa <= hi)
    xa_sub, ya_sub = xa[mask], ya[mask]
    if propagate_errors:
        err_a_sub = err_a_full[mask]
    if len(xa_sub) == 0:
        raise ValueError("重なる範囲にA側のデータ点がありません。")

    order_b = np.argsort(xb)
    yb_interp = np.interp(xa_sub, xb[order_b], yb[order_b])
    if propagate_errors:
        err_b_interp = np.interp(xa_sub, xb[order_b], err_b_full[order_b])

    if operation == "A - B":
        result = ya_sub - yb_interp
    elif operation == "B - A":
        result = yb_interp - ya_sub
    elif operation == "A + B":
        result = ya_sub + yb_interp
    elif operation == "A × B":
        result = ya_sub * yb_interp
    elif operation == "A ÷ B":
        with np.errstate(divide='ignore', invalid='ignore'):
            result = ya_sub / yb_interp
    else:  # "B ÷ A"
        with np.errstate(divide='ignore', invalid='ignore'):
            result = yb_interp / ya_sub

    made = _xy(xa_sub, result)
    if propagate_errors:
        made['df']['y_err'] = calculate_error_propagation(operation, ya_sub, err_a_sub, yb_interp, err_b_interp)
        made['y_err_col_name'] = 'y_err'
    return made, params


def _alignment(sources, params, _grid):
    ds_a, ds_b = sources
    xa, ya = numbers(ds_a, "x"), numbers(ds_a, "y")
    xb, yb = numbers(ds_b, "x"), numbers(ds_b, "y")
    result = calculate_cross_correlation_alignment(xa, ya, xb, yb)
    valid_b = ~(np.isnan(xb) | np.isnan(yb))
    return (_xy(xb[valid_b] + result['shift'], yb[valid_b]),
            {'shift': result['shift'], 'grid_step': result['grid_step']})


def _mean_and_sd(sources, params, _grid):
    """X が重なる範囲の共通の格子へ線形補間し、点ごとの平均と標本標準偏差(ddof=1)を求める。
    格子の点数は、最も点の多いデータセットに合わせる。"""
    x_arrays, y_arrays = zip(*(_enough_points(ds, 2, f"「{ds.name}」に有効なデータ点が不足しています(最低2点必要)。")
                               for ds in sources))
    x_min = max(float(np.min(x)) for x in x_arrays)
    x_max = min(float(np.max(x)) for x in x_arrays)
    if x_min >= x_max:
        raise ValueError("選択したデータセット間でX軸の範囲が重なっていません。")

    common_x = np.linspace(x_min, x_max, max(len(x) for x in x_arrays))
    stacked = np.vstack([calculate_resample_to_grid(x, y, common_x, method='linear', extrapolate=False)
                         for x, y in zip(x_arrays, y_arrays)])  # (データセット数, 点数)
    df = pd.DataFrame({'x': common_x, 'y_mean': np.nanmean(stacked, axis=0),
                       'y_sd': np.nanstd(stacked, axis=0, ddof=1)})
    return ({'df': df, 'x_col_name': 'x', 'y_col_name': 'y_mean', 'y_err_col_name': 'y_sd'},
            {'method': 'linear', 'n_source': len(sources)})


def _normalize(sources, params, _grid):
    """最大値か、指定した X での値で割る。"""
    from graphica.gui.dialogs import NormalizeDatasetDialog

    x_data, y_data = _enough_points(sources[0], 1, "有効なデータ点がありません。")
    reference_x = params['reference_x']
    if params['mode'] == NormalizeDatasetDialog.MODE_MAX:
        reference_value = float(np.max(y_data))
    else:
        x_min, x_max = float(np.min(x_data)), float(np.max(x_data))
        if reference_x < x_min or reference_x > x_max:
            raise ValueError(f"指定されたX値 ({reference_x}) がデータセットのX軸範囲 "
                             f"({x_min} 〜 {x_max}) の外にあるため、規格化できません。")
        order = np.argsort(x_data)
        reference_value = float(np.interp(reference_x, x_data[order], y_data[order]))
    if abs(reference_value) < 1e-12:
        raise ValueError("基準値が0に近すぎるため、規格化できません。")
    return (_xy(x_data, y_data / reference_value),
            {'mode': params['mode'], 'reference_x': reference_x, 'reference_value': reference_value})


def _savgol(sources, params, _grid):
    x_data, y_data = _enough_points(sources[0], 3, "有効なデータ点が不足しています。")
    return _xy(*for_each_sweep(x_data, y_data, lambda x, y: calculate_savgol(
        x, y, params['window_length'], params['polyorder'], deriv=params['deriv']))), params


def _baseline(method, params, x_data, y_data):
    if method == "als":
        return calculate_baseline_als(x_data, y_data, **params)
    if method == "polynomial":
        return calculate_baseline_polynomial(x_data, y_data, **params)
    if method == "rubberband":
        return calculate_baseline_rubberband(x_data, y_data)
    # "manual": アンカー点は自由記入のテキストで来るので、ここで数に直す(書式の誤りも同じ警告で出す)
    anchor_text = params["anchor_x_text"]
    try:
        anchor_x = [float(token) for token in anchor_text.replace("\n", ",").split(",") if token.strip()]
    except ValueError:
        raise ValueError("アンカー点のX座標は数値をカンマ区切りで入力してください。") from None
    return calculate_baseline_manual(x_data, y_data, anchor_x=anchor_x, method=params["method"])


def _peaks_point_down(x, y):
    """両端を結ぶ直線から見て、真ん中の値が上寄りなら、突き出ているのは下側。x は昇順。"""
    ends = max(1, len(y) // 20)
    line = np.interp(x, [x[0], x[-1]], [np.median(y[:ends]), np.median(y[-ends:])])
    rest = y - line
    middle = np.median(rest)
    return middle - rest.min() > rest.max() - middle


def _baseline_of_each_sweep(method, params, x_data, y_data):
    """X が往復するデータは区間ごとに引く。CV の帰りのようにピークが下向きの区間は、上側から引く。"""
    def one_sweep(x, y):
        if len(x) == len(x_data) or method == "manual" or not _peaks_point_down(x, y):
            return _baseline(method, params, x, y)
        x, baseline, corrected = _baseline(method, params, x, -y)
        return x, -baseline, -corrected

    return for_each_sweep(x_data, y_data, one_sweep)


def _baseline_correction(method):
    def compute(sources, params, _grid):
        """params に output='baseline' があれば、引いた結果ではなくベースラインの曲線。"""
        x_data, y_data = _enough_points(sources[0], 3, "有効なデータ点が不足しています。")
        settings = {key: value for key, value in params.items() if key != 'output'}
        x, baseline, corrected = _baseline_of_each_sweep(method, settings, x_data, y_data)
        return _xy(x, baseline if params.get('output') == 'baseline' else corrected), params
    return compute


def _cumulative_integral(sources, params, _grid):
    x_data, y_data = _enough_points(sources[0], 2, "有効なデータ点が不足しています(最低2点必要)。")
    result = calculate_cumulative_integral(x_data, y_data, method=params['method'])
    return _xy(result['x_used'], result['y_cumulative']), params


def split_groups(source, split_col):
    """区分列の値ごとの (値, Dataset の属性) のリストと、値が空で除いた行の数。

    分けた表は行番号が振り直されるので、除外した行の印を列にして一緒に分ける。
    """
    excluded_col = "excluded"
    while excluded_col in source.df.columns:
        excluded_col += "_"
    marked = source.df.assign(**{excluded_col: source.df.index.isin(source.masked_row_indices)})
    result = split_dataframe_by_column(marked, split_col)
    groups = []
    for label, df in result['groups']:
        excluded = df.pop(excluded_col)
        groups.append((label, {
            'df': df, 'x_col_name': source.x_col_name, 'y_col_name': source.y_col_name,
            'x_err_col_name': source.x_err_col_name, 'y_err_col_name': source.y_err_col_name,
            'masked_row_indices': df.index[excluded].tolist(),
        }))
    return groups, result['n_dropped']


def _one_group(sources, params, _grid):
    for label, made in split_groups(sources[0], params['split_column'])[0]:
        if label == params['group_value']:
            return made, params
    raise ValueError(f"列「{params['split_column']}」に「{params['group_value']}」の行が無くなりました。")


def _resample(sources, params, grid):
    """格子の並び順をそのまま使う(並べ替えない)。別のデータセットに合わせたときは、その今の X を使う。"""
    x_data, y_data = _enough_points(sources[0], 2, "有効なデータ点が不足しています(最低2点必要)。")
    if len(sources) > 1:
        grid = numbers(sources[1], "x")
        grid = grid[~np.isnan(grid)]
        if len(grid) == 0:
            raise ValueError(f"「{sources[1].name}」に有効なX値がありません。")
    y = calculate_resample_to_grid(x_data, y_data, grid, method=params['method'], extrapolate=params['extrapolate'])
    return _xy(grid, y), params


def _named_values(dataset, column):
    if column not in dataset.df.columns:
        raise ValueError(f"列「{column}」がありません。")
    return dataset.visible_df[column]


def _histogram(sources, params, _grid):
    result = calculate_histogram(_named_values(sources[0], params['column']), bins=params['bins'],
                                 density=params['density'])
    return _xy(result['bin_centers'], result['counts']), params


def _kde(sources, params, _grid):
    result = calculate_kde(_named_values(sources[0], params['column']), n_points=params['n_points'])
    return _xy(result['x_grid'], result['density']), params


def _average_duplicate_x(sources, params, _grid):
    result = calculate_average_duplicate_x(numbers(sources[0], "x"), numbers(sources[0], "y"))
    return (_xy(result['x_used'], result['y_averaged']),
            {key: result[key] for key in ('n_duplicate_groups', 'n_points_in', 'n_points_out')})


def _slice(sources, params, _grid):
    grid = sources[0].z_grid
    if grid is None:
        raise ValueError("有効な2Dグリッドデータがありません。")
    result = extract_slice(grid['x_grid'], grid['y_grid'], grid['z_grid'],
                           start=tuple(params['start']), end=tuple(params['end']), n_points=params['n_points'])
    return _xy(result['axis_values'], result['z_values']), {**params, 'axis_kind': result['axis_kind']}


def _xy_columns(_params):
    return ('x', 'y')


class Calculation(NamedTuple):
    compute: Callable[[list, dict, Any], tuple[dict, dict]]
    # 使う列(来歴の指紋を取る列)。data_fingerprint.source_fingerprint の columns
    columns: Callable[[dict], tuple[str, ...]] = _xy_columns


# 来歴の operation の名前 → 計算。フィットは設定の持ち方が違うので operations/recalculation.py にある
CALCULATIONS = {
    'arithmetic': Calculation(_arithmetic, lambda params: ('x', 'y', 'y_err') if params['error_propagated'] else ('x', 'y')),
    'xaxis_alignment': Calculation(_alignment),
    'mean_sd': Calculation(_mean_and_sd),
    'normalize': Calculation(_normalize),
    'savgol': Calculation(_savgol),
    'baseline_als': Calculation(_baseline_correction('als')),
    'baseline_polynomial': Calculation(_baseline_correction('polynomial')),
    'baseline_rubberband': Calculation(_baseline_correction('rubberband')),
    'baseline_manual': Calculation(_baseline_correction('manual')),
    'cumulative_integral': Calculation(_cumulative_integral),
    'split_by_column': Calculation(
        _one_group, lambda params: ('x', 'y', 'x_err', 'y_err', named_column(params['split_column']))),
    'resample': Calculation(_resample),
    'histogram': Calculation(_histogram, lambda params: (named_column(params['column']),)),
    'kde': Calculation(_kde, lambda params: (named_column(params['column']),)),
    'average_duplicate_x': Calculation(_average_duplicate_x),
    '2d_slice': Calculation(_slice, lambda params: ('x', 'y', 'z')),
}


def provenance_of(operation, params, sources):
    return build_provenance(operation, params, sources, CALCULATIONS[operation].columns(params))


def derived(operation, params, sources, grid=None):
    """計算した結果の、Dataset の属性(df・列の名前・来歴)。"""
    made, saved_params = CALCULATIONS[operation].compute(sources, params, grid)
    return {**made, 'provenance': provenance_of(operation, saved_params, sources)}
