"""データセットのデータ処理(規格化・平滑化・ベースライン補正・積分・リサンプリング・データセット間の演算など)の本体。

列を数に直すのは op.as_numbers() / op.valid_points() で、文字の列ならその処理の題で知らせて止める。
新しいデータセットの中身は op.derive() で作る(計算そのものは calculations.py の表。計算し直すときも同じ表を使う)。
データセットを足す操作は op.add() で Undo できる追加にする(Undo の名前はその処理の題)。
"""
import logging

import numpy as np
import pandas as pd
from PySide6.QtWidgets import QMessageBox

from graphica.gui import notify
from graphica.core.analysis import (calculate_interval_integral_of_each_sweep, calculate_iqr_outliers,
                                    calculate_zscore_outliers)
from graphica.core.i18n import tr
from graphica.core.dataset import Dataset
from graphica.core.safe_eval import safe_eval_column_formula
from graphica.core.sweeps import rising_sweeps
from graphica.gui.datasets.operations.calculations import errors_can_propagate, provenance_of, split_groups
from graphica.gui.datasets.operations.runner import Operation
from graphica.gui.dialogs import (ResultDialog, ColumnCalculatorDialog, DatasetArithmeticDialog, NormalizeDatasetDialog, SavGolDialog, BaselineCorrectionDialog, IntervalIntegralDialog, CumulativeIntegralDialog,
                         ResampleDatasetDialog, DuplicateXDialog, RowFilterDialog, OutlierDetectionDialog,
                         HistogramKDEDialog, XAxisAlignmentDialog)

logger = logging.getLogger(__name__)

# 列の値で分割したとき、これを超える数の系列ができるなら確認する(連続値の列を取り違えた疑い)。
SPLIT_BY_COLUMN_CONFIRM_THRESHOLD = 30

INTEGRAL_RESULT_WINDOW = "interval_integral"
OUTLIER_RESULT_WINDOW = "outliers"


def arithmetic(op):
    """選んだ2件 A・B の差・和・積・商を、B を A の X に線形補間してから計算し、新しいデータセットにする。"""
    ds_a, ds_b = op.selected_datasets(
        exactly=2, message="演算対象として、データセットをちょうど2つ選択してください。")[:2]

    dialog = op.ask(DatasetArithmeticDialog(ds_a.name, ds_b.name, op.parent))
    operation, output_name = dialog.get_settings()
    op.require_output_name(output_name)

    params = {'operation_symbol': operation, 'error_propagated': errors_can_propagate(ds_a, ds_b)}
    op.add_and_report(Dataset(output_name, **op.derive('arithmetic', params, [ds_a, ds_b])))


def align(op):
    """選んだ2件のうち B を、A との相互相関で求めた X のずれだけ動かした新しいデータセットを作る(A が基準)。"""
    ds_a, ds_b = op.selected_datasets(
        exactly=2, message="位置合わせ対象として、データセットをちょうど2つ選択してください。")[:2]

    dialog = op.ask(XAxisAlignmentDialog(ds_a.name, ds_b.name, op.parent))
    output_name = dialog.get_settings()
    op.require_output_name(output_name)

    made = op.derive('xaxis_alignment', {}, [ds_a, ds_b])
    op.add(Dataset(output_name, **made))
    op.status(f"「{output_name}」を追加しました(シフト量: {made['provenance']['params']['shift']:+.4g})", 4000)


def mean_and_sd(op):
    """選んだ2件以上の、点ごとの平均と標準偏差を、誤差列付きの新しいデータセットにする。"""
    selected = op.selected_datasets(
        at_least=2, message="平均±SDの生成には、データセットを2つ以上選択してください。")
    made = op.derive('mean_sd', {}, selected)

    default_name = f"{selected[0].name} 他{len(selected) - 1}件の平均±SD"
    output_name, ok = notify.get_text(op.parent, op.title, "出力データセット名:", text=default_name)
    if not ok or not output_name.strip():
        op.stop()

    op.add_and_report(Dataset(output_name.strip(), **made))


def normalize(op):
    """今のデータセットの Y を、最大値か指定した X での値で割った新しいデータセットを作る。"""
    original_dataset = op.current_dataset()
    x_data, y_data = op.valid_points(original_dataset)
    if len(x_data) == 0:
        op.stop_with_warning("有効なデータ点がありません。")

    x_min, x_max = float(np.min(x_data)), float(np.max(x_data))
    dialog = op.ask(NormalizeDatasetDialog(original_dataset.name, x_min=x_min, x_max=x_max, parent=op.parent))
    mode, reference_x, output_name = dialog.get_settings()
    op.require_output_name(output_name)

    params = {'mode': mode, 'reference_x': reference_x}
    op.add_and_report(Dataset(output_name, **op.derive('normalize', params, [original_dataset])))


