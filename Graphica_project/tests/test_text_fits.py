"""画面と全部の窓の文字が切れず、部品の高さがそろい、横にはみ出さないこと(日本語と英語)。

画面なし(offscreen)の Qt はフォントを1つも持たず、どの文字も同じ幅で測るので、起動時と同じ Yu Gothic UI を読み込む。
無い環境(macOS など)では飛ばす。
"""
import os

import pandas as pd
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QApplication, QComboBox, QDoubleSpinBox, QLineEdit,
                               QPushButton, QTabWidget)

from graphica.__main__ import APP_FONT_FAMILIES, APP_FONT_POINT_SIZE
from graphica.core import i18n
from graphica.core.analysis import calculate_curve_fit
from graphica.core.dataset import Dataset
from graphica.gui import send_to_app, theme, ui_mode
from graphica.gui.datasets.operations.fitting import dataset_from_fit
from graphica.gui.dialogs import FitDialog
from graphica.gui.dock_layout import inspector_forms
from graphica.gui.shell.settings_popover import toggle_settings_popover
from graphica.gui.update_stale_flow import failure_kind
from graphica.gui.widgets import SegmentedControl
from graphica.gui.widgets.update_stale_notice import UpdateStaleNotice
from dialog_cases import dialog_factories
from test_main_app_window import _make_isolated_main_app_window
from text_fit import BUTTON_SIDE_ROOM, crowded_forms, cut_texts

FONT_FILES = [os.path.join(os.environ.get("SystemRoot", ""), "Fonts", name)
              for name in ("YuGothR.ttc", "YuGothM.ttc", "YuGothB.ttc")]
pytestmark = pytest.mark.skipif(not all(os.path.exists(path) for path in FONT_FILES), reason="Yu Gothic UI が無い")

PAGES = ("properties", "axes", "legend", "export")


def _pump(n=4):
    for _ in range(n):
        QApplication.instance().processEvents()


@pytest.fixture(params=["ja", "en"])
def language(request):
    previous = i18n.get_language()
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language(previous)


@pytest.fixture
def app_look(qapp):
    """文字の幅を見るので、起動したときと同じフォントと見た目にする。"""
    before = qapp.font()
    loaded = [QFontDatabase.addApplicationFont(path) for path in FONT_FILES]
    assert -1 not in loaded
    font = QFont()
    font.setFamilies(APP_FONT_FAMILIES)
    font.setPointSizeF(APP_FONT_POINT_SIZE)
    qapp.setFont(font)
    theme._last_applied_dark = None
    theme.apply_theme(qapp, dark=False)
    yield
    qapp.setFont(before)
    for font_id in loaded:
        QFontDatabase.removeApplicationFont(font_id)
    theme._last_applied_dark = None


@pytest.fixture
def window(language, app_look, tmp_path, monkeypatch):
    # 「Folica に送る」のある、欄が一番混む形で見る
    monkeypatch.setattr(send_to_app, "_sender", None)
    monkeypatch.setattr(send_to_app, "find_app", lambda winreg=None: "Folica.exe")
    # 窓は言語を設定から読み直す(_make_isolated_main_app_window と同じファイル)
    QSettings(str(tmp_path / "test_settings.ini"), QSettings.Format.IniFormat).setValue("language", language)
    window = _make_isolated_main_app_window(tmp_path, monkeypatch)
    assert i18n.get_language() == language
    window.set_ui_mode(ui_mode.ADVANCED)
    window.resize(1300, 850)
    window.show()
    tab = window.tab_widget.currentWidget()
    tab._add_dataset(Dataset(name="cooling_curve", df=pd.DataFrame({"時間_s": [1.0, 2.0], "温度_degC": [3.0, 4.0]}),
                             x_col_name="時間_s", y_col_name="温度_degC"))
    _pump()
    yield window
    window.close()


def _pages(tab):
    for page in PAGES:
        tab.inspector.show_page(page)
        scroll = tab.inspector.stack.currentWidget()
        sub_tabs = scroll.findChildren(QTabWidget)
        for index in range(sub_tabs[0].count() if sub_tabs else 1):
            if sub_tabs:
                sub_tabs[0].setCurrentIndex(index)
            _pump()
            yield f"{page}{index}", scroll


