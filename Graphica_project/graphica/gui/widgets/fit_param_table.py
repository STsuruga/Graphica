"""フィットの係数ごとの設定の表。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QTableWidget, QTableWidgetItem

from graphica.gui.widgets.number_field import NumberField
from graphica.gui.widgets.table_columns import fit_columns_to_contents

# 範囲を決めていないときに欄に入れておく値
NO_LIMIT = 1e12


class FitParamTable(QTableWidget):
    """係数ごとの初期値・固定・範囲。

    値の欄は、「固定」が外れていれば初期値(触った行だけ上書きになる)、入っていれば固定値。
    固定した係数には範囲を付けられない。
    """

    def __init__(self, parent=None):
        super().__init__(0, 6, parent)
        self.setHorizontalHeaderLabels(["パラメータ", "初期値/固定値", "固定", "範囲拘束", "最小", "最大"])
        self.verticalHeader().setVisible(False)
        self.setMaximumHeight(180)
        # 「最小」「最大」の最初の値が、横にスクロールしなくても全部見える幅
        self.setMinimumWidth(600)

    def set_params(self, names, values=None, keep=False):
        """行を作り直す。values は自動で決まる初期値(無ければ 1 と表示する)。keep なら、同じ名前の行の設定を引き継ぐ。"""
        kept = {self.item(row, 0).text(): self._row_state(row) for row in range(self.rowCount())} if keep else {}
        self.setRowCount(0)
        self.setRowCount(len(names))
        for row, name in enumerate(names):
            self._fill_row(row, name, 1.0 if values is None else values[row])
            if name in kept:
                self._restore_row(row, kept[name])
        fit_columns_to_contents(self)

    def _fill_row(self, row, name, value):
        name_item = QTableWidgetItem(name)
        name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.setItem(row, 0, name_item)

        value_spin = NumberField()
        value_spin.setValue(value)
        value_spin.setProperty("_user_overridden", False)
        value_spin.valueChanged.connect(lambda _v, w=value_spin: w.setProperty("_user_overridden", True))
        # 最初に見えている値と同じ値を打っても、valueChanged は出ない
        value_spin.lineEdit().textEdited.connect(lambda _t, w=value_spin: w.setProperty("_user_overridden", True))
        fixed_check, range_check = QCheckBox(), QCheckBox()
        min_spin, max_spin = NumberField(), NumberField()
        min_spin.setValue(-NO_LIMIT)
        max_spin.setValue(NO_LIMIT)
        for spin in (min_spin, max_spin):
            spin.show_whole_value()

        def update_enabled(_checked=False):
            range_check.setEnabled(not fixed_check.isChecked())
            for spin in (min_spin, max_spin):
                spin.setEnabled(range_check.isChecked() and not fixed_check.isChecked())

        fixed_check.toggled.connect(update_enabled)
        range_check.toggled.connect(update_enabled)
        for column, widget in enumerate((value_spin, fixed_check, range_check, min_spin, max_spin), start=1):
            self.setCellWidget(row, column, widget)
        update_enabled()

    def _row_state(self, row):
        value, fixed, ranged, low, high = (self.cellWidget(row, column) for column in range(1, 6))
        return (value.value() if value.property("_user_overridden") else None,
                fixed.isChecked(), ranged.isChecked(), low.value(), high.value())

    def _restore_row(self, row, state):
        typed, fixed, ranged, low, high = state
        if typed is not None:
            self.cellWidget(row, 1).setValue(typed)
            self.cellWidget(row, 1).setProperty("_user_overridden", True)
        self.cellWidget(row, 2).setChecked(fixed)
        self.cellWidget(row, 3).setChecked(ranged)
        self.cellWidget(row, 4).setValue(low)
        self.cellWidget(row, 5).setValue(high)

    def settings(self):
        """(p0_overrides, fixed_params, bounds)。"""
        p0_overrides, fixed_params, bounds = {}, {}, {}
        for row in range(self.rowCount()):
            name = self.item(row, 0).text()
            typed, fixed, ranged, low, high = self._row_state(row)
            if fixed:
                fixed_params[name] = self.cellWidget(row, 1).value()
                continue
            if typed is not None:
                p0_overrides[name] = typed
            if ranged:
                bounds[name] = (low, high)
        return p0_overrides, fixed_params, bounds
