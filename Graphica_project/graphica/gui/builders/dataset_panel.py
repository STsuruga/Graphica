"""データセットの一覧とプロパティ欄の欄の組み立て。"""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QGroupBox, QHeaderView,
    QLabel, QLineEdit,
    QMenu, QPushButton, QSpinBox, QTextEdit, QToolButton, QTreeWidget, QTreeWidgetItemIterator, QVBoxLayout, QWidget)
from graphica.core.dataset import WATERFALL_OFFSET_ABSOLUTE, WATERFALL_OFFSET_STEP
from graphica.core.i18n import tr
from graphica.core.marker_style import (
    DEFAULT_MARKER_EDGE_WIDTH, MARKER_EDGE_COLOR, MARKER_EDGE_SAME, MARKER_FILL_COLOR, MARKER_FILL_HOLLOW,
    MARKER_FILL_SOLID)
from graphica.gui import motion, theme
from graphica.gui.builders import property_widgets
from graphica.gui.builders.property_sections import put_switch_in_section_header
from graphica.gui.builders.common import (
    COLORMAP_CHOICES, DATASET_TREE_VISIBILITY_COLUMN_WIDTH, _DatasetTreeSelectionDelegate, _insert_form_row_after,
    _svg_icon, cap_combo_width, paint_selection_band)
from graphica.gui.color_picker_widget import ColorPickerWidget
from graphica.gui.shell.row_collapse import RowCollapse
from graphica.gui.widgets.number_field import NumberField
from graphica.gui.dataset_bindings import MARKER_CHOICES
from graphica.gui.dataset_style_icon import (
    DATASET_TREE_NAME_COLUMN, DATASET_TREE_VISIBILITY_COLUMN, marker_choice_icon)


def build_dataset_color_picker(app):
    old_color_button = app.ui.color_button
    app.color_picker_widget = ColorPickerWidget(app.settings, app)
    app.ui.formLayout_4.replaceWidget(old_color_button, app.color_picker_widget)
    old_color_button.hide()
    old_color_button.deleteLater()

    # 「データ追加」のすぐ隣
    app.new_dataset_button = QPushButton(tr("新規データセット作成..."))
    app.ui.horizontalLayout_3.insertWidget(1, app.new_dataset_button)