def _show_every_row(tab):
    """条件で隠れる節と行(2D・ウォーターフォール・対数・第2軸など)も全部出す。"""
    for group in (tab._prop_sections, tab._axis_tab_sections, tab._axis_sections, {"legend": tab.legend_section}):
        for entry in group.values():
            entry['section'].show()
            entry['toggle'].show()
            if 'switch' in entry:
                entry['switch'].blockSignals(True)
                entry['switch'].setChecked(True)
                entry['switch'].blockSignals(False)
            entry['toggle'].setChecked(True)
            entry['refresh_body']()
    for form in inspector_forms(tab):
        for row in range(form.rowCount()):
            form.setRowVisible(row, True)
    for slider in tab.findChildren(QAbstractSpinBox):
        if slider.property("sliderValue"):
            slider.show()
    tab._plot_type_tiles_row.hide()  # シンプルだけの行
    _pump()


def test_every_text_in_the_inspector_fits(window):
    tab = window.tab_widget.currentWidget()
    _show_every_row(tab)
    cut = {where: found for where, scroll in _pages(tab) if (found := cut_texts(scroll))}
    assert cut == {}, "\n".join(f"{where}: {text}" for where, found in cut.items() for text in found)
    assert cut_texts(tab.inspector.tab_bar) == []


def test_the_inspector_has_no_overflow_and_one_control_height(window):
    tab = window.tab_widget.currentWidget()
    _show_every_row(tab)
    for where, scroll in _pages(tab):
        assert scroll.widget().width() <= scroll.viewport().width(), where
        assert scroll.widget().minimumSizeHint().width() <= scroll.viewport().width(), where
        assert crowded_forms(scroll) == [], where
        heights = {}
        for widget in scroll.findChildren((QAbstractSpinBox)) + scroll.findChildren(QComboBox) \
                + scroll.findChildren(QLineEdit) + scroll.findChildren(QPushButton) + scroll.findChildren(SegmentedControl):
            inner = isinstance(widget.parent(), (QAbstractSpinBox, QComboBox))
            # 色見本と文字だけのリンクは、入力欄ではない
            if widget.isVisibleTo(scroll) and not inner and widget.toolTip() != i18n.tr("クリックしてパレットを開く") \
                    and widget.objectName() != "lite_more_button":
                heights.setdefault(widget.height(), widget.objectName() or type(widget).__name__)
        assert set(heights) <= {theme.CONTROL_HEIGHT}, (where, heights)


def test_a_field_made_too_narrow_is_found(window):
    tab = window.tab_widget.currentWidget()
    tab.inspector.show_page("export")
    _pump()
    spin = tab.export_preview_panel.findChildren(QDoubleSpinBox)[0]
    spin.setFixedWidth(60)
    _pump()
    assert any("10000" in text for text in cut_texts(tab.export_preview_panel))


def test_the_save_button_is_visible_at_once_in_a_window_850_high(window):
    tab = window.tab_widget.currentWidget()
    tab.inspector.show_page("export")
    _pump()
    viewport = tab.inspector.stack.currentWidget().viewport()
    button = tab.export_preview_panel.save_button
    assert button.mapTo(viewport, button.rect().bottomLeft()).y() < viewport.height()


def test_the_smallest_window_has_no_overlap(window):
    tab = window.tab_widget.currentWidget()
    for mode in (ui_mode.ADVANCED, ui_mode.LITE):
        window.set_ui_mode(mode)
        window.resize(window.minimumSizeHint())
        _pump()
        assert crowded_forms(tab) == [], mode


def test_the_save_and_copy_buttons_keep_their_width_and_side_room_in_every_state(window):
    tab = window.tab_widget.currentWidget()
    tab.inspector.show_page("export")
    _pump()
    panel = tab.export_preview_panel
    buttons = (panel.copy_button, panel.save_button)
    widths = set()
    for change in ("show_idle", "show_busy", "show_done"):
        for button in buttons:
            getattr(button, change)()
        _pump()
        widths.add((panel.copy_format_segments.width(), *(button.width() for button in buttons)))
        for button in buttons:
            shown = button._fitting_look()
            assert shown.text == button.look.text
            assert button.width() - button._width_of(shown) >= 2 * BUTTON_SIDE_ROOM, (change, button.text())
    assert len(widths) == 1
    panel.save_button.setFixedWidth(panel.save_button.width() - 4)
    assert any(panel.save_button._looks[0].text in text for text in cut_texts(panel))


