"""用紙やスライドの上にグラフを置いて、書き出しの大きさをマウスで決める窓。

大きさの持ち主は「エクスポート」タブの幅と高さの欄。用紙・余白・置いた位置はこの窓だけのもので、書き出しにも保存にも使わない。
"""
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QLabel, QMenu, QMessageBox,
                               QPushButton, QSizePolicy, QHBoxLayout, QVBoxLayout, QWidget)

from graphica.core.i18n import tr
from graphica.core.page_margins import (MAX_MARGIN_MM, PageMarginError, PageMargins, body_area, dump_presets,
                                        find_preset, normalize_name, parse_presets, put_preset)
from graphica.gui import notify, theme
from graphica.gui.app_settings import PAGE_MARGIN_PRESETS
from graphica.gui.export_preview_panel import COPY_FORMAT_SEGMENTS_WIDTH, COPY_FORMATS
from graphica.gui.export_size import convert_length, unit_key
from graphica.gui.export_text_sizes import TEXT_KINDS
from graphica.gui.shell.inspector import scroll_page
from graphica.gui.widgets import ComboMirror, SegmentedControl

MM_PER_INCH = 25.4
MILLIMETRE_UNIT = "ミリメートル (mm)"
# 単位を替えたときの丸めは、大きさの変更とみなさない
SAME_SIZE_INCHES = 0.02
# (名前, 短い辺, 長い辺, スライドか)。B4 と B5 は日本で一般的な JIS
PAGE_SIZES = (
    ("A3", 297.0, 420.0, False),
    ("A4", 210.0, 297.0, False),
    ("A5", 148.0, 210.0, False),
    ("B4 (JIS)", 257.0, 364.0, False),
    ("B5 (JIS)", 182.0, 257.0, False),
    ("スライド 16:9", 190.5, 338.7, True),
    ("スライド 4:3", 190.5, 254.0, True),
)
DEFAULT_PAGE = "A4"
PORTRAIT, LANDSCAPE = "portrait", "landscape"

RENDER_DELAY_MS = 150
VIEW_MARGIN_PX = 28
HANDLE_SIZE_PX = 9
HANDLE_GRAB_PX = 9
MIN_GRAPH_MM = 5.0
CENTERED_MM = 0.05
SIDE_WIDTH = 288
SIDE_MARGIN = 16
WINDOW_SIZE = (980, 820)
MARGIN_BUTTON_WIDTH = 150
# 用紙はテーマに関係なく白いので、線の色も決め打ち
BODY_LINE_COLOR = QColor(0, 0, 0, 120)

# つまむ所の位置(左上から右下。0 は左・上、0.5 は真ん中、1 は右・下)とカーソル
_HANDLES = {
    (0.0, 0.0): Qt.CursorShape.SizeFDiagCursor, (1.0, 1.0): Qt.CursorShape.SizeFDiagCursor,
    (1.0, 0.0): Qt.CursorShape.SizeBDiagCursor, (0.0, 1.0): Qt.CursorShape.SizeBDiagCursor,
    (0.5, 0.0): Qt.CursorShape.SizeVerCursor, (0.5, 1.0): Qt.CursorShape.SizeVerCursor,
    (0.0, 0.5): Qt.CursorShape.SizeHorCursor, (1.0, 0.5): Qt.CursorShape.SizeHorCursor,
}


def resized_by_handle(start, handle, dx, dy, keep_aspect):
    """つまんだ所を (dx, dy) 動かしたときの幅と高さ。反対側の端は動かない。"""
    hx, hy = handle
    width = start.width() + dx * (2 * hx - 1)
    height = start.height() + dy * (2 * hy - 1)
    if keep_aspect:
        ratio = start.height() / start.width()
        if hy == 0.5:
            scale = width / start.width()
        elif hx == 0.5:
            scale = height / start.height()
        else:
            # マウスにいちばん近い、対角線の上の点に合わせる
            scale = (width + height * ratio) / (start.width() + start.height() * ratio)
        scale = max(scale, MIN_GRAPH_MM / min(start.width(), start.height()))
        return start.width() * scale, start.height() * scale
    return max(width, MIN_GRAPH_MM), max(height, MIN_GRAPH_MM)


