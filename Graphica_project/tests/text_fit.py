"""文字が部品に収まっているかを調べる(test_text_fits.py が使う)。"""
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QCheckBox, QComboBox, QDoubleSpinBox, QLabel,
                               QPushButton, QRadioButton, QSpinBox, QStyle, QStyleOptionComboBox, QTabBar)

from graphica.gui.widgets import ClampedLabel, ElidedLabel, ProgressButton, SectionHeader

# 入力欄の QLineEdit が文字の左右に必ず空ける分
LINE_EDIT_INNER_MARGIN = 2 * 2
# ボタンの文字と絵の左右に空ける分
BUTTON_SIDE_ROOM = 8
# セグメントの QSS の枠と余白。これを引いた幅に入らない文字を、Qt は「…」にする
SEGMENT_FRAME = 2 * (1 + 4)
# 右に出す状態の文字と見出しの間
HEADER_GAP = 8


def _spin_texts(spin):
    texts = [spin.lineEdit().text(), spin.specialValueText()]
    if isinstance(spin, (QSpinBox, QDoubleSpinBox)):
        texts += [spin.prefix() + spin.textFromValue(value) + spin.suffix() for value in (spin.minimum(), spin.maximum())]
    return texts


def _combo_texts(combo):
    # 幅を決めたコンボ(cap_combo_width)の長い項目は、省略して見せる決まり。選んである項目だけを見る
    if combo.sizeAdjustPolicy() == QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon:
        return [combo.currentText()]
    return [combo.itemText(index) for index in range(combo.count())]


def _wrapped_label_room(label):
    """折り返すラベル: 一番長い語が幅に、全部の行が高さに入るか。"""
    metrics, room = label.fontMetrics(), label.contentsRect()
    yield max((metrics.horizontalAdvance(word) for word in re.findall(r"[!-~]+", label.text())), default=0), room.width()
    yield label.heightForWidth(label.width()), label.height()


def _widest_line(metrics, text):
    return max(metrics.horizontalAdvance(line) for line in text.split("\n"))


def _needs(widget):
    """(文字, 要る幅, ある幅) を返す。"""
    metrics = widget.fontMetrics()
    if isinstance(widget, QAbstractSpinBox):
        room = widget.lineEdit().contentsRect().width() - LINE_EDIT_INNER_MARGIN
        for text in _spin_texts(widget):
            yield text, widget.lineEdit().fontMetrics().horizontalAdvance(text), room
    elif isinstance(widget, QComboBox):
        option = QStyleOptionComboBox()
        widget.initStyleOption(option)
        room = widget.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                             QStyle.SubControl.SC_ComboBoxEditField, widget).width()
        icon = 0 if option.currentIcon.isNull() else option.iconSize.width() + 4
        for text in _combo_texts(widget):
            yield text, metrics.horizontalAdvance(text) + icon, room
    elif isinstance(widget, ProgressButton):
        # ふだんは絵も、ほかの状態は文字が入ること
        for look in widget._looks:
            need = widget._width_of(look, with_icons=look is widget._looks[0])
            yield look.text, need + 2 * BUTTON_SIDE_ROOM, widget.width()
    elif isinstance(widget, SectionHeader):
        state = metrics.horizontalAdvance(widget.state_text()) + HEADER_GAP if widget.state_text() else 0
        yield widget.text(), widget.sizeHint().width() + state, widget.width()
    elif isinstance(widget, (QCheckBox, QRadioButton)):
        if widget.text():
            yield widget.text(), widget.sizeHint().width(), widget.width()
    elif isinstance(widget, QAbstractButton):
        if widget.text() and widget.toolButtonStyle() != Qt.ToolButtonStyle.ToolButtonIconOnly \
                if hasattr(widget, "toolButtonStyle") else widget.text():
            icon = 0 if widget.icon().isNull() else widget.iconSize().width() + 4
            frame = (2 * BUTTON_SIDE_ROOM if isinstance(widget, QPushButton)
                     else SEGMENT_FRAME if widget.objectName() == "segment" else 4)
            if widget.objectName() == "lite_more_button":
                frame = 0  # 文字だけのリンク
            yield widget.text(), _widest_line(metrics, widget.text().replace("&", "")) + icon + frame, widget.width()
    elif isinstance(widget, QTabBar):
        yield widget.tabText(0), widget.sizeHint().width(), widget.width()
    elif isinstance(widget, QLabel) and not isinstance(widget, (ElidedLabel, ClampedLabel)) and widget.text() and "<" not in widget.text():
        if widget.wordWrap():
            for need, room in _wrapped_label_room(widget):
                yield widget.text(), need, room
        else:
            yield widget.text(), _widest_line(metrics, widget.text()), widget.contentsRect().width()


def cut_texts(root, kinds=None):
    """root の中で見えている部品のうち、文字が収まっていないものを「部品「文字」要る幅 > ある幅」で返す。"""
    from PySide6.QtWidgets import QWidget
    found = []
    for widget in [root] + root.findChildren(QWidget):
        if not widget.isVisibleTo(root) or isinstance(widget.parent(), (QAbstractSpinBox, QComboBox)):
            continue
        for text, need, room in _needs(widget):
            if need > room:
                found.append(f"{type(widget).__name__}「{text}」{need} > {room}")
    return found


def crowded_forms(root):
    """重なっている部品(同じ親の、見えている部品どうし)を返す。"""
    from PySide6.QtWidgets import QWidget
    found = []
    for parent in [root] + root.findChildren(QWidget):
        layout = parent.layout()
        if layout is None or not parent.isVisibleTo(root):
            continue
        shown = [w for w in _laid_out(layout) if w.isVisibleTo(root)]
        for index, first in enumerate(shown):
            for second in shown[index + 1:]:
                overlap = first.geometry().intersected(second.geometry())
                if overlap.width() > 0 and overlap.height() > 0:
                    found.append(f"{type(first).__name__} と {type(second).__name__}({parent.objectName()})")
    return found


def _laid_out(layout):
    for index in range(layout.count()):
        item = layout.itemAt(index)
        if item.widget() is not None:
            yield item.widget()
        elif item.layout() is not None:
            yield from _laid_out(item.layout())
