"""
プラグイン作者向けのテスト用の偽物。本体(Qt・QApplication)を起動せずにテストできる。

    api = FakeGraphicaPluginAPI()
    my_plugin.register(api)
    ctx = FakePluginContext(datasets=[ds])
    api.menu_actions[0].callback(ctx)
    assert ctx.messages == [("info", "My Plugin", "3 点")]

FakeGraphicaPluginAPI は本物の GraphicaPluginAPI と同じ公開メソッドを持ち、本物が拒む
重複登録は同じく ValueError にする(偽物だけ通るとテストが通っても本体で失敗する)。
tests/test_plugin_api_contract.py が両者のシグネチャの一致を確かめている。
"""
import copy
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager

from graphica.core.color_palettes import BUILTIN_PALETTES, default_color_cycle, known_palette_names, normalize_palettes
from graphica.core.json_utils import to_plain_json
from graphica.core.named_colors import add_named_color
from graphica.core.plugin_context import PluginContext
from graphica.core.plugin_types import PluginMenuAction
from typing import TYPE_CHECKING, Any, Callable
if TYPE_CHECKING:
    from graphica.core.dataset import Dataset


class FakeGraphicaPluginAPI:
    """
    登録内容を記録するだけの GraphicaPluginAPI。

    Attributes:
        menu_actions (list[PluginMenuAction]): 本物と同じ形。callback に FakePluginContext を渡して試せる。
        panels (dict): 名前 -> {"widget_factory", "area"}。
        そのほか fit_functions / importers / exporters / processors / analyzers / plot_types /
        render_backends は、名前(または拡張子)をキーにした登録内容の辞書。
    """

    def __init__(self, plugin_name: str = "test_plugin") -> None:
        self.plugin_name = plugin_name
        self.fit_functions: dict[str, dict[str, Any]] = {}
        self.menu_actions: list[PluginMenuAction] = []
        self.importers: dict[str, dict[str, Any]] = {}
        self.exporters: dict[str, dict[str, Any]] = {}
        self.processors: dict[str, dict[str, Any]] = {}
        self.analyzers: dict[str, dict[str, Any]] = {}
        self.panels: dict[str, dict[str, Any]] = {}
        self.plot_types: dict[str, dict[str, Any]] = {}
        self.render_backends: dict[str, Any] = {}

    def register_fit_function(self, name: str, func: Callable[..., Any], param_names: list[str],
                              p0: list[float] | Callable[..., Any] | None = None) -> None:
        if name in self.fit_functions:
            raise ValueError(f"フィット関数 '{name}' は既に登録されています。")
        self.fit_functions[name] = {"func": func, "param_names": param_names, "p0": p0}

    def register_menu_action(self, text: str, callback: Callable[..., Any], shortcut: str | None = None) -> None:
        self.menu_actions.append(PluginMenuAction(
            text=text, callback=callback, shortcut=shortcut, plugin_name=self.plugin_name,
        ))

    def register_importer(self, extensions: list[str], loader: Callable[[str], Any], *, name: str | None = None,
                          priority: int = 0) -> None:
        # 本物は拡張子ごとに複数を優先度順で持つが、使える拡張子を確かめる用途にはこれで足りる。
        for ext in extensions:
            ext = ext.lower()
            if not ext.startswith('.'):
                ext = '.' + ext
            self.importers[ext] = {"loader": loader, "name": name, "priority": priority}

    def register_exporter(self, format_name: str, extension: str, writer: Callable[[Any, str], Any], *,
                          name: str | None = None) -> None:
        self.exporters[format_name.lower()] = {"extension": extension, "writer": writer, "name": name}

    def register_processor(self, name: str, fn: Callable[[Any, dict[str, Any]], Any], *, category: str = "general",
                           param_schema: list[dict[str, Any]] | None = None) -> None:
        if name in self.processors:
            raise ValueError(f"データ処理 '{name}' は既に登録されています。")
        self.processors[name] = {"fn": fn, "category": category, "param_schema": list(param_schema or [])}

    def register_analyzer(self, name: str, fn: Callable[[Any, dict[str, Any]], Any], *, output_kind: str = "table",
                          param_schema: list[dict[str, Any]] | None = None) -> None:
        if name in self.analyzers:
            raise ValueError(f"解析 '{name}' は既に登録されています。")
        self.analyzers[name] = {"fn": fn, "output_kind": output_kind, "param_schema": list(param_schema or [])}

    def register_panel(self, name: str, widget_factory: Callable[..., Any], *, area: str = "right") -> None:
        if name in self.panels:
            raise ValueError(f"パネル '{name}' は既に登録されています。")
        self.panels[name] = {"widget_factory": widget_factory, "area": area}

    def register_plot_type(self, type_name: str, drawer: Callable[..., Any], *, requires_2d: bool = False) -> None:
        if type_name in self.plot_types:
            raise ValueError(f"プロット種別 '{type_name}' は既に登録されています。")
        self.plot_types[type_name] = {"drawer": drawer, "requires_2d": requires_2d}

    def register_render_backend(self, name: str, backend: Any) -> None:
        if name in self.render_backends:
            raise ValueError(f"描画バックエンド '{name}' は既に登録されています。")
        self.render_backends[name] = {"backend": backend}


