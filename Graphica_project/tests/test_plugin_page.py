"""左の「プラグイン」のページ(gui/shell/plugin_page.py)。本物の読み込みの経路で、一時フォルダのプラグインを使う。"""
import os

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QDesktopServices, QImage
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit

import graphica.core.plugin_api as plugin_api_module
import graphica.gui.main_window as main_window_module
from graphica.gui import app_settings, notify, plugin_update_flow
from graphica.gui.main_window import PlotterApp
from graphica.gui.shell import plugin_page as plugin_page_module
from graphica.gui.shell.plugin_page import PluginPage, load_plugin_icon
from graphica.gui.widgets import ClampedLabel
from tests.test_plugin_catalog import keep_fit_functions, write_plugin  # noqa: F401

MENU_AND_PANEL = """
ran = []
def register(api):
    api.register_menu_action("開く...", lambda ctx: ran.append(("open", ctx)), shortcut="Ctrl+Alt+K")
    api.register_menu_action("使い方", lambda ctx: ran.append(("help", ctx)))
    def panel(ctx):
        from PySide6.QtWidgets import QLineEdit
        return QLineEdit()
    api.register_panel("Both の表", panel)
"""
PANELS = """
def register(api):
    from PySide6.QtWidgets import QLineEdit
    api.register_panel("こわれたパネル", lambda ctx: 1 / 0)
    api.register_panel("表 & 図", lambda ctx: QLineEdit())
    api.register_panel("もう1つ", lambda ctx: QLineEdit())
"""
PASSIVE = """
def register(api):
    api.register_plot_type("page の種類", lambda *a: None)
    api.register_importer([".abc"], lambda path: None)
    api.register_exporter("XYZ", ".xyz", lambda fig, path: None)
"""
PROCESSING = """
def register(api):
    api.register_processor("二乗", lambda ds, p: ds)
    api.register_analyzer("最大値", lambda ds, p: None)
"""


@pytest.fixture
def make_tab(tmp_path, monkeypatch, keep_fit_functions):  # noqa: F811
    """プラグインのフォルダ(tmp_path/plugins)を起動時と同じように読んだタブを作る。"""
    root = tmp_path / "plugins"
    root.mkdir()
    monkeypatch.setattr(plugin_api_module, "_singleton_api", None)
    monkeypatch.setattr(plugin_api_module, "_singleton_manager", None)
    monkeypatch.setattr(main_window_module, "plugin_search_paths", lambda: [str(root)])

    def make():
        tab = PlotterApp(run_startup_checks=False, tab_id=2)
        tab.show()
        tab.activity_rail.select_page("plugins")
        QApplication.processEvents()
        return tab
    make.root = root
    return make


def rows(page):
    return {row.entry.folder: row for row in page.rows}


def menu_texts(page, folder):
    result = []
    for action in page.build_row_menu(rows(page)[folder].entry).actions():
        if action.menu() is not None:
            result += [f"{action.text()} > {sub.text()}" for sub in action.menu().actions()]
        elif not action.isSeparator():
            result.append(action.text())
    return result


def trigger(page, folder, text):
    menu = page.build_row_menu(rows(page)[folder].entry)
    actions = [a for top in menu.actions() for a in (top.menu().actions() if top.menu() else [top])]
    next(a for a in actions if a.text().split("\t")[0] == text).trigger()


def test_every_plugin_has_a_row_and_open_runs_the_first_menu_action(make_tab):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL, name="Both", description="説明")
    write_plugin(make_tab.root, "panels", PANELS, name="A Panels")
    write_plugin(make_tab.root, "passive", PASSIVE, name="Passive")
    write_plugin(make_tab.root, "processing", PROCESSING, name="Processing")
    tab = make_tab()
    page = tab.plugin_page
    assert [row.entry.name for row in page.rows] == ["Both", "Passive", "Processing", "A Panels"]
    # 日本語の画面では、登録したパネルかメニュー項目の名前を出し、元の名前はツールチップに出す
    assert [row.name_label.text() for row in page.rows] == ["Both の表", "Passive", "Processing", "こわれたパネル"]
    assert "Both 1.0" in rows(page)["both"].name_label.toolTip()
    both = rows(page)["both"]
    assert both.open_button.text() == "開く" and both.note_texts()[0] == "説明"
    both.open_button.click()
    from graphica_plugin_both import ran
    assert ran == [("open", tab.plugin_context("both"))]
    assert page.views.currentWidget() is page.list_view

    # 開くものが無いプラグインは、増えたものを出す
    passive = rows(page)["passive"]
    assert passive.open_button is None
    assert passive.note_texts() == ["プロットの種類: page の種類", "読み込めるファイル: .abc", "書き出しの形式: XYZ"]
    processing = rows(page)["processing"]
    assert processing.open_button is None and "二乗" in processing.note_texts()[0]


