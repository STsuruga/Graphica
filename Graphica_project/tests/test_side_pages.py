"""左端の帯の解析・注釈・レイアウト・プラグインのページ(gui/shell/side_pages.py)。GUI 刷新 PR 4。"""
import os

import matplotlib
import pytest
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QIcon

import graphica.gui.datasets.processing as processing_module
from graphica.core import translations_en
from graphica.gui import theme
from graphica.gui.shell import side_pages
from graphica.gui.shell.side_pages import ANALYSIS_PROCESSING_KEYS, ROW_TEXT_WIDTH, ActionListPage, _in_two_lines
from test_main_window import _make_isolated_plotter_app


@pytest.fixture
def window(tmp_path, monkeypatch, qapp):
    w = _make_isolated_plotter_app(tmp_path, monkeypatch)
    yield w
    w.close()


def test_rail_has_the_five_pages_in_the_mockup_order(window):
    rail = window.activity_rail
    keys = ["datasets", "analysis", "notes", "layout", "plugins"]  # 固定したプラグインが、最後の「プラグイン」の下に並ぶ
    assert all(rail.page_button(key) is not None for key in keys)
    layout = rail.layout()
    order = [layout.itemAt(i).widget() for i in range(len(keys))]
    assert order == [rail.page_button(key) for key in keys]
    assert rail.current_page() == "datasets"


@pytest.mark.parametrize("key", ["datasets", "analysis", "notes", "plugins", "layout"])
def test_each_rail_button_shows_its_page(window, key):
    window.activity_rail.page_button(key).click()
    assert window.left_panel.currentWidget() is window._left_panel_pages[key]
    assert window.activity_rail.current_page() == key


def test_analysis_page_runs_the_same_operations_as_the_menu(window, monkeypatch):
    ran = []
    monkeypatch.setattr(processing_module, "run_operation", lambda operation, host, state: ran.append(operation.title))
    page = window._left_panel_pages["analysis"]
    texts = page.row_texts()
    assert "曲線フィット..." in texts and "ピーク検出..." in texts
    row = page.rows[texts.index("規格化(ノーマライズ)...")]
    row.click()
    assert ran == ["規格化(ノーマライズ)"]
    assert len([t for t in texts if t.endswith("...")]) >= len(ANALYSIS_PROCESSING_KEYS)


def test_notes_page_uses_the_menu_actions(window):
    page = window._left_panel_pages["notes"]
    actions = [getattr(row, 'action', None) for row in page.rows]
    assert window.annotation_action in actions and window.panel_labels_action in actions
    row = page.rows[actions.index(window.annotation_action)]
    row.click()
    assert window.annotation_action.isChecked() and row.isChecked()
    row.click()
    assert not window.annotation_action.isChecked()


def test_layout_page_follows_the_layout_edit_availability(window):
    page = window._left_panel_pages["layout"]
    actions = [getattr(row, 'action', None) for row in page.rows]
    assert window.minimap_action in actions and window.canvas_detach_action in actions
    row = page.rows[actions.index(window.layout_edit_action)]
    # 自由配置のときだけ使える(メニューと同じ QAction なので、有効・無効も一緒に変わる)
    assert row.isEnabled() == window.layout_edit_action.isEnabled()


def test_layout_page_opens_the_layout_popover(window):
    page = window._left_panel_pages["layout"]
    page.rows[page.row_texts().index("サブプロットの数・並び")].click()
    assert window.layout_popover.isVisible()
    window.layout_popover.hide()


# --- 行の頭の絵 ---

ICON_PAGES = ("analysis", "notes", "layout")


def _strongest_color(button, mode):
    """絵の線の色(縁のぼけた点を避けて、いちばん不透明な点で見る)。"""
    size = button.iconSize()
    image = button.icon().pixmap(size, mode).toImage()
    pixels = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    best = max(pixels, key=lambda pixel: pixel.alpha())
    assert best.alpha() > 0
    return best.name()


@pytest.mark.parametrize("key", ICON_PAGES)
def test_every_row_has_its_own_icon(window, key):
    rows = window._left_panel_pages[key].rows
    names = [row.icon_name for row in rows]
    assert None not in names and len(set(names)) == len(names)
    images = [row.icon().pixmap(row.iconSize()).toImage() for row in rows]
    for i, image in enumerate(images):
        assert all(image != other for other in images[i + 1:]), names[i]
    assert len({(row.iconSize().width(), row.iconSize().height()) for row in rows}) == 1


