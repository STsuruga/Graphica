"""「Folica に送る」。相手の exe の代わりに、受け取ったものを書き残す Python を本当に起動して確かめる。"""
import ctypes
import json
import os
import subprocess
import sys
import textwrap
import time

import numpy as np
import pandas as pd
import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox, QScrollArea

from graphica.core import i18n
from graphica.core.dataset import Dataset
from graphica.gui import app_settings, send_to_app
from graphica.gui.dataset_style_icon import DATASET_TREE_VISIBILITY_COLUMN
from graphica.gui.project_rendering import load_project
from graphica.gui.send_to_app import SendButton
from graphica.models.project import ProjectModel
from tests.test_main_app_window import _make_isolated_main_app_window

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows のファイルの扱いを使う")

RECEIVER = textwrap.dedent('''
    import json, os, sys, time
    folder = os.path.dirname(os.path.abspath(__file__))
    seen = {"args": sys.argv[1:], "cwd": os.getcwd(), "env": dict(os.environ)}
    if sys.platform == "win32":
        import ctypes
        text = ctypes.create_unicode_buffer(32768)
        ctypes.WinDLL("kernel32").GetDllDirectoryW(len(text), text)
        seen["dll_directory"] = text.value
    with open(os.path.join(folder, "plan.json"), encoding="utf-8") as f:
        plan = json.load(f)
    while plan["wait"] and not os.path.exists(os.path.join(folder, "go")):
        time.sleep(0.02)
    with open(sys.argv[2], encoding="utf-8") as f:
        seen["graph"] = json.load(f)
    path = os.path.join(folder, f"seen{len(os.listdir(folder))}.json")
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(seen, f)
    os.replace(path + ".part", path)
    os._exit(plan["code"])
''')


class Receiver:
    """差し替えた相手。answer() で終わりの番号と、go() まで待つかを決める。"""

    def __init__(self, folder):
        self.folder = folder
        self.exe = str(folder / "Folica.exe")
        (folder / "Folica.exe").write_bytes(b"")
        self.script = folder / "receiver.py"
        self.script.write_text(RECEIVER, encoding="utf-8")
        self.commands = []
        self.answer(0)

    def answer(self, code, wait=False):
        (self.folder / "plan.json").write_text(json.dumps({"code": code, "wait": wait}), encoding="utf-8")

    def go(self):
        (self.folder / "go").write_text("")

    def seen(self):
        return [json.loads(path.read_text(encoding="utf-8")) for path in
                sorted(self.folder.glob("seen*.json"), key=os.path.getmtime)]


@pytest.fixture
def receiver(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "appdata"))
    folder = tmp_path / "Folica の場所"
    folder.mkdir()
    receiver = Receiver(folder)
    real_popen = subprocess.Popen

    def popen(command, **options):
        if command[0] != receiver.exe:
            return real_popen(command, **options)
        process = real_popen([sys.executable, str(receiver.script), *command[1:]], **options)
        receiver.commands.append(process)
        return process

    monkeypatch.setattr(send_to_app.subprocess, "Popen", popen)
    monkeypatch.setattr(send_to_app, "find_app", lambda winreg=None: receiver.exe)
    monkeypatch.setattr(send_to_app, "_sender", None)
    yield receiver
    receiver.go()
    for process in receiver.commands:
        process.wait(timeout=30)
    sender = send_to_app._sender
    if sender is not None:
        sender._timer.stop()
        sender.deleteLater()


@pytest.fixture
def told(monkeypatch):
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text, *a, **k: messages.append((parent, title, text)))
    monkeypatch.setattr(send_to_app.motion, "toast", lambda widget, text: messages.append((widget, None, text)))
    return messages


@pytest.fixture
def window(receiver, told, tmp_path, monkeypatch):
    window = _make_isolated_main_app_window(tmp_path, monkeypatch)
    window.resize(1200, 800)
    window.show()
    return window


@pytest.fixture
def tab(window):
    tab = window.tab_widget.widget(0)
    tab._add_dataset(_dataset(), None, select=True)
    return tab


