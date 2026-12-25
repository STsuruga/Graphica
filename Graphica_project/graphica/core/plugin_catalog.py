"""入れているプラグインの一覧(左の「プラグイン」のページの中身)。Qt に依存しない。

登録されたもの(メニュー項目・パネル・データ処理など)をプラグインごとにまとめ、起動した後にフォルダや設定が
変わったかを調べる。変わったかどうかは、変えた画面(環境設定・更新・この一覧)に関係なく、今のフォルダと設定を
読み込んだときの記録と比べて決める。
"""
import os
import re
from dataclasses import dataclass, field
from typing import Any

from graphica.core.plugin_api import GraphicaPluginAPI
from graphica.core.plugin_manifest import (
    PLUGIN_API_VERSION, is_compatible_api_version, manifest_icon_path, manifest_mtime, parse_api_version,
    read_manifest_loosely,
)
from graphica.core.plugin_types import (
    PluginAnalyzer, PluginMenuAction, PluginPanel, PluginProcessor, PluginRegistrationError,
)
from graphica.core.plugin_updates import plugin_page_url

LOADED = "loaded"
FAILED = "failed"
DISABLED = "disabled"
NEW = "new"  # 起動した後に入れた(次の起動で初めて読み込む)

_MAX_TEXT_LENGTH = 300
_TRACKING_NUMBER = re.compile(r"\s*[((]P-\d+[))]\s*$")  # 説明の末尾の、開発用の番号
_MNEMONIC = re.compile(r"\(&\w\)")  # メニューの文字の「(&O)」


@dataclass
class PluginEntry:
    """一覧の1行。folder はフォルダ名(登録と設定で使う名前)、name は plugin.json の name、title は一覧に出す名前。"""
    folder: str
    name: str
    status: str
    title: str = ""
    version: str = ""
    description: str = ""
    directory: str | None = None
    icon_path: str | None = None
    page_url: str | None = None
    # 登録したもの(登録の順)
    menu_actions: list[PluginMenuAction] = field(default_factory=list)
    panels: list[PluginPanel] = field(default_factory=list)
    processors: list[PluginProcessor] = field(default_factory=list)
    analyzers: list[PluginAnalyzer] = field(default_factory=list)
    plot_types: list[str] = field(default_factory=list)
    fit_functions: list[str] = field(default_factory=list)
    import_extensions: list[str] = field(default_factory=list)
    export_formats: list[str] = field(default_factory=list)
    registration_errors: list[PluginRegistrationError] = field(default_factory=list)
    # 読み込めなかった理由
    error: str | None = None
    missing_modules: list[str] = field(default_factory=list)
    needs_api_version: str | None = None  # この Graphica では使えない API の版(使えるなら None)
    needs_newer_app: bool = False
    # 次の起動で変わること
    disabled_next: bool = False
    replaced: bool = False  # 起動した後に入れ直した・更新した
    next_version: str = ""  # replaced のときの、入れ直した版

    @property
    def pending(self) -> bool:
        """Graphica を起動し直すと変わることがあるか。"""
        if self.status == NEW:
            return not self.disabled_next
        return self.replaced or self.disabled_next != (self.status == DISABLED)


def _one_line(value: object) -> str:
    """plugin.json の文字列を1行にして長さを切る。文字列でなければ空。"""
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    return text if len(text) <= _MAX_TEXT_LENGTH else text[:_MAX_TEXT_LENGTH - 1] + "…"


def _version_text(manifest: dict[str, Any] | None) -> str:
    version = (manifest or {}).get("version")
    return _one_line(version if isinstance(version, str) else "" if version is None else str(version))


def _title(entry: PluginEntry, manifest: dict[str, Any] | None, language: str) -> str:
    """一覧に出す名前。plugin.json の display_name、日本語なら登録したパネルかメニュー項目の名前、name の順。

    name は英語のことが多く、日本語の画面ではどれか分かりにくいため。
    """
    names = (manifest or {}).get("display_name")
    declared = _one_line(names.get(language)) if isinstance(names, dict) else ""
    if declared:
        return declared
    if language == "ja":
        if entry.panels:
            registered = _one_line(entry.panels[0].name)
        elif entry.menu_actions:
            text = _MNEMONIC.sub("", str(entry.menu_actions[0].text)).replace("&", "")
            registered = _one_line(text).removesuffix("...").removesuffix("…").rstrip()
        else:
            registered = ""
        if registered:
            return registered
    return entry.name


def _describe(entry: PluginEntry, manifest: dict[str, Any] | None) -> None:
    entry.name = _one_line((manifest or {}).get("name")) or entry.folder
    entry.version = _version_text(manifest)
    description = (manifest or {}).get("description")
    entry.description = _one_line(_TRACKING_NUMBER.sub("", description) if isinstance(description, str) else "")
    entry.page_url = plugin_page_url(entry.folder, manifest)
    if entry.directory:
        entry.icon_path = manifest_icon_path(entry.directory, manifest)


