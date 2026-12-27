"""部品を置いた表の列の幅。"""
from graphica.gui import theme


def fit_columns_to_contents(table):
    """列を中身の幅にする。Qt は、置いた部品の幅に、セルの余白と罫線の分を足さない。"""
    table.resizeColumnsToContents()
    for column in range(table.columnCount()):
        widgets = [table.cellWidget(row, column) for row in range(table.rowCount())]
        needed = max((max(w.sizeHint().width(), w.minimumWidth()) for w in widgets if w is not None), default=0)
        if needed:
            table.setColumnWidth(column, max(table.columnWidth(column), needed + 2 * theme.TABLE_CELL_PADDING + 1))
