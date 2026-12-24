"""レイアウトの項目の控えが、解放済みの番地を指したまま残らないこと(gui/layout_wrappers.py)。"""
import collections
import ctypes
import sys

import pytest
import shiboken6
from PySide6.QtCore import QObject
from PySide6.QtGui import QWindow
from PySide6.QtWidgets import (
    QFormLayout,
    QGridLayout,
    QLabel,
    QLayoutItem,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from graphica.gui.layout_wrappers import forget_layout_items

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="番地が確保中かを Windows のヒープに聞く")


def _item_addresses():
    return [shiboken6.getCppPointer(wrapper)[0] for wrapper in shiboken6.getAllValidWrappers()
            if isinstance(wrapper, QLayoutItem) and not isinstance(wrapper, QObject)]


def _dangling_items():
    """控えのうち、番地の中身がもう項目でないものの数。"""
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetProcessHeap.restype = ctypes.c_void_p
    kernel32.HeapValidate.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    heap = kernel32.GetProcessHeap()

    def class_of(address):
        """先頭の8バイト(仮想関数表の番地)。解放済みなら None。"""
        if not kernel32.HeapValidate(heap, 0, ctypes.c_void_p(address)):
            return None
        return ctypes.c_uint64.from_address(address).value

    sample = QWidget()
    layout = QVBoxLayout(sample)
    layout.addWidget(QLabel())
    layout.addSpacing(1)
    item_classes = {class_of(shiboken6.getCppPointer(layout.itemAt(i))[0]) for i in range(layout.count())}
    return sum(class_of(address) not in item_classes for address in _item_addresses())


def _nested_form():
    """Designer の画面と同じ形: 中身のあるフォームを、別のレイアウトに組み込む。"""
    host = QWidget()
    form = QFormLayout()
    label, edit = QLabel("a"), QLineEdit()
    form.addRow(label, edit)
    QGridLayout(host).addLayout(form, 0, 0)
    return host, form, label, edit


@windows_only
def test_moving_a_widget_out_of_a_nested_layout_leaves_a_dangling_wrapper(qapp):
    """PySide の動きの確認。不合格になったら PySide 側で直ったので、forget_layout_items() は要らない。"""
    before = _dangling_items()
    left_alone, forgotten = _nested_form(), _nested_form()
    forget_layout_items(forgotten[0])
    new_home = QWidget()
    left_alone[3].setParent(new_home)
    forgotten[3].setParent(new_home)
    assert _dangling_items() == before + 1


def test_windows_are_not_mistaken_for_layout_items(qapp):
    """部品を移したあとに開いた窓の windowHandle() が、消えた項目の控えを返さない。"""
    kept = []
    mistaken = collections.Counter()
    for _round in range(6):
        for _ in range(400):
            nested = _nested_form()
            forget_layout_items(nested[0])
            kept.append((nested, QWidget()))
        for (_host, _form, label, edit), new_home in kept[-400:]:
            label.setParent(new_home)
            edit.setParent(new_home)
        shown = [QWidget() for _ in range(400)]
        for widget in shown:
            widget.show()
            handle = widget.windowHandle()
            if not isinstance(handle, QWindow):
                mistaken[type(handle).__name__] += 1
    assert not mistaken


def test_items_are_still_reachable_after_forgetting(qapp):
    host, form, label, edit = _nested_form()
    forget_layout_items(host)
    assert form.itemAt(0, QFormLayout.ItemRole.LabelRole).widget() is label
    taken = form.takeRow(0)
    assert taken.fieldItem.widget() is edit
    assert host.layout().count() == 1


@windows_only
def test_a_tab_keeps_no_dangling_layout_items(qapp):
    from graphica.gui.main_window import PlotterApp
    window = PlotterApp(run_startup_checks=False, tab_id=9)
    window.show()
    qapp.processEvents()
    assert _dangling_items() == 0