def test_the_row_menu_reaches_everything(make_tab, monkeypatch):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    write_plugin(make_tab.root, "panels", PANELS)
    write_plugin(make_tab.root, "processing", PROCESSING)
    tab = make_tab()
    page = tab.plugin_page
    own = ["フォルダを開く", "無効にする"]
    assert [t.split("\t")[0] for t in menu_texts(page, "both")] == ["開く...", "使い方", "パネル「Both の表」を表示"] + own
    assert menu_texts(page, "panels") == ["パネル「表 && 図」を表示", "パネル「もう1つ」を表示"] + own
    assert menu_texts(page, "processing") == ["データ処理 > 二乗", "解析 > 最大値"] + own

    trigger(page, "both", "使い方")
    from graphica_plugin_both import ran
    assert ran == [("help", tab.plugin_context("both"))]
    done = []
    monkeypatch.setattr(tab.plugin_runs, "run_processor", lambda p: done.append(p.name))
    monkeypatch.setattr(tab.plugin_runs, "run_analyzer", lambda a: done.append(a.name))
    trigger(page, "processing", "二乗")
    trigger(page, "processing", "最大値")
    assert done == ["二乗", "最大値"]


def test_the_row_menu_does_not_register_the_shortcut_again(make_tab):
    """同じキーが2つあると、Qt はどちらも動かさない。"""
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    page = make_tab().plugin_page
    menu = page.build_row_menu(rows(page)["both"].entry)
    assert "\t" in menu.actions()[0].text()
    assert all(action.shortcut().isEmpty() for action in menu.actions())


def test_right_click_and_the_dots_button_show_the_same_menu(make_tab, monkeypatch):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    page = make_tab().plugin_page
    shown = []
    monkeypatch.setattr(page, "_popup", lambda menu, pos: shown.append([a.text() for a in menu.actions()]))
    row = rows(page)["both"]
    row.more_button.click()
    row.customContextMenuRequested.emit(QPoint(3, 3))
    assert shown[0] == shown[1] and len(shown) == 2


def test_the_panel_keeps_its_state_and_says_whose_it_is(make_tab):
    write_plugin(make_tab.root, "panels", PANELS, name="Panel Pack")
    tab = make_tab()
    page = tab.plugin_page
    row = rows(page)["panels"]
    assert row.open_button.text() == "表示"
    assert any("こわれたパネル" in text and "division by zero" in text for text in row.note_texts())
    row.open_button.click()  # 作れなかった1つ目は飛ばす
    assert page.views.currentWidget() is page.panel_view
    assert (page.panel_plugin_label.text(), page.panel_name_label.text()) == ("こわれたパネル", "表 & 図")
    assert "Panel Pack 1.0" in page.panel_plugin_label.toolTip()
    edit = page.panel_stack.currentWidget()
    assert isinstance(edit, QLineEdit)
    edit.setText("途中の入力")

    page.back_button.click()
    assert page.views.currentWidget() is page.list_view
    trigger(page, "panels", "パネル「もう1つ」を表示")
    assert page.panel_stack.currentWidget() is tab._plugin_panels["もう1つ"]
    page.show_list()
    tab._on_toggle_dark_mode(True)  # 一覧の行は作り直すが、パネルはそのまま
    tab.show_plugin_panel("表 & 図")
    assert page.panel_stack.currentWidget() is edit and edit.text() == "途中の入力"


