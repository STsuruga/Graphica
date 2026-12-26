"""プロジェクトのファイル: 保存・読み込み・未保存の変更の確認・オートセーブと世代・最近使ったファイル。"""
import json
import logging
import os
import secrets
import shutil
import time
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QDialog, QMessageBox
from datetime import date, datetime
from graphica.core.i18n import tr
from graphica.core.app_paths import get_app_data_dir
from graphica.gui import app_settings, motion, notify
from graphica.gui import dialog_dirs
from graphica.gui.builders import canvas_area
from graphica.gui.dialogs import AutosaveHistoryDialog
from graphica.gui.shell.start_screen import recent_file_dates
from graphica.models.project import LEGACY_PICKLE_EXTENSION, PROJECT_FILE_EXTENSION, PROJECT_FILE_EXTENSIONS

logger = logging.getLogger(__name__)


AUTOSAVE_GENERATIONS = 3  # 最新の autosave.gra を含む


MAX_RECENT_FILES = 10


# 未保存の変更の確認を出すか。テストはモーダルなダイアログで止まるので tests/conftest.py が "0" にする
UNSAVED_CHANGES_PROMPT_ENV = "GRAPHICA_CONFIRM_UNSAVED_CHANGES"


def _unsaved_changes_prompt_enabled():
    return os.environ.get(UNSAVED_CHANGES_PROMPT_ENV, "1") != "0"


def check_autosave_recovery(app):
    """前回が正常に終わらず、オートセーブが残っていれば、復元するか尋ねる(起動時に1回)。

    無ければ、拡張子を .gra に変える前の版が残した autosave.graphica を探す。
    """
    if app._had_clean_exit:
        return

    autosave_path = app._autosave_filename
    if not os.path.exists(autosave_path):
        legacy_path = os.path.splitext(app._autosave_filename)[0] + '.graphica'
        if os.path.exists(legacy_path):
            autosave_path = legacy_path
        else:
            return

    reply = notify.question(
        app, "オートセーブからの復元",
        "前回はプロジェクトが正常に終了しなかったようです。\n"
        "自動保存されていたデータを復元しますか?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.Yes
    )
    if reply == QMessageBox.StandardButton.Yes:
        app._load_project_from_path(autosave_path, add_to_recent=False)


def on_show_autosave_history(app):
    """オートセーブの世代を新しい順に見せ、選んだものを読み込む(復元確認と同じく、最近使ったファイルに載せず、上書き保存の対象にもしない)。"""
    base, ext = os.path.splitext(app._autosave_filename)
    candidates = [(app._autosave_filename, "現在(最新)")]
    for gen in range(1, AUTOSAVE_GENERATIONS):
        candidates.append((f"{base}.{gen}{ext}", f"{gen}世代前"))

    generations = []
    for path, label in candidates:
        if not os.path.exists(path):
            continue
        try:
            mtime_text = datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M:%S")
        except OSError:
            mtime_text = "(更新日時不明)"
        generations.append((path, label, mtime_text))

    if not generations:
        notify.information(app, "自動バックアップ履歴", "自動バックアップファイルが見つかりませんでした。")
        return

    dialog = AutosaveHistoryDialog(generations, parent=app)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    selected_path = dialog.get_selected_path()
    if not selected_path:
        return

    reply = notify.question(
        app, "自動バックアップ履歴",
        "選択した世代の内容で復元します。現在の未保存の変更は失われます。よろしいですか?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No
    )
    if reply != QMessageBox.StandardButton.Yes:
        return

    app._load_project_from_path(selected_path, add_to_recent=False)


def update_autosave_path(app):
    """autosave_dir(空なら get_app_data_dir())から保存先を決め、フォルダを作る。

    カレントディレクトリは使わない(macOS の .app では書き込めない場所になる)。
    """
    autosave_dir = app_settings.AUTOSAVE_DIR.read(app.settings)
    if autosave_dir:
        try:
            os.makedirs(autosave_dir, exist_ok=True)
        except OSError as e:
            logger.warning("オートセーブ保存先フォルダの作成に失敗しました: %s", e)
            autosave_dir = ""
    if not autosave_dir:
        autosave_dir = get_app_data_dir()
    app._autosave_filename = os.path.join(autosave_dir, app._autosave_base_filename)