def savgol_smooth(op):
    """今のデータセットを Savitzky-Golay で平滑化(または微分)した新しいデータセットを作る。"""
    original_dataset = op.current_dataset()
    x_data, y_data = op.valid_points(original_dataset)
    if len(x_data) < 3:
        op.stop_with_warning("有効なデータ点が不足しています。")

    dialog = op.ask(SavGolDialog(original_dataset.name, max_window=len(x_data), parent=op.parent))
    window_length, polyorder, deriv, output_name = dialog.get_settings()
    op.require_output_name(output_name)

    params = {'window_length': window_length, 'polyorder': polyorder, 'deriv': deriv}
    op.add_and_report(Dataset(output_name, **op.derive('savgol', params, [original_dataset])))


def baseline_correction(op):
    """今のデータセットからベースラインを引いた新しいデータセットを作る(選べばベースライン自体も足す)。"""
    original_dataset = op.current_dataset()
    x_data, y_data = op.valid_points(original_dataset)
    if len(x_data) < 3:
        op.stop_with_warning("有効なデータ点が不足しています。")

    x_min, x_max = float(np.min(x_data)), float(np.max(x_data))
    dialog = op.ask(BaselineCorrectionDialog(
        original_dataset.name, x_min=x_min, x_max=x_max, parent=op.parent,
        n_points=max(len(rows) for rows in rising_sweeps(x_data))))
    method, params, output_name, add_baseline_dataset = dialog.get_settings()
    op.require_output_name(output_name)

    operation = f'baseline_{method}'
    corrected = Dataset(output_name, **op.derive(operation, dict(params), [original_dataset]))
    # ベースライン曲線も足すときは、補正したものと合わせて Undo 1回分にする
    with op.host.undo_macro(op.title, enabled=add_baseline_dataset):
        op.add(corrected)
        if add_baseline_dataset:
            op.add(Dataset(f"{output_name}_baseline", **op.derive(
                operation, dict(params, output='baseline'), [original_dataset])))
    op.status(f"「{output_name}」を追加しました", 3000)


def interval_integral(op):
    """今のデータセットの指定した X 範囲の積分値を、結果の窓(グラフを見ながら確かめられるよう非モーダル)に出す。"""
    original_dataset = op.current_dataset()
    x_data, y_data = op.valid_points(original_dataset)
    if len(x_data) < 2:
        op.stop_with_warning("有効なデータ点が不足しています(最低2点必要)。")

    x_min, x_max = float(np.min(x_data)), float(np.max(x_data))
    dialog = op.ask(IntervalIntegralDialog(original_dataset.name, x_min=x_min, x_max=x_max, parent=op.parent))
    method, x_range, subtract_baseline = dialog.get_settings()

    parts = op.calculate(lambda: calculate_interval_integral_of_each_sweep(
        x_data, y_data, x_range, method=method, subtract_baseline=subtract_baseline))

    method_label = "台形則(Trapezoidal)" if method == "trapezoid" else "Simpson則"
    result_text = f"[{original_dataset.name}] の区間積分結果:\n"
    result_text += f"  積分方法: {method_label}\n"
    result_text += f"  積分範囲: {x_range[0]: .6g} 〜 {x_range[1]: .6g}\n"
    result_text += f"  ベースライン差し引き: {'あり(範囲両端を結ぶ直線)' if subtract_baseline else 'なし'}\n"
    result_text += _interval_integral_lines(parts)

    op.show_result_window(INTEGRAL_RESULT_WINDOW, lambda: ResultDialog(
        "区間積分完了", result_text, op.parent, csv_data=_interval_integral_table(parts)))


def _interval_integral_lines(parts):
    done = [part for part in parts if 'integral' in part]
    ends = ("  " + tr("範囲の端の Y は、両隣の点から補間しました。") + "\n"
            if any(part['interpolated_ends'] for part in done) else "")
    if len(parts) == 1:
        return f"  使用データ点数: {done[0]['n_points']}\n{ends}  積分値 = {done[0]['integral']: .6e}\n"
    text = ends + "\n  " + tr("X が折り返すデータなので、折り返しごとに分けて積分しました。\n"
                             "  どの向きも、X の小さい方から大きい方へ積分した値です。") + "\n"
    for number, part in enumerate(parts, 1):
        text += f"  {number}: X {part['x_from']:.6g} → {part['x_to']:.6g}\n"
        if 'integral' in part:
            text += f"      使用データ点数: {part['n_points']}\n      積分値 = {part['integral']: .6e}\n"
        else:
            text += "      " + tr("積分範囲の全部を通っていないので、計算していません。") + "\n"
    return text


