"""データが無いタブの見せ方: グラフの上の案内(start_screen.py)と、左・右・下のパネルの短い案内の出し入れ。

見せ方だけを変え、プロジェクト・未保存の印・Undo には触らない。
"""
import json

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from graphica.core.axis_settings import AXIS_SETTING_DEFAULTS, axis_setting
from graphica.core.i18n import tr
from graphica.core.json_utils import GraphicaJSONEncoder
from graphica.core.label_utils import infer_axis_label_from_column_name
from graphica.gui import data_import_flow, motion
from graphica.gui.shell.icons import themed_icon
from graphica.gui.shell.start_screen import StartScreen

# データが無ければ何も変わらない設定。残っていても、整えたことにはしない
_NEEDS_DATA_KEYS = frozenset({'legend_order', 'waterfall_gaps'})


class EmptyNote(QWidget):
    """絵と短い文。中身が無い場所の真ん中に出す。"""

    def __init__(self, icon_name, text, icon_size=32, parent=None):
        super().__init__(parent)
        self.setObjectName("empty_note")
        self._icon_name = icon_name
        self._icon_size = icon_size
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 12)
        layout.setSpacing(8)
        self._icon_label = QLabel()
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text_label = QLabel(text)
        self.text_label.setObjectName("empty_note_text")
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text_label.setWordWrap(True)
        layout.addStretch(1)
        layout.addWidget(self._icon_label)
        layout.addWidget(self.text_label)
        layout.addStretch(1)
        self.refresh_icon()

    def refresh_icon(self):
        size = self._icon_size
        self._icon_label.setPixmap(themed_icon(self._icon_name, size=size, token="text_muted").pixmap(size, size))


class EmptyState:
    def __init__(self, app):
        self._app = app
        self._blank_look = None
        # 案内の代わりに空の枠を見せると決めた文書(document_id)
        self._frame_wanted_in = None
        # 読み込んだときに列名から入った軸ラベル(データを全部消しても残る)を、利用者が整えたものと見分ける
        self._seen_columns = set()

        self.screen = StartScreen(app.ui.plot_container, app.settings)
        self.screen.open_requested.connect(lambda: data_import_flow.on_open_files(app))
        self.screen.sample_requested.connect(lambda: app._load_sample_data())
        self.screen.recent_requested.connect(lambda path: app._on_open_recent_file(path))
        self.screen.empty_graph_requested.connect(self.start_with_empty_graph)

        self.list_note = EmptyNote("database", tr("まだデータがありません"))
        app.dataset_page.set_empty_note(self.list_note)
        self.property_note = EmptyNote("palette", tr("データを読み込むと、色や線をここで変えられます"))
        self.property_note.setMinimumHeight(260)
        app.ui.properties_groupbox.parentWidget().layout().insertWidget(0, self.property_note)
        self.bottom_note = EmptyNote("table", tr("データを読み込むと、表や解析の結果がここに出ます"), icon_size=24)
        app.bottom_panel.set_empty_note(self.bottom_note)

        # フォルダだけを足したときは描き直しが来ない。ドラッグでの並べ替えは「取り出して入れ直す」ので、
        # 減った知らせの場で一覧を隠すと、入れ直す前に一覧が消える
        self._list_timer = QTimer(app)
        self._list_timer.setSingleShot(True)
        self._list_timer.timeout.connect(self._refresh_list)
        model = app.ui.dataset_list_widget.model()
        model.rowsInserted.connect(lambda *_args: self._refresh_list())
        for signal in (model.rowsRemoved, model.modelReset):
            signal.connect(lambda *_args: self._list_timer.start(0))

    def remember_blank(self):
        """新しいタブの設定ができた後に呼ぶ。これと同じ間は、まだ何も整えていないとみなす。"""
        self._blank_look = self._look()
        self.refresh_recent()
        self.refresh()

    def refresh(self):
        """描き直しのたびに呼ばれる。"""
        if self._blank_look is None:
            return
        app = self._app
        datasets = app.project.datasets
        if datasets:
            self._frame_wanted_in = None
            for dataset in datasets:
                self._seen_columns.update((dataset.x_col_name, dataset.y_col_name))
        elif self._look() != self._blank_look:
            # 整えている途中で最初の値に戻しても、案内に入れ替えない
            self._frame_wanted_in = app.document_id
        self._show_screen(not datasets and self._frame_wanted_in != app.document_id)

        self._refresh_list()
        app.dataset_page.stats_box.setVisible(bool(datasets))
        self.property_note.setVisible(not datasets)
        app.inspector_target.setVisible(bool(datasets))
        app.ui.properties_groupbox.setVisible(bool(datasets))
        was_collapsed = app.bottom_panel.is_collapsed()
        app.bottom_panel.set_empty(not datasets)
        if app.bottom_panel.is_collapsed() != was_collapsed:
            app.canvas.skip_pending_relayout()

    def start_with_empty_graph(self):
        self._frame_wanted_in = self._app.document_id
        self.refresh()
        # プロパティのタブはデータが無いと案内だけなので、先に整えられる軸の設定を出す
        self._app.inspector.show_page("axes")

    def refresh_recent(self):
        self.screen.set_recent_files(self._app._get_recent_files())

    def refresh_icons(self):
        self.screen.refresh_icons()
        for note in (self.list_note, self.property_note, self.bottom_note):
            note.refresh_icon()

    def _show_screen(self, visible):
        screen = self.screen
        if visible == (not screen.isHidden()):
            return
        card = self._app.ui.plot_container
        before = motion.grab(card)
        if visible:
            # 履歴は別のタブで変わっていることがある
            self.refresh_recent()
        screen.setVisible(visible)
        if visible:
            screen.raise_()
        motion.crossfade(card, before)

    def _refresh_list(self):
        if self._blank_look is None:
            return
        has_items = self._app.ui.dataset_list_widget.topLevelItemCount() > 0
        self._app.ui.dataset_list_widget.setVisible(has_items)
        self.list_note.setVisible(not has_items)

    def _look(self):
        """今の軸・書式・配置を、比べられる形にしたもの。"""
        project = self._app.project
        labels = {infer_axis_label_from_column_name(name) for name in self._seen_columns}
        axes = [self._axis_look(settings, labels) for settings in project.all_plot_settings]
        layout = [project.layout_mode, project.panel_labels_enabled, project.share_x_axis, project.share_y_axis]
        return json.dumps([axes, layout], cls=GraphicaJSONEncoder, sort_keys=True, ensure_ascii=False)

    @staticmethod
    def _axis_look(settings, labels_from_data):
        look = {key: axis_setting(settings, key) for key in AXIS_SETTING_DEFAULTS if key not in _NEEDS_DATA_KEYS}
        for axis in ('x', 'y', 'y2'):
            if look[f'{axis}_autoscale']:
                # 自動のときの欄の数字は、表示していた範囲の控え
                del look[f'{axis}_min'], look[f'{axis}_max']
        for key in ('x_label', 'y_label'):
            if look[key] in labels_from_data:
                look[key] = ''
        return look
