"""データセットをタブの外とやり取りする本体: データ表の書き出し、別のタブへのコピー・移動、スタイルのコピー、元ファイルからの再読み込み。"""
import copy
import logging
import os
import re
import uuid

import pandas as pd
from PySide6.QtWidgets import QApplication, QMessageBox

from graphica.gui import notify
from graphica.gui import dialog_dirs
from graphica.core.atomic_write import write_csv_atomically
from graphica.core.data_content import find_lost_edits
from graphica.core.dataset import COLUMN_REFERENCE_FIELDS, with_string_columns
from graphica.core.i18n import tr
from graphica.core.methods_text import generate_methods_text
from graphica.core.row_matching import find_same_rows
from graphica.gui.datasets.operations.runner import Operation

logger = logging.getLogger(__name__)

# スタイルのコピーで写す見た目の属性。data_kind/z_col_name は「どの列を使うか」という構造の選択なので含めない
# (写すと相手を意図せず2Dマップ扱いにしてしまう)。
STYLE_ATTRS = ('plot_type', 'bar_width_from_spacing', 'color', 'linestyle', 'linewidth', 'marker', 'markersize', 'smoothing',
               'smoothing_method', 'alpha',
               'marker_fill', 'marker_face_color', 'marker_edge', 'marker_edge_color', 'marker_edge_width',
               'error_display', 'colormap', 'vmin', 'vmax', 'grid_interp_method')


def _write_failed(op, error):
    logger.exception("データセットの書き出しに失敗しました")
    op.stop_with_warning(f"ファイルの書き出しに失敗しました:\n{error}", title="書き出しエラー")


def _export_one(op, dataset):
    default_name = re.sub(r'[\\/:*?"<>|]', '_', dataset.name) or "dataset"
    file_path, selected_filter = dialog_dirs.get_save_file_name(
        op.parent, dialog_dirs.TABLE, "データ表を書き出す", default_name, "CSV Files (*.csv);;Excel Files (*.xlsx)"
    )
    if not file_path:
        op.stop()
    try:
        if file_path.lower().endswith('.xlsx') or "Excel" in selected_filter:
            if not file_path.lower().endswith('.xlsx'):
                file_path += '.xlsx'
            dataset.df.to_excel(file_path, index=False)
        else:
            if not file_path.lower().endswith('.csv'):
                file_path += '.csv'
            write_csv_atomically(file_path, dataset.df)
    except Exception as e:
        _write_failed(op, e)
    op.information(f"書き出しました:\n{file_path}", title="書き出し完了")


def _export_book(op, selected):
    file_path, _ = dialog_dirs.get_save_file_name(
        op.parent, dialog_dirs.TABLE, "データ表を書き出す", "datasets.xlsx", "Excel Files (*.xlsx)")
    if not file_path:
        op.stop()
    if not file_path.lower().endswith('.xlsx'):
        file_path += '.xlsx'
    used_sheet_names = set()
    try:
        with pd.ExcelWriter(file_path, engine='openpyxl') as writer:
            for dataset in selected:
                sheet_name = re.sub(r'[\\/:*?\[\]]', '_', dataset.name)[:31] or "Sheet"
                base_name, suffix = sheet_name, 1
                while sheet_name in used_sheet_names:
                    suffix += 1
                    sheet_name = f"{base_name[:28]}_{suffix}"
                used_sheet_names.add(sheet_name)
                dataset.df.to_excel(writer, sheet_name=sheet_name, index=False)
    except Exception as e:
        _write_failed(op, e)
    op.information(f"{len(selected)}件を書き出しました:\n{file_path}", title="書き出し完了")


def _export_folder(op, selected):
    dir_path = dialog_dirs.get_existing_directory(op.parent, dialog_dirs.TABLE, "書き出し先フォルダを選択")
    if not dir_path:
        op.stop()
    succeeded, failed = [], []
    used_names = set()
    for dataset in selected:
        base_name = re.sub(r'[\\/:*?"<>|]', '_', dataset.name) or "dataset"
        file_name, suffix = base_name, 1
        while file_name in used_names:
            suffix += 1
            file_name = f"{base_name}_{suffix}"
        used_names.add(file_name)
        try:
            write_csv_atomically(os.path.join(dir_path, f"{file_name}.csv"), dataset.df)
            succeeded.append(dataset.name)
        except Exception as e:
            failed.append(f"{dataset.name}: {e}")
    message = f"{len(succeeded)}件を書き出しました。"
    if failed:
        message += "\n\n失敗:\n" + "\n".join(failed)
    op.information(message, title="書き出し完了")


