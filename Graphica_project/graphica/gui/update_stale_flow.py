"""新しい版の確認が長く成功していないことの知らせ: 起動時の確認が失敗した後、画面が落ち着いてから帯を1つ出す。"""
import datetime
import logging
import webbrowser

from PySide6.QtCore import QTimer

from graphica.core.plugin_api import is_safe_mode_enabled
from graphica.core.update_check import LATEST_RELEASE_PAGE
from graphica.core.update_staleness import (
    CheckRecord, after_failure, after_success, days_without_success, failure_kind, parse_date, should_notify)
from graphica.gui import app_settings
from graphica.gui.startup_notice_flow import is_window_busy, when_quiet
from graphica.gui.widgets.update_stale_notice import UpdateStaleNotice

logger = logging.getLogger(__name__)

# プラグインの更新の確認(起動の 3 秒後)が始まってから出す(その窓が出る回には出さない)
SHOW_DELAY_MS = 3000

_DATE_SETTINGS = {
    "counting_from": app_settings.UPDATE_COUNTING_FROM,
    "first_failure": app_settings.UPDATE_FIRST_FAILURE,
    "last_notice": app_settings.UPDATE_STALE_LAST_NOTICE,
}


def _today():
    return datetime.date.today()


def read_record(settings):
    return CheckRecord(**{name: parse_date(setting.read(settings)) for name, setting in _DATE_SETTINGS.items()})


def _write_record(settings, record):
    for name, setting in _DATE_SETTINGS.items():
        day = getattr(record, name)
        setting.write(settings, "" if day is None else day.isoformat())


def on_check_succeeded(app):
    """起動時・手動のどちらの確認でも、成功したら数え直す。"""
    _write_record(app.settings, after_success(_today()))
    _close_notice(app)


def on_startup_check_failed(app, message):
    record = after_failure(read_record(app.settings), _today())
    _write_record(app.settings, record)
    if not (_may_show(app) and should_notify(record, _today())):
        return
    # 起動時のお知らせは、この間は待ち、帯が出たらこの回は出ない
    app._stale_notice_pending = True
    QTimer.singleShot(SHOW_DELAY_MS, app, lambda: when_quiet(
        app, _may_show, is_window_busy, lambda app: _show(app, message), lambda app: _finish(app)))


def _may_show(app):
    return not (app._closing or app._is_first_launch or app._update_notice_shown or is_safe_mode_enabled()
                or not app_settings.UPDATE_STALE_NOTICE.read(app.settings))


def _finish(app):
    app._stale_notice_pending = False


def _show(app, message):
    _finish(app)
    # 待っている間に、手動の確認が成功したかもしれない
    record, today = read_record(app.settings), _today()
    if not should_notify(record, today):
        return
    app._update_notice_shown = True
    app_settings.UPDATE_STALE_LAST_NOTICE.write(app.settings, today.isoformat())
    days = days_without_success(record, today)
    logger.info("新しい版の確認が %d 日間成功していないことを知らせます", days)
    notice = UpdateStaleNotice(app.window(), days, failure_kind(message))
    notice.open_page_requested.connect(lambda: webbrowser.open(LATEST_RELEASE_PAGE))
    notice.never_again_requested.connect(lambda: app_settings.UPDATE_STALE_NOTICE.write(app.settings, False))
    app._stale_notice = notice
    notice.show_notice()


def _close_notice(app):
    if app._stale_notice is not None:
        app._stale_notice.hide()