def build_dataset_list_buttons(app):
    app.duplicate_dataset_button = QPushButton(tr("プロット複製"))
    app.view_edit_data_button = QPushButton(tr("データ表示/編集"))
    app.fit_curve_button = QPushButton(tr("曲線フィット"))
    app.find_peaks_button = QPushButton(tr("ピーク検出"))
    app.multi_peak_fit_button = QPushButton(tr("多峰フィット"))
    app.auto_color_button = QPushButton(tr("自動配色"))
    app.new_folder_button = QPushButton(tr("新しいフォルダ"))

    # ボタンをアイコンだけにして「データ処理」「解析」「整理」の3組に分ける(文字はツールチップに残す)。
    # ダークモードの切り替えでアイコンを作り直すので(_refresh_custom_svg_icons)、対応を持っておく
    app._dataset_action_button_icons = {
        app.ui.add_dataset_button: ("file-plus", tr("データ追加")),
        app.new_dataset_button: ("table", tr("新規作成")),
        app.duplicate_dataset_button: ("copy", tr("複製")),
        app.view_edit_data_button: ("edit", tr("表示/編集")),
        app.ui.remove_dataset_button: ("trash", tr("削除")),
        app.fit_curve_button: ("chart-line", tr("曲線フィット")),
        app.find_peaks_button: ("mountain", tr("ピーク検出")),
        app.multi_peak_fit_button: ("chart-histogram", tr("多峰フィット")),
        app.auto_color_button: ("palette", tr("自動配色")),
        app.new_folder_button: ("folder-plus", tr("新しいフォルダ")),
    }
    for button, (icon_name, short_label) in app._dataset_action_button_icons.items():
        button.setToolTip(button.text() or short_label)
        button.setText("")
        button.setIcon(_svg_icon(icon_name, size=18))
        button.setProperty("iconOnly", True)
        theme.set_own_size(button, 34, 34)
        # フォーカスを持つと、押した後も :focus の枠が残って押されたままに見える
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def _make_group_separator():
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setObjectName("button_row_separator")
        sep.setFixedWidth(2)
        return sep

    # データ処理: 追加・新規作成・複製・表示編集・削除(削除は Designer の配置のまま)
    app.ui.horizontalLayout_3.insertWidget(2, app.duplicate_dataset_button)
    app.ui.horizontalLayout_3.insertWidget(3, app.view_edit_data_button)

    app.ui.horizontalLayout_3.insertWidget(5, _make_group_separator())
    # 解析
    app.ui.horizontalLayout_3.addWidget(app.fit_curve_button)
    app.ui.horizontalLayout_3.addWidget(app.find_peaks_button)
    app.ui.horizontalLayout_3.addWidget(app.multi_peak_fit_button)

    app.ui.horizontalLayout_3.addWidget(_make_group_separator())
    # 整理
    app.ui.horizontalLayout_3.addWidget(app.auto_color_button)
    app.ui.horizontalLayout_3.addWidget(app.new_folder_button)

    app.ui.horizontalLayout_3.addStretch()

    # 「⋯」: たまにしか使わない操作
    app.dataset_overflow_button = QToolButton()
    app.dataset_overflow_button.setText("⋯")
    app.dataset_overflow_button.setToolTip(tr("その他の操作"))
    app.dataset_overflow_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    app.dataset_overflow_button.setFixedSize(34, 34)
    overflow_menu = QMenu(app.dataset_overflow_button)
    app.manage_palette_action = overflow_menu.addAction(
        _svg_icon("palette", size=16), tr("パレット管理...")
    )
    app.colormap_assign_action = overflow_menu.addAction(
        _svg_icon("palette", size=16), tr("カラーマップから自動配色...")
    )
    # 登録はいつでも変わるので開くたびに作り直す。QMenu と menuAction() の両方を持つ(持たないと回収される)
    app._named_color_apply_menu = overflow_menu.addMenu(
        _svg_icon("color-swatch", size=16), tr("登録した色を適用"))
    app._named_color_apply_menu_action = app._named_color_apply_menu.menuAction()
    app._named_color_apply_menu.aboutToShow.connect(
        app.colors.populate_named_color_menu)
    app.colors.populate_named_color_menu()
    app.dataset_overflow_button.setMenu(overflow_menu)
    app.ui.horizontalLayout_3.addWidget(app.dataset_overflow_button)

    # データセットのプロパティ欄を7つの節に分ける。Designer の行もここで移すので、formLayout_4 を触る
    # 色欄の差し替え(_build_dataset_color_picker)より後であること。以降の行は app._prop_form(キー) に足す
    app._build_dataset_property_sections()


