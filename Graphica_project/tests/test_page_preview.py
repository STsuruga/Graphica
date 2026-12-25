"""用紙に置いて大きさを決める窓(gui/page_preview.py)と、「エクスポート」タブの「文字も一緒に縮める」。"""
import io
import re

import numpy as np
import pandas as pd
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from graphica.core.dataset import Dataset
from graphica.gui import dialog_dirs, notify
from graphica.gui import export_preview_panel as panel_module
from graphica.gui.page_preview import LANDSCAPE, PORTRAIT, anchored_rect, resized_by_handle
from tests.test_main_window import _make_isolated_plotter_app

MM = "ミリメートル (mm)"
CORNER, RIGHT_EDGE = (1.0, 1.0), (1.0, 0.5)


@pytest.fixture
def window(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    x = np.linspace(0, 10, 30)
    window._add_dataset(Dataset(name="sin", df=pd.DataFrame({"x": x, "y": np.sin(x)}), x_col_name="x", y_col_name="y"),
                        None, select=True)
    window.project.all_plot_settings[0].update({"x_label": "X", "legend_visible": True})
    window._update_plot()
    return window


@pytest.fixture
def panel(window):
    panel = window.export_preview_panel
    panel.unit_combo.setCurrentIndex(panel.unit_combo.findData(MM))
    _set_size(panel, 120, 80)
    return panel


@pytest.fixture
def page(panel):
    panel.page_preview_button.click()
    page = panel.page_preview_window
    page.redraw_graph()
    return page


def _set_size(panel, width, height):
    panel.width_spinbox.setValue(width)
    panel.height_spinbox.setValue(height)


def _size(panel):
    return panel.width_spinbox.value(), panel.height_spinbox.value()


def _drag(view, handle, dx, dy, release=True):
    start = (view.handle_points()[handle] if handle else view._to_screen(view.graph).center()).toPoint()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=start)
    for step in (0.5, 1.0):
        QTest.mouseMove(view, start + QPoint(round(dx * step), round(dy * step)))
    if release:
        QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=start + QPoint(dx, dy))


# --- 大きさの計算 ---

@pytest.mark.parametrize("handle, delta, expected", [
    ((1.0, 1.0), (20, -5), (120, 45)),
    ((0.0, 0.0), (20, -5), (80, 55)),
    ((1.0, 0.5), (20, 99), (120, 50)),
    ((0.5, 0.0), (99, 10), (100, 40)),
])
def test_free_resize_follows_the_mouse(handle, delta, expected):
    assert resized_by_handle(QRectF(10, 10, 100, 50), handle, *delta, keep_aspect=False) == pytest.approx(expected)


@pytest.mark.parametrize("handle, delta", [((1.0, 1.0), (30, 0)), ((0.0, 1.0), (30, 30)), ((0.5, 1.0), (0, 25)),
                                           ((1.0, 1.0), (-900, -900))])
def test_resize_keeps_the_aspect_ratio(handle, delta):
    width, height = resized_by_handle(QRectF(10, 10, 100, 50), handle, *delta, keep_aspect=True)
    assert width / height == pytest.approx(2) and height >= 5


def test_the_opposite_side_stays_still():
    start = QRectF(10, 20, 100, 50)
    assert anchored_rect(start, (0.0, 0.0), 80, 40).bottomRight() == start.bottomRight()
    assert anchored_rect(start, (1.0, 0.5), 80, 40).center().y() == start.center().y()


# --- 窓とタブの欄 ---

def test_dragging_a_corner_changes_the_fields_of_the_tab_and_redraws_only_after_release(panel, page, monkeypatch):
    monkeypatch.setattr(panel, "_render_full_figure_pixmap", lambda *a: pytest.fail("つまんでいる間に描き直した"))
    before = page.view.graph.topLeft()
    outdated = []
    panel.preview_outdated.connect(lambda: outdated.append(_size(panel)))
    _drag(page.view, CORNER, -60, -40, release=False)
    page.redraw_graph()
    width, height = _size(panel)
    assert width < 110 and width / height == pytest.approx(1.5, abs=0.01)
    assert page.view.graph.topLeft() == before
    assert (page.view.graph.width(), page.view.graph.height()) == pytest.approx((width, height), abs=1e-6)
    assert not outdated
    QTest.mouseRelease(page.view, Qt.MouseButton.LeftButton)
    assert outdated == [(width, height)]


