"""「しばらく更新を確認できていません」の帯と、出す・出さないの流れ(gui/update_stale_flow.py)。"""
import datetime
import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

import graphica.core.plugin_api as plugin_api_module
import graphica.gui.mixins.help_mixin as help_mixin_module
from graphica.core.i18n import set_language
from graphica.core.update_staleness import CERTIFICATE, CONNECTION, CheckRecord
from graphica.gui import app_settings, dialog_dirs, notify, plugin_update_flow, startup_notice_flow
from graphica.gui import update_stale_flow as flow
from graphica.gui.dialogs import PluginUpdatesDialog, PreferencesDialog
from graphica.gui.main_window import PlotterApp
from graphica.gui.widgets.update_stale_notice import UpdateStaleNotice

TODAY = datetime.date(2027, 3, 31)
OFFLINE = "<urlopen error [Errno 11001] getaddrinfo failed>"


def days_ago(number):
    return TODAY - datetime.timedelta(days=number)


class Startup:
    """1つのタブと、差し替えた今日・待ち時間。待ちは wait() で進める。"""

    def __init__(self, monkeypatch):
        self.waiting, self.opened, self.today = [], [], TODAY
        self.window = PlotterApp(run_startup_checks=False, tab_id=2)
        self.window._is_first_launch = False
        monkeypatch.setattr(flow, "_today", lambda: self.today)
        monkeypatch.setattr(flow.webbrowser, "open", self.opened.append)
        monkeypatch.setattr(flow.QTimer, "singleShot", lambda ms, owner, call: self.waiting.append(call))
        flow._write_record(self.window.settings, CheckRecord(days_ago(16), days_ago(10)))

    def fail(self, message=OFFLINE):
        self.window._on_startup_update_check_failed(message)

    def wait(self):
        waiting, self.waiting = self.waiting, []
        for call in waiting:
            call()

    @property
    def record(self):
        return flow.read_record(self.window.settings)

    @property
    def notice(self):
        notice = self.window._stale_notice
        return notice if notice is not None and not notice.isHidden() else None


@pytest.fixture
def startup(monkeypatch):
    monkeypatch.setattr(plugin_api_module, "_safe_mode_enabled", False)
    return Startup(monkeypatch)


def test_a_long_failure_shows_the_notice_once(startup):
    startup.fail()
    assert startup.notice is None  # プラグインの更新の確認を先に始めさせる
    startup.wait()
    assert "16日間" in startup.notice.title_label.text()
    assert OFFLINE not in startup.notice.detail_label.text()
    assert not startup.notice.isModal() and startup.record.last_notice == TODAY
    startup.notice.close_button.click()
    assert startup.notice is None

    startup.window._update_notice_shown = False  # 次の起動
    startup.today = TODAY + datetime.timedelta(days=13)
    startup.fail()
    assert startup.waiting == []
    startup.today = TODAY + datetime.timedelta(days=14)
    startup.fail()
    startup.wait()
    assert startup.notice is not None


def test_a_new_user_only_starts_the_count(startup):
    flow._write_record(startup.window.settings, CheckRecord())
    startup.fail()
    assert startup.waiting == []
    assert startup.record == CheckRecord(TODAY, TODAY)


@pytest.mark.parametrize("handler", ["_on_startup_update_check_succeeded", "_on_manual_update_check_succeeded"])
def test_any_success_starts_the_count_again_and_removes_the_notice(startup, monkeypatch, handler):
    monkeypatch.setattr(notify, "information", lambda *a, **k: None)
    startup.fail()
    startup.wait()
    getattr(startup.window, handler)(None)
    assert startup.notice is None and startup.record == CheckRecord(TODAY)


def test_a_success_is_recorded_before_the_update_dialog_opens(startup, monkeypatch):
    seen = []
    monkeypatch.setattr(PlotterApp, "_show_update_available_dialog", lambda self, info: seen.append(startup.record))
    startup.window._on_startup_update_check_succeeded({"tag_name": "v9.9.9"})
    assert seen == [CheckRecord(TODAY)]


def test_a_manual_success_while_waiting_cancels_it(startup, monkeypatch):
    monkeypatch.setattr(notify, "information", lambda *a, **k: None)
    startup.fail()
    startup.window._on_manual_update_check_succeeded(None)
    startup.wait()
    assert startup.window._stale_notice is None and not startup.window._stale_notice_pending


def test_a_manual_failure_does_not_show_it(startup, monkeypatch):
    monkeypatch.setattr(notify, "warning", lambda *a, **k: None)
    startup.window._on_manual_update_check_failed(OFFLINE)
    assert startup.waiting == []


# --- ほかのものに重ねない ---

@pytest.mark.parametrize("name", ["_is_first_launch", "_update_notice_shown", "_closing"])
def test_not_shown_in_these_starts(startup, name):
    setattr(startup.window, name, True)
    startup.fail()
    assert startup.waiting == [] and startup.record.last_notice is None


def test_not_shown_in_safe_mode(startup, monkeypatch):
    monkeypatch.setattr(plugin_api_module, "_safe_mode_enabled", True)
    startup.fail()
    assert startup.waiting == []


def test_an_update_dialog_shown_meanwhile_puts_it_off(startup, monkeypatch):
    startup.fail()
    monkeypatch.setattr(PluginUpdatesDialog, "__init__", lambda self, *a: super(PluginUpdatesDialog, self).__init__())
    monkeypatch.setattr(PluginUpdatesDialog, "exec", lambda self: self.DialogCode.Rejected)
    plugin_update_flow.offer_updates(startup.window, [])
    startup.wait()
    assert startup.notice is None and startup.record.last_notice is None
    assert not startup.window._stale_notice_pending