def export_data(op):
    """1件ならCSVかExcelの1ファイル、複数ならデータセットごとのCSVか、シートに分けた1つのExcelブックに書き出す。"""
    selected = op.selected_datasets(at_least=1)
    if len(selected) == 1:
        _export_one(op, selected[0])
        return

    format_choice, ok = notify.get_item(
        op.parent, "データ表を書き出す", "書き出し形式を選択してください:",
        ["CSV (データセットごとに別ファイル)", "Excel (1ブックにシート分け)"], 0, False
    )
    if not ok:
        op.stop()
    if format_choice.startswith("Excel"):
        _export_book(op, selected)
    else:
        _export_folder(op, selected)


def copy_or_move_to_tab(op, move):
    """
    選んだデータセットを複製して別のタブに足す(移動なら、足した後でこのタブから消す)。
    タブごとに Undo の履歴が別なので、相手のタブへの追加は Undo できない。移動を Undo しても
    このタブの削除だけが戻り、両方のタブにある状態になる。
    """
    selected = op.selected_datasets(at_least=1)
    sibling_tabs = op.host.sibling_tabs()
    if not sibling_tabs:
        op.stop_with_information("コピー/移動先の他のタブがありません。")

    tab_titles = [title for title, _ in sibling_tabs]
    action_label = "移動" if move else "コピー"
    choice, ok = notify.get_item(op.parent, f"別のタブへ{action_label}", "転送先のタブ:", tab_titles, 0, False)
    if not ok:
        op.stop()
    target = sibling_tabs[tab_titles.index(choice)][1]

    for dataset in selected:
        new_dataset = copy.deepcopy(dataset)
        new_dataset.dataset_id = uuid.uuid4().hex
        target.add_dataset(new_dataset, target.target_folder_for_new_dataset())

    if move:
        op.host.remove_datasets(selected, description=f"別のタブへ移動({len(selected)}件)")

    op.host.show_status(f"{len(selected)}件のデータセットを「{choice}」へ{action_label}しました")


def copy_style(op):
    """今のデータセットの見た目を値で控える(後で元を変えても控えは変わらない)。"""
    dataset = op.current_dataset()
    op.state.copied_style = {attr: getattr(dataset, attr) for attr in STYLE_ATTRS}
    op.host.show_status(f"「{dataset.name}」のスタイルをコピーしました")


def paste_style(op):
    """控えた見た目を選んだデータセットすべてに当てる(Undo 1回分)。"""
    copied_style = op.state.copied_style
    if copied_style is None:
        op.stop()
    selected_datasets = op.selected_datasets(at_least=1)

    with op.host.undo_macro(f"スタイルの貼り付け ({len(selected_datasets)}件)", enabled=len(selected_datasets) > 1):
        for dataset in selected_datasets:
            old_values = {attr: getattr(dataset, attr) for attr in STYLE_ATTRS}
            op.host.push_property_change(dataset, old_values, dict(copied_style), description="スタイルの貼り付け")


def read_source_table(dataset, settings):
    from graphica.gui.workers import (interpret_columns, read_data_file, read_excel_sheet, rename_columns,
                                      take_detected_header_row)

    if dataset.source_sheet:
        df = read_excel_sheet(dataset.source_file, sheet_name=dataset.source_sheet,
                              header_row=settings.get("header_row"))
        df = interpret_columns(df, settings, dates=False)
        rename_columns(df, settings.get("column_names"))
    else:
        df = read_data_file(dataset.source_file, settings)
    take_detected_header_row(df)
    # データセットの列名は文字列にそろえてあるので、読み直した表もそろえてから比べる
    return with_string_columns(df)


def missing_columns(df, required_columns):
    return [col for col in required_columns if col and col not in df.columns]


def read_source_table_as_before(dataset, settings, required_columns):
    """1行目を列名として読むと使っている列がそろうなら、その表。そろわなければ None。"""
    try:
        df = read_source_table(dataset, {**settings, "header_row": 1})
    except ValueError:
        return None
    return None if missing_columns(df, required_columns) else df


