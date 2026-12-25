"""左の「プラグイン」のページ(gui/shell/plugin_page.py)。本物の読み込みの経路で、一時フォルダのプラグインを使う。"""
import os

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QDesktopServices, QImage, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit

import graphica.core.plugin_api as plugin_api_module
import graphica.gui.main_window as main_window_module
from graphica.gui import app_settings, notify, plugin_update_flow
from graphica.gui.main_window import PlotterApp
from graphica.gui.shell import plugin_icons
from graphica.gui.shell import plugin_page as plugin_page_module
from graphica.gui.shell.plugin_icons import letter_labels, load_plugin_icon
from graphica.gui.shell.plugin_page import PluginPage
from graphica.gui.resources import resource_path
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
MENU_ONLY = """
ran = []
def register(api):
    api.register_menu_action("読む...", lambda ctx: ran.append(("open", ctx)), shortcut="Ctrl+Alt+M")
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


def shortcut_text(keys):
    """その OS での表記(Mac では ⌥⌘M のようになる)。"""
    return QKeySequence(keys).toString(QKeySequence.SequenceFormat.NativeText)


@pytest.fixture
def make_tab(tmp_path, monkeypatch, keep_fit_functions):  # noqa: F811
    """プラグインのフォルダ(tmp_path/plugins)を起動時と同じように読んだタブを作る。"""
    root = tmp_path / "plugins"
    root.mkdir()
    monkeypatch.setattr(plugin_api_module, "_singleton_api", None)
    monkeypatch.setattr(plugin_api_module, "_singleton_manager", None)
    monkeypatch.setattr(main_window_module, "plugin_search_paths", lambda: [str(root)])

    def make(first_tab=False):
        tab = PlotterApp(run_startup_checks=first_tab, tab_id=None if first_tab else 2)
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


def test_every_plugin_has_a_row_with_only_its_name(make_tab):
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
    assert both.open_button.text() == "開く"
    # 説明・機能・ショートカットは行に出さない(作れなかったパネルの知らせは出す)
    assert [row.note_texts() for row in page.rows[:3]] == [[], [], []]
    assert "説明" not in both.name_label.toolTip()
    assert rows(page)["passive"].open_button is None and rows(page)["processing"].open_button is None
    # 増えたものは「…」に出る
    assert menu_texts(page, "passive")[:3] == [
        "プロットの種類: page の種類", "読み込めるファイル: .abc", "書き出しの形式: XYZ"]


def test_open_shows_the_panel_or_runs_the_first_menu_action(make_tab):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    write_plugin(make_tab.root, "menu", MENU_ONLY)
    tab = make_tab()
    page = tab.plugin_page
    assert shortcut_text("Ctrl+Alt+M") in rows(page)["menu"].open_button.toolTip()
    rows(page)["menu"].open_button.click()
    from graphica_plugin_menu import ran
    assert ran == [("open", tab.plugin_context("menu"))]
    assert page.views.currentWidget() is page.list_view
    rows(page)["both"].open_button.click()
    assert page.panel_stack.currentWidget() is tab._plugin_panels["Both の表"]
    assert page.views.currentWidget() is page.panel_view


def test_the_whole_row_opens_with_the_mouse_and_the_keyboard(make_tab, monkeypatch):
    write_plugin(make_tab.root, "menu", MENU_ONLY)
    write_plugin(make_tab.root, "processing", PROCESSING)
    page = make_tab().plugin_page
    from graphica_plugin_menu import ran
    row = rows(page)["menu"]
    for widget in (row, row.name_label, row.icon_label):  # 余白・名前・絵のどこでも
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    assert len(ran) == 3
    # ダブルクリック(押す・離す・2回目の押す・離す)
    QTest.mouseClick(row, Qt.MouseButton.LeftButton)
    QTest.mouseDClick(row, Qt.MouseButton.LeftButton)
    QTest.mouseRelease(row, Qt.MouseButton.LeftButton)
    assert len(ran) == 4  # 2回は開かない
    row.setFocus(Qt.FocusReason.TabFocusReason)
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
        QTest.keyClick(row, key)
    assert len(ran) == 7
    shown = []
    monkeypatch.setattr(page, "_popup", lambda menu, pos: shown.append(menu.actions()[0].text()))
    QTest.mouseClick(row, Qt.MouseButton.RightButton)
    QTest.mousePress(row, Qt.MouseButton.LeftButton)
    QTest.mouseRelease(row, Qt.MouseButton.LeftButton, pos=QPoint(-50, -50))  # 外で離したら開かない
    QTest.mouseClick(row.more_button, Qt.MouseButton.LeftButton)
    assert len(ran) == 7 and len(shown) == 1
    # 開くものが無い行は、使えるものの並び(「…」のメニュー)を出す
    QTest.mouseClick(rows(page)["processing"], Qt.MouseButton.LeftButton)
    assert shown[1:] == ["データ処理"]


def test_the_row_menu_reaches_everything(make_tab, monkeypatch):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    write_plugin(make_tab.root, "panels", PANELS)
    write_plugin(make_tab.root, "processing", PROCESSING)
    tab = make_tab()
    page = tab.plugin_page
    own = ["フォルダを開く", "無効にする"]
    pinned = ["帯から外す"]
    assert [t.split("\t")[0] for t in menu_texts(page, "both")] == ["開く...", "使い方", "パネル「Both の表」を表示"] + pinned + own
    assert menu_texts(page, "panels") == ["パネル「表 && 図」を表示", "パネル「もう1つ」を表示"] + pinned + own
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
    assert row.open_button.toolTip() and any("こわれたパネル" in text and "division by zero" in text for text in row.note_texts())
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
    write_plugin(make_tab.root, "both", MENU_AND_PANEL, name="Both Pack")
    monkeypatch.setattr(plugin_page_module, "get_language", lambda: "en")
    row = rows(make_tab().plugin_page)["both"]
    assert row.name_label.text() == "Both Pack" and row.name_label.toolTip() == ""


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
    trigger(second.plugin_page, "both", "開く...")
    trigger(first.plugin_page, "both", "開く...")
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


def test_the_add_menu_opens_the_published_list_and_the_row_menu_opens_the_folder(make_tab, monkeypatch):
    write_plugin(make_tab.root, "nmr", name="NMR Pack", homepage="https://example.org/")
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString()) or True))
    page = make_tab().plugin_page
    page.build_add_menu().actions()[1].trigger()
    trigger(page, "nmr", "フォルダを開く")
    assert opened[0] == "https://stsuruga.github.io/Graphica/#plugins"
    assert opened[1].startswith("file:") and opened[1].endswith("/nmr")
    assert "紹介ページを開く" not in menu_texts(page, "nmr")


def test_twenty_plugins_and_long_names_fit_the_width(make_tab):
    for i in range(20):
        write_plugin(make_tab.root, f"p{i:02}", MENU_AND_PANEL.replace("Both の表", f"パネル {i}"),
                     display_name={"ja": f"{i:02} " + "とても長い名前のプラグイン" * 4})
    page = make_tab().plugin_page
    assert len(page.rows) == 20
    body = page.scroll.widget()
    assert body.width() <= page.scroll.viewport().width()
    for row in page.rows:
        assert row.width() <= body.width()
        assert row.name_label.shown_text().endswith("…") and "\n" not in row.name_label.shown_text()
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
    center = {folder: row.icon_label.pixmap().toImage().pixelColor(2, 2).name() for folder, row in rows(page).items()}
    assert center["good"] == "#22a06b" and "#22a06b" not in (center["bad"], center["plain"])
    assert all(not row.icon_label.pixmap().isNull() for row in page.rows)


def test_large_or_disguised_pictures_are_refused(tmp_path, monkeypatch):
    save_png(tmp_path / "ok.png", 300, 100)
    pixmap = load_plugin_icon(str(tmp_path / "ok.png"), size=28, ratio=2.0)
    assert (pixmap.width(), pixmap.height()) == (56, 18)
    save_png(tmp_path / "huge.png", plugin_icons.MAX_ICON_PIXELS + 1, 1)
    assert load_plugin_icon(str(tmp_path / "huge.png"), 28) is None
    (tmp_path / "svg.png").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"/>')
    assert load_plugin_icon(str(tmp_path / "svg.png"), 28) is None
    (tmp_path / "empty.png").write_bytes(b"")
    assert load_plugin_icon(str(tmp_path / "empty.png"), 28) is None
    assert load_plugin_icon(str(tmp_path / "missing.png"), 28) is None and load_plugin_icon(None, 28) is None
    monkeypatch.setattr(plugin_icons, "MAX_ICON_BYTES", 10)
    assert load_plugin_icon(str(tmp_path / "ok.png"), 28) is None


def test_the_letters_tell_plugins_apart():
    assert letter_labels(["Color Tools", "Fourier", "図を読む", "図を描く"]) == ["CT", "Fo", "図", "図を"]
    many = letter_labels([f"Plugin {i:02}" for i in range(30)] + ["", "!!", "a"])
    assert len(set(many)) == len(many)


def test_the_line_icons_exist_and_differ():
    names = list(plugin_icons.LINE_ICONS.values())
    assert len(set(names)) == len(names) and "puzzle" not in names
    for name in names:
        assert os.path.isfile(resource_path(os.path.join("assets", "icons", f"{name}.svg")))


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


# --- 左の帯に固定したプラグイン ---

def bring_up(tab, height=800):
    tab.resize(1200, height)
    QApplication.processEvents()
    return tab.plugin_page, tab.activity_rail


def test_a_pinned_panel_opens_with_one_press_from_any_page(make_tab):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    write_plugin(make_tab.root, "panels", PANELS)
    write_plugin(make_tab.root, "menu", MENU_ONLY)
    tab = make_tab()
    page, rail = bring_up(tab)
    # 起動した直後は一覧から。パネルを持つものは、最初から固定してある
    assert page.views.currentWidget() is page.list_view and rail.marked_button() is rail.page_button("plugins")
    assert sorted(rail.pin_keys()) == ["both", "panels"]
    rail.page_button("datasets").click()
    pin = rail.pin_button("both")
    pin.click()
    assert tab.left_panel.currentWidget() is page and page.views.currentWidget() is page.panel_view
    assert page.panel_stack.currentWidget() is tab._plugin_panels["Both の表"]
    assert rail.marked_button() is pin and pin.isChecked() and not rail.page_button("plugins").isChecked()
    page.panel_stack.currentWidget().setText("途中の入力")

    # 別のページへ移っても、もう1回で戻る
    rail.page_button("analysis").click()
    assert rail.marked_button() is rail.page_button("analysis") and not pin.isChecked()
    pin.click()
    assert page.panel_stack.currentWidget().text() == "途中の入力" and pin.isChecked()

    # パネルが2つ以上なら、最後に出したものから続ける
    tab.show_plugin_panel("もう1つ")
    assert rail.marked_button() is rail.pin_button("panels")
    pin.click()
    rail.pin_button("panels").click()
    assert page.panel_stack.currentWidget() is tab._plugin_panels["もう1つ"]

    # パズルは、いつも一覧(パネルを出しているときに押しても)
    rail.page_button("plugins").click()
    assert page.views.currentWidget() is page.list_view and rail.marked_button() is rail.page_button("plugins")
    pin.click()
    page.back_button.click()
    assert rail.page_button("plugins").isChecked() and not pin.isChecked()
    second = make_tab()
    assert second.plugin_page.views.currentWidget() is second.plugin_page.list_view


def test_what_is_pinned_is_remembered(make_tab):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    write_plugin(make_tab.root, "menu", MENU_ONLY)
    tab, other = make_tab(), make_tab()
    page, rail = bring_up(tab)
    trigger(page, "both", "帯から外す")
    trigger(page, "menu", "帯に固定する")
    assert rail.pin_keys() == ["menu"] == other.activity_rail.pin_keys()  # ほかのタブの帯も一緒に変わる
    restarted = make_tab()
    assert restarted.activity_rail.pin_keys() == ["menu"]
    # 固定を外したものも一覧と ≡ から開け、印はパズルに付く
    restarted.show_plugin_panel("Both の表")
    assert restarted.activity_rail.marked_button() is restarted.activity_rail.page_button("plugins")
    trigger(restarted.plugin_page, "both", "帯に固定する")
    assert restarted.activity_rail.marked_button() is restarted.activity_rail.pin_button("both")

    # 後から入れたパネルのプラグインは、選んでいないので最初から出る
    app_settings.PLUGIN_RAIL_PINS.write(restarted.settings, "壊れた設定")
    assert make_tab().activity_rail.pin_keys() == ["both"]


def test_a_pinned_plugin_without_a_panel_keeps_the_selected_page(make_tab):
    write_plugin(make_tab.root, "menu", MENU_ONLY)
    tab = make_tab()
    page, rail = bring_up(tab)
    trigger(page, "menu", "帯に固定する")
    rail.page_button("notes").click()
    rail.pin_button("menu").click()
    from graphica_plugin_menu import ran
    assert ran == [("open", tab.plugin_context("menu"))]
    assert rail.current_page() == "notes" and rail.marked_button() is rail.page_button("notes")
    assert rail.page_button("notes").isChecked() and not rail.pin_button("menu").isChecked()
    assert shortcut_text("Ctrl+Alt+M") in rail.pin_button("menu").toolTip()


def test_right_click_on_the_rail_adds_and_removes(make_tab, monkeypatch):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    write_plugin(make_tab.root, "menu", MENU_ONLY)
    write_plugin(make_tab.root, "processing", PROCESSING)
    page, rail = bring_up(make_tab())
    menus = []
    monkeypatch.setattr(page, "_popup", lambda menu, pos: menus.append(menu))
    rail.pin_button("both").customContextMenuRequested.emit(QPoint(3, 3))
    next(a for a in menus[-1].actions() if a.text() == "帯から外す").trigger()
    assert rail.pin_keys() == []
    rail.page_button("plugins").customContextMenuRequested.emit(QPoint(3, 3))
    choices = menus[-1].actions()[1:]
    assert [(a.text(), a.isChecked()) for a in choices] == [("Both の表", False), ("読む", False)]
    choices[0].trigger()
    assert rail.pin_keys() == ["both"]


def test_disabled_and_failed_plugins_are_not_on_the_rail(make_tab, monkeypatch):
    write_plugin(make_tab.root, "off", MENU_AND_PANEL)
    write_plugin(make_tab.root, "failed", PANELS + "    raise RuntimeError('止まる')\n")
    app_settings.DISABLED_PLUGINS.write(app_settings.open_settings(), ["off"])
    app_settings.PLUGIN_RAIL_PINS.write(app_settings.open_settings(), '{"off": true, "failed": true}')
    page, rail = bring_up(make_tab())
    assert len(page.rows) == 2 and rail.pin_keys() == []


def test_a_low_window_hides_the_pins_that_do_not_fit(make_tab):
    without = PlotterApp(run_startup_checks=False, tab_id=2)
    minimum = without.activity_rail.minimumSizeHint().height()
    for i in range(20):
        write_plugin(make_tab.root, f"p{i:02}", MENU_AND_PANEL.replace("Both の表", f"パネル {i:02}"))
    plugin_api_module._singleton_api = plugin_api_module._singleton_manager = None
    tab = make_tab()
    page, rail = bring_up(tab)
    assert rail.minimumSizeHint().height() == minimum
    rail.setParent(None)  # 窓の配置に大きさを戻されないよう、帯だけにする
    rail.show()
    for height in (900, 620, 500, minimum):
        rail.resize(rail.width(), height)
        shown = [b for b in (rail.pin_button(k) for k in rail.pin_keys()) if not b.isHidden()]
        assert len(shown) < 20 and shown == [rail.pin_button(k) for k in rail.pin_keys()[:len(shown)]]
        lowest = max([b.geometry().bottom() for b in shown], default=0)
        assert lowest < min(b.geometry().top() for b in rail._bottom_buttons)
        assert not any(b.geometry().intersects(p.geometry()) for b in shown for p in rail._page_buttons.values())
    # 出ていないものを一覧から開くと、印はパズルに付く。広げて出てきたら、そちらへ移る
    tab.show_plugin_panel("パネル 00")
    assert rail.marked_button() is rail.page_button("plugins")
    rail.resize(rail.width(), 800)
    assert rail.marked_button() is rail.pin_button("p00")


# --- 帯ができた版の最初の起動 ---

@pytest.fixture
def restart(make_tab, monkeypatch):
    """前の版の設定(印も固定の設定も無い)から始め、呼ぶたびに起動し直したタブを返す。"""
    from graphica.gui import plugin_update_flow

    # 最初のタブだけが行う復元の確認・案内・更新の確認は、ここでは要らない
    for name in ("_check_autosave_recovery", "_check_first_launch", "_start_startup_update_check"):
        monkeypatch.setattr(PlotterApp, name, lambda self: None)
    monkeypatch.setattr(plugin_update_flow, "start_startup_check", lambda app: None)

    def run(safe_mode=False):
        monkeypatch.setattr(plugin_api_module, "_singleton_api", None)
        monkeypatch.setattr(plugin_api_module, "_singleton_manager", None)
        monkeypatch.setattr(plugin_api_module, "_safe_mode_enabled", safe_mode)
        return make_tab(first_tab=True)
    return run


def first_pins_done():
    return app_settings.PLUGIN_RAIL_FIRST_PINS_DONE.read(app_settings.open_settings())


def test_the_first_start_pins_every_installed_plugin_once(make_tab, restart):
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    write_plugin(make_tab.root, "menu", MENU_ONLY)
    write_plugin(make_tab.root, "processing", PROCESSING)  # 開くものが無い
    write_plugin(make_tab.root, "off", MENU_ONLY)
    write_plugin(make_tab.root, "failed", "raise RuntimeError('止まる')\n")
    app_settings.DISABLED_PLUGINS.write(app_settings.open_settings(), ["off"])
    tab = restart()
    assert sorted(tab.activity_rail.pin_keys()) == ["both", "menu"] and first_pins_done()
    assert sorted(make_tab().activity_rail.pin_keys()) == ["both", "menu"]  # 2つ目のタブ

    # 外したものは戻らず、後から入れたパネルの無いものは出ない(パネルのあるものは今の決まりどおり出る)
    trigger(tab.plugin_page, "menu", "帯から外す")
    trigger(tab.plugin_page, "both", "帯から外す")
    write_plugin(make_tab.root, "later_menu", MENU_ONLY.replace("Alt+M", "Alt+L"))
    write_plugin(make_tab.root, "later_panel", MENU_AND_PANEL.replace("Both の表", "後の表"))
    assert restart().activity_rail.pin_keys() == ["later_panel"]


def test_the_first_start_keeps_what_the_user_chose(make_tab, restart):
    for folder in ("a", "b"):
        write_plugin(make_tab.root, folder, MENU_ONLY)
    write_plugin(make_tab.root, "both", MENU_AND_PANEL)
    app_settings.PLUGIN_RAIL_PINS.write(app_settings.open_settings(), '{"a": false, "both": false, "gone": false}')
    assert restart().activity_rail.pin_keys() == ["b"]
    assert '"gone": false' in app_settings.PLUGIN_RAIL_PINS.read(app_settings.open_settings())


def test_safe_mode_and_a_start_that_loads_nothing_wait_for_the_next_start(make_tab, restart):
    write_plugin(make_tab.root, "menu", MENU_ONLY)
    assert restart(safe_mode=True).activity_rail.pin_keys() == [] and not first_pins_done()
    write_plugin(make_tab.root, "menu", "raise RuntimeError('止まる')\n")
    assert restart().activity_rail.pin_keys() == [] and not first_pins_done()
    write_plugin(make_tab.root, "menu", MENU_ONLY + "# 直した\n")
    assert restart().activity_rail.pin_keys() == ["menu"] and first_pins_done()


def test_the_first_start_without_plugins_is_marked_too(make_tab, restart):
    assert restart().activity_rail.pin_keys() == [] and first_pins_done()
    write_plugin(make_tab.root, "menu", MENU_ONLY)
    assert restart().activity_rail.pin_keys() == []


def test_the_mark_stays_on_this_computer():
    assert app_settings.PLUGIN_RAIL_FIRST_PINS_DONE not in app_settings.EXPORTED_SETTINGS


# --- 色の欄のカラースタジオのボタン ---

def test_the_color_field_opens_color_studio(make_tab):
    write_plugin(make_tab.root, "color_studio", MENU_AND_PANEL)
    tab = make_tab()
    page, rail = bring_up(tab)
    rail.page_button("datasets").click()
    before = tab.color_picker_widget.color_name()
    changed = []
    tab.color_picker_widget.colorChanged.connect(changed.append)
    button = tab.color_studio_button
    row = tab.color_picker_widget._top_row
    assert row.indexOf(button) == row.indexOf(tab.color_picker_widget.hex_edit) + 1
    button.setEnabled(True)
    button.clicked.emit()
    assert page.panel_stack.currentWidget() is tab._plugin_panels["Both の表"]
    assert rail.marked_button() is rail.pin_button("color_studio")
    assert tab.color_picker_widget.color_name() == before and changed == []


def test_no_color_studio_button_without_the_plugin(make_tab):
    write_plugin(make_tab.root, "color_studio", MENU_AND_PANEL)
    app_settings.DISABLED_PLUGINS.write(app_settings.open_settings(), ["color_studio"])
    assert not hasattr(make_tab(), "color_studio_button")