def test_row_icons_follow_the_theme_and_fade_when_disabled(window):
    rows = [row for key in ICON_PAGES for row in window._left_panel_pages[key].rows]
    seen = set()
    for dark in (False, True):
        window._on_toggle_dark_mode(dark)
        tokens = theme.current_tokens()
        seen.add(tokens["accent_fg"])
        for row in rows:
            assert _strongest_color(row, QIcon.Mode.Normal) == QColor(tokens["accent_fg"]).name(), row.icon_name
            assert _strongest_color(row, QIcon.Mode.Disabled) == QColor(tokens["text_muted"]).name(), row.icon_name
    assert len(seen) == 2


def test_row_icons_follow_the_theme_color(window, qapp):
    row = window._left_panel_pages["analysis"].rows[0]
    before = _strongest_color(row, QIcon.Mode.Normal)
    try:
        theme.apply_theme(qapp, False, "#c2410c")
        window.refresh_theme_colors()
        after = _strongest_color(row, QIcon.Mode.Normal)
        assert after == QColor(theme.current_tokens()["accent_fg"]).name() != before
    finally:
        theme.apply_theme(qapp, False, theme.DEFAULT_THEME_COLOR)


def test_an_action_change_keeps_the_row_icon(window):
    """行の絵は QAction の絵(ツールバー用の色)に戻らない。"""
    page = window._left_panel_pages["notes"]
    row = page.rows[0]
    before = row.icon().cacheKey()
    row.click()
    row.click()
    assert row.icon().cacheKey() == before


def test_a_row_without_an_icon_keeps_the_same_space(qapp):
    page = ActionListPage("解析")
    plain = page.add_command("区間積分...", lambda: None)
    with_icon = page.add_command("区間積分...", lambda: None, "sum")
    assert not plain.icon().isNull() and plain.iconSize() == with_icon.iconSize()
    assert plain.sizeHint() == with_icon.sizeHint()
    image = plain.icon().pixmap(plain.iconSize()).toImage()
    assert all(image.pixelColor(x, y).alpha() == 0 for x in range(image.width()) for y in range(image.height()))


def test_english_row_texts_fit_the_panel(window, qapp):
    """テストの画面の書体は1文字がどれも同じ幅なので、実際の書体(matplotlib に入っている DejaVu Sans)で測る。"""
    path = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans.ttf")
    font_id = QFontDatabase.addApplicationFont(path)
    try:
        font = QFont(QFontDatabase.applicationFontFamilies(font_id)[0])
        font.setPixelSize(12)
        metrics = QFontMetrics(font)
        english = translations_en.TRANSLATIONS
        texts = []
        for text in (text for key in ICON_PAGES for text in window._left_panel_pages[key].row_texts()):
            # データ処理の行は、訳した題に「...」を足して作る
            texts.append(english[text] if text in english else english[text.removesuffix("...")] + "...")
        assert not any(ord(char) > 0x3000 for text in texts for char in text)
        for text in texts:
            lines = _in_two_lines(text, metrics).split("\n")
            assert len(lines) <= 2 and " ".join(lines) == text
            assert max(metrics.horizontalAdvance(line) for line in lines) <= ROW_TEXT_WIDTH, text
    finally:
        QFontDatabase.removeApplicationFont(font_id)


def test_a_long_row_is_folded_at_a_space_when_shown(qapp, monkeypatch):
    page = ActionListPage("解析")
    text = "Outlier Detection..."
    row = page.add_command(text, lambda: None, "chart-scatter")
    short = page.add_command("Sum", lambda: None, "sum")
    row.ensurePolished()
    # 字の幅は OS の書体で違うので、使える幅のほうを「最初の1語だけが入る」幅にする
    monkeypatch.setattr(side_pages, "ROW_TEXT_WIDTH", row.fontMetrics().horizontalAdvance("Outlier De"))
    page.show()
    try:
        assert row.text() == "Outlier\nDetection..."
        assert row.height() > short.height() and row.sizeHint().height() <= row.height()
        assert row.accessibleName() == text and page.row_texts()[0] == text
        page.hide()
        page.show()
        assert row.text() == "Outlier\nDetection..."
    finally:
        page.close()