def test_the_rail_always_starts_from_the_list(make_tab):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    tab = make_tab()
    page, rail = tab.plugin_page, tab.activity_rail
    # パネルが1つだけでも自動では開かない(起動した直後・新しいタブ)
    assert page.views.currentWidget() is page.list_view
    tab.show_plugin_panel("Both の表")
    edit = page.panel_stack.currentWidget()
    edit.setText("途中の入力")
    rail.page_button("datasets").click()
    rail.page_button("plugins").click()
    assert tab.left_panel.currentWidget() is page and page.views.currentWidget() is page.list_view
    trigger(page, "both", "パネル「Both の表」を表示")
    assert page.panel_stack.currentWidget() is edit and edit.text() == "途中の入力"
    rail.page_button("plugins").click()  # パネルを出しているときに、もう一度押す
    assert tab.left_panel.currentWidget() is page and page.views.currentWidget() is page.list_view
    second = make_tab()
    assert second.plugin_page.views.currentWidget() is second.plugin_page.list_view


@pytest.mark.parametrize("start", ["datasets", "plugins"])
def test_the_menu_opens_a_panel_without_passing_the_list(make_tab, monkeypatch, start):
    """≡ ▸ プラグイン ▸ パネル から開くとき、一覧が見えている瞬間が無い(切り替えの絵にも写らない)。"""
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    tab = make_tab()
    page = tab.plugin_page
    tab.activity_rail.page_button(start).click()
    seen = []
    page.views.currentChanged.connect(lambda _i: seen.append(("view", page.views.currentWidget())))
    tab.left_panel.currentChanged.connect(lambda _i: seen.append(("page", page.views.currentWidget())))
    panel_menu = next(a.menu() for a in tab._plugin_menu.actions() if a.menu() and a.text() == "パネル")
    panel_menu.actions()[0].trigger()
    assert tab.left_panel.currentWidget() is page and page.views.currentWidget() is page.panel_view
    assert seen and all(view is page.panel_view for _what, view in seen)
    assert tab.activity_rail.current_page() == "plugins"


def test_the_english_screen_uses_the_manifest_name(make_tab, monkeypatch):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL, name="Both Pack", description="Reads things (P-116)")
    monkeypatch.setattr(plugin_page_module, "get_language", lambda: "en")
    row = rows(make_tab().plugin_page)["both"]
    assert row.name_label.text() == "Both Pack" and row.name_label.toolTip() == ""
    assert row.note_texts()[0] == "Reads things"


def test_a_plugin_that_raises_does_not_stop_the_app(make_tab, monkeypatch):
    write_plugin(make_tab.root, "bad", "def register(api):\n    api.register_menu_action('開く', lambda ctx: 1 / 0)\n")
    page = make_tab().plugin_page
    shown = []
    monkeypatch.setattr(notify, "critical", lambda parent, title, text: shown.append(text))
    rows(page)["bad"].open_button.click()
    assert len(shown) == 1 and "division by zero" in shown[0] and "bad" in shown[0]


def test_each_tab_opens_its_own_plugin(make_tab):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    first, second = make_tab(), make_tab()
    from graphica_plugin_both import ran
    rows(second.plugin_page)["both"].open_button.click()
    rows(first.plugin_page)["both"].open_button.click()
    assert [ctx for _what, ctx in ran] == [second.plugin_context("both"), first.plugin_context("both")]
    second.show_plugin_panel("Both の表")
    assert second.plugin_page.panel_stack.currentWidget() is second._plugin_panels["Both の表"]
    assert first.plugin_page.views.currentWidget() is first.plugin_page.list_view


def test_disable_and_enable_use_the_same_setting_as_preferences(make_tab):
    write_plugin(make_tab.root, "a", MENU_AND_PANEL)
    write_plugin(make_tab.root, "b")
    tab, other = make_tab(), make_tab()
    page = tab.plugin_page
    assert page.restart_notice.isHidden()
    app_settings.DISABLED_PLUGINS.write(tab.settings, ["missing"])  # 今はフォルダが見つからないもの
    trigger(page, "a", "無効にする")
    assert app_settings.disabled_plugin_names(tab.settings) == {"a", "missing"}
    assert rows(page)["a"].open_button is not None  # 今の起動では、まだ使える
    assert rows(page)["a"].note_texts()[-1] == "次の起動から無効になります。"
    assert not page.restart_notice.isHidden()
    assert not other.plugin_page.restart_notice.isHidden()  # 見えているほかのタブの一覧も直る
    trigger(page, "a", "有効にする")
    assert app_settings.disabled_plugin_names(tab.settings) == {"missing"}
    assert page.restart_notice.isHidden()