def keep_column_types(op, dataset, new_df, settings):
    """使っている列が、数値や日付から文字に変わっていたら、前と同じ型にする。知らせる文のリストを返す。

    型を選んで読み込んだことを保存していない、古いプロジェクトのデータでも起きる。
    """
    from graphica.gui.workers import convert_column_type

    notes = []
    for column in dict.fromkeys([dataset.x_col_name, dataset.y_col_name, dataset.x_err_col_name, dataset.y_err_col_name]):
        if not column or column not in dataset.df.columns or new_df[column].dtype != object:
            continue
        old_dtype = dataset.df[column].dtype
        if pd.api.types.is_numeric_dtype(old_dtype):
            kind = "数値"
        elif pd.api.types.is_datetime64_any_dtype(old_dtype):
            kind = "日付"
        else:
            continue
        texts = new_df[column]
        converted, reading = convert_column_type(texts, kind, settings)
        lost = texts[texts.notna() & (texts.astype(str).str.strip() != "") & converted.isna()]
        if converted.notna().sum() == 0 or (reading is not None and reading.mixed):
            op.stop_with_warning(tr(
                "ファイルの「{column}」が、前と同じ型({kind})で読めなくなっています(「{example}」など)。再読み込みは中止しました。\n\n"
                "「データセット追加」から、読み方を選んで追加し直してください。"
            ).format(column=column, kind=tr(kind), example=(lost if len(lost) else texts.dropna()).iloc[0]))
        new_df[column] = converted
        if len(lost):
            notes.append(tr("「{column}」の、{kind}として読めない値 {count} 個(「{example}」など)を空欄にしました。").format(
                column=column, kind=tr(kind), count=len(lost), example=lost.iloc[0]))
    return notes


# 確認の文に名前を挙げる列の数。多いと窓が画面からはみ出す
MAX_LISTED_COLUMNS = 5


def _column_list(names, counts=None):
    counts = counts or {}
    listed = tr("、").join(
        tr("「{column}」").format(column=name) if counts.get(name) is None
        else tr("「{column}」{count} 個").format(column=name, count=counts[name])
        for name in list(names)[:MAX_LISTED_COLUMNS])
    if len(names) > MAX_LISTED_COLUMNS:
        listed += tr(" ほか {count} 列").format(count=len(names) - MAX_LISTED_COLUMNS)
    return listed


def describe_lost_edits(lost):
    """再読み込みで消える編集を、1行に1種類ずつ書く。"""
    lines = []
    if lost.changed_columns:
        lines.append(tr("・直した値: {columns}").format(
            columns=_column_list(lost.changed_columns, lost.changed_columns)))
    if lost.added_columns:
        lines.append(tr("・ファイルに無い列: {columns}").format(columns=_column_list(lost.added_columns)))
    if lost.deleted_columns:
        lines.append(tr("・消した列(また現れます): {columns}").format(columns=_column_list(lost.deleted_columns)))
    if lost.added_rows:
        lines.append(tr("・足した行: {count} 行").format(count=lost.added_rows))
    if lost.deleted_rows:
        lines.append(tr("・消した行(ファイルにあれば、また現れます): {count} 行").format(count=lost.deleted_rows))
    if lost.cells_unknown:
        lines.append(tr("・ファイルの中身も変わっているので、ほかに直した値があるかは分かりません。直した値も消えます。"))
    if lost.unexplained_columns:
        lines.append(tr("・ファイルと値が違う列: {columns}\n"
                        "  前の版で読み込んだデータなので、直した値なのか、ファイルが変わったのかは分かりません。").format(
            columns=_column_list(lost.unexplained_columns)))
    return "\n".join(lines)