def _dataset(name="d"):
    x = np.linspace(0.5, 5, 20)
    return Dataset(name=name, df=pd.DataFrame({"x": x, "y": np.sin(x)}), x_col_name="x", y_col_name="y")


def _button(tab):
    return tab.export_preview_panel.findChild(SendButton)


def _menu_action(tab):
    return next((action for path, action in tab._collect_menu_actions() if action.text() == "Folica に送る"), None)


def _wait_until(done, seconds=30):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "終わらない"
        QTest.qWait(20)


def _wait_for_answer():
    _wait_until(lambda: not send_to_app.graph_sender().busy)


def _click_the_eye(tab, index):
    item = tab._get_dataset_tree_item(tab.project.datasets[index])
    tab.panels['dataset_tree']._on_dataset_tree_item_clicked(item, DATASET_TREE_VISIBILITY_COLUMN)


def _outgoing(tmp_path):
    folder = tmp_path / "appdata" / "Graphica" / "outgoing"
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


# --- 相手を探す ---

class FakeRegistry:
    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, KEY_READ, KEY_WOW64_64KEY = "HKCU", "HKLM", 0x20019, 0x100

    def __init__(self, **roots):
        self.roots = roots
        self.asked = []

    def OpenKey(self, root, path, reserved, access):
        assert path == r"Software\Folica\Install" and access & self.KEY_WOW64_64KEY
        self.asked.append(root)
        if root not in self.roots:
            raise FileNotFoundError(path)
        registry = self

        class Key:
            values = registry.roots[root]

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False
        return Key()

    def QueryValueEx(self, key, name):
        if name not in key.values:
            raise FileNotFoundError(name)
        return key.values[name], 1


@pytest.fixture
def real_find_app(monkeypatch):
    """conftest が隠している本物。レジストリは差し替える。"""
    monkeypatch.undo()
    import importlib.util
    spec = importlib.util.find_spec("graphica.gui.send_to_app")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.sys, "platform", "win32")
    return module.find_app


def test_the_app_is_found_for_this_user_first_and_then_for_all_users(real_find_app, tmp_path):
    mine, everyones = tmp_path / "mine.exe", tmp_path / "all.exe"
    for exe in (mine, everyones):
        exe.write_bytes(b"")
    of_user = {"ExePath": str(mine), "Version": "0.1.0", "AddGraph": 1}
    of_all = {"ExePath": str(everyones), "Version": "0.1.0", "AddGraph": 2}

    both = FakeRegistry(HKCU=of_user, HKLM=of_all)
    assert real_find_app(both) == str(mine) and both.asked == ["HKCU"]
    assert real_find_app(FakeRegistry(HKLM=of_all)) == str(everyones)
    assert real_find_app(FakeRegistry()) is None


@pytest.mark.parametrize("change", [
    {"AddGraph": 0}, {"AddGraph": None}, {"AddGraph": "1"}, {"ExePath": None}, {"ExePath": "gone.exe"},
])
def test_an_app_that_cannot_receive_is_not_used(real_find_app, tmp_path, change):
    exe = tmp_path / "Folica.exe"
    exe.write_bytes(b"")
    values = {"ExePath": str(exe), "AddGraph": 1, **change}
    values = {name: value for name, value in values.items() if value is not None}
    assert real_find_app(FakeRegistry(HKCU=values)) is None


def test_other_systems_do_not_look_for_the_app(real_find_app, tmp_path, monkeypatch):
    exe = tmp_path / "Folica"
    exe.write_bytes(b"")
    monkeypatch.setattr(sys, "platform", "darwin")
    registry = FakeRegistry(HKCU={"ExePath": str(exe), "AddGraph": 1})
    assert real_find_app(registry) is None and registry.asked == []


# --- ボタンとメニュー ---

def test_nothing_is_shown_when_the_app_is_not_installed(receiver, told, tmp_path, monkeypatch):
    monkeypatch.setattr(send_to_app, "find_app", lambda winreg=None: None)
    tab = _make_isolated_main_app_window(tmp_path, monkeypatch).tab_widget.widget(0)
    assert _button(tab) is None and _menu_action(tab) is None


