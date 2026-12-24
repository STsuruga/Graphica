"""「用紙に置いて確認」の余白(core/page_margins.py と gui/page_preview.py)。"""
import json

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QApplication, QMessageBox, QScrollArea

from graphica.core.page_margins import (MAX_NAME_LENGTH, MarginPreset, PageMarginError, PageMargins, body_area,
                                        dump_presets, parse_presets, put_preset, remove_preset, rename_preset)
from graphica.gui import dialog_dirs, notify
from graphica.gui.app_settings import PAGE_MARGIN_PRESETS
from graphica.gui.dialogs import PageMarginManagerDialog
from tests.test_page_preview import CORNER, _drag, _set_size, _size, page, panel, window  # noqa: F401

THESIS = MarginPreset("要旨", PageMargins(20, 25, 30, 20))
POSTER = MarginPreset("ポスター", PageMargins(10, 10, 10, 10))


# --- 登録簿 ---

def test_the_text_area_is_the_page_without_the_margins():
    assert body_area((210, 297), THESIS.margins) == (30, 20, 160, 252)
    assert body_area((210, 297), PageMargins()) is None


@pytest.mark.parametrize("margins", [(0, 0, 105, 105), (200, 200, 0, 0), (500, 500, 500, 500), (0, 0, 103, 103)])
def test_margins_that_leave_no_room_have_no_text_area(margins):
    assert body_area((210, 297), PageMargins(*margins)) is None


def test_presets_survive_saving_in_their_order():
    presets = [THESIS, POSTER]
    assert parse_presets(dump_presets(presets)) == presets


@pytest.mark.parametrize("raw", ["", None, "{", "3", '{"name": "a"}', '"text"', 5])
def test_an_unreadable_value_is_an_empty_list(raw):
    assert parse_presets(raw) == []


def test_only_the_broken_entries_are_dropped():
    good = {"name": "a", "top": 1, "bottom": 2, "left": 3, "right": 4.25}
    entries = [good, 3, {"name": "b"}, {**good, "name": ""}, {**good, "name": 5}, {**good, "name": "c", "top": "1"},
               {**good, "name": "d", "top": -1}, {**good, "name": "e", "top": float("nan")},
               {**good, "name": "f", "top": True}, {**good, "name": "g", "top": 10 ** 400}, {**good, "top": 9},
               {**good, "name": "x" * (MAX_NAME_LENGTH + 1)}, {**good, "name": "z"}]
    presets = parse_presets(json.dumps(entries))
    assert [preset.name for preset in presets] == ["a", "z"]
    assert presets[0].margins == PageMargins(1, 2, 3, 4.2)


def test_editing_the_presets():
    presets = put_preset(put_preset([], " 要旨 ", THESIS.margins), "ポスター", POSTER.margins)
    assert presets == [THESIS, POSTER]
    assert put_preset(presets, "要旨", POSTER.margins)[0] == MarginPreset("要旨", POSTER.margins)
    assert rename_preset(presets, 0, "予稿")[0] == MarginPreset("予稿", THESIS.margins)
    assert rename_preset(presets, 0, "要旨") == presets
    assert remove_preset(presets, 0) == [POSTER]
    for name in ("ポスター", " "):
        with pytest.raises(PageMarginError):
            rename_preset(presets, 0, name)


# --- 窓 ---

def _center(rect):
    return rect.center().x(), rect.center().y()


def test_nothing_changes_without_margins(panel, page):  # noqa: F811
    assert page.margins() == PageMargins() and page.view.body_rect() is None
    assert page.view.base_rect() == QRectF(0, 0, 210, 297)
    assert "本文" not in page.share_label.text() and page.margin_hint.isHidden()


def test_the_buttons_use_the_text_area(panel, page):  # noqa: F811
    page.set_margins(THESIS.margins)
    page.full_width_button.click()
    assert _size(panel)[0] == 160
    assert _center(page.view.graph) == pytest.approx((110, 146))
    assert page.share_label.text() == "本文の幅の 100% · 用紙の幅の 76%"
    page.half_width_button.click()
    assert _size(panel)[0] == 80
    _set_size(panel, 20, 100)
    page.full_width_button.click()
    assert _size(panel) == pytest.approx((50.4, 252))


def test_a_centred_graph_follows_the_margins_and_a_moved_one_stays(page):  # noqa: F811
    page.margin_spinboxes.left.setValue(30)
    assert _center(page.view.graph) == pytest.approx((120, 148.5))
    _drag(page.view, None, 25, 30)
    moved = _center(page.view.graph)
    page.margin_spinboxes.left.setValue(10)
    assert _center(page.view.graph) == pytest.approx(moved)
    page.center_button.click()
    assert _center(page.view.graph) == pytest.approx((110, 148.5))


def test_margins_stay_when_the_page_changes_and_may_exceed_it(page):  # noqa: F811
    margins = PageMargins(100, 100, 20, 20)
    page.set_margins(margins)
    assert page.margin_hint.isHidden()
    page.page_combo.setCurrentIndex(page.page_combo.findData("スライド 16:9"))
    assert page.margins() == margins
    assert not page.margin_hint.isHidden() and "本文" not in page.share_label.text()
    page.full_width_button.click()
    page.grab()
    page.page_combo.setCurrentIndex(page.page_combo.findData("A4"))
    assert page.margin_hint.isHidden() and page.view.body_rect() == QRectF(20, 100, 170, 97)


def test_margins_do_not_touch_the_output(window, panel, page):  # noqa: F811
    size, document = _size(panel), window.project.content_fingerprint()
    page.set_margins(THESIS.margins)
    assert _size(panel) == size
    assert window.project.content_fingerprint() == document