def build_marker_style_controls(app):
    """マーカーの形の選択肢を名前と形の絵にし、塗りと枠線の欄を作る。出し入れは property_panel.update_marker_controls_visibility。"""
    combo = app.ui.marker_combo
    combo.clear()
    for marker, label in MARKER_CHOICES:
        icon = marker_choice_icon(marker)
        if icon is None:
            combo.addItem(tr(label), marker)
        else:
            combo.addItem(icon, tr(label), marker)

    marker_form = app._prop_form('marker')
    app.marker_fill_label = QLabel(tr("マーカーの塗り"))
    app.marker_fill_combo = QComboBox()
    app.marker_fill_combo.addItem(tr("塗りつぶし"), MARKER_FILL_SOLID)
    app.marker_fill_combo.addItem(tr("白抜き"), MARKER_FILL_HOLLOW)
    app.marker_fill_combo.addItem(tr("色を指定"), MARKER_FILL_COLOR)
    marker_form.addRow(app.marker_fill_label, app.marker_fill_combo)

    app.marker_face_color_label = QLabel(tr("塗りの色"))
    app.marker_face_color_picker = ColorPickerWidget(app.settings, app, initial_color='#ffffff')
    marker_form.addRow(app.marker_face_color_label, app.marker_face_color_picker)

    app.marker_edge_label = QLabel(tr("マーカーの枠線"))
    app.marker_edge_combo = QComboBox()
    app.marker_edge_combo.addItem(tr("系列の色"), MARKER_EDGE_SAME)
    app.marker_edge_combo.addItem(tr("色を指定"), MARKER_EDGE_COLOR)
    marker_form.addRow(app.marker_edge_label, app.marker_edge_combo)

    app.marker_edge_color_label = QLabel(tr("枠線の色"))
    app.marker_edge_color_picker = ColorPickerWidget(app.settings, app, initial_color='#000000')
    marker_form.addRow(app.marker_edge_color_label, app.marker_edge_color_picker)

    app.marker_edge_width_label = QLabel(tr("枠線の太さ"))
    app.marker_edge_width_spinbox = QDoubleSpinBox()
    app.marker_edge_width_spinbox.setRange(0.0, 10.0)
    app.marker_edge_width_spinbox.setSingleStep(0.5)
    app.marker_edge_width_spinbox.setDecimals(1)
    app.marker_edge_width_spinbox.setValue(DEFAULT_MARKER_EDGE_WIDTH)
    marker_form.addRow(app.marker_edge_width_label, app.marker_edge_width_spinbox)