class FakePluginContext(PluginContext):
    """
    メモリ上だけで動く PluginContext。本物と同じ検証をし、行った操作を記録する。

    Args:
        datasets (list[Dataset] | None): タブにあるデータセット。
        current (Dataset | None): 選ばれているデータセット。
        selected (list[Dataset] | None): 選択中のデータセット。省略時は current だけ。
        plugin_name (str): show_message の既定のタイトル。
        data_dir (str | None): 省略時は一時フォルダを作る。
        named_colors (list[dict] | None) / color_palettes (dict | None) / color_cycle (list[str] | None):
            色の初期値。
        project_data (Any): 開いているプロジェクトに入っている、このプラグインのデータ。
        subplots (int): サブプロットの数。

    Attributes:
        messages (list[tuple]): 表示したメッセージ ("info" または "error", タイトル, 本文)。
        undo_descriptions (list[str]): Undo 履歴に積まれた操作の説明。undo_group の中の変更は、
            そのグループの説明1つにまとまる(本体と同じく、何も変えなかったグループは積まない)。
        redraw_count (int): redraw() が呼ばれた回数。
        x_axis_inverted (list[bool]): サブプロットごとの X 軸の向き。True なら右ほど小さい。
        active_palette_name (str | None): set_active_color_palette() で選んだパレット名。
    """

    def __init__(self, datasets: "list[Dataset] | None" = None, current: "Dataset | None" = None,
                 selected: "list[Dataset] | None" = None, plugin_name: str = "test_plugin",
                 data_dir: str | None = None, named_colors: list[dict[str, str]] | None = None,
                 color_palettes: dict[str, list[str]] | None = None, color_cycle: list[str] | None = None,
                 project_data: Any = None, subplots: int = 1) -> None:
        self._datasets = list(datasets or [])
        self._current = current
        self._selected = list(selected) if selected is not None else ([current] if current else [])
        self._plugin_name = plugin_name
        self._data_dir = data_dir
        self._named_colors = [dict(e) for e in (named_colors or [])]
        self._palettes = normalize_palettes(color_palettes or {})
        self._color_cycle = list(color_cycle or ["#1f77b4", "#ff7f0e", "#2ca02c"])
        self._datasets_changed_callbacks: list[Callable[[], Any]] = []
        self._selection_changed_callbacks: list[Callable[[Dataset | None], Any]] = []
        self._project_data = to_plain_json(project_data)
        self._project_saving_callbacks: list[Callable[[], Any]] = []
        self._project_loaded_callbacks: list[Callable[[], Any]] = []
        self.messages: list[tuple[str, str, str]] = []  # ("info" / "error", タイトル, 本文)
        self.undo_descriptions: list[str | None] = []
        self.redraw_count = 0
        self.x_axis_inverted = [False] * subplots
        self.active_palette_name: str | None = None
        self._undo_group: dict[str, Any] | None = None

    def datasets(self) -> "list[Dataset]":
        return list(self._datasets)

    def current_dataset(self) -> "Dataset | None":
        return self._current

    def selected_datasets(self) -> "list[Dataset]":
        return list(self._selected)

    def add_dataset(self, dataset: "Dataset", description: str | None = None) -> None:
        self._datasets.append(dataset)
        self._record_undo(description or f"[{self._plugin_name}] データセットの追加")
        self.fire_datasets_changed()

    def set_dataset_properties(self, dataset: "Dataset", values: dict[str, Any], description: str | None = None) -> None:
        unknown = sorted(k for k in values if not hasattr(dataset, k))
        if unknown:
            raise AttributeError(f"Dataset に無い属性です: {', '.join(unknown)}")
        for key, value in values.items():
            setattr(dataset, key, value)
        self._record_undo(description or f"[{self._plugin_name}] プロパティの変更")
        self.fire_datasets_changed()

    def set_x_axis_inverted(self, inverted: bool, subplot: int = 0, description: str | None = None) -> None:
        if isinstance(subplot, bool) or not isinstance(subplot, int) or not 0 <= subplot < len(self.x_axis_inverted):
            raise ValueError(f"サブプロット {subplot} はありません(0〜{len(self.x_axis_inverted) - 1})。")
        if self.x_axis_inverted[subplot] == bool(inverted):
            return
        self.x_axis_inverted[subplot] = bool(inverted)
        self._record_undo(description or f"[{self._plugin_name}] X 軸の向き")

    def _record_undo(self, description: str) -> None:
        group = self._undo_group
        if group is None:
            self.undo_descriptions.append(description)
        elif not group["started"]:
            self.undo_descriptions.append(group["description"])
            group["started"] = True

    @contextmanager
    def undo_group(self, description: str) -> Iterator[None]:
        outermost = self._undo_group is None
        if outermost:
            self._undo_group = {"description": description, "started": False}
        try:
            yield
        finally:
            if outermost:
                self._undo_group = None

    def redraw(self) -> None:
        self.redraw_count += 1

    def on_datasets_changed(self, callback: Callable[[], Any]) -> None:
        self._datasets_changed_callbacks.append(callback)

    def on_selection_changed(self, callback: Callable[["Dataset | None"], Any]) -> None:
        self._selection_changed_callbacks.append(callback)

    def fire_datasets_changed(self) -> None:
        """テスト用: データセットが変わったときの通知を送る。"""
        for callback in list(self._datasets_changed_callbacks):
            callback()

    def select(self, dataset: "Dataset | None") -> None:
        """テスト用: データセット一覧で dataset を選んだことにし、通知を送る。"""
        self._current = dataset
        self._selected = [dataset] if dataset is not None else []
        for callback in list(self._selection_changed_callbacks):
            callback(dataset)

    def project_data(self) -> Any:
        return copy.deepcopy(self._project_data)

    def set_project_data(self, data: Any) -> None:
        self._project_data = to_plain_json(data)

    def on_project_saving(self, callback: Callable[[], Any]) -> None:
        self._project_saving_callbacks.append(callback)

    def on_project_loaded(self, callback: Callable[[], Any]) -> None:
        self._project_loaded_callbacks.append(callback)

    def save_project(self) -> Any:
        """テスト用: 保存の直前の通知を送り、ファイルに書かれるこのプラグインのデータを返す。"""
        for callback in list(self._project_saving_callbacks):
            callback()
        return self.project_data()

    def load_project(self, project_data: Any = None, datasets: "list[Dataset] | None" = None) -> None:
        """テスト用: 別のプロジェクトを開いたことにし、通知を送る。"""
        self._project_data = to_plain_json(project_data)
        self._datasets = list(datasets or [])
        self._current = None
        self._selected = []
        for callback in list(self._project_loaded_callbacks):
            callback()

    @property
    def parent_widget(self) -> Any:
        return None

    def show_message(self, text: str, title: str | None = None) -> None:
        self.messages.append(("info", title or self._plugin_name, text))

    def show_error(self, text: str, title: str | None = None) -> None:
        self.messages.append(("error", title or self._plugin_name, text))

    @property
    def data_dir(self) -> str:
        if self._data_dir is None:
            self._data_dir = tempfile.mkdtemp(prefix=f"graphica_{self._plugin_name}_")
        return self._data_dir

    def named_colors(self) -> list[dict[str, str]]:
        return [dict(e) for e in self._named_colors]

    def set_named_colors(self, entries: list[dict[str, str]]) -> None:
        validated: list[dict[str, str]] = []
        for entry in entries:
            validated = add_named_color(validated, entry.get("name"), entry.get("color"))
        self._named_colors = validated

    def color_palettes(self) -> dict[str, list[str]]:
        return {name: list(colors) for name, colors in self._palettes.items()}

    def set_color_palettes(self, palettes: dict[str, list[str]]) -> None:
        self._palettes = normalize_palettes(palettes)

    def active_color_cycle(self) -> list[str]:
        return list(self._color_cycle)

    def set_active_color_palette(self, name: str) -> None:
        if name not in known_palette_names(self._palettes):
            raise ValueError(f"配色パレット「{name}」はありません。")
        self.active_palette_name = name
        colors = BUILTIN_PALETTES.get(name) or self._palettes.get(name)
        self._color_cycle = list(colors) if colors else default_color_cycle()