def test_disabled_and_failed_plugins_are_listed_below_with_the_way_back(make_tab):
    write_plugin(make_tab.root, "a_off", MENU_AND_PANEL)
    write_plugin(make_tab.root, "b_needs", requires=["no_such_module_xyz"])
    write_plugin(make_tab.root, "z_ok")
    app_settings.DISABLED_PLUGINS.write(app_settings.open_settings(), ["a_off"])
    page = make_tab().plugin_page
    assert [row.entry.folder for row in page.rows] == ["z_ok", "a_off", "b_needs"]
    assert [row.property("dimmed") for row in page.rows] == [False, True, True]
    assert "no_such_module_xyz" in rows(page)["b_needs"].note_texts()[0]
    assert "有効に戻せます" in rows(page)["a_off"].note_texts()[0]
    assert rows(page)["a_off"].open_button is None
    trigger(page, "a_off", "有効にする")
    assert rows(page)["a_off"].note_texts() == ["次の起動から使えます。"]


def test_no_plugins_shows_the_explanation_and_add(make_tab, monkeypatch):
    page = make_tab().plugin_page
    assert page.list_stack.currentWidget() is page.empty and page.empty_message.text()
    assert not page.empty_add_button.isHidden()
    shown = []
    monkeypatch.setattr(page, "_popup", lambda menu, pos: shown.append([a.text() for a in menu.actions()]))
    page.empty_add_button.click()
    assert shown == [["zip ファイルを選ぶ...", "公開中のプラグインを見る"]]


def test_safe_mode_is_explained(make_tab, monkeypatch):
    write_plugin(make_tab.root, "a")
    monkeypatch.setattr(plugin_api_module, "_safe_mode_enabled", True)
    page = make_tab().plugin_page
    assert page.rows == [] and "セーフモード" in page.empty_message.text()


def test_adding_a_zip_shows_it_as_available_after_the_restart(make_tab, monkeypatch, tmp_path):
    import shutil

    import graphica.core.plugin_install as plugin_install_module
    write_plugin(tmp_path / "src", "added", name="Added Pack")
    zip_path = shutil.make_archive(str(tmp_path / "added"), "zip", tmp_path / "src")
    monkeypatch.setattr(plugin_install_module, "get_user_plugins_dir", lambda: str(make_tab.root))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (zip_path, "")))
    monkeypatch.setattr(notify, "information", lambda *a: None)
    page = make_tab().plugin_page
    page.build_add_menu().actions()[0].trigger()
    assert [row.name_label.text() for row in page.rows] == ["Added Pack"]
    assert page.rows[0].note_texts() == ["次の起動から使えます。"]
    assert not page.restart_notice.isHidden()


def test_the_update_button_and_result_reach_the_page(make_tab, monkeypatch):
    folder = write_plugin(make_tab.root, "a")
    tab = make_tab()
    page = tab.plugin_page
    called = []
    monkeypatch.setattr(plugin_update_flow, "check_now", lambda app: called.append(app))
    page.update_button.click()
    assert called == [tab]

    write_plugin(make_tab.root, "a", version="3.0")
    stat = (folder / "plugin.json").stat()
    os.utime(folder / "plugin.json", ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    monkeypatch.setattr(notify, "information", lambda *a: None)
    plugin_update_flow._on_installed(tab, [({"name": "a", "current": "1.0", "latest": "3.0"}, None)])
    assert rows(page)["a"].note_texts() == ["版 3.0 は、次の起動から使われます。"]


def test_only_the_published_or_declared_page_is_opened(make_tab, monkeypatch):
    write_plugin(make_tab.root, "nmr", name="NMR Pack")
    write_plugin(make_tab.root, "mine", homepage="https://example.org/mine")
    write_plugin(make_tab.root, "none", homepage="file:///c:/windows")
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString()) or True))
    page = make_tab().plugin_page
    trigger(page, "nmr", "紹介ページを開く")
    trigger(page, "mine", "紹介ページを開く")
    assert "紹介ページを開く" not in menu_texts(page, "none")
    page.build_add_menu().actions()[1].trigger()
    page._open_url("http://example.org")
    assert opened == ["https://stsuruga.github.io/Graphica/plugins/nmr/", "https://example.org/mine",
                      "https://stsuruga.github.io/Graphica/#plugins"]
    trigger(page, "mine", "フォルダを開く")
    assert opened[-1].startswith("file:") and opened[-1].endswith("/mine")