def rotate_autosave_generations(app, previous):
    """autosave.1.gra 以降を1つずつ古い側へ送り、previous(上書きする前の autosave.gra の控え)を autosave.1.gra にする。"""
    base, ext = os.path.splitext(app._autosave_filename)
    for gen in range(AUTOSAVE_GENERATIONS - 2, 0, -1):
        src = f"{base}.{gen}{ext}"
        if os.path.exists(src):
            os.replace(src, f"{base}.{gen + 1}{ext}")
    os.replace(previous, f"{base}.1{ext}")


def sync_project_from_ui(app):
    """UI にしか無い状態(フォルダ構造、サブプロットの行数と列数、プラグインの編集中の内容)を、保存や比較の前に ProjectModel へ移す。"""
    app._notify_plugins_project_saving()
    app.project.dataset_group_tree = app._capture_dataset_group_tree()
    app.project.layout_rows = app.subplot_rows_spinbox.value()
    app.project.layout_cols = app.subplot_cols_spinbox.value()


def remember_saved_content(app):
    """いまの内容を保存済みとみなす(保存・読み込みの成功直後に呼ぶ)。"""
    app._sync_project_from_ui()
    app._saved_content_fingerprint = app.project.content_fingerprint()


def document_title(app):
    if app._current_project_path:
        return os.path.basename(app._current_project_path)
    if app._restored_unsaved:
        return tr("無題のプロジェクト(復元)")
    return app._unsaved_title or tr("無題のプロジェクト")


def has_unsaved_changes(app):
    """データセットもプラグインのデータも無く、ファイルとも対応していない新しいタブは False。"""
    if not app.project.datasets and not app._current_project_path:
        # プラグインの画面にだけ内容があるかもしれない
        app._notify_plugins_project_saving()
        if not app.project.plugin_data:
            return False
    if app._saved_content_fingerprint is None:
        return True
    try:
        app._sync_project_from_ui()
        return app.project.content_fingerprint() != app._saved_content_fingerprint
    except Exception:
        # 比べられないまま閉じると、確認なしに失われる
        logger.exception("未保存の変更があるかを調べられませんでした")
        return True


def confirm_unsaved_changes(app, action_text):
    """未保存の変更があれば「保存 / 保存しない / キャンセル」を尋ねる。続けてよければ True。"""
    if not _unsaved_changes_prompt_enabled() or not app.has_unsaved_changes():
        return True
    name = app.document_title()
    box = QMessageBox(app)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle("保存されていない変更")
    box.setText(f"「{name}」には保存されていない変更があります。")
    box.setInformativeText(f"{action_text}前に保存しますか?")
    save_button = box.addButton("保存", QMessageBox.ButtonRole.AcceptRole)
    discard_button = box.addButton("保存しない", QMessageBox.ButtonRole.DestructiveRole)
    cancel_button = box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(save_button)
    box.setEscapeButton(cancel_button)
    box.exec()
    clicked = box.clickedButton()
    if clicked is discard_button:
        return True
    if clicked is save_button:
        app.manual_save()
        return not app.has_unsaved_changes()
    return False


def auto_save(app):
    previous = None
    try:
        app._sync_project_from_ui()
        # 空の内容で世代を送ると、前回の作業が数回で消える
        if not app.project.datasets and not app.project.plugin_data:
            return
        # 世代を送るのは書けた後。先に送ると、失敗が続いたときに全部の世代が無くなる
        if os.path.exists(app._autosave_filename):
            base, ext = os.path.splitext(app._autosave_filename)
            previous = shutil.copy2(app._autosave_filename, f"{base}.previous{ext}")
        app.project.save_project(app._autosave_filename)
        if previous:
            app._rotate_autosave_generations(previous)
        # ステータスバーの「自動保存 N 分前」の起点
        app._last_autosave_time = time.monotonic()
        canvas_area.refresh_status_bar(app)
        app.statusBar().showMessage("オートセーブ完了", 3000)
    except Exception as e:
        logger.exception("オートセーブに失敗しました")
        app.statusBar().showMessage(f"オートセーブ失敗: {e}", 3000)
    finally:
        if previous and os.path.exists(previous):
            _remove_quietly(previous)


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        logger.warning("一時ファイルを消せませんでした: %s", path)


def manual_save(app):
    """保存先が分かっていればそこへ上書きし、無ければ「名前を付けて保存」にする。"""
    if not app._current_project_path:
        app.manual_save_as()
        return
    app._save_project_to_path(app._current_project_path)