def _interval_integral_table(parts):
    tables = []
    for number, part in enumerate(parts, 1):
        if 'integral' in part:
            table = pd.DataFrame({'X': part['x_used'], 'Y(元データ)': part['y_raw_used'], 'Y(積分に使用)': part['y_used']})
            if len(parts) > 1:
                table.insert(0, '折り返し', number)
            tables.append(table)
    return pd.concat(tables, ignore_index=True)


def cumulative_integral(op):
    """今のデータセットの、X の各点までの積分値を新しいデータセットにする。"""
    original_dataset = op.current_dataset()
    x_data, y_data = op.valid_points(original_dataset)
    if len(x_data) < 2:
        op.stop_with_warning("有効なデータ点が不足しています(最低2点必要)。")

    dialog = op.ask(CumulativeIntegralDialog(original_dataset.name, parent=op.parent))
    method, output_name = dialog.get_settings()
    op.require_output_name(output_name)

    op.add_and_report(Dataset(output_name, **op.derive('cumulative_integral', {'method': method}, [original_dataset])))


def split_by_column(op):
    """
    区分列(試料名・条件など)の値ごとに、今のデータセットを別々のデータセットに分ける。元は残す。
    Dataset.color の既定は全部同じ色なので、パレットから順に色を割り当てる。追加は Undo 1回分。
    """
    original_dataset = op.current_dataset()
    columns = list(original_dataset.df.columns)
    if not columns:
        op.stop_with_warning("分割に使える列がありません。")

    split_col, ok = notify.get_item(
        op.parent, "列の値で系列に分割",
        "分割に使う列(この列の値ごとに別々の系列になります):",
        columns, 0, False,
    )
    if not ok or not split_col:
        op.stop()

    groups, n_dropped = op.calculate(lambda: split_groups(original_dataset, split_col))
    if len(groups) < 2:
        op.stop_with_information(
            f"列「{split_col}」の値は{len(groups)}種類しかないため、"
            "分割しても系列は増えません。",
        )

    if len(groups) > SPLIT_BY_COLUMN_CONFIRM_THRESHOLD:
        answer = notify.question(
            op.parent, op.title,
            f"列「{split_col}」の値は{len(groups)}種類あります。\n"
            f"同じ数({len(groups)}件)のデータセットを追加しますが、よろしいですか?\n\n"
            "(連続値の列を選んでいる場合は、意図しない大量の系列になります)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            op.stop()

    host = op.host
    color_cycle = host.active_color_cycle()
    target_folder = host.target_folder_for_new_dataset()

    with host.batched_undo_group(f"列「{split_col}」で系列に分割 ({len(groups)}件)"):
        for i, (label, attributes) in enumerate(groups):
            params = {'split_column': split_col, 'group_value': label}
            new_dataset = Dataset(
                f"{original_dataset.name} ({label})", color=color_cycle[i % len(color_cycle)],
                provenance=provenance_of('split_by_column', params, [original_dataset]), **attributes)
            host.add_dataset_with_undo(new_dataset, target_folder, description=f"「{new_dataset.name}」の追加")

    message = f"列「{split_col}」の値で{len(groups)}件の系列に分割しました"
    if n_dropped:
        message += f"(「{split_col}」が空の{n_dropped}行は除外)"
    op.status(message, 5000)


def resample(op):
    """今のデータセットを、別のデータセットの X か等間隔の格子へ補間した新しいデータセットを作る。"""
    original_dataset = op.current_dataset()
    x_data, y_data = op.valid_points(original_dataset)
    if len(x_data) < 2:
        op.stop_with_warning("有効なデータ点が不足しています(最低2点必要)。")

    other_dataset_names = [ds.name for ds in op.host.datasets() if ds is not original_dataset]

    x_min, x_max = float(np.min(x_data)), float(np.max(x_data))
    dialog = op.ask(ResampleDatasetDialog(
        original_dataset.name, other_dataset_names, x_min=x_min, x_max=x_max, parent=op.parent
    ))
    source, params, method, extrapolate, output_name = dialog.get_settings()
    op.require_output_name(output_name)

    sources, grid = [original_dataset], None
    if source == "dataset":
        target_dataset_name = params["dataset_name"]
        target_dataset = next(
            (ds for ds in op.host.datasets() if ds is not original_dataset and ds.name == target_dataset_name),
            None
        )
        if target_dataset is None:
            op.stop_with_warning("リサンプリング先のデータセットを選択してください。")
        sources.append(target_dataset)
    else:  # "linspace"
        start, stop, num_points = params["start"], params["stop"], params["num_points"]
        if start == stop:
            op.stop_with_warning("開始Xと終了Xが同じ値です。")
        grid = np.linspace(start, stop, num_points)

    params = {'source': source, 'method': method, 'extrapolate': extrapolate}
    op.add_and_report(Dataset(output_name, **op.derive('resample', params, sources, grid)))


def histogram_or_kde(op):
    """今のデータセットの数値列1つのヒストグラムかカーネル密度推定を、新しいデータセットにする。"""
    original_dataset = op.current_dataset()
    numeric_columns = original_dataset.df.select_dtypes(include=[np.number]).columns.tolist()
    if not numeric_columns:
        op.stop_with_warning("数値列がありません。")
    default_column = original_dataset.y_col_name if original_dataset.y_col_name in numeric_columns else numeric_columns[0]

    dialog = op.ask(HistogramKDEDialog(
        original_dataset.name, numeric_columns, default_column=default_column, parent=op.parent))
    settings = dialog.get_settings()
    op.require_output_name(settings['output_name'])

    histogram = settings['mode'] == 'histogram'
    params = {key: settings[key] for key in (('column', 'bins', 'density') if histogram else ('column', 'n_points'))}
    op.add_and_report(Dataset(settings['output_name'], plot_type='Bar' if histogram else 'Line',
                              bar_width_from_spacing=histogram,
                              **op.derive(settings['mode'], params, [original_dataset])))


def detect_duplicate_x(op):
    """
    同じ X の行を見つけ、平均した新しいデータセットを作るか、各 X の最初の行以外を除外(マスク)する。
    平均は除外済みの行を除いたデータから、除外する行の判定は df 全体から行う。
    """
    original_dataset = op.current_dataset()
    x_col = original_dataset.x_col_name
    n_duplicate_rows = int(original_dataset.df[x_col].duplicated(keep=False).sum())
    if n_duplicate_rows == 0:
        op.stop_with_information("重複するX値を持つ行は見つかりませんでした。")

    dialog = op.ask(DuplicateXDialog(original_dataset.name, n_duplicate_rows, parent=op.parent))
    mode, output_name = dialog.get_settings()

    if mode == "average":
        op.require_output_name(output_name)
        op.add_and_report(Dataset(output_name, **op.derive('average_duplicate_x', {}, [original_dataset])))
    else:  # "remove"
        to_mask_indices = original_dataset.df.index[original_dataset.df[x_col].duplicated(keep='first')].tolist()
        old_masked = list(original_dataset.masked_row_indices)
        new_masked = sorted(set(old_masked) | set(to_mask_indices))
        if new_masked == old_masked:
            op.stop_with_information("既にすべてマスク済みです。")
        op.host.push_masked_rows(
            original_dataset, old_masked, new_masked,
            description=f"重複X値の除去({len(to_mask_indices)}件をマスク)",
        )
        op.status(f"{len(to_mask_indices)}件をマスクしました", 3000)


def filter_rows(op):
    """条件式を満たさない行を除外(マスク)する。今までの除外に足す。"""
    original_dataset = op.current_dataset()

    dialog = op.ask(RowFilterDialog(original_dataset.df.columns.tolist(), parent=op.parent))
    formula = dialog.get_formula()
    if not formula:
        op.stop_with_warning("条件式が空です。", title="入力エラー")

    try:
        match_result = safe_eval_column_formula(original_dataset.df, formula)
    except Exception as e:
        logger.exception("行フィルタの条件式を評価できませんでした")
        op.stop_with_warning(f"条件式の評価に失敗しました:\n{e}")

    # 真偽値以外が返ったら pandas の規約で bool にする。NaN は偽(=除外する側)に倒す。
    try:
        match_bool = match_result.astype(bool)
    except (TypeError, ValueError):
        op.stop_with_warning("条件式の結果を真偽値に変換できませんでした。")
    match_bool = match_bool.fillna(False) if hasattr(match_bool, 'fillna') else match_bool

    to_mask_indices = original_dataset.df.index[~match_bool].tolist()
    old_masked = list(original_dataset.masked_row_indices)
    new_masked = sorted(set(old_masked) | set(to_mask_indices))
    if new_masked == old_masked:
        op.stop_with_information("条件を満たさない(新たにマスクされる)行はありませんでした。")

    op.host.push_masked_rows(original_dataset, old_masked, new_masked, description=f"行フィルタ({formula})")
    op.status(f"{len(new_masked) - len(old_masked)}件をマスクしました", 3000)


def _outliers(method, value, y_data):
    if method == "zscore":
        return calculate_zscore_outliers(y_data, threshold=value), f"Z-score(しきい値 |Z| > {value:g})"
    return calculate_iqr_outliers(y_data, multiplier=value), f"IQR(係数 {value:g})"


def detect_outliers(op):
    """Y の外れ値を Z-score か IQR で探して結果を出す。除外(マスク)は利用者が選んだときだけ。"""
    original_dataset = op.current_dataset()
    y_data = op.as_numbers(original_dataset, "y")
    if len(y_data) < 2:
        op.stop_with_warning("有効なデータ点が不足しています(最低2点必要)。")

    dialog = op.ask(OutlierDetectionDialog(original_dataset.name, parent=op.parent))
    method, value, apply_to_mask = dialog.get_settings()

    result, method_label = op.calculate(lambda: _outliers(method, value, y_data))

    is_outlier = result['is_outlier']
    x_data = op.as_numbers(original_dataset, "x")
    visible_index = original_dataset.visible_df.index

    result_text = f"[{original_dataset.name}] の外れ値検出結果:\n"
    result_text += f"  検出方法: {method_label}\n"
    result_text += f"  検出件数: {int(np.sum(is_outlier))}件 / 全{len(y_data)}件\n"

    if apply_to_mask and is_outlier.any():
        to_mask_indices = visible_index[is_outlier].tolist()
        old_masked = list(original_dataset.masked_row_indices)
        new_masked = sorted(set(old_masked) | set(to_mask_indices))
        op.host.push_masked_rows(
            original_dataset, old_masked, new_masked, description=f"外れ値の自動マスク({method_label})",
        )
        result_text += f"  → {len(to_mask_indices)}件をマスクに追加しました。\n"
    elif apply_to_mask:
        result_text += "  (マスク対象の行はありませんでした)\n"
    else:
        result_text += "  (プレビューのみ、マスクは適用していません)\n"

    outlier_csv_data = pd.DataFrame({'X': x_data[is_outlier], 'Y': y_data[is_outlier]})
    op.show_result_window(OUTLIER_RESULT_WINDOW, lambda: ResultDialog(
        "外れ値検出完了", result_text, op.parent, csv_data=outlier_csv_data))


def batch_column_calculate(op):
    """選んだデータセットすべてに同じ計算式で列を足す。1回の「元に戻す」で全部戻る。"""
    selected = op.selected_datasets(at_least=2, message="2つ以上のデータセットを選択してください。")

    # 式の候補には、選んだデータセットすべてにある列だけを出す
    common_columns = set(selected[0].df.columns)
    for ds in selected[1:]:
        common_columns &= set(ds.df.columns)

    dialog = op.ask(ColumnCalculatorDialog(sorted(str(c) for c in common_columns), op.parent))
    output_col, formula = dialog.get_formula()
    if not output_col or not formula:
        op.stop_with_warning("出力列または計算式が空です。", title="入力エラー")

    commands, failed = [], []
    for dataset in selected:
        try:
            commands.append(op.host.columns_command(
                dataset, {output_col: safe_eval_column_formula(dataset.df, formula)}, op.title))
        except Exception as e:
            failed.append(f"{dataset.name}: {e}")
    if commands:
        with op.host.batched_undo_group(op.title):
            for command in commands:
                op.host.undo_stack.push(command)

    message = f"{len(commands)}件のデータセットに適用しました。"
    if failed:
        message += "\n\n失敗:\n" + "\n".join(failed)
    op.information(message)


PROCESSING_OPERATIONS = {
    "arithmetic": Operation("データセット間演算", arithmetic),
    "align": Operation("X軸アライメント", align),
    "mean_and_sd": Operation("平均±SD生成", mean_and_sd),
    "normalize": Operation("規格化(ノーマライズ)", normalize),
    "savgol_smooth": Operation("Savitzky-Golayフィルタ", savgol_smooth),
    "baseline_correction": Operation("ベースライン補正", baseline_correction),
    "interval_integral": Operation("区間積分", interval_integral),
    "cumulative_integral": Operation("累積積分", cumulative_integral),
    "split_by_column": Operation("系列に分割", split_by_column),
    "resample": Operation("共通X格子へのリサンプリング/補間", resample),
    "histogram_or_kde": Operation("ヒストグラム / KDE", histogram_or_kde),
    "detect_duplicate_x": Operation("重複X値の検出", detect_duplicate_x),
    "filter_rows": Operation("行フィルタ", filter_rows),
    "detect_outliers": Operation("外れ値検出", detect_outliers),
    "batch_column_calculate": Operation("バッチ列計算", batch_column_calculate),
}