@pytest.mark.parametrize("name", ["_plugin_update_runner", "_data_load_task_runner"])
def test_waits_for_running_work(startup, name):
    startup.fail()
    setattr(startup.window, name, object())
    startup.wait()
    assert startup.notice is None and len(startup.waiting) == 1
    setattr(startup.window, name, None)
    startup.wait()
    assert startup.notice is not None


def test_waits_while_a_window_is_open(startup, monkeypatch):
    startup.fail()
    with monkeypatch.context() as mp:
        mp.setattr(QApplication, "activeModalWidget", staticmethod(lambda: startup.window))
        startup.wait()
    assert startup.notice is None
    startup.wait()
    assert startup.notice is not None


def test_the_startup_notice_waits_and_then_skips_this_start(startup, monkeypatch):
    fetched = []
    monkeypatch.setattr(startup_notice_flow, "_fetch", fetched.append)
    startup.fail()
    startup_notice_flow.start_startup_check(startup.window)
    for _ in range(3):
        startup.wait()
    assert startup.notice is not None and fetched == [] and startup.waiting == []


def test_the_startup_notice_comes_when_the_other_is_not_due(startup, monkeypatch):
    fetched = []
    monkeypatch.setattr(startup_notice_flow, "_fetch", fetched.append)
    flow._write_record(startup.window.settings, CheckRecord(days_ago(5), days_ago(5)))
    startup.fail()
    startup_notice_flow.start_startup_check(startup.window)
    assert fetched == [startup.window]


# --- 実際の確認とのつなぎ ---

def test_the_real_startup_check_leads_to_the_notice(startup, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(help_mixin_module, "check_for_update", fail)
    startup.window._start_startup_update_check()
    startup.window._update_check_task_runner.wait()
    for _ in range(20):
        QApplication.processEvents()
    startup.wait()
    assert startup.notice is not None


# --- 帯 ---

def test_the_buttons(startup):
    startup.fail()
    startup.wait()
    startup.notice.open_button.click()
    assert startup.opened == ["https://github.com/STsuruga/Graphica/releases/latest"]
    assert startup.notice is None and app_settings.UPDATE_STALE_NOTICE.read(startup.window.settings) is True


def test_never_again(startup):
    startup.fail()
    startup.wait()
    startup.notice.never_button.click()
    assert startup.notice is None and startup.opened == []
    startup.window._update_notice_shown = False
    startup.today = TODAY + datetime.timedelta(days=100)
    startup.fail()
    assert startup.waiting == []


def test_it_goes_away_by_itself_only_while_the_window_is_in_front(qapp, monkeypatch):
    window = QWidget()
    window.show()
    notice = UpdateStaleNotice(window, 16, CONNECTION)
    monkeypatch.setattr(QWidget, "isActiveWindow", lambda self: False)
    notice.show_notice()
    notice._on_timeout()
    assert notice.isVisible() and notice._timer.isActive()
    monkeypatch.setattr(QWidget, "isActiveWindow", lambda self: True)
    notice._on_timeout()
    assert not notice.isVisible()


@pytest.mark.parametrize("language", ["ja", "en"])
@pytest.mark.parametrize("kind", [CERTIFICATE, CONNECTION, None])
def test_it_fits_the_narrowest_window_and_follows_its_size(qapp, language, kind):
    from graphica.gui.main_app_window import MainAppWindow
    settings = app_settings.open_settings()
    app_settings.HAS_SHOWN_WELCOME.write(settings, True)
    app_settings.LANGUAGE.write(settings, language)
    try:
        window = MainAppWindow()
        notice = UpdateStaleNotice(window, 365, kind)
        assert ("365 days" in notice.title_label.text()) is (language == "en")
    finally:
        set_language("ja")
    window.show()
    for mode in ("advanced", "lite"):
        window.set_ui_mode(mode)
        window.resize(1600, 900)
        QApplication.processEvents()
        notice.show_notice()
        window.resize(1, 1)
        QApplication.processEvents()
        assert window.width() < 1600
        assert window.rect().contains(notice.geometry())
        for button in (notice.open_button, notice.never_button, notice.close_button):
            assert button.focusPolicy() == Qt.FocusPolicy.NoFocus
            assert notice.rect().contains(button.geometry())
        for label in (notice.title_label, notice.detail_label):
            assert notice.rect().contains(label.geometry())
            assert label.height() >= label.heightForWidth(label.width())
    window.close()


# --- 設定 ---

def test_the_preference_is_saved(startup, monkeypatch):
    def turn_off(dialog):
        assert dialog.update_stale_checkbox.isChecked()
        dialog.update_stale_checkbox.setChecked(False)
        return PreferencesDialog.DialogCode.Accepted

    monkeypatch.setattr(PreferencesDialog, "exec", turn_off)
    startup.window._on_show_preferences()
    assert app_settings.UPDATE_STALE_NOTICE.read(startup.window.settings) is False


def test_the_settings_file_carries_the_switch_but_not_the_dates(startup, monkeypatch, tmp_path):
    window, path = startup.window, str(tmp_path / "settings.json")
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (path, ""))
    monkeypatch.setattr(notify, "information", lambda *a, **k: None)
    app_settings.UPDATE_STALE_NOTICE.write(window.settings, False)
    window._on_export_settings()
    with open(path, encoding="utf-8") as f:
        saved = json.load(f)["settings"]
    assert saved["update_stale_notice"] is False
    assert not {setting.key for setting in flow._DATE_SETTINGS.values()} & set(saved)
