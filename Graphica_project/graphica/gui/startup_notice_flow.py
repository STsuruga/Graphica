"""起動時のお知らせ: ほかの起動時の窓が済んでから調べ、「次回から表示しない」にしていないものを1件だけ窓で出す。"""
import datetime
import json
import logging
import webbrowser

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt, QTimer
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import QApplication

from graphica.core.i18n import get_language
from graphica.core.plugin_api import is_safe_mode_enabled
from graphica.core.startup_notice import check_for_notice, is_allowed_url, localized
from graphica.core.version import __version__
from graphica.gui import app_settings
from graphica.gui.task_runner import TaskRunner

logger = logging.getLogger(__name__)

# 更新の確認(1.5 秒後)とプラグインの更新の確認(3 秒後)が始まった後
START_DELAY_MS = 4500
_RETRY_MS = 1000
# ほかの窓がこの回数のあいだ閉じなければ、次の起動に回す
_MAX_RETRIES = 120
_MAX_IDS = 200
_MAX_IMAGE_PIXELS = 4096
_IMAGE_FORMATS = ((b'\x89PNG\r\n\x1a\n', b'png'), (b'\xff\xd8\xff', b'jpeg'))


def _read_ids(settings, setting):
    try:
        ids = json.loads(setting.read(settings) or "[]")
    except ValueError:
        return []
    return [i for i in ids if isinstance(i, str)] if isinstance(ids, list) else []


def dismissed_notice_ids(settings):
    return _read_ids(settings, app_settings.DISMISSED_NOTICE_IDS)


def shown_notice_ids(settings):
    """出した順。最後が直近。"""
    return _read_ids(settings, app_settings.SHOWN_NOTICE_IDS)


def _add_id(settings, setting, notice_id):
    ids = [i for i in _read_ids(settings, setting) if i != notice_id] + [notice_id]
    setting.write(settings, json.dumps(ids[-_MAX_IDS:]))


def _may_show(app):
    """更新の知らせが出た回は次の起動に回す。初めての起動では、使い方の案内だけにする。"""
    return not (app._closing or app._is_first_launch or app._update_notice_shown or is_safe_mode_enabled()
                or not app_settings.STARTUP_NOTICES.read(app.settings))


def is_window_busy(app):
    return (app._update_check_task_runner is not None or app._plugin_update_runner is not None
            or app._data_load_task_runner is not None
            or QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None
            or QApplication.mouseButtons() != Qt.MouseButton.NoButton)


def _is_busy(app):
    return app._stale_notice_pending or is_window_busy(app)


def when_quiet(app, may_show, is_busy, action, on_give_up=lambda app: None, retries=_MAX_RETRIES):
    """画面が落ち着いたら action を呼ぶ。出さないことになったら on_give_up を呼ぶ。"""
    if not may_show(app):
        on_give_up(app)
    elif not is_busy(app):
        action(app)
    elif retries > 0:
        QTimer.singleShot(_RETRY_MS, app,
                          lambda: when_quiet(app, may_show, is_busy, action, on_give_up, retries - 1))
    else:
        on_give_up(app)


def _when_quiet(app, action, retries=_MAX_RETRIES):
    when_quiet(app, _may_show, _is_busy, action, retries=retries)


def start_startup_check(app):
    _when_quiet(app, _fetch)


def _fetch(app):
    if app._notice_task_runner is not None:
        return
    runner = TaskRunner(check_for_notice, __version__, dismissed_notice_ids(app.settings),
                        shown_notice_ids(app.settings), datetime.date.today(), parent=app)
    runner.succeeded.connect(lambda found: _on_fetched(app, found))
    runner.failed.connect(lambda message: _on_failed(app, message))
    app._notice_task_runner = runner
    runner.start()


def _on_fetched(app, found):
    app._notice_task_runner = None
    if found is not None:
        # 読んでいる間に、利用者がほかの窓を開いているかもしれない
        _when_quiet(app, lambda app: _show(app, *found))


def _on_failed(app, message):
    app._notice_task_runner = None
    logger.info("お知らせの確認に失敗しました: %s", message)


def _show(app, notice, image_data):
    from graphica.gui.dialogs import NoticeDialog
    # 同時に開いているほかの Graphica で、先に「次回から表示しない」にしたかもしれない
    app.settings.sync()
    if notice.id in dismissed_notice_ids(app.settings):
        return
    language = get_language()
    dialog = NoticeDialog(localized(notice.title, language), localized(notice.text, language),
                          decode_image(image_data), app)
    _add_id(app.settings, app_settings.SHOWN_NOTICE_IDS, notice.id)
    wants_details = dialog.exec() == NoticeDialog.DialogCode.Accepted
    # どの閉じ方でも、印が付いていれば二度と出さない
    if dialog.dont_show_again_checkbox.isChecked():
        _add_id(app.settings, app_settings.DISMISSED_NOTICE_IDS, notice.id)
    dialog.deleteLater()
    if wants_details and is_allowed_url(notice.url):
        webbrowser.open(notice.url)


def decode_image(data):
    """PNG か JPEG の QImage。読めない・大きすぎるときは None。

    展開する前に画素数を確かめる(小さなファイルでも、展開すると巨大になる画像がある)。
    """
    image_format = next((name for head, name in _IMAGE_FORMATS if (data or b'').startswith(head)), None)
    if image_format is None:
        return None
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, image_format)
    reader.setAutoDetectImageFormat(False)
    size = reader.size()
    if not size.isValid() or size.boundedTo(QSize(_MAX_IMAGE_PIXELS, _MAX_IMAGE_PIXELS)) != size:
        logger.info("お知らせの画像が読めないか、大きすぎます")
        return None
    image = reader.read()
    if image.isNull():
        logger.info("お知らせの画像を読めません: %s", reader.errorString())
        return None
    return image


def stop(app):
    """タブを閉じるとき: 動いている確認を止めて待つ(動いたままのスレッドを破棄すると、Qt がプロセスごと止める)。"""
    runner = app._notice_task_runner
    if runner is None:
        return
    try:
        runner.succeeded.disconnect()
        runner.failed.disconnect()
    except (RuntimeError, TypeError):
        pass
    runner.requestInterruption()
    runner.wait()
    runner.deleteLater()
    app._notice_task_runner = None