def test_a_graph_may_stick_out_of_the_text_area(panel, page):  # noqa: F811
    page.set_margins(PageMargins(20, 20, 40, 40))
    _drag(page.view, CORNER, 60, 60)
    assert _size(panel)[0] > 130
    assert "本文の幅の 1" in page.share_label.text()


def test_the_window_fits_a_low_screen(page):  # noqa: F811
    page.set_margins(PageMargins(200, 200, 0, 0))
    assert not page.margin_hint.isHidden()
    page.resize(980, 600)
    QApplication.processEvents()
    assert page.height() == 600
    scroll = page.findChild(QScrollArea)
    assert scroll.verticalScrollBar().maximum() > 0
    assert scroll.widget().width() <= scroll.viewport().width()
    for box in (*page.margin_spinboxes, page.margin_button):
        assert box.geometry().right() < scroll.widget().width()


# --- 窓での登録 ---

def _menu(page):  # noqa: F811
    page.margin_menu.aboutToShow.emit()
    return {action.text(): action for action in page.margin_menu.actions() if action.text()}


def _register(page, monkeypatch, name):  # noqa: F811
    monkeypatch.setattr(notify, "get_text", lambda *a, **k: (name, True))
    _menu(page)["この余白を登録..."].trigger()


def _saved(window):  # noqa: F811
    return parse_presets(PAGE_MARGIN_PRESETS.read(window.settings))


def test_registering_and_recalling(window, page, monkeypatch):  # noqa: F811
    page.set_margins(THESIS.margins)
    _register(page, monkeypatch, "要旨")
    assert _saved(window) == [THESIS] and page.margin_button.text() == "要旨"
    _menu(page)["余白なし"].trigger()
    assert page.margins() == PageMargins() and page.margin_button.text() == "登録した余白"
    assert not _menu(page)["要旨"].isChecked()
    _menu(page)["要旨"].trigger()
    assert page.margins() == THESIS.margins and _menu(page)["要旨"].isChecked()


def test_the_name_is_shown_only_while_the_values_match(window, page):  # noqa: F811
    PAGE_MARGIN_PRESETS.write(window.settings, dump_presets([THESIS]))
    _menu(page)["要旨"].trigger()
    page.margin_spinboxes.top.setValue(21)
    assert page.margin_button.text() == "登録した余白" and not _menu(page)["要旨"].isChecked()
    page.margin_spinboxes.top.setValue(20)
    assert page.margin_button.text() == "要旨"


def test_the_chosen_name_is_shown_among_equal_presets(window, page):  # noqa: F811
    PAGE_MARGIN_PRESETS.write(window.settings, dump_presets([THESIS, THESIS._replace(name="予稿")]))
    _menu(page)["予稿"].trigger()
    assert page.margin_button.text() == "予稿"
    assert [name for name, action in _menu(page).items() if action.isChecked()] == ["予稿"]


@pytest.mark.parametrize("answer, top", [("Yes", 5), ("No", 20)])
def test_the_same_name_is_overwritten_only_after_asking(window, page, monkeypatch, answer, top):  # noqa: F811
    PAGE_MARGIN_PRESETS.write(window.settings, dump_presets([THESIS, POSTER]))
    monkeypatch.setattr(notify, "question", lambda *a, **k: QMessageBox.StandardButton[answer])
    page.margin_spinboxes.top.setValue(5)
    _register(page, monkeypatch, "要旨")
    assert [preset.name for preset in _saved(window)] == ["要旨", "ポスター"]
    assert _saved(window)[0].margins.top == top


def test_an_empty_name_is_refused(window, page, monkeypatch):  # noqa: F811
    warnings = []
    monkeypatch.setattr(notify, "warning", lambda *a, **k: warnings.append(a[2]))
    _register(page, monkeypatch, "  ")
    assert warnings == ["登録名を入力してください。"] and _saved(window) == []


def test_renaming_and_deleting(window, page, monkeypatch):  # noqa: F811
    PAGE_MARGIN_PRESETS.write(window.settings, dump_presets([THESIS, POSTER]))
    warnings = []
    monkeypatch.setattr(notify, "warning", lambda *a, **k: warnings.append(a[2]))
    dialog = PageMarginManagerDialog(page._load_presets(), page._save_presets, page)
    monkeypatch.setattr(notify, "get_text", lambda *a, **k: ("ポスター", True))
    dialog.rename_button.click()
    assert len(warnings) == 1 and _saved(window) == [THESIS, POSTER]
    monkeypatch.setattr(notify, "get_text", lambda *a, **k: ("予稿", True))
    dialog.rename_button.click()
    assert _saved(window) == [THESIS._replace(name="予稿"), POSTER]
    dialog.delete_button.click()
    dialog.delete_button.click()
    assert _saved(window) == [] and not dialog.delete_button.isEnabled() and not dialog.rename_button.isEnabled()


def test_presets_travel_with_the_exported_settings(window, page, tmp_path, monkeypatch):  # noqa: F811
    path = str(tmp_path / "settings.json")
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (path, ""))
    monkeypatch.setattr(dialog_dirs, "get_open_file_name", lambda *a, **k: (path, ""))
    monkeypatch.setattr(notify, "information", lambda *a, **k: None)
    PAGE_MARGIN_PRESETS.write(window.settings, dump_presets([THESIS]))
    window._on_export_settings()
    PAGE_MARGIN_PRESETS.write(window.settings, "")
    window._on_import_settings()
    assert _saved(window) == [THESIS]

    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    del payload["settings"][PAGE_MARGIN_PRESETS.key]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    window._on_import_settings()
    assert _saved(window) == [THESIS]  # 余白の登録が無かった版の設定ファイル
