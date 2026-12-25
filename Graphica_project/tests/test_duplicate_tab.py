"""プロジェクトのタブの右クリックのメニューと「タブを複製」。"""
import json

import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QMenu, QMessageBox

from graphica.core.dataset import Dataset
from graphica.core.i18n import tr
from graphica.gui.main_window import UNSAVED_CHANGES_PROMPT_ENV
from tests.test_main_app_window import _make_isolated_main_app_window
from tests.test_recalculation import _fit_of, _multi_peak_of, _peaks, _source


def _pump(ms=120):
    """大きさが変わった後の余白の直し(50 ms 後)まで進める。"""
    QTest.qWait(ms)


def _dataset(name="d", **settings):
    x = np.linspace(0.5, 5, 20)
    df = pd.DataFrame({"x": x, "y": np.sin(x) + 2, "err": 0.1 + x / 50})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y", **settings)


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    window = _make_isolated_main_app_window(tmp_path, monkeypatch)
    window.resize(1200, 800)
    window.show()
    return window


@pytest.fixture
def tab(window):
    tab = window.tab_widget.widget(0)
    tab._add_dataset(_dataset(), None, select=True)
    return tab


def _titles(window):
    """帯の名前。帯と中身の順番がずれていないことも確かめる。"""
    tabs = window.tab_widget
    assert tabs.currentWidget() is tabs.widget(tabs.currentIndex())
    titles = [tabs.tabText(index) for index in range(tabs.count())]
    assert titles == [tabs.widget(index).document_title() for index in range(tabs.count())]
    return titles


def _content(tab):
    tab._sync_project_from_ui()
    return json.loads(json.dumps(tab.project._json_payload(), default=lambda v: v.tolist(), sort_keys=True))


def _pixels(tab):
    tab.window().tab_widget.setCurrentWidget(tab)
    _pump()
    tab.canvas.draw()
    return np.asarray(tab.canvas.buffer_rgba()).copy()


# --- 写す中身: 保存して開き直したものと同じ ---

def _grid(tab, rows, cols):
    tab.subplot_rows_spinbox.setValue(rows)
    tab.subplot_cols_spinbox.setValue(cols)


def _map_2d(tab):
    gx, gy = np.meshgrid(np.arange(6.0), np.arange(5.0))
    df = pd.DataFrame({"x": gx.ravel(), "y": gy.ravel(), "z": (gx * gy).ravel()})
    df.loc[7, "z"] = np.nan
    tab._add_dataset(Dataset(name="map", df=df, x_col_name="x", y_col_name="y", z_col_name="z", data_kind="2d_grid",
                             grid_keep_gaps=True, colormap="magma"))


def _shared_axes(tab):
    _grid(tab, 2, 2)
    tab.share_x_checkbox.setChecked(True)
    for target in range(4):
        tab._add_dataset(_dataset(f"d{target}", subplot_target=target, color="#d62728"))
    tab.panel_labels_action.trigger()
    tab.active_axis_combo.setCurrentIndex(2)


def _free_layout(tab):
    _grid(tab, 1, 2)
    tab._add_dataset(_dataset("右", subplot_target=1, plot_type="Bar"))
    tab.free_layout_checkbox.setChecked(True)
    tab.project.all_plot_settings[0]["free_rect"] = [0.1, 0.5, 0.35, 0.4]
    tab.project.all_plot_settings[1]["free_rect"] = [0.55, 0.12, 0.4, 0.8]


def _second_y_and_folders(tab):
    folder = tab.dataset_order.add_folder("測定")
    tab._add_dataset(_dataset("第2", use_secondary_y=True, y_err_col_name="err", plot_type="Scatter",
                              masked_row_indices=[2, 5], legend_label="$\\alpha$ 相"), folder)
    tab.project.all_plot_settings[0].update(y2_label="第2の軸", x_log=True)


def _fits_and_peaks(tab):
    source = _source(_peaks(np.linspace(0, 10, 41)))
    for dataset in [source, _fit_of(source, band_type="confidence"), *_multi_peak_of(source)]:
        tab._add_dataset(dataset)


