"""閉じて消えた部品に、あとから届いた知らせが触らない。"""
import sys
import time

import pytest
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTabBar, QWidget

from graphica.gui.dialogs import ResultDialog
from graphica.gui.motion import TabIndicator
from graphica.gui.shell.inspector import scroll_page


@pytest.fixture
def errors(monkeypatch):
    """スロットの中のエラーは呼び出し元に届かず、excepthook に渡る(アプリでは異常終了の窓が出る)。"""
    caught = []
    monkeypatch.setattr(sys, "excepthook", lambda _type, error, _traceback: caught.append(error))
    return caught


def destroy(widget):
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def test_the_tab_underline_does_not_follow_a_deleted_tab_bar(errors):
    bar = QTabBar()
    bar.addTab("a")
    TabIndicator(bar)
    bar.show()
    bar.resize(300, 30)
    destroy(bar)
    QApplication.processEvents()
    assert errors == []


def test_the_copy_button_is_not_restored_after_the_window_is_gone(errors):
    dialog = ResultDialog("t", "text")
    dialog._on_copy()
    destroy(dialog)
    QTest.qWait(1300)
    assert errors == []


def test_the_copy_button_is_restored(errors):
    dialog = ResultDialog("t", "text")
    before = dialog.copy_button.text()
    dialog._on_copy()
    assert not dialog.copy_button.isEnabled()
    # 混んでいる CI では、1.2 秒のタイマーが遅れて届く
    deadline = time.monotonic() + 15
    while not dialog.copy_button.isEnabled() and time.monotonic() < deadline:
        QTest.qWait(50)
    assert dialog.copy_button.isEnabled() and dialog.copy_button.text() == before and errors == []


def test_a_scroll_bar_whose_wrapper_is_gone_is_left_alone(errors):
    content = QWidget()
    scroll = scroll_page(content, "page")
    scroll.resize(200, 200)
    bar = scroll.verticalScrollBar()
    bar.setRange(0, 10)
    assert bar.property("scrollIdle") is False
    # 窓を消すとき、Python 側の控えが先に無くなり、本体があとから範囲の変化を知らせることがある
    shiboken6.Shiboken.invalidate(bar)
    content.setMinimumHeight(1000)
    scroll.show()
    QApplication.processEvents()
    assert errors == []
