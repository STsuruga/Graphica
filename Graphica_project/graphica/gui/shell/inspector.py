"""右のインスペクタ: 下線のタブ(プロパティ・軸・凡例・エクスポート)と、選んでいるデータセットの見出し。

幅は main_window.CONTROL_DOCK_WIDTH。中身は今の部品をそのまま並べ直す(値の対応は変わらない)。
"""
import shiboken6
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QStackedWidget, QTabBar,
                               QVBoxLayout, QWidget)

from graphica.core.data_fingerprint import changed_source_text
from graphica.core.i18n import tr
from graphica.gui import motion
from graphica.gui.builders.common import INSPECTOR_SIDE_MARGIN
from graphica.gui.dataset_bindings import MARKER_CHOICES, NO_MARKER
from graphica.gui.datasets.operations.recalculation import can_recalculate
from graphica.gui.dataset_style_icon import NON_MARKER_PLOT_TYPES, make_dataset_style_icon
from graphica.gui.widgets import ElidedLabel

# (キー, タブの名前)。並びは見本どおり
INSPECTOR_PAGES = (("properties", "プロパティ"), ("axes", "軸"), ("legend", "凡例"), ("export", "エクスポート"))


def scroll_page(widget, object_name):
    """縦だけスクロールする入れ物(横に出ると欄が切れるので、横のスクロールバーは出さない)。"""
    scroll = QScrollArea()
    scroll.setObjectName(object_name)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    # 出し入れすると中の幅が変わって欄が並び直すので、縦のスクロールバーの幅はいつも取っておき、
    # スクロールするものが無いときはつまみを見せない(QSS の scrollIdle)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    bar = scroll.verticalScrollBar()
    bar.rangeChanged.connect(lambda minimum, maximum: _set_scroll_idle(bar, maximum <= minimum))
    _set_scroll_idle(bar, True)
    scroll.setWidget(widget)
    return scroll


def _set_scroll_idle(bar, idle):
    # 窓を消すとき、Python 側の控えが先に無くなってから、範囲の変化が届くことがある
    if not shiboken6.isValid(bar) or bar.property("scrollIdle") == idle:
        return
    bar.setProperty("scrollIdle", idle)
    bar.style().unpolish(bar)
    bar.style().polish(bar)


def wrap_long_rows(widget):
    """中の QFormLayout を、入らない行は名前を上・欄を下に折り返す形にする(欄の幅に収めるため)。"""
    for form in widget.findChildren(QFormLayout):
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)