def _annotations(tab):
    dataset = tab.project.datasets[0]
    tab.project.all_plot_settings[0]["annotations"] = [
        {"type": "text", "text": "ピーク", "xy": (1.0, 2.5), "xytext": (2.0, 2.8), "color": "#000000"},
        {"type": "arrow", "text": "ここ", "xy": (3.0, 2.1), "xytext": (3.5, 2.6), "color": "#ff0000"},
        {"type": "stat", "dataset_id": dataset.dataset_id, "stat": "mean", "xy": (0.05, 0.95), "color": "#000000"},
    ]
    tab.project.all_plot_settings[0].update(title="題", legend_position=[0.4, 0.5])


def _plugin_data(tab):
    tab.plugin_context("入っていないプラグイン").set_project_data({"linked": tab.project.datasets[0].dataset_id, "cells": [1, None]})


def _column_types(tab):
    df = pd.DataFrame({
        "t": pd.date_range("2026-01-01", periods=4, freq="D"), "y": [1.0, np.nan, 3.0, 4.0],
        "n": pd.array([1, None, 3, 4], dtype="Int64"), "s": ["a", None, "c", 1.5], "b": [True, False, True, True],
        "i": np.arange(4), "f32": np.array([0.1, 0.2, 0.3, 0.4], dtype=np.float32),
    }, index=[3, 1, 7, 9])
    tab._add_dataset(Dataset(name="型", df=df, x_col_name="t", y_col_name="y", masked_row_indices=[7]))


@pytest.mark.parametrize("build", [_map_2d, _shared_axes, _free_layout, _second_y_and_folders, _fits_and_peaks,
                                   _annotations, _plugin_data, _column_types], ids=lambda build: build.__name__[1:])
def test_the_copy_equals_the_project_saved_and_opened_again(window, tab, tmp_path, build):
    build(tab)
    tab._update_plot()
    before = _content(tab)

    copied = window.duplicate_tab(tab)

    path = str(tmp_path / "saved.gra")
    tab.project.save_project(path)
    reopened = window.add_new_project_tab()
    reopened._load_project_from_path(path)
    assert _content(copied) == _content(reopened)
    assert copied.project.content_fingerprint() == reopened.project.content_fingerprint()
    assert copied.project.active_axis_index == reopened.project.active_axis_index
    for made, opened, source in zip(copied.project.datasets, reopened.project.datasets, tab.project.datasets, strict=True):
        pd.testing.assert_frame_equal(made.df, opened.df)
        assert not any(np.shares_memory(made.df[c].to_numpy(), source.df[c].to_numpy()) for c in made.df.columns
                       if made.df[c].dtype != object)
    assert _content(tab) == before
    np.testing.assert_array_equal(_pixels(copied), _pixels(reopened))


# --- 複製と元は別物 ---

def test_edits_undo_and_removal_do_not_reach_the_other_tab(window, tab):
    tab._on_duplicate_dataset()
    before, steps = _content(tab), tab.undo_stack.count()
    copied = window.duplicate_tab(tab)
    assert copied.undo_stack.count() == 0 and tab.undo_stack.count() == steps > 0

    copied.project.datasets[0].set_cell(0, "y", 99.0)
    copied.ui.x_log_checkbox.setChecked(True)
    copied.project.all_plot_settings[0].setdefault("annotations", []).append({"type": "text"})
    item = copied.dataset_tree_item(copied.project.datasets[1])
    copied.remove_dataset_items_with_undo([item])
    assert len(copied.project.datasets) == 1
    assert _content(tab) == before

    in_the_copy = copied.project.content_fingerprint()
    tab.undo_stack.undo()
    assert len(tab.project.datasets) == 1
    tab.project.datasets[0].set_cell(1, "y", -5.0)
    assert copied.project.content_fingerprint() == in_the_copy
    copied.undo_stack.undo()
    assert len(copied.project.datasets) == 2 and len(tab.project.datasets) == 1


def test_closing_the_original_leaves_the_copy(window, tab):
    copied = window.duplicate_tab(tab)
    content = _content(copied)
    window._on_tab_close_requested(window.tab_widget.indexOf(tab))
    _pump()
    assert window.tab_widget.currentWidget() is copied and _content(copied) == content


# --- ファイル ---