def test_the_button_and_the_menu_item_are_next_to_copy(tab):
    assert _button(tab).text() == "Folica に送る" and _button(tab).isEnabled()
    texts = [action.text() for action in tab._export_menu.actions()]
    assert texts[texts.index("グラフをコピー(&C)") + 1] == "Folica に送る"


def _save_button_bottom(panel):
    """欄が一番低いときの、保存のボタンの下端。"""
    panel.layout().activate()
    below = panel.findChild(send_to_app.SendButton)
    row = below.minimumSizeHint().height() + panel.layout().spacing() if below is not None else 0
    return panel.minimumSizeHint().height() - row


def test_the_button_does_not_push_the_save_button_down(tab, receiver, tmp_path, monkeypatch):
    with_button = _save_button_bottom(tab.export_preview_panel)
    monkeypatch.setattr(send_to_app, "_sender", None)
    monkeypatch.setattr(send_to_app, "find_app", lambda winreg=None: None)
    without = _make_isolated_main_app_window(tmp_path, monkeypatch).tab_widget.widget(0)
    assert _button(without) is None
    assert with_button <= _save_button_bottom(without.export_preview_panel)


@pytest.fixture
def shown_button(window, tab):
    tab.inspector.show_page("export")
    button = _button(tab)
    page = button.parentWidget()
    while not isinstance(page, QScrollArea):
        page = page.parentWidget()

    def scrolled_into_view():
        page.ensureWidgetVisible(button)
        return button.is_on_screen()
    _wait_until(scrolled_into_view)
    return button


def test_the_button_shows_the_progress_itself(window, tab, shown_button, receiver, told, monkeypatch):
    """見えているボタンの上に、右下の知らせを重ねない。印がチェックになるのは、受け取られたときだけ。"""
    monkeypatch.setattr(send_to_app.motion, "is_enabled", lambda: True)
    shown_button._done_timer.setInterval(200)
    receiver.answer(0, wait=True)
    shown_button.click()
    assert shown_button.text() == "Folica に送っています..." and not shown_button.isEnabled()
    assert shown_button.look.after is None
    places = set()
    _wait_until(lambda: places.add(shown_button._line_at) or len(places) > 3)
    receiver.go()
    _wait_for_answer()
    assert (shown_button.text(), shown_button.look.after) == ("Folica に送りました", "check")
    assert shown_button.isEnabled() and shown_button._line_at is None
    _wait_until(lambda: shown_button.text() == "Folica に送る")
    assert shown_button.look.after == "send" and told == []


def test_a_failure_puts_the_button_back(shown_button, receiver, told):
    receiver.answer(3)
    shown_button.click()
    _wait_for_answer()
    assert (shown_button.text(), shown_button.look.after) == ("Folica に送る", "send")
    assert len(told) == 1 and told[0][1] == "Folica に送る"


def test_without_motion_only_the_text_changes(shown_button, receiver):
    receiver.answer(0, wait=True)
    shown_button.click()
    QTest.qWait(50)
    assert shown_button.text() == "Folica に送っています..." and shown_button._line_at is None


def test_nothing_keeps_running_while_the_button_is_hidden(tab, shown_button, receiver, monkeypatch):
    monkeypatch.setattr(send_to_app.motion, "is_enabled", lambda: True)
    running = lambda: send_to_app.motion.running(shown_button, "_motion_line")  # noqa: E731
    receiver.answer(0, wait=True)
    shown_button.click()
    assert running() and not send_to_app.motion.busy()
    shown_button.hide()
    assert not running()
    shown_button.show()
    assert running()
    receiver.go()
    _wait_for_answer()
    assert not running() and shown_button._done_timer.isActive()
    shown_button.hide()
    assert not shown_button._done_timer.isActive() and shown_button.text() == "Folica に送る"


def test_the_width_does_not_depend_on_the_state(shown_button):
    idle = shown_button.sizeHint()
    shown_button._show_sending(True)
    assert shown_button.sizeHint() == idle
    shown_button._show_sending(False)


