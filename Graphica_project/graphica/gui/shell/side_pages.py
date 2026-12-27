"""左パネルの「解析」「注釈」「レイアウト」のページ(「プラグイン」は plugin_page.py)。

まずは今の操作を節ごとのボタンの並びで出す(GUI 刷新の決定 6。中身の作り込みは刷新の後)。押したときの動きは
メニューやボタンと同じ(同じ QAction か、同じメソッドを呼ぶ)。
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from graphica.core.i18n import tr
from graphica.gui import theme
from graphica.gui.datasets.operations.processing import PROCESSING_OPERATIONS
from graphica.gui.shell.dataset_page import LEFT_PANEL_WIDTH
from graphica.gui.shell.icons import row_icon

ROW_ICON_SIZE = 17
ROW_HEIGHT = 32
# 行の文字に使える幅: パネルの幅から、一覧の余白(8×2)・行の余白(8×2)・絵と文字の間(4)・縦のスクロールバー(12)を引く
ROW_TEXT_WIDTH = LEFT_PANEL_WIDTH - 16 - 16 - ROW_ICON_SIZE - 4 - 12


def _in_two_lines(text, metrics):
    """幅に入らない文字(英語の長い名前)は、入る所の空白で折る。QPushButton は自分では折り返さない。"""
    if metrics.horizontalAdvance(text) <= ROW_TEXT_WIDTH:
        return text
    words = text.split(" ")
    for count in range(len(words) - 1, 0, -1):
        first = " ".join(words[:count])
        if metrics.horizontalAdvance(first) <= ROW_TEXT_WIDTH:
            return first + "\n" + " ".join(words[count:])
    return text


class ActionListPage(QWidget):
    """見出しと、節ごとのボタンの並び。"""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("side_page")
        self.setFixedWidth(LEFT_PANEL_WIDTH)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        heading = QLabel(tr(title))
        heading.setObjectName("panel_title")
        heading.setFixedHeight(52)
        heading.setContentsMargins(12, 0, 0, 0)
        outer.addWidget(heading)
        scroll = QScrollArea()
        scroll.setObjectName("side_page_scroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("side_page_body")
        self._body = QVBoxLayout(body)
        self._body.setContentsMargins(8, 0, 8, 12)
        self._body.setSpacing(2)
        self._body.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self.rows = []

    def _insert(self, widget):
        self._body.insertWidget(self._body.count() - 1, widget)

    def add_section(self, title):
        label = QLabel(tr(title))
        label.setObjectName("side_page_section")
        self._insert(label)
        return label

    def _row_button(self, text, icon_name):
        # QToolButton は文字を左に寄せられない(QSS の text-align が効かない)ので QPushButton にする
        button = QPushButton()
        button.setObjectName("side_page_row")
        button.setIconSize(QSize(ROW_ICON_SIZE, ROW_ICON_SIZE))
        button.icon_name = icon_name
        button.setIcon(row_icon(icon_name, ROW_ICON_SIZE))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        theme.set_own_size(button, height=ROW_HEIGHT)
        button.setText(text)
        button.setAccessibleName(text)
        return button

    def add_action(self, action, text, icon_name=None):
        """メニューと同じ QAction の行。チェックの状態と有効・無効はメニューと一緒に変わる。

        行の文字は短い名前にする(ツールバーの QAction の文字は説明を兼ねて長いので、それはツールチップに出す)。
        """
        button = self._row_button(tr(text), icon_name)
        button.setCheckable(action.isCheckable())
        button.action = action

        def sync():
            button.setEnabled(action.isEnabled())
            button.setChecked(action.isChecked())
            button.setToolTip(action.text().replace("&", ""))

        action.changed.connect(sync)
        action.toggled.connect(lambda _checked: sync())
        # 押すとボタンのチェックが先に変わるので、QAction の側で決め直す(trigger が反転させる)
        button.clicked.connect(lambda _checked=False: (action.trigger(), sync()))
        sync()
        self._insert(button)
        self.rows.append(button)
        return button

    def add_command(self, text, slot, icon_name=None):
        button = self._row_button(tr(text), icon_name)
        button.clicked.connect(lambda _checked=False: slot())
        self._insert(button)
        self.rows.append(button)
        return button

    def showEvent(self, event):
        # 文字の幅は、テーマの文字の大きさが決まってから(見せるとき)測る
        for button in self.rows:
            metrics = button.fontMetrics()
            button.setText(_in_two_lines(button.accessibleName(), metrics))
            button.setFixedHeight(ROW_HEIGHT + metrics.lineSpacing() * button.text().count("\n"))
        super().showEvent(event)

    def refresh_icons(self):
        """テーマ(明暗・テーマカラー)を替えたとき。絵は作るときに色を焼き込んでいる。"""
        for button in self.rows:
            button.setIcon(row_icon(button.icon_name, ROW_ICON_SIZE))

    def row_texts(self):
        return [button.accessibleName().replace("&", "") for button in self.rows]


# 解析のページのデータ処理(PROCESSING_OPERATIONS のキー。よく使うものだけ。全部はデータセットのメニューにある)
ANALYSIS_PROCESSING_KEYS = ("normalize", "savgol_smooth", "baseline_correction", "interval_integral",
                            "cumulative_integral", "resample", "detect_outliers")
ANALYSIS_PROCESSING_ICONS = {
    "normalize": "arrows-vertical", "savgol_smooth": "wave-sine", "baseline_correction": "arrow-bar-to-down",
    "interval_integral": "math-integral", "cumulative_integral": "sum", "resample": "grid-dots",
    "detect_outliers": "chart-scatter",
}


def build_analysis_page(app):
    page = ActionListPage("解析")
    page.add_section("フィット")
    page.add_command("曲線フィット...", app.fitting.fit_current_dataset, "chart-line")
    page.add_command("一括フィット...", app.fitting.batch_fit_selected, "stack-2")
    page.add_command("多峰フィット...", app.fitting.multi_peak_fit_current_dataset, "chart-area-line")
    page.add_command("フィット結果を表示", app.fitting.show_fit_result, "report-analytics")
    page.add_section("ピーク")
    page.add_command("ピーク検出...", app.peaks.find_peaks, "mountain")
    page.add_command("ピークにラベルを付ける", app.peaks.add_peak_labels, "tag")
    page.add_section("データ処理")
    for key in ANALYSIS_PROCESSING_KEYS:
        # ProcessingController のメソッドは、ここに挙げたキーと同じ名前
        page.add_command(tr(PROCESSING_OPERATIONS[key].title) + "...", getattr(app.processing, key),
                         ANALYSIS_PROCESSING_ICONS.get(key))
    return page


def populate_side_pages(app):
    """解析・注釈・レイアウトのページを作って左パネルに足す。メニューの QAction を使うので、メニューを作った後に呼ぶ。"""
    for key, builder in (("analysis", build_analysis_page), ("notes", build_notes_page),
                         ("layout", build_layout_page)):
        page = builder(app)
        app.left_panel.addWidget(page)
        app._left_panel_pages[key] = page


def build_notes_page(app):
    page = ActionListPage("注釈")
    page.add_section("グラフに描く")
    page.add_action(app.annotation_action, "注釈", "message-2")
    page.add_action(app.region_highlight_action, "領域ハイライト", "highlight")
    page.add_action(app.range_select_action, "範囲を除外", "select-all")
    page.add_section("表示")
    page.add_action(app.panel_labels_action, "パネルラベルを自動表示", "square-letter-a")
    return page


def build_layout_page(app):
    page = ActionListPage("レイアウト")
    page.add_section("配置")
    page.add_action(app.layout_edit_action, "レイアウト編集(自由配置のとき)", "layout-grid")
    page.add_command("サブプロットの数・並び", lambda: _open_layout_popover(app), "table")
    page.add_section("表示")
    page.add_action(app.minimap_action, "ミニマップ", "map")
    page.add_action(app.canvas_detach_action, "キャンバスを別ウィンドウに切り離す", "external-link")
    return page


def _open_layout_popover(app):
    """サブプロットの行と列は、グラフのカードのレイアウトのボタンで開くポップアップにある。それを開く。"""
    app.layout_popover.open_below(app.card_layout_button)
