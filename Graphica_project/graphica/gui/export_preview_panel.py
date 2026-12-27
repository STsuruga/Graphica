"""書き出しのプレビューのドック。設定を変えるたびに全サブプロットの完成形を描き直し、ここから保存とコピーもできる。

一時的な MplCanvas に描くので、画面のキャンバスには触れない。
"""
import copy
import io
import os
import logging
from contextlib import contextmanager
from typing import NamedTuple

from matplotlib.backend_bases import FigureCanvasBase
from PySide6.QtCore import Qt, QTimer, QByteArray, QMimeData, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                               QLabel, QComboBox, QCheckBox, QDoubleSpinBox, QSpinBox,
                               QMessageBox, QPushButton, QApplication, QSizePolicy)

from graphica.core.i18n import tr
from graphica.gui import motion, notify
from graphica.gui import app_settings, dialog_dirs
from graphica.gui.canvas import MplCanvas
from graphica.core.plugin_api import get_plugin_api, get_registered_exporters
from graphica.core.plugin_types import PluginExecutionError
from graphica.gui.export_settings import (
    has_translucent_parts, is_scalable_format, project_has_raster_gradient_fill, save_figure, settle_layout)
from graphica.gui.export_size import (
    MIN_PREVIEW_DPI, ExportSizeFields, confirm_output_size, convert_length, preview_dpi, preview_too_large_text)
from graphica.gui.export_text_sizes import figure_text_sizes
from graphica.gui.send_to_app import add_send_button
from graphica.gui.builders.common import INSPECTOR_SIDE_MARGIN, cap_combo_width
from graphica.gui.builders.property_sections import build_section
from graphica.gui.widgets import ComboMirror, Look, ProgressButton, SegmentedControl

logger = logging.getLogger(__name__)

# 矢印の連打などで毎回重い描き直しが走らないよう、まとめるまでの待ち(ms)
PREVIEW_DEBOUNCE_MS = 150
PREVIEW_MIN_HEIGHT = 100  # 高さ 850 の窓で、保存のボタンが最初から見える高さ(余れば広がる)

# 学術誌の段組の幅(mm)。高さは図ごとに違うので決めない
SIZE_PRESET_CUSTOM = "カスタム"
JOURNAL_COLUMN_WIDTHS_MM = (
    ("学術誌 単段 (85mm)", 85.0),
    ("学術誌 1.5段 (114mm)", 114.0),
    ("学術誌 2段 (170mm)", 170.0),
)
# 値は日本語の元の文字(書き出しの処理がそれで単位を見分ける)、見せるのは短い記号
EXPORT_UNITS = (
    ("ピクセル (px)", "px"), ("インチ (in)", "in"), ("センチメートル (cm)", "cm"), ("ミリメートル (mm)", "mm"),
)
MILLIMETRE_UNIT = "ミリメートル (mm)"
INCH_UNIT = "インチ (in)"
COPY_FORMATS = ("PNG", "SVG")
COPY_FORMAT_SEGMENTS_WIDTH = 84
# 「名前を付けて保存」の形式と拡張子。名前だけを入れたときは先頭の拡張子を付ける
SAVE_FORMATS = (
    ("PNG", (".png",)), ("PDF", (".pdf",)), ("SVG", (".svg",)),
    ("TIFF", (".tif", ".tiff")), ("JPEG", (".jpg", ".jpeg")), ("EPS", (".eps",)),
)
# 単位を換算したときの丸めで出る倍率のずれは、等倍とみなす
TEXT_SCALE_TOLERANCE = 0.003
NO_PREVIEW_TEXT = "プレビューを生成できませんでした\n(データセットがないか、設定を確認してください)"


def _with_hidden_owner(view, owner):
    """見た目の部品と、隠した値の持ち主(コンボ)を1つの欄にまとめる。"""
    field = QWidget()
    layout = QHBoxLayout(field)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(view, 1)
    owner.setParent(field)
    owner.hide()
    return field


def _done_look(text):
    return Look(text, "check", text_color="success_fg", icon_color="success_fg")


def make_copy_button():
    button = ProgressButton(Look(tr("コピー"), "copy"), Look(tr("コピー中...")), _done_look(tr("コピー済み")))
    button.setProperty("resultTone", True)
    return button


def make_save_button():
    on_accent = {"text_color": "on_accent", "icon_color": "on_accent"}
    button = ProgressButton(Look(tr("名前を付けて保存..."), "download", **on_accent),
                            Look(tr("保存しています..."), **on_accent), _done_look(tr("保存しました")))
    button.setProperty("resultTone", True)
    button.setProperty("primaryButton", True)
    return button