def manual_save_as(app):
    # 保存したことがあればその場所と名前、まだならデータの隣、どちらも無ければ前回のプロジェクトのフォルダ
    file_name = ''
    if app._current_project_path:
        file_name = os.path.basename(app._current_project_path)
    elif app._unsaved_title:
        file_name = app._unsaved_title + PROJECT_FILE_EXTENSION
    filepath, _ = dialog_dirs.get_save_file_name(
        app, dialog_dirs.PROJECT, "名前を付けて保存", file_name, f"Graphica Project (*{PROJECT_FILE_EXTENSION})",
        preferred_dir=dialog_dirs.output_dir(app),
    )
    if filepath:
        # 拡張子を付けないファイルダイアログがある
        if os.path.splitext(filepath)[1].lower() not in PROJECT_FILE_EXTENSIONS:
            filepath += PROJECT_FILE_EXTENSION
        app._save_project_to_path(filepath)


def save_project_to_path(app, filepath):
    try:
        app._sync_project_from_ui()
        app.project.save_project(filepath)
        app._current_project_path = filepath
        app._restored_unsaved = False
        app._saved_content_fingerprint = app.project.content_fingerprint()
        app.statusBar().showMessage(f"保存しました: {filepath}", 3000)
        motion.toast(app, tr("保存しました"))
        app._add_recent_file(filepath)
        app.project_state_changed.emit()
    except Exception as e:
        logger.exception("プロジェクトの保存に失敗しました: %s", filepath)
        notify.critical(app, "エラー", f"保存に失敗しました:\n{e}")


def project_file_filter():
    return "Graphica Project (" + " ".join(f"*{ext}" for ext in PROJECT_FILE_EXTENSIONS) + ")"


def manual_load(app):
    if not app.confirm_unsaved_changes("別のプロジェクトを開く"):
        return
    filepath, _ = dialog_dirs.get_open_file_name(app, dialog_dirs.PROJECT, "プロジェクトを開く", project_file_filter())
    if filepath:
        app._load_project_from_path(filepath)


def show_layout_of_the_project(app):
    """読み込んだプロジェクトの配置と軸の設定を、欄に出す。"""
    project = app.project
    is_free_layout = project.layout_mode == 'free'
    # 欄を1つ変えるたびに通知が動くと、行だけ合って列がまだ前の値、といった途中の状態に
    # 読み込んだ軸の設定とデータが合わせられてしまう
    blockers = [QSignalBlocker(widget) for widget in (
        app.subplot_rows_spinbox, app.subplot_cols_spinbox, app.free_layout_checkbox,
        app.share_x_checkbox, app.share_y_checkbox,
    )]
    app.subplot_rows_spinbox.setValue(project.layout_rows)
    app.subplot_cols_spinbox.setValue(project.layout_cols)
    app.free_layout_checkbox.setChecked(is_free_layout)
    app.share_x_checkbox.setChecked(project.share_x_axis)
    app.share_y_checkbox.setChecked(project.share_y_axis)
    for blocker in blockers:
        blocker.unblock()
    app.panel_labels_action.setChecked(project.panel_labels_enabled)
    app.mouse_tools['layout_edit'].show_layout_mode(is_free_layout)

    if project.all_plot_settings:
        if project.active_axis_index >= len(project.all_plot_settings):
            project.active_axis_index = 0
        app._apply_settings_to_ui_controls(project.all_plot_settings[project.active_axis_index])
    # 設定が空で1枚だけのファイルは、既定の値で描かれるので補わない
    if not is_free_layout and max(len(project.all_plot_settings), 1) != project.layout_rows * project.layout_cols:
        app.subplot_layout.fit_to_grid()
    app._update_subplot_combos()


def _show_replaced_project(app):
    """app.project の中身を別の文書に入れ替えた後、タブの状態と画面を合わせる(保存先は無しになる)。"""
    app.document_id = secrets.token_hex(16)
    # 中身はもう入れ替わっている。この先で失敗したとき前のファイルが保存先に
    # 残っていると、上書き保存でそのファイルを別の内容で壊してしまう。
    app._current_project_path = None
    app._saved_content_fingerprint = None
    app._restored_unsaved = False
    app._unsaved_title = None

    app._rebuild_dataset_tree_widget()

    app.subplot_layout.forget_kept()

    show_layout_of_the_project(app)
    if app.project.match_shared_directions():
        app._apply_settings_to_ui_controls(app.project.all_plot_settings[app.project.active_axis_index])

    # 前の文書へのコマンドは datasets をリストごと差し戻すので、残すと
    # Undo 1回で読み込んだ内容が前の文書に置き換わる。
    app.undo_stack.clear()
    # マウスで変えた表示範囲は前の文書のもの
    app.view_navigation.forget_all_views()
    app._forget_default_style_template()
    # 描き直しと _remember_saved_content より前に知らせる(後だと、開いたままのプラグインの画面が
    # 前の文書のデータを新しい文書へ書いてしまう)
    app._notify_plugins_project_loaded()

    app.property_panel.update_ui_state()
    app._update_plot()