def test_an_edge_changes_one_side_when_the_ratio_is_free(panel, page):
    page.keep_aspect_checkbox.setChecked(False)
    _drag(page.view, RIGHT_EDGE, 40, 0)
    assert _size(panel)[0] > 125 and _size(panel)[1] == 80


def test_moving_the_graph_changes_no_size_and_keeps_its_center_on_the_page(panel, page):
    _drag(page.view, None, 5000, 30)
    assert _size(panel) == (120, 80)
    assert page.view.graph.center().x() == pytest.approx(210)
    page.center_button.click()
    assert page.view.graph.center().x() == pytest.approx(105)


def test_typing_in_the_tab_resizes_the_graph_on_the_page(panel, page):
    _set_size(panel, 90, 70)
    assert (page.view.graph.width(), page.view.graph.height()) == pytest.approx((90, 70))
    assert (page.width_spinbox.value(), page.height_spinbox.value()) == (90, 70)
    assert page.share_label.text() == "用紙の幅の 43%"


def test_width_buttons(panel, page):
    page.half_width_button.click()
    assert _size(panel) == (105, 70)
    page.full_width_button.click()
    assert _size(panel) == (210, 140)
    page.page_combo.setCurrentIndex(page.page_combo.findData("スライド 16:9"))
    page.full_width_button.click()   # 幅に合わせると高さが 225.8mm になり、スライドから出る
    assert _size(panel) == pytest.approx((285.8, 190.5), abs=0.1)
    page.keep_aspect_checkbox.setChecked(False)
    page.full_width_button.click()
    assert _size(panel) == pytest.approx((338.7, 190.5), abs=0.1)


def test_page_sizes_and_orientation(page):
    assert page.view.page == (210, 297)
    page.page_combo.setCurrentIndex(page.page_combo.findData("B4 (JIS)"))
    assert page.view.page == (257, 364)
    page.page_combo.setCurrentIndex(page.page_combo.findData("スライド 4:3"))
    assert page.view.page == (254, 190.5) and page.orientation.currentData() == LANDSCAPE
    page.orientation.setCurrentIndex(page.orientation.findData(PORTRAIT))
    assert page.view.page == (190.5, 254)


@pytest.mark.parametrize("unit", ["ピクセル (px)", "インチ (in)", "センチメートル (cm)", MM])
def test_any_unit_gives_the_same_physical_size(panel, page, unit):
    panel.unit_combo.setCurrentIndex(panel.unit_combo.findData(unit))
    page.half_width_button.click()
    assert page.view.graph.width() == pytest.approx(105, abs=0.15)
    assert panel.output_size_inches()[0] * 25.4 == pytest.approx(105, abs=0.15)


def test_a_graph_larger_than_the_page_is_still_reachable(panel, page):
    _set_size(panel, 2000, 1500)
    area = page.view.rect()
    assert all(area.contains(point.toPoint()) for point in page.view.handle_points().values())


def test_the_window_is_hidden_with_its_tab_and_comes_back(window, page):
    window.hide()
    assert not page.isVisible()
    window.show()
    assert page.isVisible()
    page.close()
    window.hide()
    window.show()
    assert not page.isVisible()


def test_changes_of_the_figure_reach_the_window_while_the_tab_is_behind(window, page):
    page._timer.stop()
    window._update_plot()
    assert page._timer.isActive()


# --- 文字も一緒に縮める ---