def anchored_rect(start, handle, width, height):
    """start の、handle の反対側の端(または真ん中)を止めたまま大きさを変えた枠。"""
    ax, ay = 1 - handle[0], 1 - handle[1]
    x = start.x() + start.width() * ax - width * ax
    y = start.y() + start.height() * ay - height * ay
    return QRectF(x, y, width, height)


class PageView(QWidget):
    """用紙とグラフの絵。座標はミリメートル(用紙の左上が原点)。"""

    # 新しい幅と高さ(mm)。受け取った側が欄に入れ、実際に入った大きさを set_graph_size() で返す
    resize_requested = Signal(float, float)
    resize_finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.keep_aspect = True
        self.page = (210.0, 297.0)
        self.margins = PageMargins()
        self.graph = QRectF(0, 0, 100, 75)
        self.pixmap = None
        self.message = ""
        self._handle = None
        self._moving = False
        self._press = None
        self._start = None
        self._frozen_view = None

    # --- 用紙とグラフの位置 ---

    def set_page(self, width_mm, height_mm):
        self.page = (width_mm, height_mm)
        self.center_graph()

    def set_margins(self, margins):
        """真ん中に置いたままのグラフは、新しい範囲の真ん中へ動かす(自分で動かしたグラフはそのまま)。"""
        offset = self.graph.center() - self.base_rect().center()
        centered = max(abs(offset.x()), abs(offset.y())) < CENTERED_MM
        self.margins = margins
        if centered:
            self.center_graph()
        self.update()

    def body_rect(self):
        """余白を除いた本文の範囲。余白が無いか、用紙に収まらなければ None。"""
        area = body_area(self.page, self.margins)
        return None if area is None else QRectF(*area)

    def base_rect(self):
        """グラフを合わせる範囲。"""
        return self.body_rect() or QRectF(0, 0, *self.page)

    def set_graph_size(self, width_mm, height_mm):
        if self._handle is not None:
            self.graph = anchored_rect(self._start, self._handle, width_mm, height_mm)
        else:
            self.graph = anchored_rect(self.graph, (0.5, 0.5), width_mm, height_mm)
        self.update()

    def center_graph(self):
        self.graph.moveCenter(self.base_rect().center())
        self.update()

    def set_picture(self, pixmap, message=""):
        self.pixmap = pixmap
        self.message = message
        self.update()

    def is_dragging(self):
        return self._press is not None

    # --- ミリメートル ⇔ 画面 ---

    def _view(self):
        """(1mm あたりの画素, 原点の x, 原点の y)。グラフが用紙より大きければ、グラフも入るように引く。

        つまんでいる間は止めておく(大きさと一緒に縮尺が変わると、マウスとずれる)。
        """
        if self._frozen_view is not None:
            return self._frozen_view
        area = QRectF(0, 0, *self.page).united(self.graph)
        scale = min((self.width() - 2 * VIEW_MARGIN_PX) / area.width(),
                    (self.height() - 2 * VIEW_MARGIN_PX) / area.height())
        return (scale, self.width() / 2 - area.center().x() * scale, self.height() / 2 - area.center().y() * scale)

    def _to_screen(self, rect):
        scale, x, y = self._view()
        return QRectF(rect.x() * scale + x, rect.y() * scale + y, rect.width() * scale, rect.height() * scale)

    def graph_pixels(self):
        """グラフを画面に描く大きさ(実際の画素)。"""
        rect = self._to_screen(self.graph)
        ratio = self.devicePixelRatioF()
        return max(1, round(rect.width() * ratio)), max(1, round(rect.height() * ratio))

    def handle_points(self):
        rect = self._to_screen(self.graph)
        return {handle: QPointF(rect.x() + rect.width() * handle[0], rect.y() + rect.height() * handle[1])
                for handle in _HANDLES}

    def _handle_at(self, pos):
        points = self.handle_points()
        # 小さいグラフではつまむ所が重なるので、いちばん近いものにする
        handle = min(points, key=lambda key: (points[key] - pos).manhattanLength())
        offset = points[handle] - pos
        return handle if max(abs(offset.x()), abs(offset.y())) <= HANDLE_GRAB_PX else None

    # --- マウス ---

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        self._handle = self._handle_at(pos)
        self._moving = self._handle is None and self._to_screen(self.graph).contains(pos)
        if self._handle is None and not self._moving:
            return
        self._frozen_view = self._view()
        self._press = pos
        self._start = QRectF(self.graph)

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self._press is None:
            handle = self._handle_at(pos)
            if handle is not None:
                self.setCursor(_HANDLES[handle])
            elif self._to_screen(self.graph).contains(pos):
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            else:
                self.unsetCursor()
            return
        delta = (pos - self._press) / self._frozen_view[0]
        if self._moving:
            center = self._start.center() + delta
            # 用紙の外に置いて見失わないよう、真ん中は用紙の中に留める
            self.graph.moveCenter(QPointF(min(max(center.x(), 0), self.page[0]), min(max(center.y(), 0), self.page[1])))
            self.update()
        else:
            self.resize_requested.emit(
                *resized_by_handle(self._start, self._handle, delta.x(), delta.y(), self.keep_aspect))

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        resized = self._handle is not None and self.graph.size() != self._start.size()
        self._handle, self._press, self._start, self._frozen_view = None, None, None, None
        self._moving = False
        self.update()
        if resized:
            self.resize_finished.emit()

    # --- 描画 ---

    def paintEvent(self, _event):
        tokens = theme.current_tokens()
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(tokens["bg"]))
        page = self._to_screen(QRectF(0, 0, *self.page))
        painter.fillRect(page.translated(2, 3), QColor(0, 0, 0, 38))
        painter.fillRect(page, Qt.GlobalColor.white)
        painter.setPen(QPen(QColor(tokens["border_strong"]), 1))
        painter.drawRect(page)

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        graph = self._to_screen(self.graph)
        if self.pixmap is not None:
            painter.drawPixmap(graph, self.pixmap, QRectF(self.pixmap.rect()))
        else:
            painter.fillRect(graph, QColor(tokens["surface_2"]))
            painter.setPen(QColor(tokens["text_secondary"]))
            painter.drawText(graph.adjusted(8, 8, -8, -8),
                             int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), self.message)

        body = self.body_rect()
        if body is not None:
            # はみ出したことが分かるよう、グラフの上に描く
            painter.setPen(QPen(BODY_LINE_COLOR, 1, Qt.PenStyle.DashLine))
            painter.drawRect(self._to_screen(body))

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        accent = QColor(tokens["accent"])
        painter.setPen(QPen(accent, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(graph)
        painter.setBrush(Qt.GlobalColor.white)
        half = HANDLE_SIZE_PX / 2
        for point in self.handle_points().values():
            painter.drawRect(QRectF(point.x() - half, point.y() - half, HANDLE_SIZE_PX, HANDLE_SIZE_PX))
        painter.end()


def _heading(text):
    label = QLabel(text)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


def _hint(text=""):
    label = QLabel(text)
    label.setProperty("hint", True)
    label.setWordWrap(True)
    return label


def _points(value):
    return f"{value:.1f}".removesuffix(".0")


class PagePreviewWindow(QWidget):
    def __init__(self, panel, main_window):
        # 親を持つ独立した窓。タブを閉じると一緒に消える
        super().__init__(main_window, Qt.WindowType.Window)
        self._panel = panel
        self._settings = main_window.settings
        self._margin_name = None
        self._text_sizes = {}
        self._hidden_with_tab = False
        # 比を固定するときの幅÷高さと、それで決めた大きさ(インチ)。欄の値は丸まるので、比はそこから測り直さない
        self._ratio = 1.0
        self._ratio_size = None
        self._keep_aspect_choice = True
        self.setWindowTitle(tr("用紙に置いて確認"))
        # 画面が低いときは、題の帯の分を残して収める
        self.resize(WINDOW_SIZE[0], min(WINDOW_SIZE[1], main_window.screen().availableGeometry().height() - 60))

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.view = PageView()
        outer.addWidget(self.view, 1)
        fields = QWidget()
        # 右の余白の分は空けておき、スクロールバーをそこに出す
        fields.setFixedWidth(SIDE_WIDTH - SIDE_MARGIN)
        side = QVBoxLayout()
        side.setSpacing(0)
        self.side_scroll = scroll_page(fields, "page_preview_scroll")
        self.side_scroll.setFixedWidth(SIDE_WIDTH)
        side.addWidget(self.side_scroll, 1)
        note = _hint(tr("保存・コピーされるのはグラフだけです。"))
        note.setFixedWidth(SIDE_WIDTH)
        note.setContentsMargins(SIDE_MARGIN, 8, SIDE_MARGIN, 6)
        side.addWidget(note)
        side.addLayout(self._build_export_buttons())
        outer.addLayout(side)
        # 知らせがボタンに重ならないように、用紙の側へ出す
        self.toast_area = self.view
        layout = QVBoxLayout(fields)
        layout.setContentsMargins(SIDE_MARGIN, SIDE_MARGIN, 0, 8)
        layout.setSpacing(8)

        layout.addWidget(_heading(tr("用紙")))
        self.page_combo = QComboBox()
        for name, _short, _long, _is_slide in PAGE_SIZES:
            self.page_combo.addItem(tr(name), name)
        layout.addWidget(self.page_combo)
        self.orientation = SegmentedControl()
        self.orientation.addItem(tr("縦"), PORTRAIT)
        self.orientation.addItem(tr("横"), LANDSCAPE)
        layout.addWidget(self.orientation)
        self.page_size_label = _hint()
        layout.addWidget(self.page_size_label)
        self._build_margin_fields(layout)

        layout.addSpacing(10)
        layout.addWidget(_heading(tr("グラフの大きさ")))
        fields = QGridLayout()
        fields.setHorizontalSpacing(12)
        fields.setVerticalSpacing(6)
        fields.setColumnStretch(1, 1)
        self.width_spinbox, self.height_spinbox = QDoubleSpinBox(), QDoubleSpinBox()
        for row, (name, spinbox) in enumerate(((tr("幅"), self.width_spinbox), (tr("高さ"), self.height_spinbox))):
            # 打っている途中の値(120 の 1 や 12)では大きさを変えない
            spinbox.setKeyboardTracking(False)
            fields.addWidget(QLabel(name), row, 0)
            fields.addWidget(spinbox, row, 1)
        layout.addLayout(fields)
        self.unit_segments = SegmentedControl()
        for index in range(panel.unit_segments.count()):
            unit = panel.unit_segments.itemData(index)
            self.unit_segments.addItem(unit_key(unit), unit, tr(unit))
        self.unit_mirror = ComboMirror(self.unit_segments, panel.unit_combo)
        layout.addWidget(self.unit_segments)
        self.keep_aspect_checkbox = theme.make_toggle_switch(QCheckBox(tr("縦横比を固定")))
        self.keep_aspect_checkbox.setChecked(True)
        layout.addWidget(self.keep_aspect_checkbox)
        self.share_label = _hint()
        layout.addWidget(self.share_label)
        buttons = QGridLayout()
        buttons.setSpacing(6)
        self.full_width_button = QPushButton(tr("幅いっぱい"))
        self.full_width_button.setToolTip(tr(
            "用紙の幅(余白があるときは本文の幅)に合わせます。縦横比を固定していてはみ出すときは、高さに合わせます。"))
        self.half_width_button = QPushButton(tr("幅の半分"))
        self.center_button = QPushButton(tr("中央に置く"))
        buttons.addWidget(self.full_width_button, 0, 0)
        buttons.addWidget(self.half_width_button, 0, 1)
        buttons.addWidget(self.center_button, 1, 0, 1, 2)
        layout.addLayout(buttons)

        layout.addSpacing(10)
        layout.addWidget(_heading(tr("文字の大きさ")))
        self.scale_text_checkbox = theme.make_toggle_switch(QCheckBox(tr("文字も一緒に縮める")))
        self.scale_text_checkbox.setToolTip(panel.scale_text_checkbox.toolTip())
        layout.addWidget(self.scale_text_checkbox)
        self.scale_hint = _hint()
        layout.addWidget(self.scale_hint)
        self._size_grid = QGridLayout()
        self._size_grid.setHorizontalSpacing(12)
        self._size_grid.setVerticalSpacing(4)
        self._size_grid.setColumnStretch(2, 1)
        self.text_size_rows = {}
        for row, (kind, name) in enumerate(TEXT_KINDS):
            labels = (QLabel(tr(name)), QLabel(), _hint())
            labels[2].setWordWrap(False)
            for column, label in enumerate(labels):
                self._size_grid.addWidget(label, row, column)
            self.text_size_rows[kind] = labels
        layout.addLayout(self._size_grid)

        layout.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(RENDER_DELAY_MS)
        self._timer.timeout.connect(self.redraw_graph)

        self.page_combo.currentIndexChanged.connect(self._on_page_changed)
        self.orientation.currentIndexChanged.connect(self._apply_page)
        self.full_width_button.clicked.connect(lambda: self._set_width_share(1.0))
        self.half_width_button.clicked.connect(lambda: self._set_width_share(0.5))
        self.center_button.clicked.connect(self.view.center_graph)
        self.keep_aspect_checkbox.toggled.connect(self._on_keep_aspect_toggled)
        self.width_spinbox.valueChanged.connect(lambda _value: self._on_field_edited(self.width_spinbox))
        self.height_spinbox.valueChanged.connect(lambda _value: self._on_field_edited(self.height_spinbox))
        self.scale_text_checkbox.toggled.connect(panel.scale_text_checkbox.setChecked)
        self.view.resize_requested.connect(self._on_resize_requested)
        self.view.resize_finished.connect(panel.refresh_preview)
        panel.preview_outdated.connect(self._on_outdated)

        self._page_is_slide = False
        self.page_combo.setCurrentIndex(self.page_combo.findData(DEFAULT_PAGE))
        self._sync()
        self._apply_page()
        # タブを替えたら一緒に隠し、戻ったら出す(ほかのタブのグラフの大きさを変えていると誤解させない)
        main_window.installEventFilter(self)

    def _build_margin_fields(self, layout):
        header = QHBoxLayout()
        header.addWidget(QLabel(tr("余白 (mm)")))
        header.addStretch(1)
        self.margin_button = QPushButton()
        self.margin_button.setMaximumWidth(MARGIN_BUTTON_WIDTH)
        self.margin_menu = QMenu(self)
        self.margin_menu.aboutToShow.connect(self._fill_margin_menu)
        self.margin_button.setMenu(self.margin_menu)
        header.addWidget(self.margin_button)
        layout.addLayout(header)

        fields = QGridLayout()
        fields.setHorizontalSpacing(8)
        fields.setVerticalSpacing(6)
        fields.setColumnStretch(1, 1)
        fields.setColumnStretch(3, 1)
        self.margin_spinboxes = PageMargins(*(QDoubleSpinBox() for _side in PageMargins._fields))
        for index, (name, spinbox) in enumerate(
                zip((tr("上"), tr("下"), tr("左"), tr("右")), self.margin_spinboxes, strict=True)):
            spinbox.setDecimals(1)
            spinbox.setRange(0, MAX_MARGIN_MM)
            spinbox.setKeyboardTracking(False)
            spinbox.valueChanged.connect(self._on_margins_changed)
            fields.addWidget(QLabel(name), index // 2, index % 2 * 2)
            fields.addWidget(spinbox, index // 2, index % 2 * 2 + 1)
        layout.addLayout(fields)
        self.margin_hint = _hint(tr("余白が用紙より大きいので、用紙全体を基準にします。"))
        layout.addWidget(self.margin_hint)

    def _build_export_buttons(self):
        """「エクスポート」タブの下と同じボタン。処理も設定もタブのもの。"""
        panel = self._panel
        grid = QGridLayout()
        grid.setContentsMargins(SIDE_MARGIN, 0, SIDE_MARGIN, 14)
        grid.setSpacing(6)
        self.copy_format_segments = SegmentedControl()
        for fmt in COPY_FORMATS:
            self.copy_format_segments.addItem(fmt, fmt, tr("クリップボードにコピーする形式"))
        self.copy_format_segments.setFixedWidth(COPY_FORMAT_SEGMENTS_WIDTH)
        self.copy_format_mirror = ComboMirror(self.copy_format_segments, panel.copy_format_combo)
        self.copy_button = QPushButton(tr("コピー"))
        self.copy_button.setToolTip(tr("現在の設定でレンダリングした画像をクリップボードにコピーします"))
        self.copy_button.clicked.connect(lambda: panel.copy_to_clipboard(self))
        self.save_button = QPushButton(tr("名前を付けて保存..."))
        self.save_button.setProperty("primaryButton", True)
        self.save_button.clicked.connect(lambda: panel.save_to_chosen_file(self))
        grid.addWidget(self.copy_format_segments, 0, 0)
        grid.addWidget(self.copy_button, 0, 1)
        grid.addWidget(self.save_button, 1, 0, 1, 2)
        grid.setColumnStretch(1, 1)
        return grid

    # --- 用紙 ---

    def _page_row(self):
        return PAGE_SIZES[self.page_combo.currentIndex()]

    def _on_page_changed(self, _index):
        is_slide = self._page_row()[3]
        if is_slide != self._page_is_slide:
            self._page_is_slide = is_slide
            self.orientation.setCurrentIndex(self.orientation.findData(LANDSCAPE if is_slide else PORTRAIT))
        self._apply_page()

    def _apply_page(self, *_args):
        _name, short, long, _is_slide = self._page_row()
        size = (short, long) if self.orientation.currentData() == PORTRAIT else (long, short)
        self.page_size_label.setText(f"{size[0]:g} × {size[1]:g} mm")
        self.view.set_page(*size)
        self._show_margins()
        self._show_size()
        self._timer.start()

    # --- 余白 ---

    def margins(self):
        return PageMargins(*(round(spinbox.value(), 1) for spinbox in self.margin_spinboxes))

    def set_margins(self, margins):
        for spinbox, value in zip(self.margin_spinboxes, margins, strict=True):
            blocked = spinbox.blockSignals(True)
            spinbox.setValue(value)
            spinbox.blockSignals(blocked)
        self._on_margins_changed()

    def _on_margins_changed(self, *_args):
        self.view.set_margins(self.margins())
        self._show_margins()
        self._show_size()

    def _show_margins(self):
        margins = self.margins()
        self.margin_hint.setVisible(any(margins) and self.view.body_rect() is None)
        preset = self._matching_preset(self._load_presets())
        name = tr("登録した余白") if preset is None else preset.name
        # メニューの印と左右の余白の分を引く。& はショートカットの印になるので重ねる
        shown = self.margin_button.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideRight, MARGIN_BUTTON_WIDTH - 48)
        self.margin_button.setText(shown.replace("&", "&&"))
        self.margin_button.setToolTip("" if preset is None else name)

    def _load_presets(self):
        return parse_presets(PAGE_MARGIN_PRESETS.read(self._settings))

    def _save_presets(self, presets):
        PAGE_MARGIN_PRESETS.write(self._settings, dump_presets(presets))

    def _matching_preset(self, presets):
        """欄の値と同じ登録。同じ値の登録が並ぶときは、選んだ方。"""
        matches = [preset for preset in presets if preset.margins == self.margins()]
        return next((preset for preset in matches if preset.name == self._margin_name), matches[0] if matches else None)

    def _fill_margin_menu(self):
        menu = self.margin_menu
        menu.clear()
        presets = self._load_presets()
        current = self._matching_preset(presets)
        for preset in presets:
            action = menu.addAction(preset.name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(preset == current)
            action.triggered.connect(lambda _checked=False, chosen=preset: self._apply_preset(chosen))
        if presets:
            menu.addSeparator()
        menu.addAction(tr("余白なし")).triggered.connect(lambda: self.set_margins(PageMargins()))
        menu.addSeparator()
        menu.addAction(tr("この余白を登録...")).triggered.connect(self._register_margins)
        manage = menu.addAction(tr("登録した余白の管理..."))
        manage.setEnabled(bool(presets))
        manage.triggered.connect(self._manage_margins)

    def _apply_preset(self, preset):
        self._margin_name = preset.name
        self.set_margins(preset.margins)

    def _register_margins(self):
        title = tr("余白を登録")
        name, ok = notify.get_text(self, title, tr("登録名(同じ名前があれば上書き)"), text=self._margin_name or "")
        if not ok:
            return
        presets = self._load_presets()
        try:
            name = normalize_name(name)
            updated = put_preset(presets, name, self.margins())
        except PageMarginError as e:
            notify.warning(self, title, str(e))
            return
        index = find_preset(presets, name)
        if index != -1 and presets[index].margins != self.margins():
            answer = notify.question(self, title, tr("「{name}」を今の余白で上書きしますか?").format(name=name))
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._save_presets(updated)
        self._margin_name = name
        self._show_margins()

    def _manage_margins(self):
        from graphica.gui.dialogs import PageMarginManagerDialog

        dialog = PageMarginManagerDialog(self._load_presets(), self._save_presets, self)
        dialog.exec()
        dialog.deleteLater()
        self._show_margins()

    # --- 大きさ ---

    def _apply_size(self, width_mm, height_mm, by_mouse=False):
        """比を固定しているときは幅だけを使う。"""
        if self.view.keep_aspect:
            height_mm = width_mm / self._ratio
        # 幅だけが入った途中の大きさも _sync() に届くので、比はここで戻す
        ratio, self._ratio_size = self._ratio, None
        self._panel.set_output_size_inches(width_mm / MM_PER_INCH, height_mm / MM_PER_INCH, by_mouse=by_mouse)
        if self.view.keep_aspect:
            self._ratio, self._ratio_size = ratio, self._panel.output_size_inches()
        self._sync()

    def _on_resize_requested(self, width_mm, height_mm):
        self._apply_size(width_mm, height_mm, by_mouse=True)

    def _on_field_edited(self, spinbox):
        panel = self._panel
        if panel.scale_text_checkbox.isChecked():
            # もう一方はタブの欄が追いかける
            (panel.width_spinbox if spinbox is self.width_spinbox else panel.height_spinbox).setValue(spinbox.value())
            return
        width, height = (
            convert_length(box.value(), panel.unit_combo.currentData(), MILLIMETRE_UNIT, panel.dpi_spinbox.value())
            for box in (self.width_spinbox, self.height_spinbox))
        if self.view.keep_aspect and spinbox is self.height_spinbox:
            width = height * self._ratio
        self._apply_size(width, height)

    def _on_keep_aspect_toggled(self, checked):
        # 「文字も一緒に縮める」の間は固定したままなので、選んだ値として覚えない
        if self.keep_aspect_checkbox.isEnabled():
            self._keep_aspect_choice = checked
        self._sync()

    def _set_width_share(self, share):
        base = self.view.base_rect()
        width, height = base.width() * share, self.view.graph.height()
        if self.view.keep_aspect:
            width = min(width, base.height() * self._ratio)
        self._apply_size(width, height)
        self.view.center_graph()

    def _on_outdated(self):
        self._sync()
        self._timer.start()

    def _sync(self, *_args):
        """タブの欄の今の値を写す。"""
        panel = self._panel
        scaling = panel.scale_text_checkbox.isChecked()
        self.scale_text_checkbox.setChecked(scaling)
        # 絵のように縮めるときは比を変えられない
        self.keep_aspect_checkbox.setEnabled(not scaling)
        blocked = self.keep_aspect_checkbox.blockSignals(True)
        self.keep_aspect_checkbox.setChecked(scaling or self._keep_aspect_choice)
        self.keep_aspect_checkbox.blockSignals(blocked)
        self.view.keep_aspect = self.keep_aspect_checkbox.isChecked()
        size = panel.output_size_inches()
        if self._ratio_size is None or max(abs(a - b) for a, b in zip(size, self._ratio_size)) > SAME_SIZE_INCHES:
            self._ratio = size[0] / size[1]
            self._ratio_size = None
        for mine, original in ((self.width_spinbox, panel.width_spinbox), (self.height_spinbox, panel.height_spinbox)):
            blocked = mine.blockSignals(True)
            mine.setDecimals(original.decimals())
            mine.setRange(original.minimum(), original.maximum())
            mine.setValue(original.value())
            mine.blockSignals(blocked)
        self.view.set_graph_size(*(side * MM_PER_INCH for side in size))
        self._show_size()
        self._show_text_sizes()

    def _show_size(self):
        graph = self.view.graph
        text = tr("用紙の幅の {percent}%").format(percent=f"{graph.width() / self.view.page[0] * 100:.0f}")
        body = self.view.body_rect()
        if body is not None:
            share = tr("本文の幅の {percent}%").format(percent=f"{graph.width() / body.width() * 100:.0f}")
            text = f"{share} · {text}"
        if unit_key(self._panel.unit_combo.currentData()) != 'mm':
            separator = " · " if body is None else "\n"
            text = f"{graph.width():.1f} × {graph.height():.1f} mm{separator}{text}"
        self.share_label.setText(text)

    def _show_text_sizes(self):
        scale = self._panel.text_scale()
        reference = self._panel.scale_reference_inches()
        if reference is None:
            self.scale_hint.setText(tr("文字と線は設定した大きさのままです。"))
        else:
            self.scale_hint.setText(tr("元の大きさ({width} × {height} mm)の {percent}%").format(
                width=f"{reference[0] * MM_PER_INCH:.1f}", height=f"{reference[1] * MM_PER_INCH:.1f}",
                percent=f"{scale * 100:.0f}"))
        for kind, (name, size, original) in self.text_size_rows.items():
            sizes = self._text_sizes.get(kind)
            for label in (name, size, original):
                label.setVisible(bool(sizes))
            if not sizes:
                continue
            size.setText(self._size_text(sizes, scale))
            original.setText("" if scale == 1 else tr("元 {size}").format(size=self._size_text(sizes, 1.0)))

    @staticmethod
    def _size_text(sizes, scale):
        """サブプロットなどで大きさが違うときは「8–12 pt」。"""
        shown = list(dict.fromkeys(_points(value * scale) for value in (sizes[0], sizes[-1])))
        return "–".join(shown) + " pt"

    # --- 描き直し ---

    def redraw_graph(self):
        if not self.isVisible() or self.view.is_dragging():
            return
        rendered = self._panel.render_preview_for(*self.view.graph_pixels())
        if rendered is None:
            return
        self._text_sizes = rendered.text_sizes
        self.view.set_picture(rendered.pixmap, rendered.message)
        self._show_text_sizes()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync()
        # ほかのタブの窓や設定の読み込みで、登録が変わっていることがある
        self._show_margins()
        self._timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._timer.start()

    def eventFilter(self, watched, event):
        # 最小化などウィンドウシステムからの通知では、Qt が窓も一緒に扱う
        if not event.spontaneous():
            if event.type() == QEvent.Type.Hide and self.isVisible():
                self._hidden_with_tab = True
                self.hide()
            elif event.type() == QEvent.Type.Show and self._hidden_with_tab:
                self._hidden_with_tab = False
                self.show()
        return super().eventFilter(watched, event)