def build_dataset_style_controls(app):
    app.x_col_combo = QComboBox()
    app.y_col_combo = QComboBox()
    app._prop_form('data').addRow("X軸の列", app.x_col_combo)
    app._prop_form('data').addRow("Y軸の列", app.y_col_combo)

    app.x_err_col_combo = QComboBox()
    app.y_err_col_combo = QComboBox()
    app._prop_form('data').addRow("X誤差列", app.x_err_col_combo)
    app._prop_form('data').addRow("Y誤差列", app.y_err_col_combo)

    app.alpha_label = QLabel("透明度")
    app.alpha_spinbox = QDoubleSpinBox()
    app.alpha_spinbox.setRange(0.0, 1.0)
    app.alpha_spinbox.setSingleStep(0.05)
    app.alpha_spinbox.setDecimals(2)
    app.alpha_spinbox.setValue(1.0)
    app._prop_form('style').addRow(app.alpha_label, app.alpha_spinbox)

    build_marker_style_controls(app)

    # グラデーション(線・面の塗り)。出し入れは property_panel.update_gradient_controls_visibility
    app.gradient_checkbox = QCheckBox(tr("グラデーションを適用"))
    put_switch_in_section_header(app, 'gradient', app.gradient_checkbox)

    app.gradient_color2_label = QLabel(tr("終端色"))
    app.gradient_color2_picker = ColorPickerWidget(app.settings, app, initial_color='#ffffff')
    app._prop_form('gradient').addRow(app.gradient_color2_label, app.gradient_color2_picker)

    app.gradient_target_label = QLabel(tr("対象"))
    app.gradient_target_combo = QComboBox()
    app.gradient_target_combo.addItem(tr("線"), "line")
    app.gradient_target_combo.addItem(tr("塗り"), "fill")
    app.gradient_target_combo.addItem(tr("両方"), "both")
    app._prop_form('gradient').addRow(app.gradient_target_label, app.gradient_target_combo)

    # ウォーターフォールは種類ではなく、どの種類とも組み合わせられるオプション。
    # 出し入れは property_panel.update_waterfall_controls_visibility
    app.waterfall_checkbox = QCheckBox(tr("ウォーターフォール表示(積み重ね)"))
    put_switch_in_section_header(app, 'waterfall', app.waterfall_checkbox)

    # オフセットの欄は大きな値や指数表記(1.5E6)も入れられる(main_window の _enable_scientific_notation_input)
    app.waterfall_offset_mode_label = QLabel(tr("オフセットの指定"))
    app.waterfall_offset_mode_combo = QComboBox()
    app.waterfall_offset_mode_combo.addItem(tr("段ごとの間隔"), WATERFALL_OFFSET_STEP)
    app.waterfall_offset_mode_combo.setItemData(0, tr("段の番号 × オフセットだけずらします"), Qt.ItemDataRole.ToolTipRole)
    app.waterfall_offset_mode_combo.addItem(tr("ずらし量をそのまま"), WATERFALL_OFFSET_ABSOLUTE)
    cap_combo_width(app.waterfall_offset_mode_combo)
    app._prop_form('waterfall').addRow(app.waterfall_offset_mode_label, app.waterfall_offset_mode_combo)

    app.waterfall_offset_x_label = QLabel(tr("Xオフセット"))
    app.waterfall_offset_x_spinbox = QDoubleSpinBox()
    app.waterfall_offset_x_spinbox.setRange(-1e6, 1e6)
    app.waterfall_offset_x_spinbox.setSingleStep(0.1)
    app.waterfall_offset_x_spinbox.setDecimals(4)
    app.waterfall_offset_x_spinbox.setValue(0.0)
    app._prop_form('waterfall').addRow(app.waterfall_offset_x_label, app.waterfall_offset_x_spinbox)

    app.waterfall_offset_y_label = QLabel(tr("Yオフセット"))
    app.waterfall_offset_y_spinbox = QDoubleSpinBox()
    app.waterfall_offset_y_spinbox.setRange(-1e6, 1e6)
    app.waterfall_offset_y_spinbox.setSingleStep(0.1)
    app.waterfall_offset_y_spinbox.setDecimals(4)
    app.waterfall_offset_y_spinbox.setValue(1.0)
    app._prop_form('waterfall').addRow(app.waterfall_offset_y_label, app.waterfall_offset_y_spinbox)

    app.waterfall_occlusion_checkbox = QCheckBox(tr("背面のトレースを隠す(オクルージョン)"))
    app.waterfall_occlusion_checkbox.setChecked(True)
    app._prop_form('waterfall').addRow(app.waterfall_occlusion_checkbox)

    # 奥の段ほど Y をわずかに縮めて立体風にする
    app.waterfall_depth_checkbox = QCheckBox(tr("奥行き効果(奥のトレースをわずかに縮小)"))
    app.waterfall_depth_checkbox.setChecked(False)
    app._prop_form('waterfall').addRow(app.waterfall_depth_checkbox)

    app.waterfall_depth_ratio_label = QLabel(tr("縮小率"))
    app.waterfall_depth_ratio_label.setToolTip(tr("1段あたりの縮小率"))
    app.waterfall_depth_ratio_spinbox = QDoubleSpinBox()
    app.waterfall_depth_ratio_spinbox.setRange(0.0, 0.9)
    app.waterfall_depth_ratio_spinbox.setSingleStep(0.01)
    app.waterfall_depth_ratio_spinbox.setDecimals(3)
    app.waterfall_depth_ratio_spinbox.setValue(0.03)
    app._prop_form('waterfall').addRow(app.waterfall_depth_ratio_label, app.waterfall_depth_ratio_spinbox)

    app.point_labels_checkbox = QCheckBox("データ点にラベルを表示")
    app._prop_form('extra').addRow(app.point_labels_checkbox)
    # 点が上限を超えてラベルを描かないときに、その理由を出す
    app.point_labels_limit_note = QLabel()
    app.point_labels_limit_note.setObjectName("point_labels_limit_note")
    app.point_labels_limit_note.setWordWrap(True)
    app.point_labels_limit_note.setVisible(False)
    app._prop_form('extra').addRow(app.point_labels_limit_note)
    app.point_label_col_label = QLabel("ラベルの内容")
    app.point_label_col_combo = QComboBox()
    app._prop_form('extra').addRow(app.point_label_col_label, app.point_label_col_combo)

    # 誤差の表し方。誤差列が無ければどれを選んでも描かれない
    app.error_display_label = QLabel(tr("誤差の表示形式"))
    app.error_display_combo = QComboBox()
    app.error_display_combo.addItem(tr("エラーバー"), "bar")
    app.error_display_combo.addItem(tr("誤差バンド"), "band")
    app.error_display_combo.addItem(tr("両方"), "both")
    app._prop_form('extra').addRow(app.error_display_label, app.error_display_combo)

    # Designer の「凡例名」の中身はデータセットの名前。凡例に出る文字は、そのすぐ下の「凡例の表示名」で決める
    app.ui.legend_name_label.setText(tr("名前"))
    # 名前を変えずに凡例の文字だけ変える。空なら名前
    app.legend_label_label = QLabel(tr("凡例の表示名"))
    app.legend_label_edit = QLineEdit()
    app.legend_label_edit.setPlaceholderText(tr("空なら名前"))
    _insert_form_row_after(app._prop_form('style'), app.ui.legend_name_edit, app.legend_label_label,
                           app.legend_label_edit)
    app.hide_from_legend_checkbox = QCheckBox(tr("凡例に表示しない"))
    _insert_form_row_after(app._prop_form('style'), app.legend_label_edit, app.hide_from_legend_checkbox)

    # X/Y/Z 列の長形式を2Dマップとして描く。関係する欄の出し入れは property_panel.update_2d_controls_visibility
    app.data_2d_checkbox = QCheckBox(tr("2Dグリッドとして扱う(ヒートマップ)"))
    app._prop_form('map').addRow(app.data_2d_checkbox)

    app.z_col_label = QLabel(tr("Z軸の列"))
    app.z_col_combo = QComboBox()
    app._prop_form('map').addRow(app.z_col_label, app.z_col_combo)

    app.colormap_label = QLabel(tr("カラーマップ"))
    app.colormap_combo = QComboBox()
    app.colormap_combo.addItems(COLORMAP_CHOICES)
    app._prop_form('map').addRow(app.colormap_label, app.colormap_combo)

    app.map_display_mode_label = QLabel(tr("表示方式"))
    app.map_display_mode_combo = QComboBox()
    app.map_display_mode_combo.addItem(tr("ヒートマップ"), "heatmap")
    app.map_display_mode_combo.addItem(tr("等高線(線)"), "contour")
    app.map_display_mode_combo.addItem(tr("等高線(塗りつぶし)"), "contour_filled")
    app.map_display_mode_combo.addItem(tr("ヒートマップ+等高線"), "heatmap_contour")
    app._prop_form('map').addRow(app.map_display_mode_label, app.map_display_mode_combo)

    app.contour_levels_label = QLabel(tr("等高線の数"))
    app.contour_levels_spinbox = QSpinBox()
    app.contour_levels_spinbox.setRange(2, 100)
    app.contour_levels_spinbox.setValue(10)
    app._prop_form('map').addRow(app.contour_levels_label, app.contour_levels_spinbox)

    app.grid_interp_method_label = QLabel(tr("補間方法"))
    app.grid_interp_method_combo = QComboBox()
    app.grid_interp_method_combo.addItems(['linear', 'cubic', 'nearest'])
    app._prop_form('map').addRow(app.grid_interp_method_label, app.grid_interp_method_combo)

    app.color_range_auto_checkbox = QCheckBox(tr("値域を自動"))
    app.color_range_auto_checkbox.setChecked(True)
    app._prop_form('map').addRow(app.color_range_auto_checkbox)

    app.vmin_label = QLabel(tr("値域の最小"))
    app.vmin_spinbox = NumberField()
    app.vmin_spinbox.setEnabled(False)
    app._prop_form('map').addRow(app.vmin_label, app.vmin_spinbox)

    app.vmax_label = QLabel(tr("値域の最大"))
    app.vmax_spinbox = NumberField()
    app.vmax_spinbox.setValue(1.0)
    app.vmax_spinbox.setEnabled(False)
    app._prop_form('map').addRow(app.vmax_label, app.vmax_spinbox)

    # 欠損値の扱いは描くときだけに効く(データ自体は変えない)。
    # ラベルの列幅は全部の節で揃えるので、ここが一番長いと全体の入力欄が狭まる。「(NaN)」はツールチップに回す
    app.nan_policy_label = QLabel(tr("欠損値の扱い"))
    app.nan_policy_label.setToolTip(tr("欠損値(NaN)を含む点の描画方法"))
    app.nan_policy_combo = QComboBox()
    app.nan_policy_combo.addItem(tr("線を切る(既定)"), "gap")
    app.nan_policy_combo.addItem(tr("前の値で埋める"), "ffill")
    app.nan_policy_combo.addItem(tr("無視してつなぐ"), "drop")
    cap_combo_width(app.nan_policy_combo)
    app._prop_form('data').addRow(app.nan_policy_label, app.nan_policy_combo)

    # 平滑化の手法。オン/オフは Designer の smoothing_checkbox
    app.smoothing_method_label = QLabel(tr("平滑化の手法"))
    app.smoothing_method_combo = QComboBox()
    app.smoothing_method_combo.addItem(tr("CubicSpline(既定)"), "cubic_spline")
    app.smoothing_method_combo.addItem(tr("移動平均"), "moving_average")
    app.smoothing_method_combo.addItem(tr("中央値フィルタ"), "median")
    app.smoothing_method_combo.addItem(tr("ガウシアンフィルタ"), "gaussian")
    # 「平滑化」のチェックは手法と対なので、_build_dataset_property_sections では移さずここで手法の直前に置く
    # (そうしないと間に「透明度」が挟まる)
    # 解析の「平滑化したデータを作る」(新しいデータセット)と区別する。こちらは表示だけ
    app.ui.smoothing_checkbox.setText(tr("見た目だけなめらかに"))
    app._prop_form('style').addRow(app.ui.smoothing_checkbox)
    app._prop_form('style').addRow(app.smoothing_method_label, app.smoothing_method_combo)

    property_widgets.build_property_widgets(app)