def _add_fit(tab):
    source = tab.project.datasets[0]
    source.df = pd.DataFrame({"時間_s": [1.0, 2.0, 3.0, 4.0], "温度_degC": [3.0, 5.1, 6.9, 9.0]})
    kind = "線形 (y = ax + b)"
    fit = calculate_curve_fit(source.x_data, source.y_data, kind)
    tab._add_dataset(dataset_from_fit(source, fit, kind, *(None,) * 7, "linear", "curve_fit")[0])
    tab.ui.dataset_list_widget.setCurrentItem(tab._get_dataset_tree_item(source))
    _pump()


def _panels(window, tab):
    for page in ("table", "fit", "residual", "provenance", "log"):
        tab.bottom_panel.show_page(page)
        yield f"bottom_{page}", window
    for page in ("analysis", "notes", "plugins", "layout", "datasets"):
        tab.activity_rail.select_page(page)
        yield f"left_{page}", window
    toggle_settings_popover(tab, tab.settings_rail_button)
    yield "settings_popover", tab.settings_popover
    tab.settings_popover.hide()
    tab.layout_popover.show()
    yield "layout_popover", tab.layout_popover
    tab.layout_popover.hide()
    notice = UpdateStaleNotice(window, 16, failure_kind("x"))
    notice.show_notice()
    tab.removal_announcer.announce("「cooling_curve」を一覧から消しました")
    yield "notices", window
    notice.close()


def _problems(shown):
    """場所 -> 切れている文字と重なっている部品。"""
    found = {}
    for where, widget in shown:
        _pump()
        if bad := cut_texts(widget) + crowded_forms(widget):
            found[where] = bad
    return found


def test_every_text_in_the_other_panels_fits(window):
    tab = window.tab_widget.currentWidget()
    _add_fit(tab)
    assert _problems(_panels(window, tab)) == {}
    window.set_ui_mode(ui_mode.LITE)
    assert _problems([("lite", window)]) == {}


def test_every_text_on_the_start_screen_fits(window):
    tab = window.tab_widget.currentWidget()
    tab.ui.dataset_list_widget.setCurrentItem(tab._get_dataset_tree_item(tab.project.datasets[0]))
    tab.ui.dataset_list_widget.currentItem().setSelected(True)
    tab._on_remove_dataset()
    _pump()
    assert tab.empty_state.screen.isVisible()
    assert _problems([("start", window)]) == {}


def _in_a_table(widget, root):
    while (widget := widget.parentWidget()) is not None and widget is not root:
        if isinstance(widget, QAbstractItemView):
            return True
    return False


def _odd_heights(root):
    """1行の部品のうち、決めた高さでないもの。大きさを自分で決めたボタン(flat)と、表の中の欄は除く。"""
    kinds = (QPushButton, QComboBox, QLineEdit, QAbstractSpinBox)
    return [f"{type(w).__name__} {w.objectName()} {w.height()}" for kind in kinds for w in root.findChildren(kind)
            if w.isVisibleTo(root) and not isinstance(w.parent(), (QAbstractSpinBox, QComboBox))
            and not (isinstance(w, QPushButton) and w.isFlat()) and not _in_a_table(w, root)
            and w.objectName() != "plugin_row_button" and w.height() != theme.CONTROL_HEIGHT]


def test_every_text_in_the_dialogs_fits_and_the_fields_have_one_height(language, app_look, tmp_path):
    problems, heights = {}, {}
    for name, make in dialog_factories(tmp_path).items():
        dialog = make()
        if hasattr(dialog, "param_checkbox"):
            dialog.param_checkbox.setChecked(True)
        dialog.show()
        problems |= _problems([(name, dialog)])
        if odd := _odd_heights(dialog):
            heights[name] = odd
        dialog.close()
        dialog.deleteLater()
    assert problems == {}
    assert heights == {}


def test_the_limits_of_a_coefficient_are_readable_without_scrolling(app_look):
    dialog = FitDialog(x_min=0.0, x_max=10.0)
    dialog.show()
    _pump()
    assert dialog.param_table.horizontalScrollBar().maximum() == 0
    assert not cut_texts(dialog)
    dialog.param_table.cellWidget(0, 4).setFixedWidth(90)
    _pump()
    assert any("-1000000000000" in text for text in cut_texts(dialog))
    dialog.close()
