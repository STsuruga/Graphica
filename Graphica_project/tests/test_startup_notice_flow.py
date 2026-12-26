"""起動時のお知らせの窓と、出す・出さないの流れ(gui/startup_notice_flow.py)。"""
import json

import pytest
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QWidget

import graphica.core.plugin_api as plugin_api_module
from graphica.core.startup_notice import parse_notices, pick_notice
from graphica.gui import app_settings, dialog_dirs, notify, plugin_update_flow
from graphica.gui import startup_notice_flow as flow
from graphica.gui.dialogs import NoticeDialog, PluginUpdatesDialog, PreferencesDialog, UpdateDialog
from graphica.gui.main_window import PlotterApp

URL = "https://stsuruga.github.io/Graphica/"


def make_notice(notice_id="sample-1", **changes):
    entry = {"id": notice_id, "title": "見本のお知らせ", "text": "1行目\n2行目", "url": URL, **changes}
    notices, problems = parse_notices({"format_version": 1, "notices": [entry]})
    assert problems == []
    return notices[0]


class SyncRunner:
    """TaskRunner の代わり。start() の中で関数を呼び、その場で結果を渡す。"""

    class _Signal:
        def __init__(self):
            self.slots = []

        def connect(self, slot):
            self.slots.append(slot)

        def emit(self, value):
            for slot in self.slots:
                slot(value)

    def __init__(self, fn, *args, parent=None):
        self.fn, self.args = fn, args
        self.succeeded, self.failed = self._Signal(), self._Signal()

    def start(self):
        try:
            result = self.fn(*self.args)
        except Exception as e:
            self.failed.emit(str(e))
        else:
            self.succeeded.emit(result)


CLOSE_WAYS = {
    "close": lambda dialog: dialog.close_button.click(),
    "x": lambda dialog: dialog.close(),
    "escape": lambda dialog: QTest.keyClick(dialog, Qt.Key.Key_Escape),
    "enter": lambda dialog: QTest.keyClick(dialog, Qt.Key.Key_Return),
    "details": lambda dialog: dialog.details_button.click(),
}


class Startup:
    """1つのタブと、差し替えた通信・窓・待ち時間。run() 1回が起動1回にあたる。"""

    def __init__(self, monkeypatch):
        self.notices = [make_notice()]
        self.image = None
        self.checks, self.shown, self.opened, self.waiting = [], [], [], []
        self.tick, self.close_way = False, "close"
        self.window = PlotterApp(run_startup_checks=False, tab_id=2)
        self.window._is_first_launch = False
        monkeypatch.setattr(flow, "TaskRunner", SyncRunner)
        monkeypatch.setattr(flow, "check_for_notice", self._check)
        monkeypatch.setattr(flow.webbrowser, "open", self.opened.append)
        monkeypatch.setattr(flow.QTimer, "singleShot", lambda ms, owner, call: self.waiting.append(call))
        monkeypatch.setattr(NoticeDialog, "exec", self._exec())

    def _check(self, version, dismissed, shown, today):
        self.checks.append((list(dismissed), list(shown)))
        notice = pick_notice(self.notices, version, today, dismissed, shown)
        return None if notice is None else (notice, self.image)

    def _exec(self):
        def fake_exec(dialog):
            self.shown.append(dialog.findChild(QLabel, "notice_title").text())
            dialog.show()
            if self.tick:
                dialog.dont_show_again_checkbox.click()
            CLOSE_WAYS[self.close_way](dialog)
            assert not dialog.isVisible()
            return dialog.result()
        return fake_exec

    def run(self):
        flow.start_startup_check(self.window)

    def wait(self):
        waiting, self.waiting = self.waiting, []
        for call in waiting:
            call()

    @property
    def dismissed(self):
        return flow.dismissed_notice_ids(self.window.settings)

    @property
    def recorded(self):
        """出した印。"""
        return flow.shown_notice_ids(self.window.settings)


@pytest.fixture
def startup(monkeypatch):
    monkeypatch.setattr(plugin_api_module, "_safe_mode_enabled", False)
    return Startup(monkeypatch)


# --- 次の起動でまた出すか・1回の起動に1件 ---