def test_the_icon_is_drawn_as_it_is_at_each_size(tab, qapp):
    """描き分けた大きさを選び、色を替えない。"""
    icon = send_to_app.icon_utils.app_icon(send_to_app.APP_ICON)
    assert {size.width() for size in icon.availableSizes()} == {16, 20, 24, 32, 40, 48}
    for size in (16, 20, 32):
        colors = {icon.pixmap(size, size).toImage().pixelColor(x, y).name() for x in range(size) for y in range(size)}
        assert {"#0f4c5c", "#ffffff", "#f2b134"} <= colors
    assert not _menu_action(tab).icon().isNull()


def test_english_texts(receiver, told, tmp_path, monkeypatch):
    window = _make_isolated_main_app_window(tmp_path, monkeypatch)
    app_settings.LANGUAGE.write(app_settings.open_settings(), "en")
    before = i18n.get_language()
    try:
        tab = window.add_new_project_tab()
        i18n.set_language("en")
        button = SendButton(tab)
        assert button.text() == "Send to Folica" and button.toolTip().startswith("Places a copy")
        button._show_sending(True)
        assert button.text() == "Sending to Folica..."
        for code, expected in ((2, "could not read the file"), (3, "did not start or did not respond")):
            sender = send_to_app.graph_sender()
            window.show()
            sender._window, sender._name = window, "a"
            sender._tell_result(code)
            assert told[-1][1] == "Send to Folica" and expected in told[-1][2]
            assert told[-1][2].startswith('"a" could not be sent to Folica.')
    finally:
        i18n.set_language(before)


# --- 渡す ---

def test_the_current_content_is_handed_over_under_the_project_name(window, tab, receiver, told, tmp_path):
    saved = tmp_path / "冷却 曲線 100%.gra"
    tab._save_project_to_path(str(saved))
    tab.project.datasets[0].name = "保存していない直し"

    _button(tab).click()
    _wait_for_answer()

    seen, = receiver.seen()
    assert seen["args"][0] == "--add-graph" and len(seen["args"]) == 2
    assert os.path.basename(seen["args"][1]) == saved.name and seen["args"][1] != str(saved)
    assert [dataset["name"] for dataset in seen["graph"]["datasets"]] == ["保存していない直し"]
    assert os.path.samefile(seen["cwd"], receiver.folder)
    assert told[-2:] == [(window, None, "Folica に送っています..."), (window, None, "Folica に送りました")]
    assert _outgoing(tmp_path) == []


def test_sending_leaves_the_tab_and_the_file_alone(window, tab, receiver, tmp_path):
    saved = tmp_path / "p.gra"
    tab._save_project_to_path(str(saved))
    tab.subplot_rows_spinbox.setValue(2)

    def state():
        return {
            "file": (saved.read_bytes(), saved.stat().st_mtime_ns), "path": tab._current_project_path,
            "model path": tab.project.current_filepath, "unsaved": tab.has_unsaved_changes(),
            "fingerprint": tab._saved_content_fingerprint, "content": tab.project.content_fingerprint(),
            "recent": tab._get_recent_files(), "undo": (tab.undo_stack.count(), tab.undo_stack.index()),
            "autosave": (os.path.exists(tab._autosave_filename), tab._last_autosave_time),
            "title": window.tab_widget.tabText(0), "id": tab.document_id,
        }

    before = state()
    assert before["unsaved"] and before["undo"][0] > 0
    _menu_action(tab).trigger()
    _wait_for_answer()
    assert len(receiver.seen()) == 1 and state() == before


def test_hidden_datasets_are_left_out(tab, receiver):
    tab._add_dataset(_dataset("隠す"), None)
    tab.project.datasets[1].visible = False
    _button(tab).click()
    _wait_for_answer()
    seen, = receiver.seen()
    assert [dataset["name"] for dataset in seen["graph"]["datasets"]] == ["d"]
    assert [ds.name for ds in tab.project.datasets] == ["d", "隠す"]
    assert "非表示のデータセットは入りません" in _button(tab).toolTip()


