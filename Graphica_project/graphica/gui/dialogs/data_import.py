"""データの取り込みのダイアログ。呼び出し側は `from graphica.gui.dialogs import X` で参照する。"""

import io
import logging
import re
import pandas as pd
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)
from PySide6.QtCore import Qt, Signal
from graphica.core import date_reading, number_reading
from graphica.core.dataset import column_key
from graphica.core.i18n import tr
from graphica.gui import column_alignment, notify
from graphica.gui.theme import current_tokens
from graphica.gui.widget_translation import translate_widget_texts
from graphica.gui.widgets.table_columns import fit_columns_to_contents
from graphica.gui.widgets.screen_fit_dialog import ScreenFitDialog
from graphica.gui.workers import NO_HEADER_ROW, convert_column_type, take_detected_header_row

logger = logging.getLogger(__name__)

# 列名の入力欄の最小の幅(px)。数値の列は見出しが狭い
COLUMN_NAME_EDITOR_MIN_WIDTH = 120

# 列ごとの注意は、列の多いファイルで窓からはみ出すので、この数まで見せる
MAX_COLUMN_NOTES = 3


def _is_text_column(df, name):
    return name in df.columns and df[name].dtype == object and any(isinstance(value, str) for value in df[name])


def _mixes_text_and_other_values(column):
    """文字だけの列はカテゴリとして描けるが、文字と数値・空欄が混ざると描けない。"""
    if column.dtype != object:
        return False
    has_text = has_other = False
    for value in column:
        if isinstance(value, str):
            has_text = True
        else:
            has_other = True
        if has_text and has_other:
            return True
    return False


class _ColumnNameEditor(QLineEdit):
    """表の見出しに重ねる入力欄。Enter / フォーカスを外すと確定(True)、Esc で取り消し(False)。"""

    finished = Signal(bool)

    def keyPressEvent(self, event):
        # 既定の処理に渡すと、ダイアログの OK / キャンセルまで動く
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.finished.emit(True)
        elif event.key() == Qt.Key.Key_Escape:
            self.finished.emit(False)
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.PopupFocusReason:  # 右クリックのメニュー
            self.finished.emit(True)


