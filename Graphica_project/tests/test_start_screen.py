"""データが無いときの画面(gui/shell/start_screen.py・empty_state.py)のテスト。"""
import json
from datetime import date

import pandas as pd
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from graphica.core.dataset import Dataset
from graphica.gui import app_settings, data_import_flow, notify, project_files
from graphica.gui.main_window import PlotterApp
from graphica.gui.shell.start_screen import day_text


@pytest.fixture
def window():
    return PlotterApp(run_startup_checks=False, tab_id=2)


def _dataset(name="d"):
    return Dataset(name=name, df=pd.DataFrame({"時間": [1.0, 2.0, 3.0], "温度": [2.0, 4.0, 3.0]}),
                   x_col_name="時間", y_col_name="温度")


def _add(window, dataset):
    window._add_dataset(dataset)
    window.redraw()


def _remove_all(window):
    window.ui.dataset_list_widget.selectAll()
    window._on_remove_dataset()


def _screen_shown(window):
    return not window.empty_state.screen.isHidden()


def _rows(screen):
    return screen.recent_rows


def test_new_tab_shows_the_start_screen_and_short_notes(window):
    assert _screen_shown(window)
    assert window.dataset_page.stats_box.isHidden()
    assert window.ui.dataset_list_widget.isHidden()
    assert not window.empty_state.list_note.isHidden()
    assert window.ui.properties_groupbox.isHidden()
    assert not window.empty_state.property_note.isHidden()
    assert window.bottom_panel.is_collapsed()


def test_showing_the_start_screen_changes_nothing_in_the_document(window):
    window.empty_state.refresh()
    assert not window.has_unsaved_changes()
    assert window.undo_stack.count() == 0


def test_first_dataset_brings_back_the_usual_screen_and_the_last_removal_the_start_screen(window):
    _add(window, _dataset())
    assert not _screen_shown(window)
    assert not window.dataset_page.stats_box.isHidden()
    assert not window.ui.dataset_list_widget.isHidden()
    assert not window.ui.properties_groupbox.isHidden()
    assert window.empty_state.property_note.isHidden()
    assert not window.bottom_panel.is_collapsed()

    _remove_all(window)
    assert not window.project.datasets
    assert _screen_shown(window)
    assert window.bottom_panel.is_collapsed()

    window.undo_stack.undo()
    assert window.project.datasets
    assert not _screen_shown(window)


def test_empty_graph_button_shows_the_frame_and_the_axes_tab(window):
    window.empty_state.screen.empty_button.click()
    assert not _screen_shown(window)
    assert window.inspector.current_page() == "axes"
    assert not window.has_unsaved_changes()
    # 描き直しても枠のまま
    window.redraw()
    assert not _screen_shown(window)


def test_empty_graph_choice_ends_when_data_came_and_went(window):
    window.empty_state.start_with_empty_graph()
    _add(window, _dataset())
    _remove_all(window)
    assert _screen_shown(window)


@pytest.mark.parametrize("change", [
    lambda window: window.ui.title_text_edit.setText("題名"),
    lambda window: window.project.all_plot_settings[0].__setitem__(
        "annotations", [{"type": "text", "text": "a", "x": 0.5, "y": 0.5}]),
    lambda window: window.project.all_plot_settings.append(dict(window.project.all_plot_settings[0])),
    lambda window: setattr(window.project, "panel_labels_enabled", True),
], ids=["title", "annotation", "subplots", "panel_labels"])
def test_a_prepared_frame_is_never_hidden(window, change):
    change(window)
    window.empty_state.refresh()
    assert not _screen_shown(window)


def test_a_loaded_project_without_data_shows_its_prepared_frame(window, tmp_path):
    other = PlotterApp(run_startup_checks=False, tab_id=3)
    other.ui.title_text_edit.setText("ひな形")
    other._on_axis_setting_changed()
    path = str(tmp_path / "frame.gra")
    other._save_project_to_path(path)
    window._load_project_from_path(path)
    assert not _screen_shown(window)


def test_dragging_items_in_the_list_does_not_hide_the_list(window, qapp):
    _add(window, _dataset())
    tree = window.ui.dataset_list_widget
    item = tree.takeTopLevelItem(0)
    assert not tree.isHidden()
    tree.addTopLevelItem(item)
    qapp.processEvents()
    assert not tree.isHidden()


def test_a_lone_folder_is_shown_in_the_list(window, monkeypatch):
    monkeypatch.setattr(notify, "get_text", lambda *_a, **_k: ("測定", True))
    window.panels["dataset_tree"]._on_new_folder()
    assert not window.ui.dataset_list_widget.isHidden()
    assert _screen_shown(window)


# --- 最近使ったファイル ---

def test_recent_files_show_up_to_four_names_and_the_day(window, tmp_path):
    paths = [str(tmp_path / f"f{n}.csv") for n in range(6)]
    for path in reversed(paths):
        open(path, "w").close()
        project_files.add_recent_file(window, path)
    names = [row.name_label.text() for row in _rows(window.empty_state.screen)]
    assert names == ["f0.csv", "f1.csv", "f2.csv", "f3.csv"]
    days = {row.day_label.text() for row in _rows(window.empty_state.screen)}
    assert days == {"きょう"}
    stored = json.loads(app_settings.RECENT_FILE_DATES.read(window.settings))
    assert set(stored) == set(app_settings.RECENT_FILES.read(window.settings))


