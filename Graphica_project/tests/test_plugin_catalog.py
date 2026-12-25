"""core/plugin_catalog.py(入れているプラグインの一覧)と、plugin.json の icon・homepage、紹介ページの決め方。"""
import json
import os

import pytest

from graphica.core.plugin_api import GraphicaPluginAPI, PluginManager
from graphica.core.plugin_catalog import DISABLED, FAILED, LOADED, NEW, build_plugin_catalog
from graphica.core.plugin_manifest import manifest_icon_path
from graphica.core.plugin_updates import (
    PUBLISHED_PLUGIN_PAGES, PUBLISHED_PLUGINS_URL, is_https_url, parse_plugin_index, plugin_page_url,
)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVERYTHING = """
def register(api):
    api.register_menu_action("開く", lambda ctx: None, shortcut="Ctrl+Alt+K")
    api.register_menu_action("使い方", lambda ctx: None)
    api.register_panel("パネル 1", lambda ctx: None)
    api.register_panel("パネル 2", lambda ctx: None)
    api.register_processor("処理", lambda ds, p: ds)
    api.register_analyzer("調べる", lambda ds, p: None)
    api.register_plot_type("catalog の種類", lambda *a: None)
    api.register_importer([".abc", "DEF"], lambda path: None, name="表示用の名前")
    api.register_exporter("XYZ", ".xyz", lambda fig, path: None, name="表示用の名前")
    api.register_fit_function("catalog の関数", lambda x, a: a * x, ["a"])
"""


def write_plugin(root, folder, code="def register(api):\n    pass\n", **manifest):
    path = root / folder
    path.mkdir(parents=True, exist_ok=True)
    (path / "__init__.py").write_text(code, encoding="utf-8")
    data = {"name": folder, "version": "1.0", "api_version": "2.0", **manifest}
    (path / "plugin.json").write_text(json.dumps(data), encoding="utf-8")
    return path


def catalog(root, disabled_at_start=(), disabled_now=None, before_build=None):
    api = GraphicaPluginAPI()
    records = PluginManager(str(root)).load_all(api, disabled_names=set(disabled_at_start))
    if before_build is not None:
        before_build()
    now = set(disabled_at_start if disabled_now is None else disabled_now)
    return {e.folder: e for e in build_plugin_catalog(api, records, [str(root)], now)}


@pytest.fixture(autouse=True)
def keep_fit_functions():
    from graphica.core import analysis
    before = dict(analysis._PLUGIN_FIT_FUNCTIONS)
    yield
    analysis._PLUGIN_FIT_FUNCTIONS.clear()
    analysis._PLUGIN_FIT_FUNCTIONS.update(before)


def test_everything_a_plugin_registers_is_collected_under_that_plugin(tmp_path):
    write_plugin(tmp_path, "full", EVERYTHING, name="Full Pack", description="1行目\n2行目")
    write_plugin(tmp_path, "other")
    entries = catalog(tmp_path)
    full = entries["full"]
    assert (full.name, full.version, full.description, full.status) == ("Full Pack", "1.0", "1行目 2行目", LOADED)
    assert [a.text for a in full.menu_actions] == ["開く", "使い方"]
    assert [p.name for p in full.panels] == ["パネル 1", "パネル 2"]
    assert [p.name for p in full.processors] == ["処理"]
    assert [a.name for a in full.analyzers] == ["調べる"]
    assert full.plot_types == ["catalog の種類"]
    assert full.fit_functions == ["catalog の関数"]
    # 読み込みと書き出しは、表示用の名前を付けていても、登録したプラグインの行に入る
    assert full.import_extensions == [".abc", ".def"]
    assert full.export_formats == ["XYZ"]
    other = entries["other"]
    assert not (other.menu_actions or other.panels or other.import_extensions or other.export_formats)
    assert not full.pending