@pytest.mark.parametrize("way", CLOSE_WAYS)
def test_without_the_tick_it_comes_back_at_the_next_start(startup, way):
    startup.close_way = way
    startup.run()
    assert startup.shown == ["見本のお知らせ"] and startup.waiting == []  # 同じ起動の中では1回だけ
    assert startup.dismissed == []
    startup.run()
    assert startup.shown == ["見本のお知らせ"] * 2
    assert startup.opened == ([URL, URL] if way == "details" else [])


@pytest.mark.parametrize("way", CLOSE_WAYS)
def test_with_the_tick_it_never_comes_back(startup, way):
    startup.tick, startup.close_way = True, way
    startup.run()
    startup.run()
    assert startup.shown == ["見本のお知らせ"] and startup.dismissed == ["sample-1"]
    assert startup.opened == ([URL] if way == "details" else [])


def test_notices_without_the_tick_take_turns(startup):
    startup.notices = [make_notice(i, title=i) for i in "abc"]
    for _ in range(5):
        startup.run()
    assert startup.shown == list("abcab")
    startup.notices.append(make_notice("new", title="new"))
    startup.run()
    startup.run()
    assert startup.shown == [*"abcab", "new", "c"]


def test_a_dismissed_notice_leaves_the_others(startup):
    startup.notices = [make_notice("a", title="a"), make_notice("b", title="b")]
    startup.tick = True
    startup.run()
    startup.tick = False
    startup.run()
    startup.run()
    assert startup.shown == ["a", "b", "b"] and startup.dismissed == ["a"]
    assert startup.checks == [([], []), (["a"], ["a"]), (["a"], ["a", "b"])]


def test_broken_marks_are_treated_as_none(startup):
    for broken in ("{", "3", '{"a": 1}'):
        for setting in (app_settings.DISMISSED_NOTICE_IDS, app_settings.SHOWN_NOTICE_IDS):
            setting.write(startup.window.settings, broken)
        assert startup.dismissed == startup.recorded == []
    startup.tick = True
    startup.run()
    assert startup.dismissed == startup.recorded == ["sample-1"]


def test_the_marks_do_not_grow_forever(startup):
    for setting in (app_settings.DISMISSED_NOTICE_IDS, app_settings.SHOWN_NOTICE_IDS):
        setting.write(startup.window.settings, json.dumps([f"n{i}" for i in range(500)]))
    startup.tick = True
    startup.run()
    for ids in (startup.dismissed, startup.recorded):
        assert len(ids) == 200 and ids[-1] == "sample-1"


@pytest.mark.parametrize("tick", [False, True])
def test_marks_that_cannot_be_saved_only_bring_it_back(startup, monkeypatch, tick):
    monkeypatch.setattr(startup.window.settings, "setValue", lambda key, value: None)
    startup.tick, startup.close_way = tick, "details"
    startup.run()
    assert startup.shown == ["見本のお知らせ"] and startup.waiting == [] and startup.opened == [URL]
    startup.run()
    assert len(startup.shown) == 2


# --- 出さない・待つ ---

def test_turned_off_means_no_request(startup):
    app_settings.STARTUP_NOTICES.write(startup.window.settings, False)
    startup.run()
    assert startup.checks == [] and startup.waiting == []


@pytest.mark.parametrize("name", ["_is_first_launch", "_update_notice_shown", "_closing"])
def test_not_on_these_starts(startup, name):
    setattr(startup.window, name, True)
    startup.run()
    assert startup.checks == [] and startup.shown == [] and startup.recorded == []


def test_not_in_safe_mode(startup, monkeypatch):
    monkeypatch.setattr(plugin_api_module, "_safe_mode_enabled", True)
    startup.run()
    assert startup.checks == []


@pytest.mark.parametrize("name", ["_update_check_task_runner", "_plugin_update_runner", "_data_load_task_runner"])
def test_waits_for_what_is_running(startup, name):
    setattr(startup.window, name, object())
    startup.run()
    assert startup.checks == []
    setattr(startup.window, name, None)
    startup.wait()
    assert startup.shown == ["見本のお知らせ"]


def test_waits_until_another_window_is_closed(startup, monkeypatch):
    other = QWidget()
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: other))
    startup.run()
    startup.wait()
    assert startup.checks == [] and startup.shown == []
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: None))
    startup.wait()
    assert startup.shown == ["見本のお知らせ"]


