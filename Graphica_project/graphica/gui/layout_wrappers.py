"""レイアウトの項目(QWidgetItem など)の Python 側の控えを捨てる。

中身のあるレイアウトを addLayout() などで組み込むと、PySide は項目の控えを自分で作り、レイアウトが消えるまで持ち続ける。
部品を別の場所へ移すと Qt は項目を解放するが、控えは残り、同じ番地に作られた窓(QWindow)などを取り違えて返す。
その後はプロセスごと落ちることがある。
"""
import shiboken6
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QLayout


def forget_layout_items(root):
    """root の中のレイアウトの項目の控えを捨てる(要るときは itemAt() が作り直す)。

    部品を移す前に呼ぶ。itemAt() や takeRow() の戻り値を使っている途中では呼ばない(その控えも使えなくなる)。
    """
    for layout in root.findChildren(QLayout):
        for index in range(layout.count()):
            item = layout.itemAt(index)
            # 入れ子のレイアウトは QObject なので、消えれば PySide が気づく。Python で作った余白は作った側が持っている
            if item is not None and not isinstance(item, QObject) and not shiboken6.createdByPython(item):
                shiboken6.invalidate(item)