def test_saving_the_copy_asks_where_and_never_touches_the_original_file(window, tab, tmp_path, monkeypatch):
    path = tmp_path / "測定.gra"
    tab._save_project_to_path(str(path))
    tab.project.all_plot_settings[0]["title"] = "保存していない題"
    saved, recent = path.read_bytes(), tab._get_recent_files()
    assert tab.has_unsaved_changes()

    copied = window.duplicate_tab(tab)

    assert copied.project.all_plot_settings[0]["title"] == "保存していない題"
    assert (tab.document_title(), tab._current_project_path) == ("測定.gra", str(path)) and tab.has_unsaved_changes()
    assert copied._current_project_path is None and copied.has_unsaved_changes()
    assert copied._get_recent_files() == recent

    asked = []

    def choose(parent, title, start, file_filter):
        asked.append(start)
        return str(tmp_path / "別.gra"), file_filter

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    copied.save_project_action.trigger()
    assert [start.replace("\\", "/").rsplit("/", 1)[1] for start in asked] == ["測定 (copy).gra"]
    assert path.read_bytes() == saved and (tmp_path / "別.gra").exists()
    assert _titles(window) == ["測定.gra", "別.gra"]
    assert not copied.has_unsaved_changes() and tab.has_unsaved_changes()


def test_the_original_stays_saved(window, tab, tmp_path):
    tab._save_project_to_path(str(tmp_path / "a.gra"))
    window.duplicate_tab(tab)
    assert not tab.has_unsaved_changes()


def test_autosaves_are_kept_apart(window, tab):
    copied = window.duplicate_tab(tab)
    second = window.duplicate_tab(copied)
    assert len({t._autosave_filename for t in (tab, copied, second)}) == 3
    copied.project.datasets[0].name = "複製の側"
    for each in (tab, copied, second):
        each.auto_save()
    names = [json.load(open(t._autosave_filename, encoding="utf-8"))["datasets"][0]["name"] for t in (tab, copied, second)]
    assert names == ["d", "複製の側", "d"]
    assert copied._current_project_path is None and copied.has_unsaved_changes()


def test_closing_the_copy_asks_first(window, tab, tmp_path, monkeypatch):
    monkeypatch.setenv(UNSAVED_CHANGES_PROMPT_ENV, "1")
    tab._save_project_to_path(str(tmp_path / "a.gra"))
    copied = window.duplicate_tab(tab)
    asked = []

    def press(label):
        def run(box):
            asked.append(box.text())
            next(button for button in box.buttons() if button.text() == label).click()
            return 0
        monkeypatch.setattr(QMessageBox, "exec", run)

    press("キャンセル")
    window._on_tab_close_requested(window.tab_widget.indexOf(copied))
    assert window.tab_widget.indexOf(copied) == 1 and "a (copy)" in asked[0]
    press("保存しない")
    window._on_tab_close_requested(window.tab_widget.indexOf(copied))
    assert _titles(window) == ["a.gra"] and len(asked) == 2


def test_a_copy_of_an_empty_tab_is_like_a_new_tab(window):
    copied = window.duplicate_tab(window.tab_widget.widget(0))
    assert not copied.has_unsaved_changes()


# --- 名前と位置 ---

def test_copies_are_named_apart_and_placed_right_after_their_original(window, tab, tmp_path):
    tab._save_project_to_path(str(tmp_path / "a.gra"))
    last = window.add_new_project_tab()
    first = window.duplicate_tab(tab)
    assert window.tab_widget.currentWidget() is first
    window.duplicate_tab(tab)
    window.duplicate_tab(first)
    assert _titles(window) == ["a.gra", "a (copy 2)", "a (copy)", "a (copy 3)", "無題のプロジェクト"]
    window.duplicate_tab(last)
    assert _titles(window)[-2:] == ["無題のプロジェクト", "無題のプロジェクト (copy)"]


def test_after_reordering_the_tabs(window, tab):
    other = window.add_new_project_tab()
    other._add_dataset(_dataset("other"))
    window.tab_widget.tabBar().moveTab(1, 0)
    copied = window.duplicate_tab(tab)
    tabs = window.tab_widget
    assert [tabs.widget(i) for i in range(3)] == [other, tab, copied] and _titles(window)
    assert copied.project.datasets[0].name == "d"
    copied_other = window.duplicate_tab(other)
    assert [tabs.widget(i) for i in range(4)] == [other, copied_other, tab, copied] and _titles(window)
    assert copied_other.project.datasets[0].name == "other"
    assert window.undo_group.activeStack() is copied_other.undo_stack


def test_opening_another_project_in_the_copy_drops_its_name(window, tab, tmp_path):
    path = str(tmp_path / "a.gra")
    tab._save_project_to_path(path)
    copied = window.duplicate_tab(tab)
    copied._load_project_from_path(path, add_to_recent=False)
    assert copied.document_title() == tr("無題のプロジェクト(復元)")