def test_scaling_keeps_the_ratio_and_starts_from_the_size_when_turned_on(panel):
    panel.scale_text_checkbox.setChecked(True)
    assert panel.text_scale() == 1
    panel.width_spinbox.setValue(60)
    assert _size(panel) == (60, 40) and panel.text_scale() == pytest.approx(0.5)
    panel.height_spinbox.setValue(20)
    assert _size(panel) == (30, 20) and panel.text_scale() == pytest.approx(0.25)
    assert "25%" in panel.text_scale_label.text() and not panel.text_scale_label.isHidden()
    panel.scale_text_checkbox.setChecked(False)
    assert panel.text_scale() == 1 and _size(panel) == (30, 20) and panel.text_scale_label.isHidden()


@pytest.mark.parametrize("unit", ["ピクセル (px)", "インチ (in)", "センチメートル (cm)"])
def test_switching_the_unit_is_not_a_change_of_scale(panel, unit):
    panel.scale_text_checkbox.setChecked(True)
    panel.unit_combo.setCurrentIndex(panel.unit_combo.findData(unit))
    assert panel.text_scale() == 1


def test_journal_width_scales_the_whole_graph(panel):
    panel.scale_text_checkbox.setChecked(True)
    panel.size_preset_combo.setCurrentIndex(panel.size_preset_combo.findData(85.0))
    assert _size(panel) == pytest.approx((85, 56.7)) and panel.text_scale() == pytest.approx(85 / 120)


def test_the_window_shows_the_scaled_text_sizes(panel, page):
    size, original = page.text_size_rows["axis_label"][1:]
    before = float(size.text().split()[0])
    assert original.text() == ""
    page.scale_text_checkbox.click()
    assert panel.scale_text_checkbox.isChecked() and not page.keep_aspect_checkbox.isEnabled()
    panel.width_spinbox.setValue(60)
    assert float(size.text().split()[0]) == pytest.approx(before / 2, abs=0.05)
    assert str(before).removesuffix(".0") in original.text()
    assert page.text_size_rows["title"][0].isHidden()   # 題名の無い図では行を出さない
    panel.scale_text_checkbox.setChecked(False)
    assert not page.scale_text_checkbox.isChecked() and float(size.text().split()[0]) == before


def _copied_svg(panel):
    panel.copy_format_combo.setCurrentText("SVG")
    panel.copy_to_clipboard()
    mime = QApplication.clipboard().mimeData()
    return bytes(mime.data("image/svg+xml")).decode("utf-8"), QApplication.clipboard().image()


def test_copy_and_the_shown_sizes_match_the_text_in_the_output(panel, page):
    panel.scale_text_checkbox.setChecked(True)
    panel.width_spinbox.setValue(60)
    page.redraw_graph()
    svg, image = _copied_svg(panel)
    width = float(re.search(r'\swidth="([\d.]+)pt"', svg).group(1))
    view_box = float(re.search(r'viewBox="0 0 ([\d.]+)', svg).group(1))
    assert width == pytest.approx(60 / 25.4 * 72, abs=0.01)
    assert (image.width(), image.height()) == (round(60 / 25.4 * 150), round(40 / 25.4 * 150))
    in_svg = {float(v) * width / view_box for v in re.findall(r"font(?:-size)?: (?:\w+ )*?([\d.]+)px", svg)}
    shown = {float(page.text_size_rows[kind][1].text().split()[0]) for kind in ("axis_label", "tick", "legend")}
    assert in_svg and shown == {round(v, 1) for v in in_svg}


@pytest.mark.parametrize("scale_on", [False, True])
def test_save_uses_the_scale(panel, tmp_path, monkeypatch, scale_on):
    panel.scale_text_checkbox.setChecked(scale_on)
    _set_size(panel, 60, 40)
    path = tmp_path / "figure.png"
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (str(path), ""))
    figures = []
    original = panel_module.save_figure
    monkeypatch.setattr(panel_module, "save_figure", lambda fig, *a, **k: (
        figures.append(tuple(fig.get_size_inches() * 25.4)), original(fig, *a, **k)))
    panel.save_to_chosen_file()
    assert figures == [pytest.approx((120, 80) if scale_on else (60, 40), abs=0.1)]
    image = Image.open(io.BytesIO(path.read_bytes()))
    assert image.size == (round(60 / 25.4 * 150), round(40 / 25.4 * 150))