class TargetHeader(QWidget):
    """選んでいるデータセットの見出し: 線の見本・名前・「時間_s → 温度_degC · Line」。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("inspector_target")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(INSPECTOR_SIDE_MARGIN, 8, INSPECTOR_SIDE_MARGIN, 8)
        outer.setSpacing(8)
        layout = QHBoxLayout()
        layout.setSpacing(8)
        self.swatch = QLabel()
        self.swatch.setFixedWidth(24)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.name_label = ElidedLabel("-")
        self.name_label.setObjectName("inspector_target_name")
        self.sub_label = ElidedLabel("")
        self.sub_label.setObjectName("inspector_target_sub")
        texts.addWidget(self.name_label)
        texts.addWidget(self.sub_label)
        layout.addWidget(self.swatch)
        layout.addLayout(texts, 1)
        self.changed_label = QLabel()
        self.changed_label.setObjectName("changed_source_note")
        self.changed_label.setWordWrap(True)
        self.changed_label.hide()
        outer.addLayout(layout)
        outer.addWidget(self.changed_label)
        self.recalculate_button = QPushButton(tr("同じ設定で計算し直す"))
        self.recalculate_button.setToolTip(tr("今のデータで計算し直します。1回の「元に戻す」で前の結果に戻せます。"))
        self.recalculate_button.hide()
        outer.addWidget(self.recalculate_button)

    def set_dataset(self, dataset, changed_text=""):
        self.changed_label.setText(f"⚠ {changed_text}" if changed_text else "")
        self.changed_label.setVisible(bool(changed_text))
        self.recalculate_button.setVisible(bool(changed_text) and can_recalculate(dataset))
        if dataset is None:
            self.swatch.clear()
            self.name_label.setText(tr("データセットを選んでください"))
            self.sub_label.setText("")
            return
        self.swatch.setPixmap(make_dataset_style_icon(dataset).pixmap(QSize(24, 10)))
        self.name_label.setText(dataset.name)
        x_name = getattr(dataset, 'x_col_name', '') or ''
        y_name = getattr(dataset, 'y_col_name', '') or ''
        self.sub_label.setText(f"{x_name} → {y_name} · {dataset.plot_type}")


def section_state_texts(dataset):
    """閉じていても分かるよう、節の見出しの右に出す今の状態(節のキー -> 文字)。"""
    if dataset is None:
        return {}
    marker_names = dict(MARKER_CHOICES)
    if dataset.plot_type in NON_MARKER_PLOT_TYPES or dataset.marker in (NO_MARKER, None, ''):
        marker = tr("なし")
    else:
        marker = tr(marker_names.get(dataset.marker, dataset.marker))
    on, off = tr("オン"), tr("オフ")
    return {
        "marker": marker,
        "gradient": on if dataset.gradient_enabled else off,
        "waterfall": on if dataset.waterfall_enabled else off,
        "map": "2D" if getattr(dataset, 'data_kind', '1d') == '2d_grid' else off,
    }


def refresh_target(app):
    """右の見出しと、節の見出しの右の状態の文字を、欄に出しているデータセットに合わせる。"""
    if not hasattr(app, 'inspector_target'):  # 組み立ての途中
        return
    dataset = app.property_panel.shown_dataset()
    changed = app.changed_source_names.get(getattr(dataset, 'dataset_id', None))
    app.inspector_target.set_dataset(dataset, changed_source_text(changed))
    states = section_state_texts(dataset)
    for key, entry in getattr(app, '_prop_sections', {}).items():
        toggle = entry['toggle']
        if hasattr(toggle, 'set_state_text'):
            # スイッチのある節は、スイッチがオン/オフを見せる
            toggle.set_state_text("" if 'switch' in entry else states.get(key, ""))


# タブとタブの間(QSS の QTabBar#inspector_tabs::tab の margin-right と同じ値)
INSPECTOR_TAB_SPACING = 16


class Inspector(QWidget):
    """下線のタブと、タブごとのページ。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("inspector")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.tab_bar = QTabBar()
        self.tab_bar.setObjectName("inspector_tabs")
        self.tab_bar.setDrawBase(False)
        self.tab_bar.setExpanding(False)
        self.tab_bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(INSPECTOR_SIDE_MARGIN, 0, INSPECTOR_SIDE_MARGIN, 0)
        tab_row.addWidget(self.tab_bar)
        tab_row.addStretch(1)
        tab_box = QWidget()
        tab_box.setObjectName("inspector_tab_row")
        tab_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tab_box.setLayout(tab_row)
        layout.addWidget(tab_box)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self._keys = []
        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        self.tab_indicator = motion.TabIndicator(self.tab_bar, trailing_margin=INSPECTOR_TAB_SPACING)

    def _on_tab_changed(self, index):
        before = motion.grab(self.stack)
        self.stack.setCurrentIndex(index)
        motion.crossfade(self.stack, before)

    def add_page(self, key, title, widget):
        self._keys.append(key)
        self.stack.addWidget(widget)
        self.tab_bar.addTab(tr(title))

    def page_index(self, key):
        return self._keys.index(key)

    def show_page(self, key):
        self.tab_bar.setCurrentIndex(self.page_index(key))

    def current_page(self):
        index = self.tab_bar.currentIndex()
        return self._keys[index] if 0 <= index < len(self._keys) else None

    def set_page_visible(self, key, visible):
        """タブを見せる・隠す(アドバンスドだけの「凡例」)。隠したタブを開いていたら最初のタブへ。"""
        index = self.page_index(key)
        self.tab_bar.setTabVisible(index, visible)
        # タブを出し直しても QTabBar は自分の幅の目安を知らせないので、並びの幅が前のまま残り、
        # 「エクスポート」が切れて ‹ › が出る(シンプル → アドバンスドで凡例のタブを出したとき)
        self.tab_bar.updateGeometry()
        if not visible and self.tab_bar.currentIndex() == index:
            self.tab_bar.setCurrentIndex(0)

    def is_page_visible(self, key):
        return self.tab_bar.isTabVisible(self.page_index(key))
