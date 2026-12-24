"""フィットの初期値・範囲の欄: 小さい値と指数の書き方を丸めない。"""
import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QValidator
from PySide6.QtTest import QTest

from graphica.gui.dialogs import FitDialog, MultiPeakFitDialog
from graphica.gui.widgets.number_field import NumberField


def _type(field, text):
    field.lineEdit().selectAll()
    QTest.keyClicks(field.lineEdit(), text)
    QTest.keyClick(field.lineEdit(), Qt.Key.Key_Return)


@pytest.mark.parametrize("value", [0.0, 1.0, -2.5e-9, 6.02214076e23, 0.1 + 0.2, 1 / 3, 1e-300, 123456.789, -1e12])
def test_a_value_is_kept_as_it_is(value):
    field = NumberField()
    field.setValue(value)
    assert field.value() == value
    field.interpretText()
    assert field.value() == value


@pytest.mark.parametrize("text, value", [("2.5e-9", 2.5e-9), ("1E3", 1e3), ("-.5", -.5), ("3.", 3), ("+4e+2", 400), ("0", 0)])
def test_what_is_typed_is_the_value(text, value):
    field = NumberField()
    field.setValue(7)
    _type(field, text)
    assert field.value() == value


def test_unfinished_and_wrong_texts():
    field = NumberField()
    states = {text: field.validate(text, 0)[0] for text in ("", "-", "1e", "1e-", "1.", "abc", "1,5", "nan", "1e999")}
    assert states["1."] == QValidator.State.Acceptable
    assert {t for t, s in states.items() if s == QValidator.State.Intermediate} == {"", "-", "1e", "1e-", "1e999"}
    assert {t for t, s in states.items() if s == QValidator.State.Invalid} == {"abc", "1,5", "nan"}
    # 途中のまま離れたら、最後に数として読めた値になり、表示もそれに戻る
    _type(field, "12e")
    assert field.value() == 12 and field.text() == "12"


def test_the_arrows_follow_the_size_of_the_value():
    field = NumberField()
    for start, up in ((3e-9, 4e-9), (0.2, 0.3), (1, 2), (250, 251), (0, 1)):
        field.setValue(start)
        field.stepUp()
        assert field.value() == up


def test_the_fit_dialog_keeps_small_values():
    x = np.linspace(2.5e-9, 8.1234567891e-9, 5)
    dialog = FitDialog(x_min=float(x.min()), x_max=float(x.max()))
    dialog.range_checkbox.setChecked(True)
    assert dialog.get_x_range() == (x.min(), x.max())
    table = dialog.param_table
    _type(table.cellWidget(0, 1), "2e-9")
    table.cellWidget(1, 3).setChecked(True)
    _type(table.cellWidget(1, 4), "-3e-8")
    _type(table.cellWidget(1, 5), "1.5e15")
    p0, fixed, bounds = dialog.get_param_settings()
    assert (p0, fixed, bounds) == ({"a": 2e-9}, {}, {"b": (-3e-8, 1.5e15)})


def test_an_initial_value_equal_to_the_one_shown_counts():
    dialog = FitDialog()
    assert dialog.get_param_settings()[0] == {}
    _type(dialog.param_table.cellWidget(0, 1), "1")
    assert dialog.get_param_settings()[0] == {"a": 1}


def test_the_multi_peak_dialog_keeps_small_values():
    guess = {"center": 3.1e-9, "height": 2e15, "width": 4e-10}
    assert MultiPeakFitDialog(initial_guesses=[guess]).get_initial_guesses() == [guess]