class ColumnPreviewDialog(ScreenFitDialog):
    """読み込む前に内容を見せて X/Y の列を選ばせる(列の多いファイルで意図しない列が選ばれないように)。

    Excel はシートとヘッダー行、CSV は文字コード・区切り文字・ヘッダー行・固定長を変えられ、変えるたびにファイルから読み直す。
    列名は表の見出しで書き換えられる。
    """

    # 表示名 -> read_csv の sep。「空白」は空白の連続を区切りとする正規表現なので python エンジンで読む
    _DELIMITER_CHOICES = {
        "カンマ (,)": ",",
        "タブ": "\t",
        "セミコロン (;)": ";",
        "空白": r"\s+",
    }
    _DELIMITER_CUSTOM_LABEL = "その他..."

    _ENCODING_CHOICES = {
        "UTF-8": "utf-8",
        "UTF-8 (BOM付き)": "utf-8-sig",
        "Shift_JIS": "cp932",
        "Latin-1": "latin-1",
        "UTF-16": "utf-16",
    }
    _AUTO_LABEL = "自動判定"

    def __init__(self, df, file_name, parent=None, file_path=None, pasted_text=None):
        """df は自動判定で読んだもの。file_path(貼り付けでは pasted_text)は設定を変えたときの読み直しに使う。"""
        super().__init__(parent)
        self.setWindowTitle(tr("列の選択: {name}").format(name=file_name))
        self.resize(600, 660)

        self.file_path = file_path
        self.pasted_text = pasted_text
        self.current_df = df
        # 読んだままの表。型の上書きはいつもここから変換する(変換した値をもう一度変換すると、値が失われる)
        self._read_df = df
        self._read_columns = [column_key(c) for c in df.columns]
        # {元の列名: 付けた列名}。読み直しても、同じ名前の列があれば当て直す
        self.column_names = {}
        self._name_editor = None
        self._detected_header_row = take_detected_header_row(df)
        self._header_row_chosen = False
        from graphica.gui.workers import is_delimited_text_file, is_excel_file
        self.is_excel = is_excel_file(file_path)
        # 組み込みの CSV の読み込みを通ったファイルだけ(プラグインで読んだ形式や貼り付けは対象外)。.txt も CSV と同じ
        self.is_csv = not self.is_excel and is_delimited_text_file(file_path)
        # {列名: "数値" / "文字列" / "日付"}
        self.type_overrides = {}
        # 自動で日付にした列 {元の列名: (ファイルにあった文字, 日付)}。型の上書きは日付ではなく、この文字から変換する
        self._date_columns = {}
        self._numeric_table_note = ""
        # 見出しと列の数が合わないときの注意
        self._alignment_notes = []
        # 自動で読んだ日付の列のうち、月と日の順番がはっきりしないもの {元の列名: DateReading}
        self._unclear_dates = {}
        self._type_notes = []
        # 列名ごとの、文字の列だという注意
        self._text_column_notes = {}
        self._date_order_chosen = False
        # 左端にある、見出しの無い列の数。X/Y の初めの選択では飛ばす
        self._leading_unnamed_columns = 0

        self.sheet_names = []
        if self.is_excel:
            try:
                from graphica.gui.workers import excel_engine_for
                self.sheet_names = pd.ExcelFile(file_path, engine=excel_engine_for(file_path)).sheet_names
            except Exception as e:
                logger.warning("Excelのシート一覧取得に失敗しました: %s", e)

        self._detected_encoding = None
        self._detected_delimiter = None
        if self.is_csv:
            from graphica.gui.workers import detect_csv_encoding, detect_csv_delimiter
            try:
                self._detected_encoding = detect_csv_encoding(file_path)
            except Exception as e:
                logger.warning("CSVの文字コード自動判定に失敗しました: %s", e)
                self._detected_encoding = 'utf-8-sig'
            try:
                self._detected_delimiter = detect_csv_delimiter(file_path, self._detected_encoding)
            except Exception as e:
                logger.warning("CSVの区切り文字自動判定に失敗しました: %s", e)
                self._detected_delimiter = ','

        layout = self.add_scroll_body()

        if self.is_excel:
            excel_form = QFormLayout()
            if self.sheet_names:
                self.sheet_combo = QComboBox()
                self.sheet_combo.addItems(self.sheet_names)
                self.sheet_combo.currentIndexChanged.connect(self._on_sheet_or_header_changed)
                excel_form.addRow("シート", self.sheet_combo)
            else:
                self.sheet_combo = None

            self.header_row_spinbox = self._make_header_row_spinbox(
                "列名として使う行を指定します(データの上に説明行がある場合など)。見出しの行が無いときは「なし」(0)にします")
            excel_form.addRow("ヘッダー行", self.header_row_spinbox)

            # usecols は "A,C:E" のような Excel の列表記をそのまま受け付ける
            self.usecols_edit = QLineEdit()
            self.usecols_edit.setPlaceholderText("例: A,C:E (空欄で全列)")
            self.usecols_edit.setToolTip("読み込む列をExcelの列表記で指定します(空欄なら全列を読み込みます)")
            self.usecols_edit.editingFinished.connect(self._on_sheet_or_header_changed)
            excel_form.addRow("使用する列 (usecols)", self.usecols_edit)

            self.nrows_spinbox = QSpinBox()
            self.nrows_spinbox.setRange(0, 10_000_000)
            self.nrows_spinbox.setValue(0)
            self.nrows_spinbox.setSpecialValueText(tr("全行"))
            self.nrows_spinbox.setToolTip("ヘッダー行より下で読み込む最大行数(0で全行)")
            self.nrows_spinbox.valueChanged.connect(self._on_sheet_or_header_changed)
            excel_form.addRow("読み込む最大行数", self.nrows_spinbox)

            layout.addLayout(excel_form)

            self.check_types_button = QPushButton("列の型を確認...")
            self.check_types_button.clicked.connect(self._on_check_column_types)
            layout.addWidget(self.check_types_button)
        else:
            self.sheet_combo = None
            self.header_row_spinbox = None
            self.usecols_edit = None
            self.nrows_spinbox = None

        if self.is_csv:
            csv_form = QFormLayout()

            self.encoding_combo = QComboBox()
            for label in [self._AUTO_LABEL, *self._ENCODING_CHOICES]:
                self.encoding_combo.addItem(tr(label), label)
            self.encoding_combo.setToolTip(
                tr("文字化けする場合は手動で選択してください(自動判定は「{encoding}」と判定しました)")
                .format(encoding=self._detected_encoding)
            )
            csv_form.addRow("文字コード", self.encoding_combo)

            self.delimiter_combo = QComboBox()
            for label in [self._AUTO_LABEL, *self._DELIMITER_CHOICES, self._DELIMITER_CUSTOM_LABEL]:
                self.delimiter_combo.addItem(tr(label), label)
            self.delimiter_combo.setToolTip(
                tr("自動判定は「{delimiter}」と判定しました")
                .format(delimiter=self._describe_delimiter(self._detected_delimiter))
            )
            csv_form.addRow("区切り文字", self.delimiter_combo)

            self.custom_delimiter_label = QLabel("区切り文字(直接入力)")
            self.custom_delimiter_edit = QLineEdit()
            self.custom_delimiter_edit.setPlaceholderText("区切り文字を入力(例: |)")
            csv_form.addRow(self.custom_delimiter_label, self.custom_delimiter_edit)
            self.custom_delimiter_label.setVisible(False)
            self.custom_delimiter_edit.setVisible(False)

            self.csv_header_row_spinbox = self._make_header_row_spinbox(
                "列名として使う行を指定します(装置が出力する説明文などの前文がある場合は、"
                "その行数分だけ後ろにずらしてください)。見出しの行が無いときは「なし」(0)にします"
            )
            csv_form.addRow("ヘッダー行", self.csv_header_row_spinbox)
            self._add_unnamed_columns_row(csv_form)

            self.fixed_width_checkbox = QCheckBox("固定長フォーマットとして読み込む")
            self.fixed_width_checkbox.setToolTip("区切り文字を使わず、列の文字位置で区切られたデータの場合に選択します")
            csv_form.addRow(self.fixed_width_checkbox)

            self.fixed_width_label = QLabel("列幅 (固定長)")
            self.fixed_width_edit = QLineEdit()
            self.fixed_width_edit.setPlaceholderText("カンマ区切りで指定(空欄なら自動推測)")
            csv_form.addRow(self.fixed_width_label, self.fixed_width_edit)
            self.fixed_width_label.setVisible(False)
            self.fixed_width_edit.setVisible(False)

            self.csv_nrows_spinbox = QSpinBox()
            self.csv_nrows_spinbox.setRange(0, 10_000_000)
            self.csv_nrows_spinbox.setValue(0)
            self.csv_nrows_spinbox.setSpecialValueText(tr("全行"))
            self.csv_nrows_spinbox.setToolTip("ヘッダー行より下で読み込む最大行数(0で全行)")
            csv_form.addRow("読み込む最大行数", self.csv_nrows_spinbox)

            layout.addLayout(csv_form)

            self.check_types_button = QPushButton("列の型を確認...")
            self.check_types_button.clicked.connect(self._on_check_column_types)
            layout.addWidget(self.check_types_button)

            self.encoding_combo.currentIndexChanged.connect(self._reload_csv_preview)
            self.delimiter_combo.currentIndexChanged.connect(self._on_delimiter_combo_changed)
            self.custom_delimiter_edit.editingFinished.connect(self._reload_csv_preview)
            self.fixed_width_checkbox.toggled.connect(self._on_fixed_width_toggled)
            self.fixed_width_edit.editingFinished.connect(self._reload_csv_preview)
            self.csv_nrows_spinbox.valueChanged.connect(self._reload_csv_preview)
        else:
            self.encoding_combo = None
            self.delimiter_combo = None
            self.custom_delimiter_edit = None
            self.csv_header_row_spinbox = None
            self.fixed_width_checkbox = None
            self.fixed_width_edit = None
            self.csv_nrows_spinbox = None

        if pasted_text is not None:
            pasted_form = QFormLayout()
            self.pasted_header_row_spinbox = self._make_header_row_spinbox(
                "列名として使う行を指定します。見出しの行が無いときは「なし」(0)にします")
            pasted_form.addRow("ヘッダー行", self.pasted_header_row_spinbox)
            self._add_unnamed_columns_row(pasted_form)
            layout.addLayout(pasted_form)
            self.check_types_button = QPushButton("列の型を確認...")
            self.check_types_button.clicked.connect(self._on_check_column_types)
            layout.addWidget(self.check_types_button)
        else:
            self.pasted_header_row_spinbox = None

        choice_form = QFormLayout()
        self._add_date_order_row(choice_form)
        self._add_number_style_row(choice_form)
        layout.addLayout(choice_form)

        self.info_label = QLabel()
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)
        self.alignment_label = QLabel()
        self.alignment_label.setObjectName("import_alignment_note")
        self.alignment_label.setWordWrap(True)
        self.alignment_label.setStyleSheet(f"color: {current_tokens()['danger']};")
        self.alignment_label.hide()
        layout.addWidget(self.alignment_label)

        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setToolTip("ダブルクリックで列名を書き換えられます")
        header.sectionDoubleClicked.connect(self._start_editing_column_name)
        self.table.horizontalScrollBar().valueChanged.connect(lambda _value: self._finish_editing_column_name(True))
        layout.addWidget(self.table)
        self.keep_readable(self.table, 150)

        form = QFormLayout()
        self.x_col_combo = QComboBox()
        self.y_col_combo = QComboBox()
        form.addRow("X軸の列", self.x_col_combo)
        form.addRow("Y軸の列", self.y_col_combo)
        layout.addLayout(form)
        self.x_col_combo.currentIndexChanged.connect(self._show_notes)
        self.y_col_combo.currentIndexChanged.connect(self._show_notes)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                    QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        self.layout().addWidget(button_box)
        translate_widget_texts(self)

        if self.is_csv:
            # 最初に読んだ df はカンマ区切りなので、区切りが違うと1列に潰れている。判定した設定で読み直す
            self._reload_csv_preview()
        else:
            if pasted_text is not None:
                self._check_pasted_alignment()
            self._apply_type_overrides()
            self._rebuild_preview_table()

    def _add_unnamed_columns_row(self, form):
        """見出しが列より少ない表でだけ見せる欄。どちらの端の列に見出しが無いかは、ファイルからは決められない。"""
        self.unnamed_columns_label = QLabel("見出しの無い列")
        self.unnamed_columns_combo = QComboBox()
        self.unnamed_columns_combo.addItem(tr("左端"), column_alignment.UNNAMED_FIRST)
        self.unnamed_columns_combo.addItem(tr("右端"), column_alignment.UNNAMED_LAST)
        self.unnamed_columns_combo.setToolTip("見出しの数がデータの列より少ないとき、どちらの端の列に見出しが無いかを選びます")
        self.unnamed_columns_combo.currentIndexChanged.connect(
            self._reload_csv_preview if self.is_csv else self._reload_pasted_text)
        form.addRow(self.unnamed_columns_label, self.unnamed_columns_combo)
        self.unnamed_columns_label.hide()
        self.unnamed_columns_combo.hide()

    def _add_date_order_row(self, form):
        """「03/04/2025」のように、月と日のどちらが先かを値から決められない列があるときだけ見せる欄。"""
        self.date_order_label = QLabel("日付の順番")
        self.date_order_combo = QComboBox()
        self.date_order_combo.addItem(tr("月/日/年"), date_reading.MONTH_FIRST)
        self.date_order_combo.addItem(tr("日/月/年"), date_reading.DAY_FIRST)
        self.date_order_combo.setToolTip("「03/04/2025」のような日付の、月と日のどちらが先かを選びます")
        self.date_order_combo.activated.connect(self._on_date_order_chosen)
        form.addRow(self.date_order_label, self.date_order_combo)
        self.date_order_label.hide()
        self.date_order_combo.hide()

    def _add_number_style_row(self, form):
        """「1,234」や「0,50」のように、数値が文字のまま読まれた列があるときだけ見せる欄。"""
        self.number_style_label = QLabel("数値の書き方")
        self.number_style_combo = QComboBox()
        self.number_style_combo.addItem(tr("文字のまま"), None)
        self.number_style_combo.addItem(tr("1,234.5(コンマは桁区切り)"), number_reading.COMMA_THOUSANDS)
        self.number_style_combo.addItem(tr("1.234,5(コンマは小数点)"), number_reading.COMMA_DECIMAL)
        self.number_style_combo.setToolTip("「1,234」や「0,50」のコンマが、桁区切りか小数点かを選びます")
        self.number_style_combo.activated.connect(self._on_number_style_chosen)
        form.addRow(self.number_style_label, self.number_style_combo)
        self.number_style_label.hide()
        self.number_style_combo.hide()

    def _on_number_style_chosen(self, _index):
        self._apply_type_overrides()
        self._rebuild_preview_table()

    def _on_date_order_chosen(self, _index):
        self._date_order_chosen = True
        if self.is_csv:
            self._reload_csv_preview()
        else:
            self._apply_type_overrides()
            self._rebuild_preview_table()

    def _check_alignment(self, rows, header_row):
        self._alignment_notes = column_alignment.alignment_notes(rows, header_row, self.unnamed_columns_combo.currentData())
        choosable = column_alignment.has_unnamed_columns(rows, header_row)
        self._leading_unnamed_columns = 0
        if choosable and self.unnamed_columns_combo.currentData() == column_alignment.UNNAMED_FIRST:
            self._leading_unnamed_columns = column_alignment.unnamed_column_count(rows, header_row)
        self.unnamed_columns_label.setVisible(choosable)
        self.unnamed_columns_combo.setVisible(choosable)

    def _check_pasted_alignment(self):
        from graphica.gui.workers import detect_clipboard_delimiter
        rows = column_alignment.scan_uneven_rows(
            lambda: io.StringIO(self.pasted_text), detect_clipboard_delimiter(self.pasted_text))
        self._check_alignment(rows, self.pasted_header_row_spinbox.value())

    def _make_header_row_spinbox(self, tooltip):
        spinbox = QSpinBox()
        spinbox.setRange(NO_HEADER_ROW, 100)
        spinbox.setSpecialValueText(tr("なし"))
        spinbox.setValue(self._detected_header_row)
        spinbox.setToolTip(tooltip)
        spinbox.valueChanged.connect(self._on_header_row_edited)
        return spinbox

    def _header_spinbox(self):
        """いま使っている「ヘッダー行」の欄。プラグインで読んだ形式には無い。"""
        return self.header_row_spinbox or self.csv_header_row_spinbox or self.pasted_header_row_spinbox

    def _on_header_row_edited(self, _value):
        self._header_row_chosen = True
        if self.is_excel:
            self._on_sheet_or_header_changed()
        elif self.is_csv:
            self._reload_csv_preview()
        else:
            self._reload_pasted_text()

    def _set_detected_header_row(self, header_row):
        """利用者がヘッダー行を選んだあとは、判定が変わっても欄の値は変えない。"""
        self._detected_header_row = header_row
        if not self._header_row_chosen:
            spinbox = self._header_spinbox()
            spinbox.blockSignals(True)
            spinbox.setValue(header_row)
            spinbox.blockSignals(False)

    @staticmethod
    def _describe_delimiter(delimiter):
        labels = {',': tr('カンマ'), '\t': tr('タブ'), ';': tr('セミコロン'), ' ': tr('空白'), r'\s+': tr('空白')}
        return labels.get(delimiter, repr(delimiter))

    def _resolve_csv_encoding(self):
        text = self.encoding_combo.currentData()
        if text == self._AUTO_LABEL:
            return self._detected_encoding or 'utf-8-sig'
        return self._ENCODING_CHOICES.get(text, 'utf-8-sig')

    def _resolve_csv_delimiter(self):
        text = self.delimiter_combo.currentData()
        if text == self._AUTO_LABEL:
            return self._detected_delimiter or ','
        if text == self._DELIMITER_CUSTOM_LABEL:
            return self.custom_delimiter_edit.text() or ','
        return self._DELIMITER_CHOICES.get(text, ',')

    def _resolve_column_widths(self):
        """固定長でなければ None、列幅が空欄なら空のリスト(自動推測)。"""
        if not self.fixed_width_checkbox.isChecked():
            return None
        return [int(w.strip()) for w in self.fixed_width_edit.text().split(',') if w.strip()]

    def _csv_settings_are_automatic(self):
        """区切り・ヘッダー行・固定長を利用者が指定していない(指定したらその通りに読む)。"""
        return (self.delimiter_combo.currentData() == self._AUTO_LABEL
                and self.csv_header_row_spinbox.value() == self._detected_header_row
                and not self.fixed_width_checkbox.isChecked())

    def _on_delimiter_combo_changed(self, _index=None):
        is_custom = self.delimiter_combo.currentData() == self._DELIMITER_CUSTOM_LABEL
        self.custom_delimiter_label.setVisible(is_custom)
        self.custom_delimiter_edit.setVisible(is_custom)
        self._reload_csv_preview()

    def _on_fixed_width_toggled(self, checked):
        self.delimiter_combo.setEnabled(not checked)
        self.custom_delimiter_edit.setEnabled(not checked)
        self.fixed_width_label.setVisible(checked)
        self.fixed_width_edit.setVisible(checked)
        self._reload_csv_preview()

    def _reload_csv_preview(self, *_args):
        """CSV の設定が変わったら読み直す。区切りが正規表現のことがあるので python エンジンで読む。"""
        from graphica.gui.workers import (detect_header_row, read_date_columns, read_delimited_text,
                                          read_with_header_row, text_table_reader)

        encoding = self._resolve_csv_encoding()
        nrows = self.csv_nrows_spinbox.value() or None
        delimiter = self._resolve_csv_delimiter()
        table = None
        try:
            widths = self._resolve_column_widths()
            read = text_table_reader(self.file_path, encoding, delimiter, column_widths=widths, engine='python',
                                     nrows=nrows)
            self._set_detected_header_row(detect_header_row(read))
            header_row = self.csv_header_row_spinbox.value()
            if widths is not None:
                new_df, rows = read_with_header_row(read, header_row), []
            else:
                new_df, table = read_delimited_text(
                    self.file_path, encoding, delimiter, header_row, self._csv_settings_are_automatic(),
                    unnamed=self.unnamed_columns_combo.currentData(), engine='python', nrows=nrows)
                rows = column_alignment.scan_uneven_rows(
                    lambda: open(self.file_path, encoding=encoding, newline=''), delimiter)
        except Exception as e:
            logger.exception("CSV のプレビューを読み込めませんでした")
            notify.warning(
                self, "読み込みエラー",
                f"指定した条件(文字コード/区切り文字/ヘッダー行/固定長)では読み込めませんでした:\n{e}"
            )
            return
        self._numeric_table_note = ""
        if table is not None:
            self._numeric_table_note = tr(
                "前後の説明の行を除き、{first}〜{last} 行目の数値の表を読み込みました。"
            ).format(first=table.first_line + 1, last=table.stop_line)
            self._check_alignment([], NO_HEADER_ROW)
            self._alignment_notes = column_alignment.left_out_notes(
                column_alignment.scan_file_rows(self.file_path, encoding, table.delimiter), table)
        else:
            self._check_alignment(rows, header_row)
        texts = new_df.copy(deep=False)
        new_df, unclear = read_date_columns(new_df, self.date_order_combo.currentData())
        self._unclear_dates = {column_key(c): reading for c, reading in unclear.items()}
        self._date_columns = {column_key(c): (texts[c], new_df[c]) for c in new_df.columns
                              if new_df[c].dtype != texts[c].dtype}
        self._show_reloaded(new_df)

    def _reload_pasted_text(self):
        from graphica.gui.workers import read_pasted_text

        try:
            new_df = read_pasted_text(self.pasted_text, self.pasted_header_row_spinbox.value(),
                                      unnamed=self.unnamed_columns_combo.currentData())
        except ValueError as e:
            logger.exception("貼り付けた表のプレビューを読み込めませんでした")
            notify.warning(self, "読み込みエラー", f"指定したヘッダー行では読み込めませんでした:\n{e}")
            return
        self._check_pasted_alignment()
        self._show_reloaded(new_df)

    def _show_reloaded(self, df):
        """読み直した表に、付けた列名と列の型を当て直して見せる。"""
        self._read_df = df
        self._read_columns = [column_key(c) for c in df.columns]
        names = list(self._read_columns)
        for index, original in enumerate(self._read_columns):
            name = self.column_names.get(original)
            if name is not None and name not in names:
                names[index] = name
        self._set_columns(df, names)
        self._apply_type_overrides()
        self._rebuild_preview_table()

    def _set_columns(self, df, names):
        if names != [column_key(c) for c in df.columns]:
            df = df.copy(deep=False)  # 渡された表の列名は変えない
            df.columns = names
        self.current_df = df

    def _on_sheet_or_header_changed(self):
        """シート・ヘッダー行・使う列・最大行数が変わったら読み直す。"""
        sheet_name = self.sheet_combo.currentText() if self.sheet_combo else 0
        header_row = self.header_row_spinbox.value() if self._header_row_chosen else None
        usecols = self.usecols_edit.text().strip() or None if self.usecols_edit else None
        nrows = (self.nrows_spinbox.value() or None) if self.nrows_spinbox else None
        try:
            from graphica.gui.workers import read_excel_sheet
            new_df = read_excel_sheet(self.file_path, sheet_name=sheet_name, header_row=header_row,
                                      usecols=usecols, nrows=nrows)
        except Exception as e:
            logger.exception("Excel のプレビューを読み込めませんでした")
            notify.warning(
                self, "読み込みエラー",
                f"指定した条件(シート/ヘッダー行/使用する列/最大行数)では読み込めませんでした:\n{e}"
            )
            return
        if header_row is None:
            self._set_detected_header_row(take_detected_header_row(new_df))
        self._show_reloaded(new_df)

    def _on_check_column_types(self):
        dialog = ColumnTypeDialog(self.current_df, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.type_overrides = dialog.get_overrides()
            self._apply_type_overrides()
            self._rebuild_preview_table()

    def _apply_type_overrides(self):
        """列の型の上書きを current_df に当てる。読み直した後も、同じ名前の列があれば当て直す。"""
        names = [column_key(c) for c in self.current_df.columns]
        df = self._read_df.copy(deep=False)
        df.columns = names
        self._type_notes = []
        self._text_column_notes = {}
        unclear = {}
        style = self.number_style_combo.currentData()
        has_styled_numbers = changed = False
        for index, (name, original) in enumerate(zip(names, self._read_columns)):
            override = self.type_overrides.get(name)
            values = self._read_df.iloc[:, index]
            found = number_reading.inspect(values) if original not in self._unclear_dates else None
            has_styled_numbers |= found is not None and bool(found.styles)
            if override is None:
                if original in self._unclear_dates:
                    unclear[name] = self._unclear_dates[original]
                elif found is not None:
                    if found.kind == number_reading.STYLED and style in found.styles:
                        df.isetitem(index, number_reading.as_numbers(values, style))
                        changed = True
                    else:
                        self._text_column_notes[name] = number_reading.note(name, found)
                continue
            texts, _dates = self._date_columns.get(original, (values, values))
            try:
                converted, reading = convert_column_type(texts, override, {
                    "number_style": style, "date_order": self.date_order_combo.currentData()})
                if reading is not None and reading.undecided:
                    unclear[name] = reading
            except Exception as e:
                logger.warning("列「%s」の型変換(%s)に失敗しました: %s", name, override, e)
                continue
            df.isetitem(index, converted)
            changed = True
            if override != "文字列":
                self._note_unreadable_values(name, override, texts, converted)
        self.current_df = df if changed or names != self._read_columns else self._read_df
        self._note_unclear_dates(unclear)
        self.number_style_label.setVisible(has_styled_numbers)
        self.number_style_combo.setVisible(has_styled_numbers)

    def _note_unreadable_values(self, name, kind, texts, converted):
        lost = texts[texts.notna() & (texts.astype(str).str.strip() != "") & converted.isna()]
        if not len(lost):
            return
        if kind == "日付":
            note = tr("「{column}」には、日付として読めない値が {count} 個あります(「{example}」など)。空欄になります。")
        else:
            note = tr("「{column}」には、数値として読めない値が {count} 個あります(「{example}」など)。空欄になります。")
        self._type_notes.append(note.format(column=name, count=len(lost), example=lost.iloc[0]))

    def _note_unclear_dates(self, unclear):
        undecided = {name: reading.undecided for name, reading in unclear.items() if reading.undecided}
        if not self._date_order_chosen:
            self._type_notes += [date_reading.undecided_note(name, example, self.date_order_combo.currentData())
                                 for name, example in undecided.items()]
        self._type_notes += [date_reading.mixed_note(name, reading.mixed)
                             for name, reading in unclear.items() if reading.mixed]
        self.date_order_label.setVisible(bool(undecided))
        self.date_order_combo.setVisible(bool(undecided))

    def _rebuild_preview_table(self):
        df = self.current_df
        columns = [str(c) for c in df.columns]

        lines = [
            tr("{rows}行 × {columns}列 が見つかりました。"
               "プレビューを確認し、X軸・Y軸に使う列を選択してください。").format(rows=len(df), columns=len(columns)),
            tr("列名は、表の見出しをダブルクリックすると書き換えられます。"),
        ]
        if self._numeric_table_note:
            lines.append(self._numeric_table_note)
        elif not self._header_row_chosen and self._detected_header_row == NO_HEADER_ROW:
            lines.append(tr("1行目がすべて数値なので、見出しの行が無いデータとして読み込みました。\n"
                            "1行目を列名にするときは、「ヘッダー行」を 1 にしてください。"))
        self.info_label.setText("\n".join(lines))

        preview_row_count = min(len(df), 20)
        self.table.clear()
        self.table.setRowCount(preview_row_count)
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        for r in range(preview_row_count):
            for c in range(len(columns)):
                value = df.iloc[r, c]
                text = "" if pd.isna(value) else str(value)
                self.table.setItem(r, c, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()

        # できるだけ前の選択を残し、無ければ、見出しのある先頭の2列
        first = self._leading_unnamed_columns if self._leading_unnamed_columns + 1 < len(columns) else 0
        prev_x = self.x_col_combo.currentText()
        prev_y = self.y_col_combo.currentText()
        self.x_col_combo.blockSignals(True)
        self.y_col_combo.blockSignals(True)
        self.x_col_combo.clear()
        self.y_col_combo.clear()
        self.x_col_combo.addItems(columns)
        self.y_col_combo.addItems(columns)
        if prev_x in columns:
            self.x_col_combo.setCurrentText(prev_x)
        elif len(columns) >= 1:
            self.x_col_combo.setCurrentIndex(first)
        if prev_y in columns:
            self.y_col_combo.setCurrentText(prev_y)
        elif len(columns) >= 2:
            self.y_col_combo.setCurrentIndex(first + 1)
        self.x_col_combo.blockSignals(False)
        self.y_col_combo.blockSignals(False)
        self._show_notes()

    def _show_notes(self, *_args):
        selected = self.get_selected_columns()
        # 使う列の注意を先に出す
        column_notes = [*self._type_notes, *(note for name, note in sorted(
            self._text_column_notes.items(), key=lambda item: item[0] not in selected))]
        notes = [*self._alignment_notes, *column_notes[:MAX_COLUMN_NOTES]]
        if len(column_notes) > MAX_COLUMN_NOTES:
            notes.append(tr("ほかの {count} 列にも、同じような注意があります。").format(
                count=len(column_notes) - MAX_COLUMN_NOTES))
        y_col = selected[1]
        if y_col not in self._text_column_notes and _is_text_column(self.current_df, y_col):
            notes.append(tr("Y軸の「{column}」は文字の列なので、値ではなく項目として並びます。").format(column=y_col))
        self.alignment_label.setText("\n".join(notes))
        self.alignment_label.setVisible(bool(notes))

    def _start_editing_column_name(self, index):
        self._finish_editing_column_name(True)
        header = self.table.horizontalHeader()
        editor = _ColumnNameEditor(column_key(self.current_df.columns[index]), header.viewport())
        editor.setGeometry(header.sectionViewportPosition(index), 0,
                           max(header.sectionSize(index), COLUMN_NAME_EDITOR_MIN_WIDTH), header.height())
        editor.finished.connect(self._finish_editing_column_name)
        self._name_editor = (editor, index)
        editor.selectAll()
        editor.show()
        editor.setFocus()

    def _finish_editing_column_name(self, commit):
        """入力中の列名を確定する。使えない名前なら警告して元の名前に戻し、False を返す。"""
        if self._name_editor is None:
            return True
        # 欄を隠すとフォーカスが外れて、もう一度ここに来る
        (editor, index), self._name_editor = self._name_editor, None
        editor.hide()
        editor.deleteLater()
        return self.rename_column(index, editor.text()) if commit else True

    def rename_column(self, index, name):
        """空欄にすると読み込んだときの列名に戻す。ほかの列と同じ名前には変えられない。"""
        names = [column_key(c) for c in self.current_df.columns]
        original, current = self._read_columns[index], names[index]
        name = name.strip() or original
        if name == current:
            return True
        if name in names:
            notify.warning(self, tr("列名"), tr("列名「{name}」は、ほかの列で使われています。").format(name=name))
            return False
        self.column_names[original] = name
        if current in self.type_overrides:
            self.type_overrides[name] = self.type_overrides.pop(current)
        names[index] = name
        self._set_columns(self.current_df, names)
        self._apply_type_overrides()  # 注意の文の列名も変える
        selected = self.x_col_combo.currentIndex(), self.y_col_combo.currentIndex()
        self._rebuild_preview_table()
        self.x_col_combo.setCurrentIndex(selected[0])
        self.y_col_combo.setCurrentIndex(selected[1])
        return True

    def accept(self):
        if not self._finish_editing_column_name(True):
            return
        # 文字と数値(や空欄)が混ざった Y の列は、描画の途中で matplotlib が例外を出す。その前に理由を伝える
        _x_col, y_col = self.get_selected_columns()
        if y_col in self.current_df.columns and _mixes_text_and_other_values(self.current_df[y_col]):
            notify.warning(
                self, "Y軸の列を確認してください",
                f"Y軸の列「{y_col}」には、文字と数値(または空欄)が混ざっているため、このままでは描画できません。\n\n"
                "「列の型を確認...」で数値に変換するか、ヘッダー行や別の列を選び直してください。"
            )
            return
        super().accept()

    def get_selected_columns(self):
        """(X の列名, Y の列名)"""
        return self.x_col_combo.currentText(), self.y_col_combo.currentText()

    def get_dataframe(self):
        """いま見せている DataFrame(シートなどを変えていればそれを反映したもの)。"""
        return self.current_df

    def get_read_settings(self):
        """自動判定から変えた読み方(Dataset.source_read_settings)。すべて自動なら None。"""
        settings = {}
        spinbox = self._header_spinbox()
        # Excel はシートごとに判定が違うので、選んだ値を必ず残す
        if self._header_row_chosen and (self.is_excel or spinbox.value() != self._detected_header_row):
            settings["header_row"] = spinbox.value()
        if self.is_csv:
            if self.encoding_combo.currentData() != self._AUTO_LABEL:
                settings["encoding"] = self._resolve_csv_encoding()
            if self.fixed_width_checkbox.isChecked():
                settings["column_widths"] = self._resolve_column_widths()
            elif self.delimiter_combo.currentData() != self._AUTO_LABEL:
                settings["delimiter"] = self._resolve_csv_delimiter()
            if not self.unnamed_columns_combo.isHidden() and (
                    self.unnamed_columns_combo.currentData() != column_alignment.UNNAMED_FIRST):
                settings["unnamed_columns"] = self.unnamed_columns_combo.currentData()
        if not self.date_order_combo.isHidden() and self.date_order_combo.currentData() != date_reading.MONTH_FIRST:
            settings["date_order"] = self.date_order_combo.currentData()
        if not self.number_style_combo.isHidden() and self.number_style_combo.currentData() is not None:
            settings["number_style"] = self.number_style_combo.currentData()
        types = {original: self.type_overrides[column_key(name)]
                 for original, name in zip(self._read_columns, self.current_df.columns)
                 if column_key(name) in self.type_overrides}
        if types:
            settings["column_types"] = types
        names = {original: column_key(name)
                 for original, name in zip(self._read_columns, self.current_df.columns)
                 if column_key(name) != original}
        if names:
            settings["column_names"] = names
        return settings or None


class ColumnTypeDialog(ScreenFitDialog):
    """自動判定した列の型を見せ、「数値」「文字列」「日付」に直せるようにする(日付が数値として読まれることがある)。"""

    OVERRIDE_CHOICES = ["自動 (変換しない)", "数値", "文字列", "日付"]

    def __init__(self, df, parent=None):
        super().__init__(parent)
        self.setWindowTitle("列の型を確認")
        self.resize(480, 400)

        layout = QVBoxLayout(self)
        info_label = QLabel(
            "各列について、現在検出されている型を表示しています。"
            "日付が数値として読み込まれている場合など、意図と異なる場合は"
            "「上書き後の型」で変換方法を選択してください。"
        )
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        self.table = QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["列名", "検出された型", "上書き後の型"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setRowCount(len(df.columns))

        self._override_combos = {}
        for row, col_name in enumerate(df.columns):
            self.table.setItem(row, 0, QTableWidgetItem(str(col_name)))

            detected_item = QTableWidgetItem(str(df[col_name].dtype))
            detected_item.setFlags(detected_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 1, detected_item)

            combo = QComboBox()
            combo.addItems(self.OVERRIDE_CHOICES)
            self.table.setCellWidget(row, 2, combo)
            self._override_combos[str(col_name)] = combo

        fit_columns_to_contents(self.table)
        layout.addWidget(self.table)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                    QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

    def get_overrides(self):
        """「自動」以外にした列だけの {列名: "数値" / "文字列" / "日付"}。"""
        overrides = {}
        for col_name, combo in self._override_combos.items():
            text = combo.currentText()
            if text != "自動 (変換しない)":
                overrides[col_name] = text
        return overrides


class ExcelMultiSheetDialog(ScreenFitDialog):
    """取り込むシートを選ぶ。複数選ぶとシートごとに別のデータセットになる。"""

    def __init__(self, sheet_names, parent=None):
        super().__init__(parent)
        self.setWindowTitle("シートの選択")
        self.resize(320, 380)

        layout = QVBoxLayout(self)
        info_label = QLabel(
            "読み込むシートを選択してください(複数選択可)。\n"
            "2つ以上選択すると、シートごとに別々のデータセットとして追加されます。"
        )
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        self.sheet_list = QListWidget()
        self.sheet_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        for i, name in enumerate(sheet_names):
            item = QListWidgetItem(str(name))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if i == 0 else Qt.CheckState.Unchecked)
            self.sheet_list.addItem(item)
        layout.addWidget(self.sheet_list)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                    QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

    def get_selected_sheets(self):
        """チェックしたシート名(シートの順)。"""
        result = []
        for i in range(self.sheet_list.count()):
            item = self.sheet_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                result.append(item.text())
        return result


class FolderImportDialog(ScreenFitDialog):
    """フォルダ一括取り込みの対象の一覧と、ファイル名から条件を取り出す正規表現。読み込みはドラッグ&ドロップと同じ待ち行列。"""

    def __init__(self, folder_path, file_names, parent=None):
        super().__init__(parent)
        self.setWindowTitle("フォルダから一括インポート")
        self.resize(480, 340)

        layout = QVBoxLayout(self)
        # 長い場所は区切りの所で折り返す(空白の無い文字は、そのままだと右が切れる)
        folder_label = QLabel("フォルダ: " + re.sub(r"([\\/])", "\\1\u200b", str(folder_path)))
        folder_label.setWordWrap(True)
        layout.addWidget(folder_label)
        layout.addWidget(QLabel(f"対象ファイル: {len(file_names)}件"))

        self.file_list = QListWidget()
        self.file_list.addItems(file_names)
        self.file_list.setMaximumHeight(130)
        layout.addWidget(self.file_list)

        layout.addWidget(QLabel(
            "ファイル名から抽出する正規表現(任意、名前付きグループが新しい列になります):"
        ))
        self.regex_edit = QLineEdit()
        self.regex_edit.setPlaceholderText(r"例: (?P<temp>\d+)C_(?P<run>\d+)\.csv")
        layout.addWidget(self.regex_edit)

        self.preview_label = QLabel("")
        self.preview_label.setWordWrap(True)
        self.preview_label.setProperty("hint", True)
        layout.addWidget(self.preview_label)

        self._first_file_name = file_names[0] if file_names else ""
        self.regex_edit.textChanged.connect(self._update_preview)
        self._update_preview()

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                    QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

    def _update_preview(self):
        """先頭のファイル名で取り出した結果をその場で見せる。"""
        pattern = self.regex_edit.text().strip()
        if not pattern:
            self.preview_label.setText("(正規表現が未入力のため、列は追加されません)")
            return
        try:
            match = re.search(pattern, self._first_file_name)
        except re.error as e:
            self.preview_label.setText(f"正規表現エラー: {e}")
            return
        if match is None:
            self.preview_label.setText(f"「{self._first_file_name}」にマッチしません")
            return
        groups = match.groupdict()
        if not groups:
            self.preview_label.setText("名前付きグループ (?P<name>...) がありません(列は追加されません)")
            return
        preview = ", ".join(f"{k}={v}" for k, v in groups.items())
        self.preview_label.setText(f"「{self._first_file_name}」からの抽出例: {preview}")

    def get_regex_pattern(self):
        """正規表現。空なら None。"""
        pattern = self.regex_edit.text().strip()
        return pattern if pattern else None


class NewDatasetDialog(ScreenFitDialog):
    """名前・列名・行数だけで空のデータセットを作る(作った後はデータエディタで打ち込む)。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        from graphica.core.i18n import tr

        self.setWindowTitle(tr("新規データセットを作成"))
        self.resize(360, 180)

        layout = QFormLayout(self)

        self.name_edit = QLineEdit(tr("新規データセット"))
        layout.addRow(tr("データセット名"), self.name_edit)

        self.columns_edit = QLineEdit("X, Y")
        self.columns_edit.setToolTip(tr("カンマ区切りで列名を入力してください(例: X, Y, 誤差)"))
        layout.addRow(tr("列名 (カンマ区切り)"), self.columns_edit)

        self.rows_spinbox = QSpinBox()
        self.rows_spinbox.setRange(0, 10000)
        self.rows_spinbox.setValue(5)
        layout.addRow(tr("初期の空行数"), self.rows_spinbox)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                       QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(self._on_accept)
        button_box.rejected.connect(self.reject)
        layout.addRow(button_box)

    def _on_accept(self):
        from graphica.core.i18n import tr
        if not self.get_dataset_name():
            notify.warning(self, tr("新規データセットを作成"), tr("データセット名を入力してください。"))
            return
        if not self.get_column_names():
            notify.warning(self, tr("新規データセットを作成"), tr("列名を1つ以上入力してください。"))
            return
        self.accept()

    def get_dataset_name(self):
        return self.name_edit.text().strip()

    def get_column_names(self):
        """カンマ区切りを列名のリストにする(重複と空は除く)。"""
        raw = self.columns_edit.text()
        names = [c.strip() for c in raw.split(',') if c.strip()]
        unique_names = []
        for name in names:
            if name not in unique_names:
                unique_names.append(name)
        return unique_names

    def get_row_count(self):
        return self.rows_spinbox.value()