def build_fit_info_and_stats(app):
    # フィットの結果の文。置き場所は下のパネルの「フィット結果」のタブ(shell/bottom_panel.py)
    app.fit_info_textedit = QTextEdit()
    app.fit_info_textedit.setObjectName("fit_info_textedit")
    app.fit_info_textedit.setReadOnly(True)
    app.fit_info_textedit.setPlaceholderText(tr("フィットした曲線か、フィットしたデータセットを選ぶと、ここに式とパラメータが出ます。"))

    # 統計の1行(件数・平均・標準偏差・最小・最大)。選択が変わるたびに property_panel.update_stats_summary_label が
    # 更新する。画面には左パネルの統計カードを出す(GUI 刷新の決定 10 でツールバーの統計ボタンはやめた)
    app.stats_summary_label = QLabel("-")
    app.stats_summary_label.setWordWrap(True)
    app.stats_summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)


Y2_SPINBOX_MIN_WIDTH = 100


def _y2_value_spinbox():
    spinbox = NumberField()
    spinbox.setMinimumWidth(Y2_SPINBOX_MIN_WIDTH)
    return spinbox


def _build_secondary_y_axis_group(app):
    """「Y軸」タブの末尾に、第 2 Y 軸の範囲と目盛りの欄を足す(主の Y 軸の欄と同じ並び)。"""
    app.y2_axis_group = QGroupBox(tr("第2Y軸"))
    form = QFormLayout(app.y2_axis_group)
    app.y2_autoscale_checkbox = QCheckBox(tr("自動スケール"))
    app.y2_autoscale_checkbox.setChecked(True)
    form.addRow(app.y2_autoscale_checkbox)
    app.y2_min_spinbox = _y2_value_spinbox()
    form.addRow(tr("最小値"), app.y2_min_spinbox)
    app.y2_max_spinbox = _y2_value_spinbox()
    app.y2_max_spinbox.setValue(1.0)
    form.addRow(tr("最大値"), app.y2_max_spinbox)
    app.y2_log_checkbox = QCheckBox(tr("対数表示"))
    form.addRow(app.y2_log_checkbox)
    # 対数軸で表示されない 0 以下の値を知らせる(中身は log_axis_notes.update_log_axis_notes)
    app.y2_log_note = QLabel()
    app.y2_log_note.setObjectName("y2_log_note")
    app.y2_log_note.setWordWrap(True)
    app.y2_log_note.setVisible(False)
    form.addRow(app.y2_log_note)
    app.y2_invert_checkbox = QCheckBox(tr("軸を反転"))
    form.addRow(app.y2_invert_checkbox)
    app.y2_ticks_visible_checkbox = QCheckBox(tr("目盛を表示"))
    app.y2_ticks_visible_checkbox.setChecked(True)
    form.addRow(app.y2_ticks_visible_checkbox)
    app.y2_major_tick_mode_combo = QComboBox()
    # 選んだ番号で値を持つ(index の束ね)ので、表示を訳してよい
    app.y2_major_tick_mode_combo.addItems([tr("自動"), tr("固定間隔")])
    form.addRow(tr("主目盛"), app.y2_major_tick_mode_combo)
    app.y2_major_tick_interval_spinbox = _y2_value_spinbox()
    app.y2_major_tick_interval_spinbox.setValue(1.0)
    form.addRow(tr("間隔"), app.y2_major_tick_interval_spinbox)
    app.y2_minor_ticks_visible_checkbox = QCheckBox(tr("補助目盛を表示"))
    form.addRow(app.y2_minor_ticks_visible_checkbox)
    app.y2_minor_tick_interval_spinbox = _y2_value_spinbox()
    app.y2_minor_tick_interval_spinbox.setValue(0.5)
    form.addRow(tr("補助目盛の間隔"), app.y2_minor_tick_interval_spinbox)
    app.y2_tick_labels_visible_checkbox = QCheckBox(tr("目盛の数値を表示"))
    app.y2_tick_labels_visible_checkbox.setChecked(True)
    form.addRow(app.y2_tick_labels_visible_checkbox)
    layout = app.ui.gridLayout_3
    layout.addWidget(app.y2_axis_group, layout.rowCount(), 0, 1, layout.columnCount() or 1)


