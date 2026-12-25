"""起動時のお知らせの窓と、出す・出さないの流れ(gui/startup_notice_flow.py)。"""
import json

import pytest
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QWidget

import graphica.core.plugin_api as plugin_api_module
from graphica.core.startup_notice import parse_notices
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


class Startup:
    """1つのタブと、差し替えた通信・窓・待ち時間。"""

    def __init__(self, monkeypatch):
        self.notices = [make_notice()]
        self.image = None
        self.checks, self.shown, self.opened, self.waiting = [], [], [], []
        self.answer = QDialog.DialogCode.Rejected
        self.window = PlotterApp(run_startup_checks=False, tab_id=2)
        self.window._is_first_launch = False
        monkeypatch.setattr(flow, "TaskRunner", SyncRunner)
        monkeypatch.setattr(flow, "check_for_notice", self._check)
        monkeypatch.setattr(flow.webbrowser, "open", self.opened.append)
        monkeypatch.setattr(flow.QTimer, "singleShot", lambda ms, owner, call: self.waiting.append(call))
        monkeypatch.setattr(NoticeDialog, "exec", self._exec())

    def _check(self, version, seen, today):
        self.checks.append(list(seen))
        notice = next((n for n in self.notices if n.id not in seen), None)
        return None if notice is None else (notice, self.image)

    def _exec(self):
        def fake_exec(dialog):
            self.shown.append(dialog.findChild(QLabel, "notice_title").text())
            return self.answer
        return fake_exec

    def run(self):
        flow.start_startup_check(self.window)

    def wait(self):
        waiting, self.waiting = self.waiting, []
        for call in waiting:
            call()

    @property
    def seen(self):
        return flow.seen_notice_ids(self.window.settings)


@pytest.fixture
def startup(monkeypatch):
    monkeypatch.setattr(plugin_api_module, "_safe_mode_enabled", False)
    return Startup(monkeypatch)


# --- 1回だけ・1件だけ ---

def test_each_notice_is_shown_once_and_one_per_start(startup):
    startup.notices = [make_notice("a", title="1つ目"), make_notice("b", title="2つ目")]
    startup.run()
    assert startup.shown == ["1つ目"] and startup.seen == ["a"]
    startup.run()
    startup.run()
    assert startup.shown == ["1つ目", "2つ目"] and startup.seen == ["a", "b"]
    assert startup.checks == [[], ["a"], ["a", "b"]]


def test_details_opens_the_page_and_close_does_not(startup):
    startup.run()
    assert startup.opened == []
    startup.notices = [make_notice("b")]
    startup.answer = QDialog.DialogCode.Accepted
    startup.run()
    assert startup.opened == [URL]


def test_a_broken_seen_mark_is_treated_as_nothing_seen(startup):
    for broken in ("{", "3", '{"a": 1}'):
        app_settings.SEEN_NOTICE_IDS.write(startup.window.settings, broken)
        assert startup.seen == []
    startup.run()
    assert startup.seen == ["sample-1"]


def test_the_seen_marks_do_not_grow_forever(startup):
    app_settings.SEEN_NOTICE_IDS.write(startup.window.settings, json.dumps([f"n{i}" for i in range(500)]))
    startup.run()
    assert len(startup.seen) == 200 and startup.seen[-1] == "sample-1"


# --- 出さない・待つ ---

def test_turned_off_means_no_request(startup):
    app_settings.STARTUP_NOTICES.write(startup.window.settings, False)
    startup.run()
    assert startup.checks == [] and startup.waiting == []


@pytest.mark.parametrize("name", ["_is_first_launch", "_update_notice_shown", "_closing"])
def test_not_on_these_starts(startup, name):
    setattr(startup.window, name, True)
    startup.run()
    assert startup.checks == [] and startup.shown == [] and startup.seen == []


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
    assert startup.shown == [] and startup.seen == []
    # その間に更新の知らせが出たら、印を付けずに次の起動へ回す
    open_windows.clear()
    startup.window._update_notice_shown = True
    startup.wait()
    assert startup.shown == [] and startup.seen == []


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
    assert startup.shown == [] and startup.seen == [] and startup.window._notice_task_runner is None


def test_another_graphica_may_have_shown_it_meanwhile(startup):
    flow._remember_seen(startup.window.settings, "sample-1")
    flow._show(startup.window, make_notice(), None)
    assert startup.shown == []


def test_a_window_that_cannot_be_made_leaves_no_mark(startup, monkeypatch):
    def broken(self, *args):
        raise RuntimeError("窓を作れない")

    monkeypatch.setattr(NoticeDialog, "__init__", broken)
    with pytest.raises(RuntimeError):
        flow._show(startup.window, make_notice(), None)
    assert startup.seen == []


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


def test_the_settings_file_carries_the_switch_but_not_the_seen_marks(startup, monkeypatch, tmp_path):
    """見た印を持ち込むと、別の PC でまだ見ていないお知らせが出なくなる。"""
    window, path = startup.window, str(tmp_path / "settings.json")
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (path, ""))
    monkeypatch.setattr(dialog_dirs, "get_open_file_name", lambda *a, **k: (path, ""))
    monkeypatch.setattr(notify, "information", lambda *a, **k: None)
    app_settings.STARTUP_NOTICES.write(window.settings, False)
    startup_seen = json.dumps(["here"])
    app_settings.SEEN_NOTICE_IDS.write(window.settings, startup_seen)
    window._on_export_settings()
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    assert payload["settings"]["startup_notices"] is False
    assert app_settings.SEEN_NOTICE_IDS.key not in payload["settings"]

    payload["settings"][app_settings.SEEN_NOTICE_IDS.key] = json.dumps(["elsewhere"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    app_settings.STARTUP_NOTICES.write(window.settings, True)
    window._on_import_settings()
    assert app_settings.STARTUP_NOTICES.read(window.settings) is False
    assert startup.seen == ["here"]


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