def confirm_losing_edits(op, dataset, new_df):
    """読み直すと消える編集があれば、挙げて確かめる。続けないなら何も変えずに止める。"""
    lost = find_lost_edits(dataset.df, dataset.source_content, dataset.source_column_names(), new_df)
    if not lost:
        return
    answer = notify.question(
        op.parent, tr(op.title),
        tr("「{name}」を読み直すと、次のものが消えます。\n\n{edits}\n\n"
           "読み直しますか?(読み直した後も、「元に戻す」で戻せます)").format(
            name=dataset.name, edits=describe_lost_edits(lost)),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if answer != QMessageBox.StandardButton.Yes:
        op.stop()


def reload_from_source(op):
    """
    元のファイルを読み直して df だけを差し替える。書式・注釈・使う列の選択はそのまま。
    列の選択で変えた読み方(source_read_settings)は同じにし、ほかは自動判定で読み直す。
    使っている列が無くなっていたら何も変えずに止める。除外は、すべての値が同じ行に引き継ぐ。
    直した値や足した列など、読み直すと消えるものがあれば、続けるかを確かめる。
    """
    dataset = op.current_dataset()
    if not dataset.source_file:
        op.stop()

    if not os.path.exists(dataset.source_file):
        op.stop_with_warning(f"元ファイルが見つかりません:\n{dataset.source_file}")

    required_columns = [getattr(dataset, name) for name in COLUMN_REFERENCE_FIELDS]
    settings = dataset.source_read_settings or {}
    try:
        new_df = read_source_table(dataset, settings)
        missing = missing_columns(new_df, required_columns)
        if missing and "header_row" not in settings:
            # 見出しの有無の判定が読み込んだときと違うことがある(1行目の数値を列名にして読んだ古いプロジェクトなど)
            other_df = read_source_table_as_before(dataset, settings, required_columns)
            if other_df is not None:
                new_df, missing = other_df, []
    except Exception as e:
        logger.exception("元ファイルからの再読み込みに失敗しました")
        op.stop_with_warning(f"ファイルの読み込みに失敗しました:\n{e}")

    duplicated = list(new_df.columns[new_df.columns.duplicated()])
    if duplicated:
        op.stop_with_warning(tr(
            "名前を変えた列が、ファイルのほかの列と同じ名前になります: {columns}\n\n"
            "どちらの列か決められないので、再読み込みは中止しました。データエディタで別の名前にしてください。"
        ).format(columns=_column_list(duplicated)))

    original_names = dataset.source_column_names()
    added = [column for column in missing if dataset.source_content and column in dataset.df.columns
             and original_names.get(column, column) not in dataset.source_content["columns"]]
    if added:
        op.stop_with_warning(tr(
            "使っている列 {columns} は、読み込んだ後に足した列で、ファイルにはありません。再読み込みは中止しました。\n\n"
            "再読み込みするには、先に「プロパティ」で、ファイルにある列を使うように変えてください。"
        ).format(columns=_column_list(added)))
    if missing:
        op.stop_with_warning(
            "再読み込みしたファイルに、現在使用中の列が見つかりませんでした:\n"
            + "\n".join(missing)
            + "\n\nファイルの構造(列名/区切り文字/ヘッダー行など)が変わった可能性があります。"
            "「データセット追加」から改めてインポートし直すことをお勧めします。"
            "再読み込みは中止しました。"
        )

    notes = keep_column_types(op, dataset, new_df, settings)
    confirm_losing_edits(op, dataset, new_df)
    old_masked = [label for label in dataset.masked_row_indices if label in dataset.df.index]
    masked = find_same_rows(dataset.df, old_masked, new_df,
                            [dataset.x_col_name, dataset.y_col_name]) if old_masked else []
    if len(masked) < len(old_masked):
        notes.append(tr("除外していた {total} 行のうち {lost} 行は、ファイルの中に同じ値の行が無いので、除外を引き継げませんでした。").format(
            total=len(old_masked), lost=len(old_masked) - len(masked)))

    # 読み直した後に列名を変えてから取り消しても、列の指定が df と食い違わないようにする
    kept = {name: getattr(dataset, name) for name in (*COLUMN_REFERENCE_FIELDS, 'source_read_settings')}
    old_values = {'df': dataset.df, 'masked_row_indices': list(dataset.masked_row_indices),
                  'source_content': dataset.source_content, **kept}
    new_values = {'df': new_df, 'masked_row_indices': masked,
                  'source_content': dataset.source_content_of(new_df), **kept}
    # DataFrame を含む辞書は == で比べられないので、変化の有無は確かめずに積む。
    op.host.push_property_change(dataset, old_values, new_values,
                                 f"「{dataset.name}」を再読み込み", skip_if_unchanged=False)
    op.host.show_status(f"「{dataset.name}」を元ファイルから再読み込みしました")
    if notes:
        op.information("\n\n".join(notes))


def copy_methods_text(op):
    """今のデータセットの処理履歴から「方法」節向けの説明文を作り、クリップボードに写す。"""
    dataset = op.current_dataset()
    if dataset.provenance is None:
        op.stop()
    QApplication.clipboard().setText(generate_methods_text(dataset, op.host.project))
    op.host.show_status("「方法」文をクリップボードにコピーしました")


TRANSFER_OPERATIONS = {
    "export_data": Operation("データ表を書き出す", export_data),
    "copy_to_tab": Operation("タブ間のデータセット転送", lambda op: copy_or_move_to_tab(op, move=False)),
    "move_to_tab": Operation("タブ間のデータセット転送", lambda op: copy_or_move_to_tab(op, move=True)),
    "copy_style": Operation("スタイルのコピー", copy_style),
    "paste_style": Operation("スタイルの貼り付け", paste_style),
    "reload_from_source": Operation("再読み込み", reload_from_source),
    "copy_methods_text": Operation("「方法」文のコピー", copy_methods_text),
}