def build_secondary_y_controls(app):
    app.use_secondary_y_checkbox = QCheckBox("第2Y軸 (右側) を使用")
    # どの Y 軸に描くかは Y の列と一緒に決めるので、「Y軸の列」の行のすぐ下に置く
    _insert_form_row_after(app._prop_form('data'), app.y_col_combo, app.use_secondary_y_checkbox)

    app.y2_label_text_label = QLabel("第2Y軸ラベル")
    app.y2_label_text_edit = QLineEdit()
    _insert_form_row_after(app.ui.formLayout_3, app.ui.y_label_text_edit,
                           app.y2_label_text_label, app.y2_label_text_edit)

    _build_secondary_y_axis_group(app)

def add_subplot_target_row(app):
    app.subplot_target_label = QLabel("描画先プロット")
    app.subplot_target_combo = QComboBox()
    app._prop_form('place').addRow(app.subplot_target_label, app.subplot_target_combo)


class DatasetTreeWidget(QTreeWidget):
    """ドロップで項目を動かした後に items_dropped を出す。

    QTreeWidget のドロップは項目を取り出して入れ直すので、モデルの rowsMoved は出ない。
    引数は、どの項目も親(フォルダ)が変わらなかったか。
    """
    items_dropped = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        # 1つだけ選び直したとき、選択の帯を前の行から滑らせる(動いている間の位置。止まっていれば None)
        self.sliding_selection_band = None
        self.currentItemChanged.connect(self._slide_selection_band)
        self.row_collapse = None  # 行が縮んで消える動き。初めて使うときに作る

    def _band_rect(self, item):
        rect = self.visualItemRect(item)
        if not rect.isValid():
            return None
        return QRectF(0, rect.top(), self.viewport().width() - 1, rect.height())

    def _slide_selection_band(self, current, previous):
        if current is None or previous is None or len(self.selectedItems()) > 1 or not self.isVisible():
            return
        start, end = self._band_rect(previous), self._band_rect(current)
        if start is None or end is None or not motion.is_enabled():
            return
        self.sliding_selection_band = start

        def step(rect):
            self.sliding_selection_band = rect
            self.viewport().update()

        def finish():
            self.sliding_selection_band = None
            self.viewport().update()

        motion.animate_value(self, "_motion_band", start, end, step, finish, after_paint=True)

    def end_selection_slide(self):
        motion.stop(self, "_motion_band")
        # 動き出しを待っているものも、これで始まらない
        self._motion_band = None
        self.sliding_selection_band = None

    def picture_before_removal(self):
        """行を消す前に呼び、消した後に show_removal() へ渡す。動きを出さないときは None。"""
        if not motion.is_enabled() or not self.isVisible():
            return None
        if self.row_collapse is None:
            self.row_collapse = RowCollapse(self)
        return self.row_collapse.picture_before()

    def show_removal(self, picture_before):
        if picture_before is not None:
            self.row_collapse.play(picture_before)

    def paintEvent(self, event):
        if self.sliding_selection_band is not None:
            painter = QPainter(self.viewport())
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            paint_selection_band(painter, self.sliding_selection_band)
            painter.end()
        super().paintEvent(event)

    def dropEvent(self, event):
        parents = [(item, item.parent()) for item in self._all_items()]
        super().dropEvent(event)
        self.items_dropped.emit(all(item.parent() is parent for item, parent in parents))

    def _all_items(self):
        items = []
        iterator = QTreeWidgetItemIterator(self)
        while iterator.value() is not None:
            items.append(iterator.value())
            iterator += 1
        return items