@contextmanager
def _working(button):
    """処理の間、押したボタンを「〜中」にする。show_done() まで進まなければ元に戻す。描く処理が画面を止めるので、線は流さない。"""
    if button is not None:
        button.show_busy(flow=False)
    try:
        yield
    finally:
        if button is not None and button.is_busy():
            button.show_idle()


class RenderedPreview(NamedTuple):
    """描いた絵と、図の中の文字の大きさ(縮める前の pt)。描けなければ pixmap は None で、理由が message に入る。"""
    pixmap: QPixmap | None
    text_sizes: dict
    message: str


def draw_whole_figure(app, width_in, height_in, dpi, *, full_resolution, visible_range):
    """全サブプロットを出力の配色で描いた、別の MplCanvas。描けるものが無ければ None。使い終わったら deleteLater() する。

    visible_range=True なら、マウスで変えた表示範囲のまま描く。
    """
    project = app.project
    grid = app.subplot_rows_spinbox.value(), app.subplot_cols_spinbox.value()
    if project.layout_mode == 'free':
        if not project.all_plot_settings:
            return None
    elif grid[0] * grid[1] == 0:
        return None

    canvas = MplCanvas(width=width_in, height=height_in, dpi=dpi)
    canvas.dark_mode = app.output_dark_mode()
    if visible_range:
        # 当て直すときに設定と合わない範囲を消すので、画面の記録を写して渡す
        canvas.view_overrides = copy.deepcopy(app.canvas.view_overrides)
    canvas.redraw_project(project, full_resolution=full_resolution, grid=grid)
    return canvas