def test_what_is_hidden_after_opening_the_copy_stays_in_every_other_file(window, tab, receiver, tmp_path):
    """除くのは送るときだけ。相手から開いたファイルを、保存・自動保存・タブの複製・描く役に通しても残り、また表示できる。"""
    tab._add_dataset(_dataset("後で隠す"), None)
    tab._add_dataset(_dataset("送る前に隠した"), None)
    tab.project.datasets[2].visible = False
    _button(tab).click()
    _wait_for_answer()
    working = tmp_path / "作業用.gra"
    working.write_text(json.dumps(receiver.seen()[0]["graph"]), encoding="utf-8")

    opened = window.add_new_project_tab()
    opened._load_project_from_path(str(working))
    hidden = opened.project.datasets[1]
    assert [ds.name for ds in opened.project.datasets] == ["d", "後で隠す"]
    _click_the_eye(opened, 1)
    opened._save_project_to_path(str(working))
    other, autosaved = tmp_path / "別名.gra", tmp_path / "自動保存.gra"
    opened._save_project_to_path(str(other))
    opened._autosave_filename = str(autosaved)
    opened.auto_save()
    projects = [window.duplicate_tab(opened).project, load_project(str(working))]
    for path in (working, other, autosaved):
        projects.append(ProjectModel())
        projects[-1].load_project(str(path))
    for project in projects:
        kept = project.datasets[1]
        assert (len(project.datasets), kept.name, kept.visible) == (2, "後で隠す", False)
        pd.testing.assert_frame_equal(kept.df, hidden.df)

    again = window.add_new_project_tab()
    again._load_project_from_path(str(working))
    _click_the_eye(again, 1)
    shown = again.project.datasets[1]
    assert shown.visible and shown.artist.axes is again.canvas.all_axes[0]


def test_a_graph_with_everything_hidden_is_not_sent(window, tab, receiver, told, tmp_path):
    tab.project.datasets[0].visible = False
    _button(tab).click()
    assert told[-1][0] is window and "全部、非表示" in told[-1][2]
    assert not receiver.commands and _button(tab).isEnabled() and _outgoing(tmp_path) == []


def test_a_graph_without_data_can_still_be_sent(window, receiver):
    _button(window.tab_widget.widget(0)).click()
    _wait_for_answer()
    seen, = receiver.seen()
    assert seen["graph"]["datasets"] == []


def test_an_unsaved_tab_and_the_same_name_twice(tab, receiver, tmp_path):
    for _ in range(2):
        _button(tab).click()
        _wait_for_answer()
    paths = [seen["args"][1] for seen in receiver.seen()]
    assert [os.path.basename(path) for path in paths] == ["無題のプロジェクト.gra"] * 2
    assert paths[0] != paths[1] and _outgoing(tmp_path) == []


@pytest.mark.parametrize("name, stem", [
    ("冷却曲線 (copy 2)", "冷却曲線 (copy 2)"), ("v1.2", "v1.2"), ('a/b\\c:d*e?f"g<h>i|j', "a_b_c_d_e_f_g_h_i_j"),
    ("改行\nタブ\t", "改行_タブ_"), ("  前後  ", "前後"), ("点...", "点"), ("", "_"), ("...", "_"),
    ("CON", "_CON"), ("nul.2", "_nul.2"), ("com1", "_com1"), ("console", "console"), ("長" * 300, "長" * 120),
])
def test_names_become_file_names(name, stem, tmp_path):
    assert send_to_app.file_stem(name) == stem
    if sys.platform == "win32":
        path = tmp_path / (stem + ".gra")
        path.write_text("x")
        assert os.listdir(tmp_path) == [path.name]
        path.unlink()


def test_everything_is_disabled_until_the_answer_comes(window, tab, receiver):
    other = window.add_new_project_tab()
    receiver.answer(0, wait=True)
    _button(tab).click()
    later = window.add_new_project_tab()
    for each in (tab, other, later):
        assert not _button(each).isEnabled() and not _menu_action(each).isEnabled()
        assert _button(each).text() == "Folica に送っています..."
    send_to_app.graph_sender().send(other)
    # 待っている間も画面は動く
    ticks = []
    timer = send_to_app.QTimer()
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start(10)
    _wait_until(lambda: len(ticks) > 5)
    assert send_to_app.graph_sender().busy and len(receiver.commands) == 1

    receiver.go()
    _wait_for_answer()
    for each in (tab, other, later):
        assert _button(each).isEnabled() and _menu_action(each).isEnabled()
        assert _button(each).text() == "Folica に送る"


