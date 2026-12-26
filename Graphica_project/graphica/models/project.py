import copy
import hashlib
import json
import os
import logging
import uuid

from PySide6.QtCore import QObject, Signal

from graphica.core.atomic_write import write_text_atomically
from graphica.core.axis_settings import axis_inverted, axis_setting
from graphica.core.dataset import Dataset
from graphica.core.json_utils import GraphicaJSONEncoder, to_plain_json

logger = logging.getLogger(__name__)

# 保存は .gra。.graphica(以前の拡張子)も中身は同じ JSON なので読み書きできる
PROJECT_FILE_EXTENSION = '.gra'
PROJECT_FILE_EXTENSIONS = ('.gra', '.graphica')
LEGACY_PICKLE_EXTENSION = '.pkl'


# format_version が無いファイルは 0。構造を変えたら上げて、前の版からの変換を _MIGRATIONS に足す
CURRENT_FORMAT_VERSION = 1


def _migrate_v0_to_v1(data):
    """0 から 1 は format_version を足しただけで、構造は同じ。"""
    return data


# from_version -> (from_version + 1) の形にする関数
_MIGRATIONS = {
    0: _migrate_v0_to_v1,
}


def _migrate_project_data(data):
    """CURRENT_FORMAT_VERSION まで順に変換する。新しい版のファイルはエラーにする(黙って半分だけ読まない)。"""
    version = data.get('format_version', 0)
    if version > CURRENT_FORMAT_VERSION:
        raise ProjectTooNewError(
            f"このプロジェクトファイルはバージョン{version}で保存されていますが、"
            f"このアプリケーションが対応しているのはバージョン{CURRENT_FORMAT_VERSION}までです。"
            "アプリケーションを最新版に更新してください。"
        )
    while version < CURRENT_FORMAT_VERSION:
        migrate = _MIGRATIONS.get(version)
        if migrate is None:
            raise ValueError(f"バージョン{version}からの移行手順が見つかりません。")
        data = migrate(data)
        version += 1
    return data


class ProjectTooNewError(ValueError):
    """このアプリより新しい版で保存されたファイル。"""