def _collect_registrations(entry: PluginEntry, api: GraphicaPluginAPI) -> None:
    folder = entry.folder
    entry.menu_actions = [a for a in api.menu_actions if a.plugin_name == folder]
    entry.panels = [p for p in api.get_panels() if p.plugin_name == folder]
    entry.processors = [p for p in api.get_processors() if p.plugin_name == folder]
    entry.analyzers = [a for a in api.get_analyzers() if a.plugin_name == folder]
    entry.plot_types = [t.type_name for t in api.get_plot_types() if t.plugin_name == folder]
    entry.fit_functions = [f.name for f in api.get_fit_functions() if f.plugin_name == folder]
    entry.import_extensions = list(dict.fromkeys(
        i.extension for i in api.get_importers() if i.plugin_name == folder))
    entry.export_formats = [e.format_name for e in api.get_exporters() if e.plugin_name == folder]
    entry.registration_errors = [e for e in api.registration_errors if e.plugin_name == folder]


def _registered_plugin_names(api: GraphicaPluginAPI) -> list[str]:
    registered: list[Any] = [
        *api.menu_actions, *api.get_panels(), *api.get_processors(), *api.get_analyzers(), *api.get_plot_types(),
        *api.get_fit_functions(), *api.get_importers(), *api.get_exporters(), *api.registration_errors,
    ]
    return list(dict.fromkeys(item.plugin_name for item in registered))


def _installed_folders(search_dirs: list[str]) -> dict[str, str]:
    """今あるプラグインのフォルダ名 -> パス。同名は先の探索フォルダのもの(PluginManager と同じ)。"""
    found: dict[str, str] = {}
    for search_dir in search_dirs:
        try:
            folders = sorted(os.listdir(search_dir))
        except OSError:
            continue
        for folder in folders:
            path = os.path.join(search_dir, folder)
            # .tmp_install_* は展開の途中、*.old-* は入れ替えで退避した古い版
            if folder.startswith(".") or ".old-" in folder or folder in found:
                continue
            if os.path.isfile(os.path.join(path, "__init__.py")):
                found[folder] = path
    return found


def build_plugin_catalog(api: GraphicaPluginAPI, records: list[dict[str, Any]] | None, search_dirs: list[str],
                         disabled_names: set[str], language: str = "ja") -> list[PluginEntry]:
    """一覧の行を、名前の順で返す。

    Args:
        api: 読み込み済みの登録窓口。
        records: get_loaded_plugin_records() の結果(未読み込みなら None)。
        search_dirs: get_plugin_search_dirs() の結果。起動した後に入れたものを探す。
        disabled_names: 今の設定で無効になっているフォルダ名(次の起動で効く)。
        language: 名前を選ぶ言語("ja" / "en")。
    """
    entries = []
    seen = set()
    for record in records or []:
        folder = record["name"]
        seen.add(folder)
        directory = record.get("directory")
        status = DISABLED if record.get("disabled") else FAILED if record.get("error") else LOADED
        entry = PluginEntry(folder=folder, name=folder, status=status, directory=directory,
                            disabled_next=folder in disabled_names, error=record.get("error"),
                            missing_modules=list(record.get("missing") or []))
        manifest = record.get("info")
        if manifest is None and directory:
            manifest = read_manifest_loosely(directory)
        _describe(entry, manifest)
        _note_api_version(entry, manifest)
        _collect_registrations(entry, api)
        entry.title = _title(entry, manifest, language)
        _note_replacement(entry, record)
        entries.append(entry)
    for folder in _registered_plugin_names(api):
        if folder not in seen:
            seen.add(folder)
            entry = PluginEntry(folder=folder, name=folder, status=LOADED, disabled_next=folder in disabled_names)
            _collect_registrations(entry, api)
            entry.title = _title(entry, None, language)
            entries.append(entry)
    for folder, path in _installed_folders(search_dirs).items():
        if folder not in seen:
            entry = PluginEntry(folder=folder, name=folder, status=NEW, directory=path,
                                disabled_next=folder in disabled_names)
            manifest = read_manifest_loosely(path)
            _describe(entry, manifest)
            entry.title = _title(entry, manifest, language)
            entries.append(entry)
    return sorted(entries, key=lambda e: (e.title.casefold(), e.folder))


def _note_api_version(entry: PluginEntry, manifest: dict[str, Any] | None) -> None:
    if entry.status != FAILED or manifest is None or "api_version" not in manifest:
        return
    needed = manifest["api_version"]
    if is_compatible_api_version(needed):
        return
    entry.needs_api_version = _one_line(str(needed))
    plugin, app = parse_api_version(needed), parse_api_version(PLUGIN_API_VERSION)
    entry.needs_newer_app = plugin is not None and app is not None and plugin > app


def _note_replacement(entry: PluginEntry, record: dict[str, Any]) -> None:
    if not entry.directory or "manifest_mtime" not in record:
        return
    current = manifest_mtime(entry.directory)
    if current is None or current == record["manifest_mtime"]:
        return
    entry.replaced = True
    entry.next_version = _version_text(read_manifest_loosely(entry.directory))
