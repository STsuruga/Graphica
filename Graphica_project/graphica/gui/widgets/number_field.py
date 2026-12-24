"""桁を決めない数値の欄。2.5e-9 のような小さい値や指数の書き方を、丸めずに扱う。"""
import math
import re

from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QDoubleSpinBox

_NUMBER = re.compile(r'[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?')
_UNFINISHED = re.compile(r'[+-]?(\d*\.?\d*)([eE][+-]?\d*)?')
LARGEST = 1e300


class NumberField(QDoubleSpinBox):
    """QDoubleSpinBox と同じように使う。表示は、読み直すと同じ値になる最短の書き方。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        # 既定の桁数のままだと、setValue がこの桁で丸める
        self.setDecimals(323)
        self.setRange(-LARGEST, LARGEST)

    def textFromValue(self, value):
        text = f"{value:.15g}"
        return text if float(text) == value else repr(value)

    def valueFromText(self, text):
        return float(text) if _NUMBER.fullmatch(text.strip()) else 0.0

    def validate(self, text, position):
        stripped = text.strip()
        if _NUMBER.fullmatch(stripped):
            inside = self.minimum() <= float(stripped) <= self.maximum()
            return (QValidator.State.Acceptable if inside else QValidator.State.Intermediate), text, position
        unfinished = _UNFINISHED.fullmatch(stripped)
        return (QValidator.State.Intermediate if unfinished else QValidator.State.Invalid), text, position

    def stepBy(self, steps):
        # 1 より小さい値は、その桁の 1 ずつ動かす(3e-9 → 4e-9)
        value = self.value()
        size = 10.0 ** math.floor(math.log10(abs(value))) if 0 < abs(value) < 1 else 1.0
        self.setValue(float(f"{value + steps * size:.12g}"))