def test_twenty_plugins_and_long_names_fit_the_width(make_tab):
    for i in range(20):
        write_plugin(make_tab.root, f"p{i:02}", MENU_AND_PANEL.replace("Both の表", f"パネル {i}"),
                     display_name={"ja": f"{i:02} " + "とても長い名前のプラグイン" * 4}, description="LongUnbrokenDescription" * 10)
    page = make_tab().plugin_page
    assert len(page.rows) == 20
    body = page.scroll.widget()
    assert body.width() <= page.scroll.viewport().width()
    for row in page.rows:
        assert row.width() <= body.width()
        assert row.name_label.shown_text().endswith("…") and row.name_label.shown_text().count("\n") == 1
        assert row.more_button.geometry().right() <= row.width()
        assert row.height() >= row.sizeHint().height()
    assert page.scroll.verticalScrollBar().maximum() > 0


def test_the_list_is_rebuilt_only_when_something_changed(make_tab):
    write_plugin(make_tab.root, "a")
    page = make_tab().plugin_page
    before = list(page.rows)
    page.refresh()
    assert page.rows == before


# --- 絵 ---

def save_png(path, width=64, height=64):
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor("#22A06B"))
    assert image.save(str(path), "PNG")


def test_the_plugin_picture_is_used_and_a_bad_one_falls_back(make_tab):
    save_png(write_plugin(make_tab.root, "good", icon="icon.png") / "icon.png")
    (write_plugin(make_tab.root, "bad", icon="icon.png") / "icon.png").write_bytes(b"not a picture")
    write_plugin(make_tab.root, "plain")
    page = make_tab().plugin_page
    assert {folder: row.has_own_icon for folder, row in rows(page).items()} == {
        "good": True, "bad": False, "plain": False}
    assert all(not row.icon_label.pixmap().isNull() for row in page.rows)


def test_large_or_disguised_pictures_are_refused(tmp_path, monkeypatch):
    save_png(tmp_path / "ok.png", 300, 100)
    pixmap = load_plugin_icon(str(tmp_path / "ok.png"), size=28, ratio=2.0)
    assert (pixmap.width(), pixmap.height()) == (56, 18)
    save_png(tmp_path / "huge.png", plugin_page_module.MAX_ICON_PIXELS + 1, 1)
    assert load_plugin_icon(str(tmp_path / "huge.png")) is None
    (tmp_path / "svg.png").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"/>')
    assert load_plugin_icon(str(tmp_path / "svg.png")) is None
    (tmp_path / "empty.png").write_bytes(b"")
    assert load_plugin_icon(str(tmp_path / "empty.png")) is None
    assert load_plugin_icon(str(tmp_path / "missing.png")) is None and load_plugin_icon(None) is None
    monkeypatch.setattr(plugin_page_module, "MAX_ICON_BYTES", 10)
    assert load_plugin_icon(str(tmp_path / "ok.png")) is None


# --- 折り返すラベル ---

def test_clamped_label_keeps_the_full_text_and_shows_markup_as_is():
    label = ClampedLabel("短い", max_lines=2)
    label.resize(200, 60)
    assert label.shown_text() == "短い" and label.toolTip() == ""
    label.setText("<b>x</b> " * 40)
    label.resize(120, 60)
    label._clamp()
    assert label.text() == "<b>x</b> " * 40
    assert label.shown_text().count("\n") == 1 and label.shown_text().endswith("…")
    assert "&lt;b&gt;" in label.toolTip()


def test_the_page_starts_unbuilt_and_costs_nothing_until_shown(make_tab):
    write_plugin(make_tab.root, "a")
    tab = PlotterApp(run_startup_checks=False, tab_id=2)
    assert isinstance(tab.plugin_page, PluginPage) and tab.plugin_page.rows == []