def project_snapshot(app):
    """保存すると書き出される、今の中身の写し(open_snapshot に渡す)。保存と同じで、入力の途中の欄の値は入らない。"""
    app._sync_project_from_ui()
    return app.project.snapshot()


def open_snapshot(app, snapshot, title):
    """別のタブの project_snapshot() を、まだ保存していないプロジェクト title として開く。失敗は呼ぶ側に任せる。"""
    app.project.load_snapshot(snapshot)
    _show_replaced_project(app)
    app._unsaved_title = title
    app.project_state_changed.emit()


def load_project_from_path(app, filepath, add_to_recent=True):
    """add_to_recent=False はオートセーブからの復元。最近使ったファイルに載せず、上書き保存の対象にもしない。"""
    try:
        app.project.load_project(filepath)
        _show_replaced_project(app)

        app.statusBar().showMessage("プロジェクトを読み込みました", 3000)
        if add_to_recent:
            app._add_recent_file(filepath)
            app._current_project_path = filepath
            app._remember_saved_content()
        else:
            app._restored_unsaved = True
        app.project_state_changed.emit()
    except Exception as e:
        logger.exception("プロジェクトの読み込みに失敗しました: %s", filepath)
        notify.critical(app, "エラー", f"読み込みに失敗しました:\n{e}")


def get_recent_files(app):
    return app_settings.as_list_keeping_empty_string(app_settings.RECENT_FILES.read(app.settings))


def add_recent_file(app, file_path):
    file_path = os.path.abspath(file_path)
    files = app._get_recent_files()
    if file_path in files:
        files.remove(file_path)
    files.insert(0, file_path)
    files = files[:MAX_RECENT_FILES]
    app_settings.RECENT_FILES.write(app.settings, files)
    dates = {**recent_file_dates(app.settings), file_path: date.today().isoformat()}
    app_settings.RECENT_FILE_DATES.write(
        app.settings, json.dumps({path: day for path, day in dates.items() if path in files}, ensure_ascii=False))
    app._update_recent_files_menu()


def update_recent_files_menu(app):
    # メニューは画面を組み立てる途中で先に作られる
    if hasattr(app, 'empty_state'):
        app.empty_state.refresh_recent()
    try:
        app.recent_files_menu.clear()
        files = app._get_recent_files()

        if not files:
            empty_action = app.recent_files_menu.addAction(tr("(履歴なし)"))
            empty_action.setEnabled(False)
            return

        for file_path in files:
            action = app.recent_files_menu.addAction(file_path)
            action.triggered.connect(lambda checked=False, p=file_path: app._on_open_recent_file(p))

        app.recent_files_menu.addSeparator()
        clear_action = app.recent_files_menu.addAction(tr("履歴をクリア"))
        clear_action.triggered.connect(app._on_clear_recent_files)
    except RuntimeError:
        # まれにメニューの C++ 側が破棄済みのことがある(PySide6 の回収、原因は未特定)。表示が古いだけなので落とさない
        logger.warning("recent_files_menuの更新に失敗しました(既に破棄されている可能性があります)。", exc_info=True)


def on_open_recent_file(app, file_path):
    if not os.path.exists(file_path):
        notify.warning(app, "エラー", f"ファイルが見つかりません:\n{file_path}")
        files = app._get_recent_files()
        if file_path in files:
            files.remove(file_path)
            app_settings.RECENT_FILES.write(app.settings, files)
            app._update_recent_files_menu()
        return

    # .pkl は開けないが、データとして読ませずに「対応していない」と知らせる
    if file_path.lower().endswith(PROJECT_FILE_EXTENSIONS + (LEGACY_PICKLE_EXTENSION,)):
        if not app.confirm_unsaved_changes("別のプロジェクトを開く"):
            return
        app._load_project_from_path(file_path)
    else:
        app.load_data(file_path)


def on_clear_recent_files(app):
    app_settings.RECENT_FILES.write(app.settings, [])
    app_settings.RECENT_FILE_DATES.write(app.settings, "")
    app._update_recent_files_menu()