def test_a_format_that_cannot_be_scaled_is_refused_with_a_message(panel, tmp_path, monkeypatch):
    path = tmp_path / "figure.webp"
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (str(path), ""))
    messages = []
    monkeypatch.setattr(notify, "warning", lambda *a, **k: messages.append(a[1]))
    panel.scale_text_checkbox.setChecked(True)
    panel.width_spinbox.setValue(60)
    panel.save_to_chosen_file()
    assert messages and not path.exists()


# --- 書き出しのボタン ---

def test_the_buttons_of_the_window_run_the_export_of_the_tab(panel, page, monkeypatch):
    calls = []
    monkeypatch.setattr(panel, "copy_to_clipboard", lambda *a: calls.append(("copy", a)))
    monkeypatch.setattr(panel, "save_to_chosen_file", lambda *a: calls.append(("save", a)))
    page.copy_button.click()
    page.save_button.click()
    assert calls == [("copy", (page,)), ("save", (page,))]


def test_the_copy_format_is_shared_with_the_tab(panel, page):
    assert page.copy_format_segments.currentData() == panel.copy_format_combo.currentText() == "PNG"
    page.copy_format_segments.setCurrentIndex(page.copy_format_segments.findData("SVG"))
    assert panel.copy_format_combo.currentText() == "SVG" == panel.copy_format_segments.currentData()
    panel.copy_format_segments.setCurrentIndex(panel.copy_format_segments.findData("PNG"))
    assert page.copy_format_segments.currentData() == "PNG"


@pytest.mark.parametrize("from_window", [False, True])
def test_dialogs_and_messages_appear_over_the_window_that_was_used(
        window, panel, page, tmp_path, monkeypatch, from_window):
    window.project.datasets[0].alpha = 0.5
    parents = []
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda parent, *a, **k: (
        parents.append(parent), (str(tmp_path / "figure.eps"), ""))[1])
    monkeypatch.setattr(notify, "warning", lambda parent, *a, **k: parents.append(parent))
    monkeypatch.setattr(panel_module.motion, "toast", lambda widget, text: parents.append(widget))
    (page.save_button if from_window else panel.save_button).click()
    assert (tmp_path / "figure.eps").exists()
    assert parents == [page if from_window else window] * 3


def test_the_notice_does_not_cover_the_buttons(panel, page, tmp_path, monkeypatch):
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (str(tmp_path / "figure.png"), ""))
    page.save_button.click()
    assert page.view._toast.isVisible() and page.view._toast.parentWidget() is page.view


def test_the_buttons_stay_visible_in_a_small_window(page):
    page.resize(page.minimumSizeHint())
    QApplication.processEvents()
    areas = [QRect(widget.mapTo(page, QPoint(0, 0)), widget.size())
             for widget in (page.copy_format_segments, page.copy_button, page.save_button)]
    assert all(page.rect().contains(area) for area in areas)
    assert not any(a.intersects(b) for i, a in enumerate(areas) for b in areas[i + 1:])
    bottom_of_fields = page.side_scroll.mapTo(page, QPoint(0, page.side_scroll.height())).y()
    assert all(area.top() >= bottom_of_fields for area in areas)


def test_a_tiny_scaled_graph_is_still_previewed_and_copied(panel, page):
    """縮めた後の解像度のままでは、文字が1画素より小さくなって描けない。"""
    panel.scale_text_checkbox.setChecked(True)
    panel.width_spinbox.setValue(6)
    page.redraw_graph()
    assert page.view.pixmap is not None
    svg, image = _copied_svg(panel)
    assert svg and image.width() == round(6 / 25.4 * 150)


