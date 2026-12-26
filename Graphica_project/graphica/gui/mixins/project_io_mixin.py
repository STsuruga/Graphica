"""プロジェクトの保存と読み込みのメニュー、書式テンプレート、環境設定、設定の書き出しと読み込み。"""
import json
import logging

from graphica.gui import notify
from graphica.gui import motion
from graphica.gui import dialog_dirs
from graphica.gui import app_settings
from graphica.core.bar_layout import as_new_bar
from graphica.core.atomic_write import write_text_atomically
from graphica.gui import theme
from graphica.gui.builders import canvas_area
from graphica.gui.theme_color import normalize_hex
from graphica.gui.dialogs import PreferencesDialog
from graphica.gui.datasets.operations.transfer import STYLE_ATTRS
from graphica.gui.shell.plugin_page import refresh_visible_plugin_pages
from graphica.core.i18n import tr, get_language

logger = logging.getLogger(__name__)

AUTOSAVE_INTERVAL_MIN_BOUNDS = (0, 180)

TEMPLATE_FORMAT_VERSION = 1

# 書き出すキーは app_settings.EXPORTED_SETTINGS。ウィンドウの状態や最近使ったファイルなど、
# その環境だけの項目は入れない(別の PC に持ち込んでも意味が無いか害になる)
SETTINGS_EXPORT_FORMAT_VERSION = 1

# サブプロットの中身に近いもの。テンプレートでは保存も適用もしない(適用先の値を残す)
TEMPLATE_EXCLUDED_AXIS_SETTING_KEYS = ('annotations', 'legend_order', 'free_rect', 'waterfall_gaps', 'y_autoscale_margin')

# 何を測ったかで決まる設定。頼まれたときだけ当てる(別の測定に当てると、データが図の外に出たり、軸の名前が違ったりする)
TEMPLATE_CONTENT_AXIS_SETTING_KEYS = frozenset({
    'title', 'x_label', 'y_label', 'y2_label', 'colorbar_label',
    'x_secondary_axis_source_unit', 'x_secondary_axis_target_unit',
    *(f'{axis}_{name}' for axis in ('x', 'y', 'y2') for name in (
        'autoscale', 'min', 'max', 'log', 'invert',
        'major_tick_mode', 'major_tick_interval', 'minor_ticks_visible', 'minor_tick_interval')),
})
# 色の範囲は Z の値なので、軸の範囲と同じ扱い
TEMPLATE_CONTENT_DATASET_KEYS = frozenset({'vmin', 'vmax'})


def template_parts(style, with_content, content_keys):
    """テンプレートの1つ分のうち、当てるもの。with_content でなければ見た目だけ。"""
    return {key: value for key, value in style.items()
            if key not in TEMPLATE_EXCLUDED_AXIS_SETTING_KEYS and (with_content or key not in content_keys)}


def read_style_template(file_path):
    """書式テンプレートのファイルを読む。"""
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def _apply_dataset_style(dataset, style, with_content):
    for attr, value in template_parts(style, with_content, TEMPLATE_CONTENT_DATASET_KEYS).items():
        setattr(dataset, attr, value)