def test_a_window_opened_while_reading_is_not_covered(startup, monkeypatch):
    open_windows = []
    monkeypatch.setattr(QApplication, "activeModalWidget",
                        staticmethod(lambda: open_windows[-1] if open_windows else None))
    real_check = startup._check

    def check(*args):
        open_windows.append(QWidget())
        return real_check(*args)

    monkeypatch.setattr(flow, "check_for_notice", check)
    startup.run()
    assert startup.shown == [] and startup.recorded == []
    # その間に更新の知らせが出たら、印を付けずに次の起動へ回す
    open_windows.clear()
    startup.window._update_notice_shown = True
    startup.wait()
    assert startup.shown == [] and startup.recorded == []


def test_gives_up_until_the_next_start_when_a_window_stays_open(startup, monkeypatch):
    monkeypatch.setattr(flow, "_is_busy", lambda app: True)
    flow._when_quiet(startup.window, lambda app: pytest.fail("待たずに始めた"), retries=2)
    startup.wait()
    startup.wait()
    assert startup.waiting == []


def test_nothing_new_and_failures_show_nothing(startup, monkeypatch):
    startup.notices = []
    startup.run()

    def fail(*args):
        raise RuntimeError("想定外")

    monkeypatch.setattr(flow, "check_for_notice", fail)
    startup.run()
    assert startup.shown == [] and startup.recorded == [] and startup.window._notice_task_runner is None


def test_another_graphica_may_have_dismissed_it_meanwhile(startup):
    flow._add_id(startup.window.settings, app_settings.DISMISSED_NOTICE_IDS, "sample-1")
    flow._show(startup.window, make_notice(), None)
    assert startup.shown == []


def test_a_window_that_cannot_be_made_leaves_no_mark(startup, monkeypatch):
    def broken(self, *args):
        raise RuntimeError("窓を作れない")

    monkeypatch.setattr(NoticeDialog, "__init__", broken)
    with pytest.raises(RuntimeError):
        flow._show(startup.window, make_notice(), None)
    assert startup.recorded == startup.dismissed == []


# --- 起動の流れとのつながり ---

