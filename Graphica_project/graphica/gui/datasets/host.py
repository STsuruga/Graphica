"""機能ごとのクラスが本体(PlotterApp の1タブ)に頼むことの窓口。"""
from contextlib import contextmanager

from graphica.core.axis_settings import axis_setting
from graphica.core.commands import SetAnnotationsCommand, SetColumnsCommand, SetMaskedRowsCommand


class DatasetHost:
    """機能ごとのクラスが PlotterApp の内部に直接触らないよう、使う操作だけをここに集める。"""

    def __init__(self, app):
        self._app = app

    @property
    def parent_widget(self):
        return self._app

    @property
    def undo_stack(self):
        return self._app.undo_stack

    @contextmanager
    def undo_macro(self, text, enabled=True):
        """中の操作を Undo 1回分にまとめる(enabled=False なら何もしない)。"""
        if enabled:
            self._app.undo_stack.beginMacro(text)
        try:
            yield
        finally:
            if enabled:
                self._app.undo_stack.endMacro()

    def current_dataset(self):
        return self._app.current_dataset()

    def add_derived_dataset(self, dataset, source, description):
        self.add_derived_datasets([dataset], source, description)

    def add_derived_datasets(self, datasets, source, description):
        """source と同じフォルダにデータセットを足して描き直す(Undo 1回で消える。今の選択は変えない)。"""
        source_item = self._app.dataset_tree_item(source)
        folder = source_item.parent() if source_item else None

        def add():
            for dataset in datasets:
                self._app.dataset_order.append(dataset, folder)
            self._app.redraw()

        self._app.push_dataset_additions(add, list(datasets), description)

    def add_annotation(self, axis_index, annotation, description):
        self._app.add_annotation(axis_index, annotation, description)

    def annotations(self, axis_index):
        """その軸の注釈(リストはコピー)。"""
        return list(axis_setting(self._app.project.all_plot_settings[axis_index], 'annotations'))

    def add_annotations_to_active_axis(self, annotations, description):
        """今の軸に注釈をまとめて足す(Undo 1回分)。"""
        project = self._app.project
        index = project.active_axis_index
        if index >= len(project.all_plot_settings):
            return
        old_annotations = self.annotations(index)
        self._app.undo_stack.push(SetAnnotationsCommand(
            project, index, old_annotations, old_annotations + list(annotations),
            self._app.redraw_appearance, description=description))

    def point_above(self, dataset, x, y, rise):
        """
        データの点が描かれている位置から、画面で軸の高さの rise 倍だけ上の点。注釈の座標(左の Y 軸)で返す。
        段に積んだ図・第2Y軸・対数の軸でも、その点のすぐ上になる。
        """
        canvas, index = self._app.canvas, dataset.subplot_target
        x, y = canvas.data_to_display(dataset, x, y)
        if not 0 <= index < len(canvas.all_axes):
            return float(x), float(y)
        ax = canvas.all_axes[index]
        own = (canvas.all_secondary_axes[index] if dataset.use_secondary_y else None) or ax
        for axes in (ax, own):
            axes.get_xlim(), axes.get_ylim()  # 自動の範囲が決まる前だと、変換が古いまま
        pixel_x, pixel_y = own.transData.transform((x, y))
        above = ax.transData.inverted().transform((pixel_x, pixel_y + rise * ax.bbox.height))
        return float(x), float(above[1])

    def selected_datasets(self):
        return self._app.selected_datasets()

    def target_folder_for_new_dataset(self):
        """ツリーで選ばれているのがフォルダならそのフォルダ(新しいデータセットの置き場所)、それ以外は None。"""
        return self._app.target_folder_for_new_dataset()

    def add_datasets_to_folder(self, datasets, folder, description):
        """まとめて足してから1回だけ描き直す(1件ずつ描き直すと件数分のフル再描画になる)。Undo 1回で消える。"""
        def add():
            for dataset in datasets:
                self._app.dataset_order.append(dataset, folder)
            self._app.redraw()

        self._app.push_dataset_additions(add, list(datasets), description)

    def axis_count(self):
        return len(self._app.project.all_plot_settings)

    def show_status(self, text, msecs=3000):
        self._app.statusBar().showMessage(text, msecs)

    def set_fit_button_enabled(self, enabled):
        # 計算の間に選択を外していたら、終わっても押せないままにする(選択でボタンを決める update_ui_state と同じ)
        self._app.fit_curve_button.setEnabled(enabled and bool(self.selected_datasets()))

    def set_multi_peak_fit_button_enabled(self, enabled):
        self._app.multi_peak_fit_button.setEnabled(enabled)

    def set_recalculate_button_enabled(self, enabled):
        self._app.inspector_target.recalculate_button.setEnabled(enabled)

    def pending_peak_guesses(self):
        """グラフ上のクリックで置いた多峰フィットの初期値(のコピー)。"""
        return list(self._app.pending_peak_guesses())

    def finish_peak_placement(self):
        """置いた初期値を消し、ピーク配置モードを抜ける。"""
        self._app.clear_pending_peak_guesses()
        if getattr(self._app, 'peak_placement_mode_enabled', False):
            self._app.peak_placement_action.setChecked(False)
            self._app.toggle_peak_placement_mode(False)

    def datasets(self):
        """タブの全データセット(リストはコピー)。"""
        return list(self._app.project.datasets)

    def add_dataset(self, dataset, parent_folder=None, select=True):
        """ツリーと描画に足す(Undo の対象にはしない)。"""
        return self._app.add_dataset(dataset, parent_folder, select=select)

    def add_dataset_with_undo(self, dataset, parent_folder=None, description="データセットの追加"):
        self._app.add_dataset_with_undo(dataset, parent_folder=parent_folder, description=description)

    def redraw(self):
        self._app.redraw()

    def deferred_redraw(self):
        """中で頼まれた描き直しを、抜けるときの1回にまとめる。"""
        return self._app.deferred_redraw()

    def batched_undo_group(self, text):
        """Undo 1回分にまとめ、描き直しも(Undo・Redo のときも)最後の1回にする。"""
        return self._app.batched_undo_group(text)

    def refresh_ui_state(self):
        """選択中のデータセットに合わせてパネルとメニューの状態を更新する。"""
        self._app.property_panel.update_ui_state()

    def active_color_cycle(self):
        return self._app.colors.active_color_cycle()

    @property
    def project(self):
        """文書全体。読むためだけに使う(書き換えは host の操作を通す)。"""
        return self._app.project

    @property
    def settings(self):
        """アプリ全体の設定(QSettings)。"""
        return self._app.settings

    def push_masked_rows(self, dataset, old_masked, new_masked, description):
        """行のマスクの変更を Undo できる形で積む。積んだときも Undo/Redo でも描き直し、統計値も合わせる。"""
        self._app.undo_stack.push(SetMaskedRowsCommand(
            dataset, old_masked, new_masked, description=description,
            on_applied=self._app.property_panel.on_data_structure_changed))

    def columns_command(self, dataset, columns, description):
        """列({列名: 値})を書き込むコマンド。積むまでは何も変わらない。書き込めない値なら例外になる。"""
        return SetColumnsCommand(dataset, columns, description,
                                 on_applied=self._app.property_panel.on_data_structure_changed)

    def push_property_change(self, dataset, old_values, new_values, description, skip_if_unchanged=True):
        """データセットの属性の変更を Undo できる形で積む(skip_if_unchanged なら変化が無いときは何もしない)。"""
        self._app.push_dataset_property_command(dataset, old_values, new_values, description,
                                                skip_if_unchanged=skip_if_unchanged)

    def remove_datasets(self, datasets, description=None):
        """確認なしで Undo できる形で消す。"""
        items = [item for dataset in datasets
                 if (item := self._app.dataset_tree_item(dataset)) is not None]
        self._app.remove_dataset_items_with_undo(items, description=description)

    def sibling_tabs(self):
        """ほかのタブの (タブの見出し, そのタブの DatasetHost)。タブの窓に入っていなければ空。"""
        from graphica.gui.main_app_window import MainAppWindow  # main_app_window がこのパッケージを読み込むので遅らせる
        top = self._app.window()
        if not isinstance(top, MainAppWindow):
            return []
        tabs = top.tab_widget
        return [(tabs.tabText(i), tabs.widget(i).dataset_host)
                for i in range(tabs.count()) if tabs.widget(i) is not self._app]