def test_no_data_shows_a_message_on_the_page(window, page, monkeypatch):
    monkeypatch.setattr(window.export_preview_panel, "_render_full_figure_pixmap", lambda *a: None)
    page.redraw_graph()
    assert page.view.pixmap is None and page.view.message
    page.view.grab()


def test_every_text_of_the_window_has_an_english_translation(panel, page):
    from PySide6.QtWidgets import QAbstractButton, QLabel

    from graphica.core.translations_en import TRANSLATIONS

    texts = {w.text() for kind in (QLabel, QAbstractButton) for w in page.findChildren(kind)}
    texts |= {w.toolTip() for w in page.findChildren(QAbstractButton)} | {page.windowTitle()}
    texts |= {page.page_combo.itemText(i) for i in range(page.page_combo.count())}
    japanese = {text for text in texts if re.search("[ぁ-んァ-ヶ一-龥]", text)}
    filled = {"用紙の幅の 57%"}   # 数字を埋めた後の文字
    assert japanese - filled <= set(TRANSLATIONS)


# --- 窓の数値の欄 ---

def test_typing_in_the_window_keeps_the_ratio_only_while_it_is_locked(panel, page):
    page.width_spinbox.setValue(90)
    assert _size(panel) == (90, 60)
    page.height_spinbox.setValue(40)
    assert _size(panel) == (60, 40)
    page.keep_aspect_checkbox.click()
    page.height_spinbox.setValue(70)
    assert _size(panel) == (60, 70)
    page.keep_aspect_checkbox.click()
    page.width_spinbox.setValue(120)
    assert _size(panel) == (120, 140)


def test_the_locked_ratio_does_not_drift_by_rounding(panel, page):
    panel.unit_combo.setCurrentIndex(panel.unit_combo.findData("ピクセル (px)"))
    before = _size(panel)
    for width in (7, 11, 3, before[0]):
        page.width_spinbox.setValue(width)
    assert _size(panel) == before


def test_a_typed_height_is_kept_while_the_text_is_scaled(panel, page):
    _set_size(panel, 40, 120)
    page.scale_text_checkbox.click()
    page.height_spinbox.setValue(100)
    assert _size(panel) == pytest.approx((33.3, 100))


def test_half_typed_numbers_do_not_resize_the_graph(panel, page):
    page.width_spinbox.selectAll()
    QTest.keyClicks(page.width_spinbox, "95")
    assert _size(panel) == (120, 80)
    QTest.keyClick(page.width_spinbox, Qt.Key.Key_Return)
    assert _size(panel) == pytest.approx((95, 63.3))


def test_the_unit_is_shared_with_the_tab(panel, page):
    page.unit_segments.setCurrentIndex(page.unit_segments.findData("センチメートル (cm)"))
    assert panel.unit_combo.currentData() == "センチメートル (cm)"
    assert (page.width_spinbox.value(), page.height_spinbox.value()) == (12, 8) == _size(panel)
    assert "120.0 × 80.0 mm" in page.share_label.text()


def test_scaling_the_text_locks_the_ratio_and_gives_the_choice_back(page):
    page.keep_aspect_checkbox.click()
    page.scale_text_checkbox.click()
    assert page.keep_aspect_checkbox.isChecked() and not page.keep_aspect_checkbox.isEnabled()
    page.scale_text_checkbox.click()
    assert not page.keep_aspect_checkbox.isChecked() and page.keep_aspect_checkbox.isEnabled()


def test_no_button_text_is_cut_off_with_a_larger_font(page):
    from PySide6.QtWidgets import QPushButton

    font = page.font()
    font.setPointSizeF(11)
    page.setFont(font)
    QApplication.processEvents()
    for button in page.findChildren(QPushButton):
        assert button.width() >= button.sizeHint().width(), button.text()


def test_the_legend_is_settled_only_while_the_text_is_scaled(panel):
    def location():
        return panel._make_temp_canvas_for_full_figure(4, 3, 50).fig.axes[0].get_legend()._loc

    assert location() == 0
    panel.scale_text_checkbox.setChecked(True)
    assert isinstance(location(), tuple)