class ProjectIOMixin:
    def _on_save_project(self):
        self.manual_save()

    def _on_save_project_as(self):
        self.manual_save_as()

    def _on_load_project(self):
        self.manual_load()

    def _on_configure_autosave_interval(self):
        """0 分で無効。"""
        current_minutes = (self.autosave_timer.interval() // 60000) if self.autosave_timer.isActive() else 0
        min_minutes, max_minutes = AUTOSAVE_INTERVAL_MIN_BOUNDS
        minutes, ok = notify.get_int(
            self, "オートセーブ間隔の設定",
            "オートセーブの間隔を分単位で入力してください (0で無効化):",
            current_minutes, min_minutes, max_minutes
        )
        if not ok:
            return

        self._apply_autosave_interval(minutes)

    def _apply_autosave_interval(self, minutes):
        """メニューと環境設定の両方から呼ばれる。"""
        app_settings.AUTOSAVE_INTERVAL_MIN.write(self.settings, minutes)
        if minutes <= 0:
            self.autosave_timer.stop()
            self.statusBar().showMessage("オートセーブを無効化しました", 3000)
        else:
            self.autosave_timer.start(minutes * 60 * 1000)
            self.statusBar().showMessage(f"オートセーブ間隔を{minutes}分に設定しました", 3000)

        self._update_autosave_menu_text()
        canvas_area.refresh_status_bar(self)

    def _on_show_preferences(self):
        self.show_preferences()

    def show_preferences(self, page=None):
        """page は最初に出すタブ('ai' なら「AI 連携」)。"""
        current_minutes = (self.autosave_timer.interval() // 60000) if self.autosave_timer.isActive() else 0
        # 言語だけは、未設定なら今の表示言語を既定にする
        current_language = app_settings.LANGUAGE.read(self.settings, default=get_language())
        current_autosave_dir = app_settings.AUTOSAVE_DIR.read(self.settings)
        current_point_label_max = app_settings.POINT_LABEL_MAX_POINTS.read(self.settings)
        current_snap_to_grid = app_settings.SNAP_TO_GRID_ENABLED.read(self.settings)
        current_snap_grid_interval = app_settings.SNAP_GRID_INTERVAL_PX.read(self.settings)

        # main_window がこの mixin を import しているので、関数の中で import する
        from graphica.core.plugin_api import get_loaded_plugin_records, get_plugin_registration_errors
        current_disabled_plugin_names = app_settings.disabled_plugin_names(self.settings)

        current_default_template = app_settings.DEFAULT_STYLE_TEMPLATE.read(self.settings)
        current_template_with_content = app_settings.DEFAULT_STYLE_TEMPLATE_WITH_CONTENT.read(self.settings)
        current_wheel_zoom_speed = app_settings.WHEEL_ZOOM_SPEED.read(self.settings)
        dlg = PreferencesDialog(
            self.canvas.dark_mode, current_minutes,
            autosave_bounds=AUTOSAVE_INTERVAL_MIN_BOUNDS, parent=self,
            current_language=current_language, autosave_dir=current_autosave_dir,
            point_label_max_points=current_point_label_max,
            snap_to_grid_enabled=current_snap_to_grid,
            snap_grid_interval_px=current_snap_grid_interval,
            plugin_records=get_loaded_plugin_records(),
            plugin_registration_errors=get_plugin_registration_errors(),
            disabled_plugin_names=current_disabled_plugin_names,
            default_style_template=current_default_template,
            default_style_template_with_content=current_template_with_content,
            wheel_zoom_speed=current_wheel_zoom_speed,
            theme_color=theme.current_theme_color(),
            on_check_plugin_updates=self._on_check_plugin_updates,
            animations=app_settings.ANIMATIONS.read(self.settings),
            startup_notices=app_settings.STARTUP_NOTICES.read(self.settings),
            update_stale_notice=app_settings.UPDATE_STALE_NOTICE.read(self.settings),
            ai_link_enabled=app_settings.AI_LINK_ENABLED.read(self.settings),
            ai_scope=app_settings.AI_SCOPE.read(self.settings),
        )
        if page is not None:
            dlg.show_page(page)
        accepted = dlg.exec() == PreferencesDialog.DialogCode.Accepted
        if not accepted:
            # zip を入れるのは、環境設定をキャンセルで閉じても済んでいる
            refresh_visible_plugin_pages()
            return

        (new_dark_mode, new_autosave_minutes, new_language,
         new_autosave_dir, new_point_label_max,
         new_snap_to_grid, new_snap_grid_interval) = dlg.get_settings()

        # 次の起動から効く(読み込んだプラグインをその場で入れ替える仕組みは無い)
        new_disabled_plugin_names = dlg.get_disabled_plugin_names()
        if new_disabled_plugin_names != current_disabled_plugin_names:
            app_settings.DISABLED_PLUGINS.write(self.settings, list(new_disabled_plugin_names))
        refresh_visible_plugin_pages()

        if new_autosave_dir != current_autosave_dir:
            app_settings.AUTOSAVE_DIR.write(self.settings, new_autosave_dir)
            self._update_autosave_path()

        # 次に作るタブ・プロジェクトから効く(開いているタブの見た目は変えない)
        new_default_template = dlg.get_default_style_template()
        if new_default_template != current_default_template:
            app_settings.DEFAULT_STYLE_TEMPLATE.write(self.settings, new_default_template)
        new_template_with_content = dlg.get_default_style_template_with_content()
        if new_template_with_content != current_template_with_content:
            app_settings.DEFAULT_STYLE_TEMPLATE_WITH_CONTENT.write(self.settings, new_template_with_content)

        # どのタブもホイールのたびに設定を読むので、書くだけで全部のタブに効く
        new_wheel_zoom_speed = dlg.get_wheel_zoom_speed()
        if new_wheel_zoom_speed != current_wheel_zoom_speed:
            app_settings.WHEEL_ZOOM_SPEED.write(self.settings, new_wheel_zoom_speed)

        # 動きは開いている全部のタブに同時に効く(gui/motion.py の1つの切り替え)
        new_animations = dlg.get_animations()
        if new_animations != app_settings.ANIMATIONS.read(self.settings):
            app_settings.ANIMATIONS.write(self.settings, new_animations)
            motion.set_enabled(new_animations)

        # 次の起動から効く
        new_startup_notices = dlg.get_startup_notices()
        if new_startup_notices != app_settings.STARTUP_NOTICES.read(self.settings):
            app_settings.STARTUP_NOTICES.write(self.settings, new_startup_notices)
        new_update_stale_notice = dlg.get_update_stale_notice()
        if new_update_stale_notice != app_settings.UPDATE_STALE_NOTICE.read(self.settings):
            app_settings.UPDATE_STALE_NOTICE.write(self.settings, new_update_stale_notice)

        self._apply_ai_link_settings(*dlg.get_ai_link_settings())

        new_theme_color = dlg.get_theme_color()
        if new_theme_color != normalize_hex(theme.current_theme_color()):
            self.set_theme_color(new_theme_color)

        # 表示メニューのチェック経由で切り替える(toggled から _on_toggle_dark_mode が適用し、チェックの状態も揃う)
        if new_dark_mode != self.canvas.dark_mode:
            self.dark_mode_action.setChecked(new_dark_mode)

        if new_autosave_minutes != current_minutes:
            self._apply_autosave_interval(new_autosave_minutes)

        if new_point_label_max != current_point_label_max:
            app_settings.POINT_LABEL_MAX_POINTS.write(self.settings, new_point_label_max)
            self.canvas.point_label_max_points = new_point_label_max
            self._update_plot()
            self.property_panel.update_point_labels_limit_note()

        if new_snap_to_grid != current_snap_to_grid:
            app_settings.SNAP_TO_GRID_ENABLED.write(self.settings, new_snap_to_grid)
            self.snap_to_grid_enabled = new_snap_to_grid
        if new_snap_grid_interval != current_snap_grid_interval:
            app_settings.SNAP_GRID_INTERVAL_PX.write(self.settings, new_snap_grid_interval)
            self.snap_grid_interval_px = new_snap_grid_interval

        # 作った画面をその場で訳し直す仕組みは無いので、次の起動からと知らせる
        if new_language != current_language:
            app_settings.LANGUAGE.write(self.settings, new_language)
            notify.information(
                self, tr("表示言語の変更"),
                tr("表示言語の変更は、次回起動時に反映されます。")
            )

    def _apply_ai_link_settings(self, enabled, scope):
        if enabled == app_settings.AI_LINK_ENABLED.read(self.settings) \
                and scope == app_settings.AI_SCOPE.read(self.settings):
            return
        app_settings.AI_LINK_ENABLED.write(self.settings, enabled)
        app_settings.AI_SCOPE.write(self.settings, scope)
        ai_link = getattr(self.window(), 'ai_link', None)
        if ai_link is None:
            return
        ai_link.refresh_from_settings()
        if enabled and not ai_link.is_active():
            notify.information(self, tr("AI 連携"), tr(
                "AI からの操作は、先に起動した Graphica が受け付けています。そちらを閉じると、このウィンドウが受け付けます。"))

    def _update_autosave_menu_text(self):
        if not self.autosave_timer.isActive():
            self.autosave_interval_action.setText(tr("オートセーブ: 無効(&I)..."))
        else:
            minutes = self.autosave_timer.interval() // 60000
            self.autosave_interval_action.setText(tr("オートセーブ: {minutes}分間隔(&I)...").format(minutes=minutes))

    def _on_save_plot_template(self):
        """全サブプロットの見た目と全データセットのスタイルを *.graphica-style に保存する(データは含めない)。"""
        file_path, _ = dialog_dirs.get_save_file_name(
            self, dialog_dirs.TEMPLATE, "書式テンプレートを保存", "", "Graphica Style Template (*.graphica-style)"
        )
        if not file_path:
            return
        if not (file_path.endswith('.graphica-style') or file_path.endswith('.json')):
            file_path += '.graphica-style'

        # 今の軸の欄の値はまだ all_plot_settings に入っていない
        if self.project.active_axis_index < len(self.project.all_plot_settings):
            self.project.all_plot_settings[self.project.active_axis_index] = self._gather_settings_from_ui()

        subplot_styles = [
            {k: v for k, v in settings.items() if k not in TEMPLATE_EXCLUDED_AXIS_SETTING_KEYS}
            for settings in self.project.all_plot_settings
        ]
        dataset_styles = [
            {attr: getattr(ds, attr) for attr in STYLE_ATTRS}
            for ds in self.project.datasets
        ]

        template_data = {
            'format_version': TEMPLATE_FORMAT_VERSION,
            'subplot_styles': subplot_styles,
            'dataset_styles': dataset_styles,
        }

        try:
            write_text_atomically(file_path, json.dumps(template_data, indent=4, ensure_ascii=False))
        except Exception as e:
            notify.warning(self, "保存エラー", f"テンプレートの保存中にエラーが発生しました:\n{e}")
            logger.exception("テンプレートの保存中にエラー")

    def _on_load_plot_template_with_content(self):
        self._on_load_plot_template(with_content=True)

    def _on_load_plot_template(self, *, with_content=False):
        """書式テンプレートを今のプロジェクトに当てる(Undo 1回で戻せる)。
        with_content なら、題・軸ラベル・範囲など、測定ごとに違う設定も当てる。

        新しい形式(format_version あり)は、保存した順にサブプロットとデータセットへ繰り返し当てる(数が違ってもよい)。
        古い .json(plot_settings だけ)は今の軸だけに当てる。
        """
        file_path, _ = dialog_dirs.get_open_file_name(
            self, dialog_dirs.TEMPLATE, "書式テンプレートを適用", "Graphica Style Template (*.graphica-style *.json)"
        )
        if not file_path:
            return

        try:
            if not self._apply_plot_template(read_style_template(file_path), with_content):
                notify.warning(self, "読込エラー", "有効な書式設定がファイルに含まれていません。")
            elif not with_content:
                self.statusBar().showMessage(tr("見た目だけを当てました。題・軸ラベル・範囲はそのままです。"), 6000)
        except Exception as e:
            notify.warning(self, "読込エラー", f"テンプレートの読み込み中にエラーが発生しました:\n{e}")
            logger.exception("テンプレートの読み込み中にエラー")

    def _apply_plot_template(self, template_data, with_content=False):
        """書式テンプレートの中身を今のプロジェクトに当てる。有効な書式が無ければ何もせず False。

        手動の適用(_on_load_plot_template)と、新しいタブへの既定のテンプレート(_apply_default_style_template)の共通の経路。
        """
        active = self.project.active_axis_index
        if active < len(self.project.all_plot_settings):
            # 今の軸の欄の値を失わないように
            self.project.all_plot_settings[active] = self._gather_settings_from_ui()

        axes_before = {index: dict(settings) for index, settings in enumerate(self.project.all_plot_settings)}
        record = self.panels['axis_settings'].record_axis_changes

        if 'format_version' not in template_data:
            # 古い形式: 今の軸だけ
            settings = template_data.get('plot_settings', {})
            if not settings:
                return False
            self._apply_settings_to_ui_controls({
                **self._gather_settings_from_ui(),
                **template_parts(settings, with_content, TEMPLATE_CONTENT_AXIS_SETTING_KEYS)})
            self.project.all_plot_settings[active] = self._gather_settings_from_ui()
            self.project.match_shared_directions(active)
            record(axes_before, "書式テンプレートの適用")
            self._update_plot_appearance()
            return True

        subplot_styles = template_data.get('subplot_styles') or []
        if not subplot_styles:
            return False

        for i, settings in enumerate(self.project.all_plot_settings):
            style = subplot_styles[i % len(subplot_styles)]
            merged = {**settings, **template_parts(style, with_content, TEMPLATE_CONTENT_AXIS_SETTING_KEYS)}
            self.project.all_plot_settings[i] = merged
        self.project.match_shared_directions()
        if active < len(self.project.all_plot_settings):
            self._apply_settings_to_ui_controls(self.project.all_plot_settings[active])

        dataset_styles = template_data.get('dataset_styles') or []
        dataset_changes = []
        if dataset_styles:
            for i, dataset in enumerate(self.project.datasets):
                old = {attr: getattr(dataset, attr) for attr in STYLE_ATTRS}
                _apply_dataset_style(dataset, dataset_styles[i % len(dataset_styles)], with_content)
                changed = {attr: getattr(dataset, attr) for attr in STYLE_ATTRS if getattr(dataset, attr) != old[attr]}
                if changed:
                    old, changed = as_new_bar(dataset, {attr: old[attr] for attr in changed}, changed)
                    for attr, value in changed.items():
                        setattr(dataset, attr, value)
                    dataset_changes.append((dataset, old, changed))

        record(axes_before, "書式テンプレートの適用", dataset_changes=dataset_changes)
        self.property_panel.update_ui_state()
        self._update_plot()
        return True

    def _apply_default_style_template(self):
        """環境設定の既定の書式テンプレートを、この新しいタブに当てる。

        データセットのスタイルは、このあと読み込むデータセットに順に当てる(_style_imported_dataset)。
        ファイルが無いか読めなければ、知らせるだけで何も当てない。
        """
        self._default_dataset_styles = []
        self._styled_import_count = 0
        file_path = app_settings.DEFAULT_STYLE_TEMPLATE.read(self.settings)
        if not file_path:
            return
        try:
            template_data = read_style_template(file_path)
        except (OSError, ValueError) as e:
            logger.warning("既定の書式テンプレートを読めませんでした: %s (%s)", file_path, e)
            self.statusBar().showMessage(tr("既定の書式テンプレートを読めませんでした: {path}").format(path=file_path), 8000)
            return
        if not self._apply_plot_template(template_data, app_settings.DEFAULT_STYLE_TEMPLATE_WITH_CONTENT.read(self.settings)):
            logger.warning("既定の書式テンプレートに有効な書式がありません: %s", file_path)
            return
        if 'format_version' in template_data:
            self._default_dataset_styles = list(template_data.get('dataset_styles') or [])

    def _style_imported_dataset(self, dataset):
        """読み込んだデータセットに、今のパレットの次の色を当て、既定の書式テンプレートがあればそのスタイルを
        読み込んだ順に繰り返し当てる(手動の適用と同じ順。テンプレートの色が優先)。"""
        # 何もしないと全部同じ既定の色になり、自動配色を押すまで見分けられない
        color_cycle = self.colors.active_color_cycle()
        if color_cycle:
            dataset.color = color_cycle[len(self.project.datasets) % len(color_cycle)]
        styles = getattr(self, '_default_dataset_styles', None)
        if not styles:
            return
        _apply_dataset_style(dataset, styles[self._styled_import_count % len(styles)],
                             app_settings.DEFAULT_STYLE_TEMPLATE_WITH_CONTENT.read(self.settings))
        self._styled_import_count += 1

    def _forget_default_style_template(self):
        """開いたプロジェクトには、そのプロジェクトの書式があるので、既定のテンプレートはもう当てない。"""
        self._default_dataset_styles = []

    def _on_export_settings(self):
        """app_settings.EXPORTED_SETTINGS のキーだけを JSON に書き出す(別の PC や研究室での共有用)。"""
        file_path, _ = dialog_dirs.get_save_file_name(
            self, dialog_dirs.OTHER, "設定・スタイルをエクスポート", "graphica_settings.json", "JSON Files (*.json)"
        )
        if not file_path:
            return
        if not file_path.endswith('.json'):
            file_path += '.json'

        exported = {setting.key: setting.read_for_export(self.settings) for setting in app_settings.EXPORTED_SETTINGS}

        payload = {'format_version': SETTINGS_EXPORT_FORMAT_VERSION, 'settings': exported}
        try:
            write_text_atomically(file_path, json.dumps(payload, indent=4, ensure_ascii=False))
            notify.information(self, "設定・スタイルをエクスポート", f"エクスポートしました:\n{file_path}")
        except Exception as e:
            notify.warning(self, "保存エラー", f"設定のエクスポート中にエラーが発生しました:\n{e}")
            logger.exception("設定のエクスポート中にエラー")

    def _on_import_settings(self):
        """書き出した JSON から app_settings.EXPORTED_SETTINGS のキーだけを QSettings に入れる(未知のキーは無視)。

        言語・ダークモード・パレットなどをその場で当て直すと影響が広いので、次の起動から効くと知らせる。
        """
        file_path, _ = dialog_dirs.get_open_file_name(
            self, dialog_dirs.OTHER, "設定・スタイルをインポート", "JSON Files (*.json)"
        )
        if not file_path:
            return

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                payload = json.load(f)
        except Exception as e:
            notify.warning(self, "設定・スタイルをインポート", f"ファイルの読み込みに失敗しました:\n{e}")
            logger.exception("設定のインポート中にエラー")
            return

        data = payload.get('settings') if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            # 手で書いた設定ファイルも読めるよう、settings キーが無くてもよい
            data = payload if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            notify.warning(self, "設定・スタイルをインポート", "対応していないファイル形式です。")
            return

        valid_keys = {setting.key for setting in app_settings.EXPORTED_SETTINGS}
        imported_count = 0
        for key, value in data.items():
            if key not in valid_keys:
                continue
            if key == app_settings.DISABLED_PLUGINS.key:
                # この PC で無効にしたものは残して足す(置き換えると、無効にしたはずのプラグインが次の起動で動き出す)
                names = [value] if isinstance(value, str) else value if isinstance(value, list) else []
                value = sorted(app_settings.disabled_plugin_names(self.settings) | {str(name) for name in names})
            self.settings.setValue(key, value)
            imported_count += 1

        if imported_count == 0:
            notify.information(self, "設定・スタイルをインポート", "インポート対象の設定が見つかりませんでした。")
            return

        notify.information(
            self, "設定・スタイルをインポート",
            f"{imported_count}件の設定を反映しました。\n"
            "表示言語など一部の設定は、次回起動時に反映されます。"
        )