# --- メニュー ---

@pytest.fixture
def menus(monkeypatch):
    """開いたメニューの項目名を記録し、choose に入れた名前の項目を選ぶ。"""
    class Menus(list):
        choose = None

    shown = Menus()

    class RecordingMenu(QMenu):
        # QMenu.exec を差し替えても、作ったメニューの exec には効かない
        def exec(self, pos):
            shown.append([action.text() for action in self.actions()])
            return next((action for action in self.actions() if action.text() == shown.choose), None)

    monkeypatch.setattr("graphica.gui.main_app_window.QMenu", RecordingMenu)
    return shown


def _right_click(bar, pos):
    QApplication.sendEvent(bar, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, bar.mapToGlobal(pos)))


def test_right_click_duplicates_the_clicked_tab_not_the_open_one(window, tab, menus):
    window.add_new_project_tab()
    _pump(10)
    bar = window.tab_widget.tabBar()
    _right_click(bar, bar.tabRect(0).center())
    assert menus == [["タブを複製"]] and window.tab_widget.count() == 2
    assert window.tab_widget.currentIndex() == 1

    menus.choose = "タブを複製"
    _right_click(bar, bar.tabRect(0).center())
    assert window.tab_widget.count() == 3 and window.tab_widget.currentIndex() == 1
    assert window.tab_widget.currentWidget().project.datasets[0].name == "d"


def test_no_menu_outside_the_tabs(window, menus):
    bar = window.tab_widget.tabBar()
    _right_click(bar, QPoint(bar.tabRect(0).right() + 30, 5))
    assert menus == []


# --- 途中の入力・失敗・待ちの表示 ---

def test_a_half_typed_value_is_treated_like_saving(window, tab, tmp_path):
    tab.ui.x_autoscale_checkbox.setChecked(False)
    box = tab.ui.x_max_spinbox
    window.activateWindow()
    box.setFocus()
    box.selectAll()
    QTest.keyClicks(box, "7.5")
    path = str(tmp_path / "saved.gra")
    tab._sync_project_from_ui()
    tab.project.save_project(path)
    saved = json.load(open(path, encoding="utf-8"))["all_plot_settings"][0]["x_max"]
    copied = window.duplicate_tab(tab)
    assert copied.project.all_plot_settings[0]["x_max"] == saved != 7.5


@pytest.mark.parametrize("where", ["snapshot", "draw"])
def test_a_failure_leaves_no_tab_and_tells_why(window, tab, monkeypatch, where):
    other = window.add_new_project_tab()
    before = _content(tab)
    if where == "snapshot":
        monkeypatch.setattr(tab.project, "plugin_data", {"p": object()})
    else:
        monkeypatch.setattr("graphica.gui.project_files.show_layout_of_the_project",
                            lambda app: (_ for _ in ()).throw(ValueError("壊れた配置")))
    told = []
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda parent, title, text: told.append((title, text))))

    assert window.duplicate_tab(tab) is None

    monkeypatch.undo()
    assert len(told) == 1 and told[0][0] == "タブを複製"
    assert "JSON serializable" in told[0][1] if where == "snapshot" else "壊れた配置" in told[0][1]
    assert window.tab_widget.count() == 2 and window.tab_widget.currentWidget() is other
    assert window.undo_group.activeStack() is other.undo_stack and len(window._tab_menus) == 2
    assert _content(tab) == before and QApplication.overrideCursor() is None
    _pump(10)
    assert not [label for label in window.findChildren(QLabel, "toast") if "複製" in label.text()]


def test_a_wait_notice_is_shown_until_the_copy_is_drawn(window, tab, monkeypatch):
    def notices():
        return [label for label in window.findChildren(QLabel, "toast") if label.isVisible()]

    seen = []
    take = type(tab).project_snapshot

    def watched(app):
        seen.append((notices()[0].text(), QApplication.overrideCursor().shape()))
        return take(app)

    monkeypatch.setattr(type(tab), "project_snapshot", watched)
    window.duplicate_tab(tab)
    assert seen == [("タブを複製しています...", Qt.CursorShape.WaitCursor)]
    assert len(notices()) == 1 and QApplication.overrideCursor() is None
    _pump(300)
    assert notices() == []