def replace_dataset_list_with_tree(app):
    """Designer の QListWidget を、同じセルに「検索欄 + QTreeWidget」を縦に並べたものへ差し替える。"""
    old_widget = app.ui.dataset_list_widget
    parent_widget = old_widget.parentWidget()
    parent_layout = parent_widget.layout()

    idx = parent_layout.indexOf(old_widget)
    row = col = rowspan = colspan = None
    if isinstance(parent_layout, QGridLayout):
        row, col, rowspan, colspan = parent_layout.getItemPosition(idx)

    parent_layout.removeWidget(old_widget)
    old_widget.setParent(None)
    old_widget.deleteLater()

    container = QWidget(parent_widget)
    container_layout = QVBoxLayout(container)
    container_layout.setContentsMargins(0, 0, 0, 0)
    container_layout.setSpacing(8)

    search_edit = QLineEdit(container)
    search_edit.setObjectName("dataset_search_edit")
    search_edit.setPlaceholderText("データセットを検索...")
    search_edit.setClearButtonEnabled(True)
    container_layout.addWidget(search_edit)

    tree = DatasetTreeWidget(container)
    tree.setObjectName("dataset_list_widget")
    tree.setHeaderHidden(True)
    # 列1は表示/非表示の目のアイコン。stretchLastSection のままだと目の列が余白を吸って広がる
    tree.setColumnCount(2)
    header = tree.header()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(DATASET_TREE_NAME_COLUMN, QHeaderView.ResizeMode.Stretch)
    header.setSectionResizeMode(DATASET_TREE_VISIBILITY_COLUMN, QHeaderView.ResizeMode.Fixed)
    tree.setColumnWidth(DATASET_TREE_VISIBILITY_COLUMN, DATASET_TREE_VISIBILITY_COLUMN_WIDTH)
    tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
    tree.setDefaultDropAction(Qt.DropAction.MoveAction)
    tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    # 行の伸びをキャンバスに譲ったので、放っておくと数件でも窮屈な高さまで縮む
    tree.setMinimumHeight(90)
    tree.setItemDelegate(_DatasetTreeSelectionDelegate(tree))
    container_layout.addWidget(tree)

    if isinstance(parent_layout, QGridLayout) and row is not None:
        parent_layout.addWidget(container, row, col, rowspan, colspan)
    else:
        parent_layout.addWidget(container)

    app.ui.dataset_list_widget = tree
    app.dataset_search_edit = search_edit