# --- 結果 ---

@pytest.mark.parametrize("code, reason", [
    (2, "読めませんでした"), (3, "Folica を開いてから、もう一度"), (1, "Folica を開いてから、もう一度"),
    (0xC0000005 if sys.platform == "win32" else 99, "Folica を開いてから、もう一度"),
])
def test_a_failure_is_told_with_what_to_do_next(window, tab, receiver, told, tmp_path, code, reason):
    receiver.answer(code)
    _button(tab).click()
    _wait_for_answer()
    parent, title, text = told[-1]
    assert parent is window and title == "Folica に送る"
    assert text.startswith("「無題のプロジェクト」を Folica に送れませんでした。") and reason in text
    assert _button(tab).isEnabled() and _outgoing(tmp_path) == []


def test_an_app_that_cannot_be_started(tab, receiver, told, tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("壊れた exe")
    monkeypatch.setattr(send_to_app.subprocess, "Popen", refuse)
    _button(tab).click()
    assert "Folica を開いてから、もう一度" in told[-1][2]
    assert _button(tab).isEnabled() and _outgoing(tmp_path) == []


def test_an_app_removed_after_the_start(tab, receiver, told, monkeypatch):
    monkeypatch.setattr(send_to_app, "find_app", lambda winreg=None: None)
    _button(tab).click()
    assert "Folica を入れ直してから" in told[-1][2] and _button(tab).isEnabled() and not receiver.commands


def test_a_copy_that_cannot_be_written(tab, receiver, told, tmp_path, monkeypatch):
    def fail(path):
        raise OSError(28, "空きがありません {}")
    monkeypatch.setattr(tab.project, "write_copy", fail)
    _button(tab).click()
    assert "写しを書けませんでした" in told[-1][2] and "空きがありません {}" in told[-1][2]
    assert _button(tab).isEnabled() and not receiver.commands and _outgoing(tmp_path) == []


def test_two_minutes_are_waited_for_but_not_forever(tab, receiver, told, tmp_path, monkeypatch):
    receiver.answer(0, wait=True)
    _button(tab).click()
    sender = send_to_app.graph_sender()
    started = sender._started_at
    monkeypatch.setattr(send_to_app.time, "monotonic", lambda: started + 150)
    sender._check()
    assert sender.busy

    monkeypatch.setattr(send_to_app.time, "monotonic", lambda: started + 301)
    sender._check()
    monkeypatch.undo()
    assert not sender.busy and "もう一度" in told[-1][2]
    process, = receiver.commands
    # 命令は止めず、読んでいる途中の写しも消さない
    assert process.poll() is None and len(_outgoing(tmp_path)) == 2
    receiver.go()
    assert process.wait(timeout=30) == 0


# --- 待っている間に閉じる ---

@pytest.mark.parametrize("code", [0, 3])
def test_closing_the_tab_while_waiting(window, tab, receiver, told, tmp_path, code):
    receiver.answer(code, wait=True)
    _button(tab).click()
    window._on_tab_close_requested(0)
    QTest.qWait(100)
    receiver.go()
    _wait_for_answer()
    assert told[-1][0] is window and _outgoing(tmp_path) == []
    assert _button(window.tab_widget.widget(0)).isEnabled()


@pytest.mark.parametrize("delete", [False, True])
def test_closing_the_window_while_waiting(window, tab, receiver, told, tmp_path, delete):
    receiver.answer(3, wait=True)
    _button(tab).click()
    window.close()
    if delete:
        window.deleteLater()
    QTest.qWait(100)
    receiver.go()
    _wait_for_answer()
    assert told[-1][2] == "Folica に送っています..." and _outgoing(tmp_path) == []


LEAVE_WHILE_SENDING = textwrap.dedent('''
    import subprocess, sys
    from PySide6.QtWidgets import QApplication, QWidget
    from graphica.gui import send_to_app
    from graphica.models.project import ProjectModel

    app = QApplication([])
    real = subprocess.Popen
    receiver = sys.argv[1]
    subprocess.Popen = lambda command, **options: real([sys.executable, receiver, *command[1:]], **options)
    send_to_app.find_app = lambda winreg=None: receiver

    class Tab(QWidget):
        project = ProjectModel()
        _sync_project_from_ui = staticmethod(lambda: None)
        document_title = staticmethod(lambda: "途中")

    tab = Tab()
    tab.show()
    send_to_app.graph_sender().send(tab)
    assert send_to_app.graph_sender().busy
''')


@windows_only
def test_the_command_and_its_copy_outlive_graphica(receiver, tmp_path):
    receiver.answer(0, wait=True)
    subprocess.run([sys.executable, "-c", LEAVE_WHILE_SENDING, str(receiver.script)], check=True, timeout=60)
    assert len(_outgoing(tmp_path)) == 2
    # Graphica は終わったが、命令がまだ写しを使っている
    send_to_app.remove_leftover_copies()
    assert len(_outgoing(tmp_path)) == 2 and receiver.seen() == []

    receiver.go()
    _wait_until(receiver.seen)
    assert os.path.basename(receiver.seen()[0]["args"][1]) == "途中.gra"

    def cleaned():
        send_to_app.remove_leftover_copies()
        return _outgoing(tmp_path) == []
    _wait_until(cleaned)


# --- 片付け ---

@windows_only
def test_leftovers_are_removed_at_the_start_but_not_copies_in_use(receiver, tmp_path):
    left, mark = send_to_app._new_copy_folder()
    mark.close()
    without_mark, mark = send_to_app._new_copy_folder()
    mark.close()
    os.remove(without_mark + send_to_app.MARK)
    for folder in (left, without_mark):
        with open(os.path.join(folder, "a.gra"), "w") as f:
            f.write("x")
    used, mark = send_to_app._new_copy_folder()

    send_to_app.graph_sender()
    name = os.path.basename(used)
    assert _outgoing(tmp_path) == [name, name + send_to_app.MARK]
    send_to_app._remove_copy(used, mark)
    assert _outgoing(tmp_path) == []


# --- 渡す環境 ---

def test_the_app_does_not_get_the_parts_of_graphica(tab, receiver, tmp_path, monkeypatch):
    parts, others = str(tmp_path / "Graphica" / "_internal"), str(tmp_path / "Graphica" / "_internal2")
    own_path = os.pathsep.join([parts, os.path.join(parts, "PySide6"), others, os.environ["PATH"]])
    monkeypatch.setattr(sys, "_MEIPASS", parts, raising=False)
    for name, value in {
        "PATH": own_path, "QT_PLUGIN_PATH": os.path.join(parts, "PySide6", "plugins"),
        "QML2_IMPORT_PATH": os.path.join(parts, "PySide6", "qml"), "_PYI_APPLICATION_HOME_DIR": parts,
        "_PYI_ARCHIVE_FILE": "Graphica.exe", "MPLCONFIGDIR": "temporary", "KEPT_SETTING": "a;b:c",
    }.items():
        monkeypatch.setenv(name, value)
    before = dict(os.environ)

    _button(tab).click()
    _wait_for_answer()

    env = {name.upper(): value for name, value in receiver.seen()[0]["env"].items()}
    assert parts not in {part for value in env.values() for part in value.split(os.pathsep)}
    assert not {"QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "MPLCONFIGDIR"} & set(env)
    assert not [name for name in env if name.startswith("_PYI_")]
    paths = env["PATH"].split(os.pathsep)
    assert paths[0] == others and env["KEPT_SETTING"] == "a;b:c"
    assert not [path for path in paths if os.path.basename(os.path.normpath(path)).lower() == "pyside6"]
    assert dict(os.environ) == before


@windows_only
def test_the_dll_folder_is_not_inherited_and_is_put_back(tab, receiver, tmp_path):
    kernel32 = ctypes.WinDLL("kernel32")
    text = ctypes.create_unicode_buffer(32768)
    kernel32.SetDllDirectoryW(ctypes.c_wchar_p(str(tmp_path)))
    try:
        _button(tab).click()
        kernel32.GetDllDirectoryW(len(text), text)
        assert text.value == str(tmp_path)
        _wait_for_answer()
    finally:
        kernel32.SetDllDirectoryW(None)
    assert receiver.seen()[0]["dll_directory"] == ""