class ProjectModel(QObject):
    """1つの文書(データセット、軸ごとの設定、レイアウト)。

    既存の変更箇所は PlotterApp._update_plot() を直接呼ぶ。changed は、そのメソッドを知らない新しい経路が
    再描画を頼むためのもので、今は誰も発行しない。
    """

    changed = Signal()

    def __init__(self):
        super().__init__()
        # 最後に保存・読み込みしたパス(オートセーブでも変わる。上書き保存先は PlotterApp._current_project_path)
        self.current_filepath = ""

        self.datasets = []
        # {'name', 'children': [...]} の入れ子。子はフォルダか {'dataset': Dataset}。name='' のルートは表示しない
        self.dataset_group_tree = {'name': '', 'children': []}
        self.all_plot_settings = []     # 軸ごとの設定(core/axis_settings.py)
        self.active_axis_index = 0

        self.layout_rows = 1
        self.layout_cols = 1
        # 'grid' か 'free'。'free' では all_plot_settings の数がサブプロットの数で、各設定の
        # 'free_rect' に (left, bottom, width, height) を 0〜1 で持つ
        self.layout_mode = 'grid'

        # (a)(b)(c)… は描くときに並びから決めるので、文字は保存しない
        self.panel_labels_enabled = False

        # 全部のサブプロットの軸を束ね、内側の目盛りラベルを隠す。グリッドのときだけ
        self.share_x_axis = False
        self.share_y_axis = False

        # プラグイン名 -> JSON にできる値(PluginContext.set_project_data)。入っていないプラグインの分も消さずに持ち回る
        self.plugin_data = {}

    def notify_changed(self):
        self.changed.emit()

    def shared_axes(self):
        """全部のサブプロットで束ねて描く軸('x'・'y')。"""
        if self.layout_mode == 'free':
            return ()
        return tuple(key for key, shared in (('x', self.share_x_axis), ('y', self.share_y_axis)) if shared)

    def match_shared_directions(self, leader=-1):
        """束ねた軸の向きを、leader 番目のサブプロットにそろえる。変えた {番号: 元の設定} を返す。

        束ねた軸の向きは1つなので、違う設定が残っていると、最後に描いたサブプロットのものになってしまう。
        """
        settings_list, replaced = self.all_plot_settings, {}
        for axis_key in self.shared_axes() if settings_list else ():
            inverted = axis_inverted(settings_list[leader], axis_key)
            for index, settings in enumerate(settings_list):
                if axis_inverted(settings, axis_key) != inverted:
                    replaced.setdefault(index, settings)
                    key = f'{axis_key}_invert'
                    settings_list[index] = {**settings, key: not axis_setting(settings, key)}
        return replaced

    def settle_layout(self):
        """読み込んだ直後に、画面を作らずに描けるよう、軸の設定の数と束ねた軸の向きをそろえる。

        窓で開いたとき(gui/project_files.py の _show_replaced_project)と同じ結果にすること。
        """
        settings_list = self.all_plot_settings
        if self.active_axis_index >= len(settings_list):
            self.active_axis_index = 0
        total = self.layout_rows * self.layout_cols
        if self.layout_mode != 'free' and total > 0 and max(len(settings_list), 1) != total:
            # 足りない分は、編集中だった軸の設定で補う。データに付いているものは引き継がない
            fresh = settings_list[self.active_axis_index] if settings_list else {}
            fresh = {**fresh, 'annotations': [], 'legend_order': [], 'waterfall_gaps': []}
            missing = max(total - len(settings_list), 0)
            self.all_plot_settings = settings_list[:total] + [copy.deepcopy(fresh) for _ in range(missing)]
            for dataset in self.datasets:
                dataset.subplot_target = min(dataset.subplot_target, total - 1)
            if self.active_axis_index >= total:
                self.active_axis_index = 0
        self.match_shared_directions()

    def save_project(self, filepath):
        """JSON で保存する(開いてもコードが実行されない)。拡張子は .gra か .graphica。"""
        ext = os.path.splitext(filepath)[1].lower()
        if ext not in PROJECT_FILE_EXTENSIONS:
            raise ValueError(f"サポートされていない拡張子です: {ext}")
        self._save_project_json(filepath)
        self.current_filepath = filepath

    def write_copy(self, filepath):
        """今の中身を filepath にも書く。保存したことにはしない(current_filepath を変えない)。"""
        self._save_project_json(filepath)

    def load_project(self, filepath):
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"ファイルが見つかりません: {filepath}")

        ext = os.path.splitext(filepath)[1].lower()
        if ext == LEGACY_PICKLE_EXTENSION:
            raise ValueError("旧形式(.pkl)のプロジェクトには対応していません。")
        if ext not in PROJECT_FILE_EXTENSIONS:
            raise ValueError(f"サポートされていない拡張子です: {ext}")
        self._load_project_json(filepath)
        self.current_filepath = filepath

    @staticmethod
    def _tree_to_json(node):
        """Dataset の参照を dataset_id の文字列にする(JSON にするため)。"""
        if 'dataset' in node:
            return {'dataset_id': node['dataset'].dataset_id}
        return {
            'name': node.get('name', ''),
            'children': [ProjectModel._tree_to_json(child) for child in node.get('children', [])],
        }

    @staticmethod
    def _tree_from_json(node, dataset_map):
        """_tree_to_json() の逆。見つからない ID は警告して除く(壊れたファイルでも読めるように)。

        dataset_map は ID -> まだ並びに置いていないデータセットの列。同じ ID の系列があれば(複製が ID まで写していた
        ころのファイル)、出てきた順に1本ずつ割り当てる。
        """
        if 'dataset_id' in node:
            candidates = dataset_map.get(node['dataset_id'])
            ds = candidates.pop(0) if candidates else None
            if ds is None:
                logger.warning(
                    "dataset_group_tree内に存在しないdataset_idがあるため、"
                    "このリーフをスキップします: %s", node['dataset_id']
                )
                return None
            return {'dataset': ds}

        children = []
        for child in node.get('children', []):
            converted = ProjectModel._tree_from_json(child, dataset_map)
            if converted is not None:
                children.append(converted)
        return {'name': node.get('name', ''), 'children': children}

    def _make_dataset_ids_unique(self):
        """同じ ID の2本目以降に新しい ID を振る(並びを決めてから。統計値ラベルなどの参照は1本目を指したまま)。"""
        seen = set()
        for ds in self.datasets:
            if ds.dataset_id in seen:
                logger.warning("同じ dataset_id のデータセットがあったため、新しい ID を振りました: %s", ds.name)
                ds.dataset_id = uuid.uuid4().hex
            seen.add(ds.dataset_id)

    def content_fingerprint(self):
        """保存すると書き出される内容のハッシュ(未保存の変更の判定)。

        Undo の clean 状態では判定しない(軸の設定・列の計算・フォルダ操作は Undo の対象外)。
        呼ぶ前に UI にしか無い状態を反映しておくこと(PlotterApp._sync_project_from_ui)。
        """
        payload = self._json_payload()
        # 編集対象のサブプロットを切り替えただけで保存の確認が出ないように
        payload.pop('active_axis_index', None)
        text = json.dumps(payload, cls=GraphicaJSONEncoder, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(text.encode('utf-8')).hexdigest()

    def snapshot(self):
        """今の中身の、何も共有しない写し(load_snapshot に渡す)。

        保存して開き直すのと同じ変換を通す。データの表だけは、大きいと JSON にするのに何十秒もかかるので、そのまま写す。
        """
        payload = self._json_payload(dataset_to_dict=Dataset._settings_to_dict)
        return to_plain_json(payload), [ds.df.copy() for ds in self.datasets]

    def load_snapshot(self, snapshot):
        """snapshot() の中身にする。ファイルとは対応しない。"""
        data, tables = snapshot
        self._load_project_data(data, tables)
        self.current_filepath = ""

    def _json_payload(self, dataset_to_dict=Dataset.to_dict):
        """.graphica に書き出す辞書(保存・snapshot・content_fingerprint で共有)。"""
        payload = {
            'format_version': CURRENT_FORMAT_VERSION,
            'datasets': [dataset_to_dict(ds) for ds in self.datasets],
            'dataset_group_tree': self._tree_to_json(self.dataset_group_tree),
            'all_plot_settings': self.all_plot_settings,
            'active_axis_index': self.active_axis_index,
            'layout_rows': self.layout_rows,
            'layout_cols': self.layout_cols,
            'layout_mode': self.layout_mode,
            'panel_labels_enabled': self.panel_labels_enabled,
            'share_x_axis': self.share_x_axis,
            'share_y_axis': self.share_y_axis,
        }
        # 使っていないプロジェクトのファイルは今までと同じ中身にする
        if self.plugin_data:
            payload['plugin_data'] = self.plugin_data
        return payload

    def _save_project_json(self, filepath):
        # 名前に日本語が多いので \uXXXX にせず読める形で残す
        text = json.dumps(self._json_payload(), cls=GraphicaJSONEncoder, indent=2, ensure_ascii=False)
        write_text_atomically(filepath, text)

    def _load_project_json(self, filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
        self._load_project_data(_migrate_project_data(data))

    def _load_project_data(self, data, tables=None):
        """data は _json_payload() の形。tables があれば、データセットの表は data でなくそこから取る。"""
        self.datasets = [Dataset.from_dict(d) for d in data.get('datasets', [])]
        if tables is not None:
            for ds, table in zip(self.datasets, tables, strict=True):
                ds.df = table
        dataset_map = {}
        for ds in self.datasets:
            dataset_map.setdefault(ds.dataset_id, []).append(ds)

        tree_data = data.get('dataset_group_tree')
        if tree_data:
            self.dataset_group_tree = self._tree_from_json(tree_data, dataset_map)
        else:
            # キーが無ければ、.pkl と同じく全部をルートに置く
            self.dataset_group_tree = {
                'name': '', 'children': [{'dataset': ds} for ds in self.datasets]
            }
        self._make_dataset_ids_unique()

        self.all_plot_settings = data.get('all_plot_settings', [])
        self.active_axis_index = data.get('active_axis_index', 0)
        self.layout_rows = data.get('layout_rows', 1)
        self.layout_cols = data.get('layout_cols', 1)
        self.layout_mode = data.get('layout_mode', 'grid')
        self.panel_labels_enabled = data.get('panel_labels_enabled', False)
        self.share_x_axis = data.get('share_x_axis', False)
        self.share_y_axis = data.get('share_y_axis', False)
        plugin_data = data.get('plugin_data', {})
        if not isinstance(plugin_data, dict):
            logger.warning("plugin_data の形が不正なため、プラグインのデータを読み飛ばします")
            plugin_data = {}
        self.plugin_data = plugin_data