def test_a_failed_plugin_says_why(tmp_path):
    write_plugin(tmp_path, "boom", "raise RuntimeError('途中で止まる')\n")
    write_plugin(tmp_path, "needs", name="Needs", requires=["no_such_module_xyz"])
    write_plugin(tmp_path, "newer", name="Newer", api_version="2.99")
    write_plugin(tmp_path, "older", api_version="1.0")
    (write_plugin(tmp_path, "broken") / "plugin.json").write_text("{", encoding="utf-8")
    entries = catalog(tmp_path)
    assert {e.status for e in entries.values()} == {FAILED}
    assert "途中で止まる" in entries["boom"].error
    assert entries["needs"].missing_modules == ["no_such_module_xyz"]
    # 弾かれたものも、名前は plugin.json から出す
    assert entries["newer"].name == "Newer"
    assert entries["newer"].needs_api_version == "2.99" and entries["newer"].needs_newer_app
    assert entries["older"].needs_api_version == "1.0" and not entries["older"].needs_newer_app
    assert entries["broken"].name == "broken" and entries["broken"].needs_api_version is None


def test_changes_that_wait_for_a_restart(tmp_path):
    for folder in ("keep", "off", "on", "updated", "reinstalled"):
        write_plugin(tmp_path, folder)

    def change_on_disk():
        write_plugin(tmp_path, "updated", version="2.0")
        for folder in ("updated", "reinstalled"):
            manifest = tmp_path / folder / "plugin.json"
            stat = manifest.stat()
            os.utime(manifest, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
        write_plugin(tmp_path, "added", name="Added")
        write_plugin(tmp_path, "added_off")
        write_plugin(tmp_path, ".tmp_install_x")
        write_plugin(tmp_path, "keep.old-0123")

    entries = catalog(tmp_path, disabled_at_start={"on"}, disabled_now={"off", "added_off"},
                      before_build=change_on_disk)
    assert set(entries) == {"keep", "off", "on", "updated", "reinstalled", "added", "added_off"}
    assert {f for f, e in entries.items() if e.pending} == {"off", "on", "updated", "reinstalled", "added"}
    assert entries["on"].status == DISABLED and not entries["on"].disabled_next
    assert (entries["updated"].version, entries["updated"].next_version) == ("1.0", "2.0")
    assert entries["added"].status == NEW and entries["added"].name == "Added"


def test_a_plugin_whose_folder_was_removed_stays_until_the_restart(tmp_path):
    import shutil
    write_plugin(tmp_path, "gone", EVERYTHING)
    entry = catalog(tmp_path, before_build=lambda: shutil.rmtree(tmp_path / "gone"))["gone"]
    assert entry.status == LOADED and len(entry.menu_actions) == 2 and entry.icon_path is None


@pytest.mark.parametrize("manifest", [
    {"name": ["a"], "description": {"x": 1}, "version": 3, "icon": 5, "homepage": 7},
    {"name": "  ", "description": None, "version": None, "icon": None},
])
def test_odd_manifest_values_do_not_break_the_list(tmp_path, manifest):
    write_plugin(tmp_path, "odd", **manifest)
    entry = catalog(tmp_path)["odd"]
    assert entry.name == "odd" and entry.description == "" and entry.icon_path is None and entry.page_url is None


def test_registration_errors_belong_to_their_plugin(tmp_path):
    code = "def register(api):\n    api.register_processor('同じ名前', lambda d, p: d)\n"
    write_plugin(tmp_path, "a", code)
    write_plugin(tmp_path, "b", code)
    entries = catalog(tmp_path)
    assert not entries["a"].registration_errors
    assert "同じ名前" in entries["b"].registration_errors[0].message


MENU_ONLY = "def register(api):\n    api.register_menu_action('{}', lambda ctx: None)\n"


@pytest.mark.parametrize("code, manifest, ja, en", [
    (EVERYTHING, {}, "パネル 1", "Pack"),
    (MENU_ONLY.format("図を読む..."), {}, "図を読む", "Pack"),
    (MENU_ONLY.format("表を開く(&O)…"), {}, "表を開く", "Pack"),
    (MENU_ONLY.format("..."), {}, "Pack", "Pack"),
    ("def register(api):\n    pass\n", {}, "Pack", "Pack"),
    (EVERYTHING, {"display_name": {"ja": "表示名", "en": "Shown"}}, "表示名", "Shown"),
    (EVERYTHING, {"display_name": {"en": "Shown"}}, "パネル 1", "Shown"),
    (EVERYTHING, {"display_name": {"ja": 5, "en": " "}}, "パネル 1", "Pack"),
    (EVERYTHING, {"display_name": "文字だけ"}, "パネル 1", "Pack"),
])
def test_the_name_shown_in_each_language(tmp_path, code, manifest, ja, en):
    write_plugin(tmp_path, "p", code, name="Pack", **manifest)
    api = GraphicaPluginAPI()
    records = PluginManager(str(tmp_path)).load_all(api)
    shown = [build_plugin_catalog(api, records, [str(tmp_path)], set(), language)[0].title for language in ("ja", "en")]
    assert shown == [ja, en]


@pytest.mark.parametrize("text, shown", [
    ("表を開く(P-116)", "表を開く"), ("Opens tables (P-116) ", "Opens tables"), ("表(P-1)", "表"),
    ("(P-1) の表", "(P-1) の表"), ("式 (P-T 図)", "式 (P-T 図)"),
])
def test_the_tracking_number_is_not_shown(tmp_path, text, shown):
    write_plugin(tmp_path, "p", description=text)
    assert catalog(tmp_path)["p"].description == shown


# --- icon ---

def test_icon_is_a_picture_inside_the_plugin_folder(tmp_path):
    folder = write_plugin(tmp_path, "p")
    (folder / "img").mkdir()
    (folder / "img" / "Icon.PNG").write_bytes(b"x")
    assert manifest_icon_path(str(folder), {"icon": "img/Icon.PNG"}) == os.path.realpath(folder / "img" / "Icon.PNG")
    assert manifest_icon_path(str(folder), {"icon": "img\\Icon.PNG"}) is not None


@pytest.mark.parametrize("value", [
    "../outside.png", "img/../../outside.png", "..\\outside.png", "/outside.png", "\\\\server\\share\\a.png",
    "//server/share/a.png", "C:outside.png", "C:\\outside.png", "file:///outside.png", "missing.png", "icon.svg",
    "folder.png", "", "a\0.png", None, 3, ["icon.png"],
])
def test_icon_outside_the_folder_or_not_a_picture_is_ignored(tmp_path, value):
    folder = write_plugin(tmp_path, "p")
    (tmp_path / "outside.png").write_bytes(b"x")
    (folder / "icon.svg").write_text("<svg/>")
    (folder / "folder.png").mkdir()
    assert manifest_icon_path(str(folder), {"icon": value}) is None


def test_icon_link_that_leaves_the_folder_is_ignored(tmp_path):
    folder = write_plugin(tmp_path, "p")
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"x")
    try:
        os.symlink(outside, folder / "icon.png")
    except OSError:
        pytest.skip("この環境ではリンクを作れない")
    assert manifest_icon_path(str(folder), {"icon": "icon.png"}) is None