def test_update_notices_postpone_it(startup, monkeypatch):
    monkeypatch.setattr(UpdateDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    startup.window._show_update_available_dialog({"tag_name": "v9.9.9", "body": "", "assets": []})
    assert startup.window._update_notice_shown

    startup.window._update_notice_shown = False
    monkeypatch.setattr(PluginUpdatesDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    plugin_update_flow.offer_updates(startup.window, [{"name": "a", "current": "1", "latest": "2"}])
    assert startup.window._update_notice_shown


@pytest.mark.parametrize("welcome_shown", [False, True])
def test_only_the_first_tab_starts_it_and_the_first_launch_is_known(monkeypatch, welcome_shown):
    """初回の案内が印を付けた後でも、初めての起動だったことを覚えている。"""
    app_settings.HAS_SHOWN_WELCOME.write(app_settings.open_settings(), welcome_shown)
    timers = []
    monkeypatch.setattr(flow, "START_DELAY_MS", 0)
    monkeypatch.setattr(flow, "start_startup_check", timers.append)
    monkeypatch.setattr(PlotterApp, "_show_welcome_dialog", lambda self, **kwargs: None)
    first, second = PlotterApp(run_startup_checks=True), PlotterApp(run_startup_checks=False, tab_id=2)
    for _ in range(5):
        QApplication.processEvents()
    assert timers == [first]
    assert app_settings.HAS_SHOWN_WELCOME.read(first.settings) is True
    assert first._is_first_launch is not welcome_shown
    second.close()
    first.close()


def test_closing_the_tab_stops_the_check(monkeypatch):
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    window._is_first_launch = False
    started = []

    def slow_check(*args, is_cancelled, **kwargs):
        started.append(True)
        while not is_cancelled():
            pass
        return make_notice(), None

    monkeypatch.setattr(flow, "check_for_notice", slow_check)
    monkeypatch.setattr(flow, "_show", lambda *args: pytest.fail("閉じたタブに出した"))
    flow.start_startup_check(window)
    assert window._notice_task_runner is not None
    window.close()
    assert window._notice_task_runner is None
    QApplication.processEvents()
    flow.start_startup_check(window)
    assert window._notice_task_runner is None


# --- 設定 ---

def test_the_preference_is_saved(startup, monkeypatch):
    settings = startup.window.settings

    def turn_off(dialog):
        assert dialog.startup_notices_checkbox.isChecked()
        dialog.startup_notices_checkbox.setChecked(False)
        return PreferencesDialog.DialogCode.Accepted

    monkeypatch.setattr(PreferencesDialog, "exec", turn_off)
    startup.window._on_show_preferences()
    assert app_settings.STARTUP_NOTICES.read(settings) is False


def test_the_settings_file_carries_the_switch_but_not_the_marks(startup, monkeypatch, tmp_path):
    """印を持ち込むと、別の PC でまだ見ていないお知らせが出なくなる。"""
    window, path = startup.window, str(tmp_path / "settings.json")
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (path, ""))
    monkeypatch.setattr(dialog_dirs, "get_open_file_name", lambda *a, **k: (path, ""))
    monkeypatch.setattr(notify, "information", lambda *a, **k: None)
    app_settings.STARTUP_NOTICES.write(window.settings, False)
    marks = (app_settings.DISMISSED_NOTICE_IDS, app_settings.SHOWN_NOTICE_IDS)
    for setting in marks:
        setting.write(window.settings, json.dumps(["here"]))
    window._on_export_settings()
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    assert payload["settings"]["startup_notices"] is False
    for setting in marks:
        assert setting.key not in payload["settings"]
        payload["settings"][setting.key] = json.dumps(["elsewhere"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    app_settings.STARTUP_NOTICES.write(window.settings, True)
    window._on_import_settings()
    assert app_settings.STARTUP_NOTICES.read(window.settings) is False
    assert startup.dismissed == startup.recorded == ["here"]


# --- 窓 ---

def test_the_text_is_never_read_as_markup(qapp):
    text = '<a href="https://example.com">押す</a> <b>太字</b> **強調**'
    dialog = NoticeDialog(text, text)
    for name in ("notice_title", "notice_text"):
        label = dialog.findChild(QLabel, name)
        assert label.text() == text and label.textFormat() == Qt.TextFormat.PlainText
        assert not label.openExternalLinks()


def test_enter_and_escape_do_not_open_the_page(qapp):
    dialog = NoticeDialog("題", "文")
    assert not dialog.dont_show_again_checkbox.isChecked()
    assert dialog.close_button.isDefault()
    assert not dialog.details_button.isDefault() and not dialog.details_button.autoDefault()
    dialog.details_button.click()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close_button.click()
    assert dialog.result() == QDialog.DialogCode.Rejected


def encoded(width, height, image_format="PNG"):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, image_format)
    return bytes(buffer.data())


@pytest.mark.parametrize("image_format", ["PNG", "JPEG"])
def test_a_large_image_is_fitted(qapp, image_format):
    dialog = NoticeDialog("題", "文", flow.decode_image(encoded(1600, 900, image_format)))
    pixmap = dialog.findChild(QLabel, "notice_image").pixmap()
    size = pixmap.deviceIndependentSize()
    assert (round(size.width()), round(size.height())) == (400, 225)


def test_a_small_image_is_not_enlarged_and_no_image_leaves_no_gap(qapp):
    dialog = NoticeDialog("題", "文", flow.decode_image(encoded(40, 20)))
    assert dialog.findChild(QLabel, "notice_image").pixmap().width() == 40
    assert NoticeDialog("題", "文").findChild(QLabel, "notice_image") is None


@pytest.mark.parametrize("data", [
    None, b"", b"GIF89a", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"\x89PNG\r\n\x1a\nbroken",
    encoded(40, 40)[:60], encoded(5000, 1)],
    ids=["none", "empty", "gif", "svg", "broken", "cut off", "too wide"])
def test_images_that_cannot_be_used(qapp, data):
    assert flow.decode_image(data) is None


def test_a_bad_image_still_shows_the_notice(startup):
    startup.image = b"not an image"
    startup.run()
    assert startup.shown == ["見本のお知らせ"]