def test_no_recent_files_hides_the_whole_section(window):
    project_files.on_clear_recent_files(window)
    assert _rows(window.empty_state.screen) == []
    assert window.empty_state.screen.recent_box.isHidden()


def test_recent_file_opens_through_the_menu_path(window, tmp_path, monkeypatch):
    path = str(tmp_path / "a.csv")
    open(path, "w").close()
    project_files.add_recent_file(window, path)
    opened = []
    monkeypatch.setattr(window, "_on_open_recent_file", opened.append)
    _rows(window.empty_state.screen)[0].click()
    assert opened == [path]


def test_broken_date_setting_only_loses_the_days(window, tmp_path):
    path = str(tmp_path / "a.csv")
    app_settings.RECENT_FILES.write(window.settings, [path])
    app_settings.RECENT_FILE_DATES.write(window.settings, "{こわれた")
    window.empty_state.refresh_recent()
    assert len(_rows(window.empty_state.screen)) == 1


@pytest.mark.parametrize("day,expected", [
    ("2026-12-27", "きょう"), ("2026-12-26", "きのう"), ("2026-12-24", "12月24日"), ("2025-03-02", "2025年3月2日"),
    ("こわれた", ""), ("", ""),
])
def test_day_text(day, expected):
    assert day_text(day, date(2026, 12, 27)) == expected


# --- 開く ---

def test_open_button_sends_files_the_same_way_as_a_drop(window, monkeypatch):
    calls = []
    monkeypatch.setattr(data_import_flow.dialog_dirs, "get_open_file_names",
                        lambda *args, **_k: (calls.append(args) or ["C:/x/a.csv", "C:/x/b.gra"], ""))
    monkeypatch.setattr(window, "confirm_unsaved_changes", lambda *_a: True)
    order = []
    monkeypatch.setattr(window, "_load_project_from_path", lambda path: order.append(("project", path)))
    monkeypatch.setattr(window, "_queue_data_files", lambda paths: order.append(("data", paths)))
    window.empty_state.screen.open_button.click()
    assert order == [("project", "C:/x/b.gra"), ("data", ["C:/x/a.csv"])]
    file_filter = calls[0][3]
    assert all(f"*{ext}" in file_filter.split(";;")[0] for ext in (".csv", ".xlsx", ".gra"))


def test_sample_button_uses_the_menu_action(window, monkeypatch):
    calls = []
    monkeypatch.setattr(window, "_load_sample_data", lambda: calls.append(True))
    window.empty_state.screen.sample_button.click()
    assert calls == [True]


# --- 大きさとキーボード ---

def test_start_screen_covers_the_card_without_changing_its_minimum_size(window):
    card = window.ui.plot_container
    minimum = card.minimumSizeHint()
    window.empty_state.screen.setVisible(False)
    assert card.minimumSizeHint() == minimum
    window.empty_state.screen.setVisible(True)
    window.resize(1200, 800)
    window.show()
    assert window.empty_state.screen.geometry() == card.rect().adjusted(1, 1, -1, -1)


def test_every_button_can_be_reached_with_the_keyboard(window, tmp_path):
    project_files.add_recent_file(window, str(tmp_path / "a.csv"))
    buttons = window.empty_state.screen.findChildren(QPushButton)
    assert len(buttons) >= 4
    assert all(button.focusPolicy() & Qt.FocusPolicy.TabFocus for button in buttons)


def test_the_keyboard_moves_in_the_order_on_the_screen(window, tmp_path):
    for name in ("b.csv", "a.csv"):
        project_files.add_recent_file(window, str(tmp_path / name))
    screen = window.empty_state.screen
    expected = [screen.open_button, screen.sample_button, *screen.recent_rows, screen.empty_button]
    reached = [screen.open_button]
    while len(reached) < len(expected):
        following = reached[-1].nextInFocusChain()
        while following not in expected:
            following = following.nextInFocusChain()
        reached.append(following)
    assert reached == expected


def test_bottom_panel_opened_by_hand_stays_open_and_shows_a_note(window):
    panel = window.bottom_panel
    panel.collapse_button.click()
    assert not panel.is_collapsed()
    assert not window.empty_state.bottom_note.isHidden()
    panel.show_page("log")
    assert window.empty_state.bottom_note.isHidden()
    _add(window, _dataset())
    assert not panel.is_collapsed()


def test_bottom_panel_closed_by_hand_is_not_reopened_by_data(window):
    _add(window, _dataset())
    window.bottom_panel.collapse_button.click()
    _remove_all(window)
    _add(window, _dataset("e"))
    assert window.bottom_panel.is_collapsed()


def test_export_does_not_contain_the_start_screen(window, tmp_path):
    """図の中には何も描き足さない(画面の部品を重ねているだけ)。"""
    shown = tmp_path / "shown.png"
    hidden = tmp_path / "hidden.png"
    window.canvas.fig.savefig(shown)
    window.empty_state.screen.setVisible(False)
    window.canvas.fig.savefig(hidden)
    assert shown.read_bytes() == hidden.read_bytes()