class ExportPreviewPanel(QWidget):
    # 図か書き出しの設定が変わり、描いた絵が古くなった(タブが隠れていても出す)
    preview_outdated = Signal()

    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self.main_window = main_window
        self._current_pixmap = None
        self.page_preview_window = None
        # 「文字も一緒に縮める」をオンにしたときの図の大きさ(インチ)。オフなら None
        self._scale_reference = None
        self._resizing_by_mouse = False
        self._last_text_sizes = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(INSPECTOR_SIDE_MARGIN, 4, INSPECTOR_SIDE_MARGIN, 8)
        layout.setSpacing(8)

        # ほかのタブと同じ開閉できる節(名前の列の幅もそろう)
        self._size_section = build_section(tr("大きさ"), opened=True, first=True)
        self._options_section = build_section(tr("書き出し方"), opened=True)
        form = self._size_section['form']
        self.size_preset_combo = QComboBox()
        self.size_preset_combo.addItem(tr(SIZE_PRESET_CUSTOM), None)
        for label, width_mm in JOURNAL_COLUMN_WIDTHS_MM:
            self.size_preset_combo.addItem(tr(label), width_mm)
        cap_combo_width(self.size_preset_combo)
        self.size_preset_combo.setToolTip(tr("学術誌の段の幅に合わせる(単位はミリメートルになる)"))
        form.addRow(tr("段幅"), self.size_preset_combo)

        self.width_spinbox = QDoubleSpinBox()
        self.width_spinbox.setRange(1, 10000)
        self.width_spinbox.setDecimals(1)
        self.width_spinbox.setValue(800)
        form.addRow("幅", self.width_spinbox)

        self.height_spinbox = QDoubleSpinBox()
        self.height_spinbox.setRange(1, 10000)
        self.height_spinbox.setDecimals(1)
        self.height_spinbox.setValue(600)
        form.addRow("高さ", self.height_spinbox)

        self.unit_combo = QComboBox()
        for unit, _short in EXPORT_UNITS:
            self.unit_combo.addItem(tr(unit), unit)
        # 単位は選択肢が少ないのでセグメントで見せる(値の持ち主はコンボのまま)
        self.unit_segments = SegmentedControl()
        for unit, short in EXPORT_UNITS:
            self.unit_segments.addItem(short, unit, tr(unit))
        form.addRow("単位", _with_hidden_owner(self.unit_segments, self.unit_combo))

        self.dpi_spinbox = QSpinBox()
        self.dpi_spinbox.setRange(50, 1200)
        self.dpi_spinbox.setValue(150)
        self.dpi_spinbox.setSuffix(" dpi")
        form.addRow("解像度", self.dpi_spinbox)

        self.output_size_label = QLabel()
        self.output_size_label.setProperty("hint", True)
        form.addRow(self.output_size_label)
        # 単位のコンボの描き直しより先に換算が済むよう、ほかの通知をつなぐ前に作る
        self._size_fields = ExportSizeFields(
            self.width_spinbox, self.height_spinbox, self.unit_combo, self.dpi_spinbox, self.output_size_label)

        self.scale_text_checkbox = QCheckBox(tr("文字も一緒に縮める"))
        self.scale_text_checkbox.setToolTip(tr(
            "オンにしてから幅や高さを変えると、グラフ全体を絵のように伸び縮みさせます(文字と線も同じ割合で変わり、縦横の比は"
            "保たれます)。オフのときは、大きさを変えても文字と線は設定した大きさのままです。"))
        form.addRow(self.scale_text_checkbox)
        self.text_scale_label = QLabel()
        self.text_scale_label.setProperty("hint", True)
        self.text_scale_label.setWordWrap(True)
        self.text_scale_label.hide()
        form.addRow(self.text_scale_label)
        self.page_preview_button = QPushButton(tr("用紙に置いて確認..."))
        self.page_preview_button.setToolTip(tr("A4 やスライドの上にグラフを置き、マウスで大きさを決めます。"))
        self.page_preview_button.clicked.connect(self.open_page_preview)
        form.addRow(self.page_preview_button)

        form = self._options_section['form']
        self.transparent_checkbox = QCheckBox("背景を透過")
        self.transparent_checkbox.setChecked(True)
        form.addRow(self.transparent_checkbox)

        # ダークのまま書き出すと、透過した白い紙に明るい文字と目盛が乗って読めない図になる
        self.light_colors_checkbox = QCheckBox(tr("ライト配色で書き出す"))
        self.light_colors_checkbox.setChecked(True)
        self.light_colors_checkbox.setToolTip(tr(
            "ダークモードのときも、書き出し・コピー・印刷はライトの配色(白地に濃い文字)で描きます。"))
        form.addRow(self.light_colors_checkbox)

        # 「名前を付けてエクスポート」は画面の図をそのまま書き出すので、既定はそれと同じ範囲にする
        self.visible_range_checkbox = QCheckBox("表示中の範囲で書き出す")
        self.visible_range_checkbox.setChecked(True)
        self.visible_range_checkbox.setToolTip("グラフの上でマウスで拡大・移動した範囲で書き出します。外すと、プロットのプロパティで決めた範囲(自動ならデータ全体)で書き出します。")
        form.addRow(self.visible_range_checkbox)

        self.svg_text_as_path_checkbox = QCheckBox("文字をアウトライン化する(SVG)")
        self.svg_text_as_path_checkbox.setToolTip(
            "SVG保存/コピー時、目盛の数字やラベルの文字をパス(輪郭線)として出力します。"
        )
        form.addRow(self.svg_text_as_path_checkbox)

        self.crop_outside_frame_checkbox = QCheckBox("枠の外を切り落とす(SVG/PDF)")
        self.crop_outside_frame_checkbox.setToolTip("SVG・PDF で、プロット枠の外にはみ出す線・点・塗りを削って書き出します(クリッピングマスクも使いません)。PowerPoint で「図形に変換」したときなどに、枠の外のデータが出てこなくなります。オフのときは枠の外のデータも残し、マスクで隠します。2D マップは削らずマスクで隠します。")
        form.addRow(self.crop_outside_frame_checkbox)

        # プレビューは応答を優先して常に間引いて描く。このチェックは保存とコピーだけに効く。
        # 間引くと細いピークの高さや形が変わるので、既定はオン。解像度(dpi)と取り違えられたので、名前で「間引かない」と言う
        self.full_resolution_checkbox = QCheckBox("データを間引かずに保存/コピー")
        self.full_resolution_checkbox.setToolTip(
            "「名前を付けて保存」「コピー」で、点数の多い Line(折れ線)データセットや 2D マップ(ヒートマップ/等高線)を、"
            "画面表示用に間引かず全データ点で描きます(処理が遅くなる場合があります)。画像の解像度(dpi)とは別の設定です。常に描き直すプレビュー自体は、応答を優先して間引いたまま表示します。"
        )
        self.full_resolution_checkbox.setChecked(True)
        form.addRow(self.full_resolution_checkbox)

        sections = QVBoxLayout()
        sections.setSpacing(0)  # 節の間は、節の中の余白が空ける(ほかのタブと同じ)
        sections.addWidget(self._size_section['section'])
        sections.addWidget(self._options_section['section'])
        layout.addLayout(sections)

        self.preview_label = QLabel("プレビューがここに表示されます")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumSize(200, PREVIEW_MIN_HEIGHT)
        self.preview_label.setObjectName("export_preview_frame")
        self.preview_label.setWordWrap(True)
        layout.addWidget(self.preview_label, 1)
        self.thinned_label = QLabel()
        self.thinned_label.setProperty("hint", True)
        self.thinned_label.setWordWrap(True)
        self.thinned_label.hide()
        layout.addWidget(self.thinned_label)
        self._preview_is_thinned = False
        self.full_resolution_checkbox.toggled.connect(self._update_thinned_label)

        button_row = QHBoxLayout()
        button_row.setSpacing(4)
        # SVG はベクター画像を受け付けるアプリ(Illustrator、Inkscape など)に貼れる
        self.copy_format_combo = QComboBox()
        self.copy_format_combo.addItems(COPY_FORMATS)
        self.copy_format_segments = SegmentedControl()
        for fmt in COPY_FORMATS:
            self.copy_format_segments.addItem(fmt, fmt, tr("クリップボードにコピーする形式"))
        # 隣のボタンの文字が先。余った幅だけをもらう
        self.copy_format_segments.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.copy_format_segments.setMinimumWidth(COPY_FORMAT_SEGMENTS_WIDTH)
        button_row.addWidget(_with_hidden_owner(self.copy_format_segments, self.copy_format_combo), 1)
        self.copy_format_mirror = ComboMirror(self.copy_format_segments, self.copy_format_combo)

        self.copy_button = make_copy_button()
        self.copy_button.setToolTip("現在の設定でレンダリングした画像をクリップボードにコピーします")
        self.copy_button.clicked.connect(self._on_copy_clicked)
        button_row.addWidget(self.copy_button)

        self.save_button = make_save_button()
        self.save_button.clicked.connect(self._on_save_clicked)
        button_row.addWidget(self.save_button)
        layout.addLayout(button_row)
        add_send_button(main_window, layout)

        self.unit_mirror = ComboMirror(self.unit_segments, self.unit_combo)
        self.size_preset_combo.currentIndexChanged.connect(self._on_size_preset_changed)

        # 比をそろえてから描き直すよう、描き直しより先につなぐ
        self.scale_text_checkbox.toggled.connect(self._on_scale_text_toggled)
        self.width_spinbox.valueChanged.connect(self._height_follows_width)
        self.height_spinbox.valueChanged.connect(self._width_follows_height)
        for signal in (self.width_spinbox.valueChanged, self.height_spinbox.valueChanged,
                       self.unit_combo.currentIndexChanged, self.dpi_spinbox.valueChanged):
            signal.connect(self._update_text_scale_label)

        self.scale_text_checkbox.toggled.connect(self.refresh_preview)
        self.width_spinbox.valueChanged.connect(self.refresh_preview)
        self.height_spinbox.valueChanged.connect(self.refresh_preview)
        self.unit_combo.currentIndexChanged.connect(self.refresh_preview)
        self.dpi_spinbox.valueChanged.connect(self.refresh_preview)
        self.visible_range_checkbox.toggled.connect(self.refresh_preview)
        self.light_colors_checkbox.toggled.connect(self.refresh_preview)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(PREVIEW_DEBOUNCE_MS)
        self._refresh_timer.timeout.connect(self._render_if_shown)

    def section_forms(self):
        return [self._size_section['form'], self._options_section['form']]

    def _on_size_preset_changed(self, _index):
        """「カスタム」なら入力した値をそのまま残す。単位を先に替える(今の幅がミリメートルに換算されてから入れ直す)。"""
        width_mm = self.size_preset_combo.currentData()
        if width_mm is None:
            return
        self.unit_combo.setCurrentIndex(self.unit_combo.findData(MILLIMETRE_UNIT))
        self.width_spinbox.setValue(width_mm)

    # --- 大きさと、文字も一緒に縮める倍率 ---

    def output_size_inches(self):
        return self._size_fields.size_in_inches()

    def set_output_size_inches(self, width_in, height_in, by_mouse=False):
        """幅と高さの欄に入れる(単位の桁に丸まる)。文字も一緒に縮めるときは幅だけを使い、高さは比から決まる。

        by_mouse=True の間は描き直さないので、終わったら refresh_preview() を呼ぶこと。
        """
        unit, dpi = self.unit_combo.currentData(), self.dpi_spinbox.value()
        self._resizing_by_mouse = by_mouse
        try:
            self.width_spinbox.setValue(convert_length(width_in, INCH_UNIT, unit, dpi))
            if self._scale_reference is None:
                self.height_spinbox.setValue(convert_length(height_in, INCH_UNIT, unit, dpi))
        finally:
            self._resizing_by_mouse = False

    def scale_reference_inches(self):
        """文字も一緒に縮めるときの、100% の大きさ。オフなら None。"""
        return self._scale_reference

    def text_scale(self):
        """文字と線に掛かる倍率(文字も一緒に縮めないなら 1)。"""
        if self._scale_reference is None:
            return 1.0
        scale = self.output_size_inches()[0] / self._scale_reference[0]
        return 1.0 if abs(scale - 1) < TEXT_SCALE_TOLERANCE else scale

    def _on_scale_text_toggled(self, checked):
        self._scale_reference = self.output_size_inches() if checked else None
        self._update_text_scale_label()

    def _height_follows_width(self, value):
        if self._scale_reference is not None:
            self._set_quietly(self.height_spinbox, value * self._scale_reference[1] / self._scale_reference[0])

    def _width_follows_height(self, value):
        if self._scale_reference is not None:
            self._set_quietly(self.width_spinbox, value * self._scale_reference[0] / self._scale_reference[1])

    def _set_quietly(self, spinbox, value):
        """互いに追いかけ合わないよう、通知を止めて入れる。"""
        was_blocked = spinbox.blockSignals(True)
        try:
            spinbox.setValue(value)
        finally:
            spinbox.blockSignals(was_blocked)
        self._size_fields.update_pixel_label()

    def _update_text_scale_label(self, *_args):
        self.text_scale_label.setVisible(self._scale_reference is not None)
        self.text_scale_label.setText(tr("文字と線は {percent}% の大きさで書き出します").format(
            percent=f"{self.text_scale() * 100:.0f}"))

    def open_page_preview(self):
        from graphica.gui.page_preview import PagePreviewWindow

        if self.page_preview_window is None:
            self.page_preview_window = PagePreviewWindow(self, self.main_window)
        self.page_preview_window.show()
        self.page_preview_window.raise_()
        self.page_preview_window.activateWindow()

    def get_options(self):
        """書き出しの設定(_calculate_size_in_inches で使える)。"""
        return {
            "width": self.width_spinbox.value(),
            "height": self.height_spinbox.value(),
            "unit": self.unit_combo.currentData(),
            "dpi": self.dpi_spinbox.value(),
            "transparent": self.transparent_checkbox.isChecked(),
            "svg_text_as_path": self.svg_text_as_path_checkbox.isChecked(),
            "crop_outside_frame": self.crop_outside_frame_checkbox.isChecked(),
            "full_resolution": self.full_resolution_checkbox.isChecked(),
            "visible_range": self.visible_range_checkbox.isChecked(),
        }

    def refresh_preview(self):
        """少し待ってまとめて描く。隠れている間は描かない(表示したときに refresh_preview が呼ばれる)。"""
        if self._resizing_by_mouse:
            return
        self.preview_outdated.emit()
        if not self.isVisible():
            return
        self._refresh_timer.start()

    def _render_if_shown(self):
        """実際に見えているときだけ描く。プロパティとタブで並べたドックは、後ろのタブでも isVisible() が真のままなので、
        見えている領域で確かめる(前に出たときはドックの visibilityChanged から refresh_preview が呼ばれる)。"""
        if self.isVisible() and not self.visibleRegion().isEmpty():
            self._render_preview()

    def _render_preview(self):
        rendered = self.render_preview_for(self.preview_label.width(), self.preview_label.height())
        if rendered is None:
            return
        self._current_pixmap = rendered.pixmap
        self._update_thinned_label()
        if rendered.pixmap is None:
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText(rendered.message)
            return
        self.preview_label.setText("")
        self.preview_label.setPixmap(
            rendered.pixmap.scaled(self.preview_label.size(),
                                   Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
        )

    def _update_thinned_label(self, *_args):
        self.thinned_label.setVisible(self._preview_is_thinned)
        self.thinned_label.setText(
            tr("プレビューは点を間引いて表示しています(保存・コピーは全点で描きます)。")
            if self.full_resolution_checkbox.isChecked()
            else tr("点を間引いて表示しています(保存・コピーも間引きます)。"))

    def render_preview_for(self, target_width_px, target_height_px):
        """今の設定の図を、見せる大きさ(画素)に合う解像度で描く。大きさが 0 なら None。"""
        options = self.get_options()
        width_in, height_in = self.main_window._calculate_size_in_inches(options)
        if width_in <= 0 or height_in <= 0:
            return None
        scale = self.text_scale()
        figure_size = (width_in / scale, height_in / scale)
        # 書き出しの解像度のまま描いてから縮めると、大きな図や高い解像度で固まる。欄に合う解像度で描く
        dpi = preview_dpi(*figure_size, options["dpi"] if scale == 1 else max(options["dpi"] * scale, MIN_PREVIEW_DPI),
                          target_width_px, target_height_px)
        if dpi is None:
            return RenderedPreview(None, {}, preview_too_large_text(width_in, height_in, options["dpi"]))
        self._last_text_sizes = {}
        self._preview_is_thinned = False
        pixmap = self._render_full_figure_pixmap(*figure_size, dpi)
        if pixmap is None or pixmap.isNull():
            return RenderedPreview(None, {}, tr(NO_PREVIEW_TEXT))
        return RenderedPreview(pixmap, self._last_text_sizes, "")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._current_pixmap is not None and not self._current_pixmap.isNull():
            self.preview_label.setPixmap(
                self._current_pixmap.scaled(self.preview_label.size(),
                                            Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation)
            )
            # 欄に合わせた解像度で描いているので、欄が描いた画像より大きくなったら描き直す
            if (self._current_pixmap.width() < self.preview_label.width()
                    and self._current_pixmap.height() < self.preview_label.height()):
                self.refresh_preview()

    def _make_temp_canvas_for_full_figure(self, width_in, height_in, dpi, full_resolution=False):
        """全サブプロットを描いた一時的な MplCanvas。描けるものが無ければ None。

        full_resolution=True は間引かない。常に描き直すプレビューでは False、保存とコピーでだけ設定の値を渡す。
        """
        temp_canvas = draw_whole_figure(self.main_window, width_in, height_in, dpi, full_resolution=full_resolution,
                                        visible_range=self.visible_range_checkbox.isChecked())
        if temp_canvas is not None and self._scale_reference is not None:
            # 等倍で書き出した図と同じ配置にして、倍率が変わっても動かないようにする
            settle_layout(temp_canvas.fig, self.dpi_spinbox.value())
        return temp_canvas

    def _make_temp_canvas_for_output(self, width_in, height_in, dpi, scale, full_resolution):
        """書き出す大きさ(インチ)の 1/scale の図。save_figure() に同じ scale を渡すと、書き出す大きさになる。"""
        if scale != 1:
            width_in, height_in, dpi = width_in / scale, height_in / scale, max(dpi * scale, MIN_PREVIEW_DPI)
        return self._make_temp_canvas_for_full_figure(width_in, height_in, dpi, full_resolution=full_resolution)

    def _render_full_figure_pixmap(self, width_in, height_in, dpi):
        """画面のプレビュー用。常に不透明で描く(透過は保存とコピーのときだけ選べる)。"""
        try:
            temp_canvas = self._make_temp_canvas_for_full_figure(width_in, height_in, dpi)
            if temp_canvas is None:
                return None
            try:
                buf = io.BytesIO()
                save_figure(temp_canvas.fig, buf, 'png', dpi=dpi, transparent=False)
                buf.seek(0)
                pixmap = QPixmap()
                pixmap.loadFromData(buf.read())
                buf.close()
                self._last_text_sizes = figure_text_sizes(temp_canvas.fig)
                self._preview_is_thinned = bool(temp_canvas.thinned_dataset_ids)
                return pixmap
            finally:
                temp_canvas.deleteLater()
        except Exception:
            logger.exception("エクスポートプレビューの生成に失敗しました。")
            return None

    def _render_full_figure_bytes(self, width_in, height_in, dpi, fmt, transparent, svg_text_as_path=False,
                                   full_resolution=False, crop_outside_frame=False, scale=1.0):
        """'png' か 'svg' で書いたバイト列。width_in と height_in は書き出す大きさ。"""
        try:
            temp_canvas = self._make_temp_canvas_for_output(width_in, height_in, dpi, scale, full_resolution)
            if temp_canvas is None:
                return None
            try:
                buf = io.BytesIO()
                save_figure(temp_canvas.fig, buf, fmt, dpi=dpi, transparent=transparent,
                            svg_text_as_path=svg_text_as_path, crop_outside_frame=crop_outside_frame, scale=scale)
                buf.seek(0)
                data = buf.read()
                buf.close()
                return data
            finally:
                temp_canvas.deleteLater()
        except Exception:
            logger.exception("エクスポートプレビューのレンダリングに失敗しました(形式: %s)。", fmt)
            return None

    def _on_copy_clicked(self):
        self.copy_to_clipboard(button=self.copy_button)

    def _tell_done(self, window, button, toast_text, status_text, status_is_new=False):
        """押したボタンが見えていれば、そこにだけ出す。status_is_new は、下の帯にボタンに無いこと(保存先)が入るとき。"""
        on_button = button is not None and button.is_on_screen()
        if on_button:
            button.show_done()
        else:
            motion.toast(window, toast_text)
        if status_is_new or not on_button:
            self.main_window.statusBar().showMessage(status_text, 3000)

    def copy_to_clipboard(self, window=None, button=None):
        """このタブの設定でコピーする(メニューの「グラフをコピー」もここを通る)。

        知らせは window(省略時はタブの画面)に出す。button は押したボタンで、終わったことをそこに出す。
        """
        window = window or self
        options = self.get_options()
        width_in, height_in = self.main_window._calculate_size_in_inches(options)
        if width_in <= 0 or height_in <= 0:
            notify.warning(window, "コピーエラー", "コピーする画像がありません。")
            return
        if not confirm_output_size(window, width_in, height_in, options["dpi"]):
            return

        with _working(button):
            self._copy(window, button, options, width_in, height_in)

    def _copy(self, window, button, options, width_in, height_in):
        scale = self.text_scale()
        if self.copy_format_combo.currentText() == "SVG":
            svg_bytes = self._render_full_figure_bytes(
                width_in, height_in, options["dpi"], fmt='svg', transparent=options["transparent"],
                svg_text_as_path=options["svg_text_as_path"], full_resolution=options["full_resolution"],
                crop_outside_frame=options["crop_outside_frame"], scale=scale
            )
            if svg_bytes is None:
                notify.warning(window, "コピーエラー", "コピーする画像がありません。")
                return
            mime_data = QMimeData()
            mime_data.setData("image/svg+xml", QByteArray(svg_bytes))
            # SVG だけでは Word や PowerPoint が貼り付けられないので、PNG も同じ QMimeData に載せる。
            # その PNG は透過にしない(macOS のクリップボードはアルファを引き継がず、貼ると真っ黒になる)
            png_fallback_bytes = self._render_full_figure_bytes(
                width_in, height_in, options["dpi"], fmt='png', transparent=False,
                full_resolution=options["full_resolution"], scale=scale
            )
            if png_fallback_bytes is not None:
                fallback_pixmap = QPixmap()
                fallback_pixmap.loadFromData(png_fallback_bytes)
                if not fallback_pixmap.isNull():
                    mime_data.setImageData(fallback_pixmap.toImage())
            QApplication.clipboard().setMimeData(mime_data)
            self._tell_done(window, button, tr("コピーしました"), "プレビュー画像をSVG形式でクリップボードにコピーしました")
        else:
            # 上と同じ理由で透過にしない
            png_bytes = self._render_full_figure_bytes(
                width_in, height_in, options["dpi"], fmt='png', transparent=False,
                full_resolution=options["full_resolution"], scale=scale
            )
            if png_bytes is None:
                notify.warning(window, "コピーエラー", "コピーする画像がありません。")
                return
            pixmap = QPixmap()
            pixmap.loadFromData(png_bytes)
            QApplication.clipboard().setPixmap(pixmap)
            self._tell_done(window, button, tr("コピーしました"), "プレビュー画像をクリップボードにコピーしました")

    def _on_save_clicked(self):
        self.save_to_chosen_file(button=self.save_button)

    def _ask_save_path(self, window):
        """保存先を聞く。やめたら空。名前だけのときは選んだ形式の拡張子を付ける(付けない保存の画面がある)。"""
        mw = self.main_window
        settings = app_settings.open_settings()
        formats = {f"{name} ({' '.join('*' + ext for ext in extensions)})": extensions
                   for name, extensions in SAVE_FORMATS}
        for exporter in get_registered_exporters():
            formats.setdefault(f"{exporter.format_name} (*{exporter.extension})", (exporter.extension,))
        last = app_settings.LAST_FIGURE_FORMAT.read(settings)
        title = tr("プロットを保存")
        path, chosen = dialog_dirs.get_save_file_name(
            window, dialog_dirs.EXPORT, title, dialog_dirs.project_stem(mw), ";;".join(formats),
            preferred_dir=dialog_dirs.output_dir(mw),
            first_filter=next((text for text, extensions in formats.items() if last in extensions), ""))
        if not path:
            return ""
        extension = os.path.splitext(path)[1].lower()
        known = {ext for extensions in formats.values() for ext in extensions}
        known |= {f".{fmt}" for fmt in FigureCanvasBase.get_supported_filetypes()}
        if extension not in known and chosen in formats:
            extension = formats[chosen][0]
            path += extension
            # 保存の画面は、拡張子を付ける前の名前でしか上書きを確かめていない
            if os.path.exists(path):
                question = tr("「{name}」はすでにあります。上書きしますか?").format(name=os.path.basename(path))
                if notify.question(window, title, question) != QMessageBox.StandardButton.Yes:
                    return ""
        app_settings.LAST_FIGURE_FORMAT.write(settings, extension)
        return path

    def _warn_about_changed_look(self, window, file_ext, figure, by_plugin):
        """ベクター形式で見た目や中身が変わる所を知らせる(書き出しは続ける)。"""
        notes = []
        if file_ext in ('.svg', '.pdf', '.eps') and project_has_raster_gradient_fill(self.main_window.project):
            notes.append(tr("グラデーション塗りが有効なデータセットが含まれています。\n"
                            "この部分は画像(ラスタ)として埋め込まれるため、拡大すると"
                            "他の要素のようにはくっきり表示されません。"))
        if file_ext == '.eps' and not by_plugin and has_translucent_parts(figure):
            notes.append(tr("半透明の部分(塗り・誤差の帯・線など)が含まれています。\n"
                            "EPS は半透明を表せないため、透けない濃い色で書き出されます。"))
        if notes:
            notify.warning(window, tr("ベクター出力時の注意"),
                           "\n\n".join([*notes, tr("エクスポートは続行します。")]))

    def save_to_chosen_file(self, window=None, button=None):
        """保存先を聞いて、このタブの設定で書き出す(メニューと上部バーの「エクスポート」もここを通る)。

        形式は拡張子で決める。プラグインの書き出しの拡張子なら、その writer に図を渡す。
        保存の画面と知らせは window(省略時はメイン画面)の上に出す。button は押したボタンで、終わったことをそこに出す。
        """
        mw = self.main_window
        window = window or mw
        options = self.get_options()
        width_in, height_in = mw._calculate_size_in_inches(options)

        layout_mode = getattr(mw.project, 'layout_mode', 'grid')
        if layout_mode == 'free':
            if not mw.project.all_plot_settings:
                notify.warning(window, "保存エラー", "有効なプロットがありません。")
                return
        else:
            rows = mw.subplot_rows_spinbox.value()
            cols = mw.subplot_cols_spinbox.value()
            if rows * cols == 0:
                notify.warning(window, "保存エラー", "有効なプロットがありません。")
                return
        # PDF・SVG でも、一時的な図をこの解像度で描いてから保存する
        if not confirm_output_size(window, width_in, height_in, options["dpi"]):
            return

        file_path = self._ask_save_path(window)
        if not file_path:
            return

        file_ext = os.path.splitext(file_path)[1].lower()
        api = get_plugin_api()
        exporter = api.get_exporter_for_extension(file_ext) if api is not None else None
        scale = self.text_scale()
        if scale != 1 and (exporter is not None or not is_scalable_format(file_ext)):
            notify.warning(
                window, tr("この形式では縮められません"),
                tr("「文字も一緒に縮める」で大きさを変えた図は、PNG・PDF・SVG・TIFF・JPEG・EPS にだけ書き出せます。\n"
                   "形式を変えるか、「文字も一緒に縮める」をオフにしてください。"))
            return

        with _working(button):
            self._write_file(window, button, options, width_in, height_in, scale, file_path, exporter)

    def _write_file(self, window, button, options, width_in, height_in, scale, file_path, exporter):
        file_ext = os.path.splitext(file_path)[1].lower()
        temp_canvas = self._make_temp_canvas_for_output(
            width_in, height_in, options["dpi"], scale, options["full_resolution"])
        if temp_canvas is None:
            notify.warning(window, "保存エラー", "有効なプロットがありません。")
            return
        try:
            self._warn_about_changed_look(window, file_ext, temp_canvas.fig, exporter is not None)
            if exporter is not None:
                try:
                    exporter.writer(temp_canvas.fig, file_path)
                except Exception as e:
                    raise PluginExecutionError(
                        exporter.name, f"「{file_path}」への書き出しに失敗しました: {e}") from e
            else:
                save_figure(temp_canvas.fig, file_path, file_ext, dpi=options["dpi"],
                            transparent=options["transparent"],
                            svg_text_as_path=options.get("svg_text_as_path", False),
                            crop_outside_frame=options.get("crop_outside_frame", False), scale=scale)
            self._tell_done(window, button, tr("書き出しました"), f"保存しました: {file_path}", status_is_new=True)
        except Exception as e:
            logger.exception("エクスポートに失敗しました。")
            notify.warning(window, "保存エラー", f"エクスポート中にエラーが発生しました:\n{e}")
        finally:
            temp_canvas.deleteLater()