# --- 紹介ページ ---

def test_published_pages_match_the_index_and_the_site():
    with open(os.path.join(PROJECT_ROOT, "docs", "plugin_index.json"), encoding="utf-8") as f:
        index = parse_plugin_index(json.load(f))
    assert PUBLISHED_PLUGIN_PAGES == {
        e["folder"]: (e["name"], e["repo"].split("/")[1].removeprefix("graphica-plugin-")) for e in index}
    for _name, page in PUBLISHED_PLUGIN_PAGES.values():
        assert os.path.isfile(os.path.join(PROJECT_ROOT, "docs", "site", "plugins", page, "index.html"))
    assert is_https_url(PUBLISHED_PLUGINS_URL)


def test_plugin_page_url():
    nmr = "https://stsuruga.github.io/Graphica/plugins/nmr/"
    assert plugin_page_url("nmr", {"name": "NMR Pack"}) == nmr
    # 同じフォルダ名の別のプラグイン
    assert plugin_page_url("nmr", {"name": "Someone Else's NMR"}) is None
    assert plugin_page_url("mine", {"name": "Mine"}) is None
    assert plugin_page_url("mine", {"homepage": "https://example.org/mine"}) == "https://example.org/mine"
    assert plugin_page_url("nmr", {"name": "NMR Pack", "homepage": "http://example.org"}) == nmr


@pytest.mark.parametrize("url", ["http://a.org", "file:///c:/x", "javascript:alert(1)", "https://", "https:///x", "",
                                 "https://github.com@evil.example/", "https://a.org/ b", "https://[", None, 1])
def test_only_https_urls_can_be_opened(url):
    assert not is_https_url(url)
