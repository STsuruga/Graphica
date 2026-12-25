"""環境設定の窓の高さ: 低い画面でも OK が画面の中にあり、中身だけがスクロールすること。"""
import pytest
from PySide6.QtCore import QPoint, QPointF, QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QComboBox, QDialogButtonBox

from graphica.core import i18n
from graphica.gui import theme
from graphica.gui.dialogs import PreferencesDialog

TASKBAR = 48
# 画面の高さ(画素)と拡大率。アプリから見える高さは、割ってからタスクバーを引いたもの
SCREENS = [(768, 1.0), (768, 1.25), (768, 1.5), (1080, 1.0), (1080, 1.25), (1080, 1.5)]


class _Screen:
    def __init__(self, available):
        self._available = available

    def availableGeometry(self):
        return QRect(0, 0, 1920, self._available)


@pytest.fixture
def open_preferences(qapp):
    theme.apply_theme(qapp, dark=False)

    def open_(available):
        dialog = PreferencesDialog(dark_mode=False, autosave_minutes=5)
        dialog.screen = lambda: _Screen(available)
        dialog.show()
        for _ in range(3):
            QApplication.processEvents()
        return dialog

    return open_


def _general_page(dialog):
    return dialog.tabs.widget(0)


@pytest.mark.parametrize("language", ["ja", "en"])
@pytest.mark.parametrize("height,scale", SCREENS)
def test_ok_is_on_a_low_screen(open_preferences, monkeypatch, height, scale, language):
    monkeypatch.setattr(i18n, "_current_language", language)
    available = int(height / scale) - TASKBAR
    dialog = open_preferences(available)
    assert dialog.tabs.tabText(0) == {"ja": "一般", "en": "General"}[language]
    margins = dialog.windowHandle().frameMargins()
    assert dialog.height() + margins.top() + margins.bottom() <= available
    for which in (QDialogButtonBox.StandardButton.Ok, QDialogButtonBox.StandardButton.Cancel):
        button = dialog.findChild(QDialogButtonBox).button(which)
        assert button.isVisible()
        assert dialog.rect().contains(QRect(button.mapTo(dialog, QPoint(0, 0)), button.size()))
    page = _general_page(dialog)
    assert page.widget().width() <= page.viewport().width()  # 横にはスクロールできないので、切れてはいけない


def test_the_last_row_can_be_reached_on_a_low_screen(open_preferences):
    dialog = open_preferences(464)
    page = _general_page(dialog)
    page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
    button = dialog.unregister_file_association_button
    assert page.viewport().rect().contains(QRect(button.mapTo(page.viewport(), QPoint(0, 0)), button.size()))


def test_everything_is_shown_without_scrolling_on_a_tall_screen(open_preferences):
    dialog = open_preferences(1400)
    assert _general_page(dialog).verticalScrollBar().maximum() == 0
    assert dialog.height() < 1400


def test_the_wheel_scrolls_without_changing_values(open_preferences):
    theme.disable_scroll_value_change()
    dialog = open_preferences(464)
    page = _general_page(dialog)
    bar = page.verticalScrollBar()
    fields = page.findChildren(QAbstractSpinBox) + page.findChildren(QComboBox)
    assert len(fields) == 5

    def value(field):
        return field.currentIndex() if isinstance(field, QComboBox) else field.value()

    for field in fields:
        for delta in (-120, 120):
            page.ensureWidgetVisible(field)
            before, position = value(field), bar.value()
            # 部品に直接送ると親へ渡らないので、本物と同じく窓に送る
            QTest.wheelEvent(dialog.windowHandle(), QPointF(field.mapTo(dialog, field.rect().center())), QPoint(0, delta))
            assert value(field) == before
            at_the_end = position == (bar.maximum() if delta < 0 else 0)
            assert at_the_end or (bar.value() - position) * delta < 0
