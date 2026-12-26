"""一覧から消した行が縮んで消える動き。

行もデータも先に消し終えてあり、消す前と後の一覧の絵を重ねて動きだけを見せる。途中で一覧が変わるか押されたら、すぐやめる。
"""
from typing import NamedTuple

from PySide6.QtCore import QEvent, QPoint, QRectF
from PySide6.QtGui import QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QTreeWidgetItem, QWidget

from graphica.gui import motion


class _Row(NamedTuple):
    item: QTreeWidgetItem
    top: int
    height: int


class _Picture(NamedTuple):
    pixmap: QPixmap
    rows: list


class _Strip(NamedTuple):
    """絵の中の1行。top から end へ動き、vanishing なら高さも 0 になる。"""
    pixmap: QPixmap
    source_top: int
    height: int
    top: float
    end: float
    vanishing: bool


class RowCollapse(QWidget):
    def __init__(self, tree):
        super().__init__(tree.viewport())
        self._tree = tree
        self._strips = []
        self._progress = 0.0
        self.hide()
        tree.viewport().installEventFilter(self)
        # 途中で元に戻す・追加する・スクロールするなど。絵が今の一覧と合わなくなる
        tree.model().rowsInserted.connect(self.finish)
        tree.model().rowsRemoved.connect(self.finish)
        tree.model().modelReset.connect(self.finish)
        tree.verticalScrollBar().valueChanged.connect(self.finish)

    def picture_before(self):
        """消す前の一覧の絵。動きを出さないときは None。"""
        self.finish()
        return self._picture()

    def play(self, before):
        """消し終えた後に呼ぶ。before は picture_before() の戻り値。"""
        after = self._picture() if before is not None else None
        if after is None:
            return
        self._strips = _strips(before, after)
        if not any(strip.vanishing for strip in self._strips):
            self._strips = []
            return
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        motion.animate_value(self, "_motion_collapse", 0.0, 1.0, self._step, self.finish,
                             motion.EXPAND_MS, motion.EXPAND_EASING, after_paint=True)

    def finish(self, *_args):
        if not self._strips:
            return
        self._strips = []
        motion.stop(self, "_motion_collapse")
        self._motion_collapse = None
        self.hide()

    def _step(self, progress):
        self._progress = progress
        self.update()

    def _picture(self):
        self._tree.end_selection_slide()
        # 消してスクロールバーが要らなくなると一覧の幅が変わる。撮る前に済ませる
        self._tree.updateGeometries()
        pixmap = motion.grab(self._tree.viewport())
        return None if pixmap is None else _Picture(pixmap, _rows_in_view(self._tree))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Base))
        ratio = self.devicePixelRatioF()
        for strip in self._strips:
            left = 1.0 - self._progress
            height = strip.height * left if strip.vanishing else strip.height
            if height <= 0:
                continue
            top = round((strip.top * left + strip.end * self._progress) * ratio) / ratio
            # 縮む行は、文字をつぶさず上下を切り詰める
            source_top = strip.source_top + (strip.height - height) / 2
            painter.setOpacity(left if strip.vanishing else 1.0)
            width = strip.pixmap.width()
            painter.drawPixmap(QRectF(0, top, width / ratio, height), strip.pixmap,
                               QRectF(0, source_top * ratio, width, height * ratio))

    def mousePressEvent(self, event):
        # 動いている行を押しても、下にある実際の行とは位置がずれている。違う行を選ばないよう、動きだけ終わらせる
        event.accept()
        self.finish()

    def wheelEvent(self, event):
        self.finish()
        event.ignore()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            # 消した後に下の統計の欄の高さが変わると、一覧も数ピクセル伸び縮みする
            self.setGeometry(self.parentWidget().rect())
        elif event.type() == QEvent.Type.Hide:
            self.finish()
        return False


def _rows_in_view(tree):
    rows = []
    item = tree.itemAt(QPoint(1, 0))
    while item is not None:
        rect = tree.visualItemRect(item)
        if rect.top() >= tree.viewport().height():
            break
        rows.append(_Row(item, rect.top(), rect.height()))
        item = tree.itemBelow(item)
    return rows


def _strips(before, after):
    new_tops = {id(row.item): row.top for row in after.rows}
    shifts = {id(row.item): new_tops[id(row.item)] - row.top for row in before.rows if id(row.item) in new_tops}
    strips = []

    shift = next(iter(shifts.values()), 0)
    for row in after.rows:
        # 消した分だけ下から入ってくる行は、すぐ上の行と一緒に動かす
        shift = shifts.get(id(row.item), shift)
        strips.append(_Strip(after.pixmap, row.top, row.height, row.top - shift, row.top, False))

    end = None
    for row in reversed(before.rows):
        if id(row.item) in new_tops:
            end = new_tops[id(row.item)]
        elif row.item.treeWidget() is None:
            strips.append(_Strip(before.pixmap, row.top, row.height, row.top, _end_of(row, end, before, shifts), True))
        else:
            # 一覧に残っているが、スクロールの位置が変わって見えなくなる行
            shift = next(iter(shifts.values()), 0)
            strips.append(_Strip(before.pixmap, row.top, row.height, row.top, row.top + shift, False))
    return strips


def _end_of(row, next_top, before, shifts):
    """消える行が向かう位置。下に残る行があればその上の縁、無ければ上に残る行の下の縁。"""
    if next_top is not None:
        return next_top
    kept_above = [other for other in before.rows if other.top < row.top and id(other.item) in shifts]
    if kept_above:
        last = kept_above[-1]
        return last.top + shifts[id(last.item)] + last.height
    return before.rows[0].top
