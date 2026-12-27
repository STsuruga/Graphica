"""左パネルの「プラグイン」のページ。入れているプラグインの一覧と、選んだプラグインのパネルを同じ場所に出す。

一覧の中身(どのプラグインが何を足したか、起動し直すと何が変わるか)は core/plugin_catalog.py が決める。
行から呼ぶ操作は ≡ ▸ プラグイン・環境設定・≡ ▸ ヘルプ と同じもの。左の帯に固定するもの(選んだ結果は設定
plugin_rail_pins_json)と、その開き方もここで決め、帯(shell/rail.py)は並べて描くだけ。
"""
import json
import os

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from graphica.core.i18n import get_language, tr
from graphica.core.plugin_api import (
    get_loaded_plugin_records, get_plugin_search_dirs, is_safe_mode_enabled,
)
from graphica.core.plugin_catalog import DISABLED, FAILED, LOADED, NEW, build_plugin_catalog
from graphica.core.plugin_manifest import PLUGIN_API_VERSION
from graphica.core.plugin_updates import PUBLISHED_PLUGINS_URL
from graphica.gui import app_settings, motion, notify, theme
from graphica.gui.builders.common import discard_widget
from graphica.gui.shell.dataset_page import LEFT_PANEL_WIDTH
from graphica.gui.shell.icons import themed_icon
from graphica.gui.shell.plugin_icons import COLOR_STUDIO_FOLDER, letter_labels, plugin_pixmap, plugin_rail_icon
from graphica.gui.shell.rail import RailPin
from graphica.gui.widgets import ClampedLabel
from graphica.gui.widgets.clamped_label import plain_tooltip

ROW_ICON_SIZE = 22

def _shortcut_text(menu_action):
    if not menu_action.shortcut:
        return ""
    return QKeySequence(menu_action.shortcut).toString(QKeySequence.SequenceFormat.NativeText)


def _original_name(entry):
    """plugin.json の name と違う名前を出しているときの、元の名前と版。同じなら空。"""
    return f"{entry.name} {entry.version}".rstrip() if entry.title != entry.name else ""


def _join(names):
    return ", ".join(str(name) for name in names)


def feature_lines(entry):
    """「開く」ではなく、アプリのほかの場所に増えたもの(種類の欄・読み込み・書き出し・フィット)。"""
    lines = []
    for names, text in ((entry.plot_types, "プロットの種類: {names}"), (entry.fit_functions, "フィットの関数: {names}"),
                        (entry.import_extensions, "読み込めるファイル: {names}"),
                        (entry.export_formats, "書き出しの形式: {names}")):
        if names:
            lines.append(tr(text).format(names=_join(names)))
    return lines


def failure_texts(entry):
    """読み込めなかった (理由, 戻し方)。"""
    if entry.missing_modules:
        return (tr("必要な部品がありません: {names}").format(names=_join(entry.missing_modules)),
                tr("Graphica に入っていない部品を使うプラグインです。使わないなら、右クリックから無効にできます。"))
    if entry.needs_api_version is not None:
        reason = tr("この Graphica では使えない版です(プラグイン API {needed}、この Graphica は {current})。").format(
            needed=entry.needs_api_version, current=PLUGIN_API_VERSION)
        if entry.needs_newer_app:
            return reason, tr("Graphica を新しい版に更新すると使えます。")
        return reason, tr("プラグインの新しい版を入れてください。")
    return (entry.error or "",
            tr("プラグインの新しい版があれば入れてください。使わないなら、右クリックから無効にできます。"))


class PluginRow(QFrame):
    """一覧の1行: 絵、名前、「開く」、「…」。どこを押しても開き、右クリックでは「…」と同じメニューを出す。

    開くものが無い行(データ処理だけのもの、無効のものなど)は、押すと「…」のメニューを出す。
    """

    def __init__(self, page, entry, icon_label="?", parent=None):
        super().__init__(parent)
        self.setObjectName("plugin_row")
        self.setProperty("dimmed", entry.status != LOADED)
        self.entry = entry
        self._page = page
        self._pressed = False
        # 押したときに枠が残らないよう、フォーカスは Tab キーだけで持つ
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(entry.title)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: page.show_row_menu(entry, self.mapToGlobal(pos)))

        grid = QGridLayout(self)
        grid.setContentsMargins(8, 4, 4, 4)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(2)
        grid.setColumnStretch(1, 1)

        self.icon_label = QLabel()
        self.icon_label.setObjectName("plugin_row_icon")
        self.icon_label.setFixedSize(ROW_ICON_SIZE, ROW_ICON_SIZE)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setPixmap(plugin_pixmap(
            entry, icon_label, ROW_ICON_SIZE, "text_secondary" if entry.status == LOADED else "text_muted",
            self.devicePixelRatioF()))
        grid.addWidget(self.icon_label, 0, 0, Qt.AlignmentFlag.AlignVCenter)

        self.name_label = ClampedLabel(entry.title, max_lines=1)
        self.name_label.set_tooltip_note(_original_name(entry))
        self.name_label.setObjectName("plugin_row_name")
        grid.addWidget(self.name_label, 0, 1, Qt.AlignmentFlag.AlignVCenter)

        buttons = QHBoxLayout()
        buttons.setSpacing(2)
        self.open_button = None
        tooltip = page.open_tooltip(entry)
        if tooltip:
            self.open_button = QPushButton(tr("開く"))
            self.open_button.setObjectName("plugin_row_button")
            self.open_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.open_button.setToolTip(plain_tooltip(tooltip))
            self.open_button.setAccessibleName(f"{tr('開く')}: {entry.title}")
            self.open_button.clicked.connect(lambda _checked=False: page.open_plugin(entry))
            buttons.addWidget(self.open_button)
        self.more_button = _icon_button("dots", tr("ほかの操作"), size=26)
        self.more_button.setAccessibleName(f"{tr('ほかの操作')}: {entry.title}")
        self.more_button.clicked.connect(lambda _checked=False: self._show_menu())
        buttons.addWidget(self.more_button)
        grid.addLayout(buttons, 0, 2, Qt.AlignmentFlag.AlignVCenter)

        self.note_labels = []
        row = 1
        for text, kind, max_lines in page.row_notes(entry):
            label = ClampedLabel(text, max_lines=max_lines)
            label.setObjectName("plugin_row_note")
            label.setProperty("kind", kind)
            grid.addWidget(label, row, 1, 1, 2)
            self.note_labels.append(label)
            row += 1

    def _show_menu(self):
        self._page.show_row_menu(self.entry, self.more_button.mapToGlobal(self.more_button.rect().bottomLeft()))

    def activate(self):
        if self.open_button is not None:
            self._page.open_plugin(self.entry)
        else:
            self._show_menu()

    def mousePressEvent(self, event):
        self._pressed = event.button() == Qt.MouseButton.LeftButton
        event.accept()

    def mouseDoubleClickEvent(self, event):
        event.accept()  # 1回目で開いている。もう一度は開かない

    def mouseReleaseEvent(self, event):
        pressed, self._pressed = self._pressed, False
        if pressed and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activate()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and not event.isAutoRepeat():
            self.activate()
        else:
            super().keyPressEvent(event)

    def note_texts(self):
        return [label.text() for label in self.note_labels]


def _icon_button(icon_name, tooltip, size=28):
    button = QPushButton()
    button.setProperty("iconOnly", True)
    button.setProperty("ghostButton", True)
    button.setProperty("iconName", icon_name)
    theme.set_own_size(button, size, size)
    button.setIconSize(QSize(16, 16))
    button.setIcon(themed_icon(icon_name, size=16))
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class PluginPage(QWidget):
    """一覧(list_view)と、パネル(panel_view)のどちらかを出す。パネルの部品は作ったまま持ち続ける。

    shown_plugin_changed は、出しているパネルのプラグインのフォルダ名(一覧に戻したら空)。
    pins_changed は、帯に固定するもの(RailPin の list)。
    """
    shown_plugin_changed = Signal(str)
    pins_changed = Signal(list)

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.setObjectName("side_page")
        self.setFixedWidth(LEFT_PANEL_WIDTH)
        self._app = app
        self.panels = {}
        self.panel_errors = {}
        self._last_panels = {}  # フォルダ名 -> 最後に出したパネル(パネルが2つ以上のプラグインで、続きから開く)
        self._pin_state = None
        self.entries = []
        self.rows = []
        self._built = False
        self._menu = None  # 出しているメニュー(参照が無いと PySide が回収する)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.views = QStackedWidget()
        layout.addWidget(self.views)
        self.list_view = self._build_list_view()
        self.views.addWidget(self.list_view)
        self.panel_view = self._build_panel_view()
        self.views.addWidget(self.panel_view)

    def _build_list_view(self):
        view = QWidget()
        view.setObjectName("side_page")
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        head_box = QWidget()
        head_box.setFixedHeight(52)
        head = QHBoxLayout(head_box)
        head.setContentsMargins(12, 0, 12, 0)
        title = QLabel(tr("プラグイン"))
        title.setObjectName("panel_title")
        head.addWidget(title)
        head.addStretch(1)
        self.add_button = self._make_add_button()
        head.addWidget(self.add_button)
        layout.addWidget(head_box)

        self.restart_notice = QLabel(tr("変更は、Graphica を起動し直すと反映されます。"))
        self.restart_notice.setObjectName("plugin_restart_notice")
        self.restart_notice.setWordWrap(True)
        self.restart_notice.hide()
        notice_row = QVBoxLayout()
        notice_row.setContentsMargins(12, 0, 12, 0)
        notice_row.addWidget(self.restart_notice)
        layout.addLayout(notice_row)

        self.list_stack = QStackedWidget()
        layout.addWidget(self.list_stack, 1)
        self.empty = self._build_empty()
        self.list_stack.addWidget(self.empty)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("side_page_scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("side_page_body")
        self._body = QVBoxLayout(body)
        self._body.setContentsMargins(8, 4, 8, 12)
        self._body.setSpacing(2)
        self._body.addStretch(1)
        self.scroll.setWidget(body)
        self.list_stack.addWidget(self.scroll)

        foot = QFrame()
        foot.setObjectName("panel_foot")
        foot_layout = QHBoxLayout(foot)
        foot_layout.setContentsMargins(8, 4, 8, 4)
        self.update_button = QPushButton(tr("更新を確認..."))
        self.update_button.setObjectName("side_page_row")
        self.update_button.setIconSize(QSize(16, 16))
        self.update_button.setIcon(themed_icon("refresh", size=16))
        theme.set_own_size(self.update_button, height=theme.CONTROL_HEIGHT)
        self.update_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_button.clicked.connect(lambda _checked=False: self._app._on_check_plugin_updates())
        foot_layout.addWidget(self.update_button)
        layout.addWidget(foot)
        return view

    def _make_add_button(self):
        button = QPushButton(tr("追加"))
        button.setProperty("primaryButton", True)
        button.setIconSize(QSize(14, 14))
        button.setIcon(themed_icon("plus", size=14, token="on_accent"))
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False, b=button: self._popup(
            self.build_add_menu(), b.mapToGlobal(b.rect().bottomLeft())))
        return button

    def _build_empty(self):
        empty = QWidget()
        layout = QVBoxLayout(empty)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)
        self.empty_message = QLabel()
        self.empty_message.setObjectName("side_page_note")
        self.empty_message.setWordWrap(True)
        layout.addWidget(self.empty_message)
        self.empty_add_button = self._make_add_button()
        layout.addWidget(self.empty_add_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        return empty

    def _build_panel_view(self):
        view = QWidget()
        view.setObjectName("side_page")
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        head_box = QWidget()
        head_box.setFixedHeight(52)
        head = QHBoxLayout(head_box)
        head.setContentsMargins(8, 0, 12, 0)
        head.setSpacing(8)
        self.back_button = _icon_button("arrow-left", tr("プラグインの一覧に戻る"))
        self.back_button.clicked.connect(lambda _checked=False: self.show_list())
        head.addWidget(self.back_button)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.addStretch(1)
        self.panel_plugin_label = ClampedLabel(max_lines=1)
        self.panel_plugin_label.setObjectName("panel_title")
        titles.addWidget(self.panel_plugin_label)
        self.panel_name_label = ClampedLabel(max_lines=1)
        self.panel_name_label.setObjectName("plugin_row_note")
        titles.addWidget(self.panel_name_label)
        titles.addStretch(1)
        head.addLayout(titles, 1)
        layout.addWidget(head_box)
        self.panel_stack = QStackedWidget()
        layout.addWidget(self.panel_stack, 1)
        return view

    # --- パネル ---

    def add_panel(self, name, widget):
        self.panels[name] = widget
        self.panel_stack.addWidget(widget)

    def add_panel_error(self, name, error):
        """このタブで作れなかったパネル(行に理由を出す)。"""
        self.panel_errors[name] = str(error)

    def show_panel(self, name):
        widget = self.panels.get(name)
        if widget is None:
            return
        self.refresh()
        entry = next((e for e in self.entries if any(p.name == name for p in e.panels)), None)
        plugin_name = entry.title if entry is not None else name
        self.panel_plugin_label.setText(plugin_name)
        self.panel_plugin_label.set_tooltip_note(_original_name(entry) if entry is not None else "")
        self.panel_name_label.setText(name)
        self.panel_name_label.setVisible(name != plugin_name)
        self.panel_stack.setCurrentWidget(widget)
        self._switch_view(self.panel_view)
        if entry is not None:
            self._last_panels[entry.folder] = name
        self.shown_plugin_changed.emit(entry.folder if entry is not None else "")

    def show_list(self):
        self.refresh()
        self._switch_view(self.list_view)
        self.shown_plugin_changed.emit("")

    def _switch_view(self, view):
        if self.views.currentWidget() is view:
            return
        before = motion.grab(self.views)
        self.views.setCurrentWidget(view)
        motion.crossfade(self.views, before)

    # --- 一覧 ---

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()  # 環境設定やほかのタブで変えた分も、見せるときに拾う

    def refresh(self, force=False):
        """一覧を今の状態に合わせる。変わっていなければ何もしない(スクロールの位置もそのまま)。"""
        entries = self._catalog()
        if self._built and not force and entries == self.entries:
            return
        self._built = True
        self.entries = entries
        position = self.scroll.verticalScrollBar().value()
        while self._body.count() > 1:  # 最後は伸びる余白
            discard_widget(self._body.takeAt(0).widget())
        self.rows = []
        self._labels = self._icon_labels(entries)
        self._add_rows(None, [e for e in entries if e.status == LOADED])
        self._add_rows("次の起動から使えるもの", [e for e in entries if e.status == NEW and not e.disabled_next])
        self._add_rows("無効・読み込めないもの", [e for e in entries if e.status in (FAILED, DISABLED)
                                      or (e.status == NEW and e.disabled_next)])
        self.restart_notice.setVisible(any(e.pending for e in entries))
        if is_safe_mode_enabled():
            self.empty_message.setText(tr("セーフモードで起動しているので、プラグインを読み込んでいません。普通に起動し直すと使えます。"))
        else:
            self.empty_message.setText(tr("プラグインは入っていません。プラグインを入れると、測定データの読み込みや専用の画面などを増やせます。"))
        self.list_stack.setCurrentWidget(self.scroll if entries else self.empty)
        # 見出しの「追加」と二重に出さない
        self.add_button.setVisible(bool(entries))
        self._body.activate()
        self.scroll.verticalScrollBar().setValue(position)

    def _catalog(self):
        return build_plugin_catalog(self._app.plugin_api, get_loaded_plugin_records(), get_plugin_search_dirs(),
                                    app_settings.disabled_plugin_names(self._app.settings), get_language())

    @staticmethod
    def _icon_labels(entries):
        return dict(zip((e.folder for e in entries), letter_labels([e.title for e in entries]), strict=True))

    def plot_type_pixmap(self, type_name, size, token):
        """種類を足したプラグインの絵(「種別」のコンボ用)。見つからなければ None。"""
        entries = self._catalog()
        entry = next((e for e in entries if type_name in e.plot_types), None)
        if entry is None:
            return None
        return plugin_pixmap(entry, self._icon_labels(entries)[entry.folder], size, token)

    def _add_rows(self, title, entries):
        if not entries:
            return
        if title is not None:
            label = QLabel(tr(title))
            label.setObjectName("side_page_section")
            self._body.insertWidget(self._body.count() - 1, label)
        for entry in entries:
            row = PluginRow(self, entry, self._labels[entry.folder])
            self._body.insertWidget(self._body.count() - 1, row)
            self.rows.append(row)

    def refresh_icons(self):
        for button in (self.add_button, self.empty_add_button):
            button.setIcon(themed_icon("plus", size=14, token="on_accent"))
        self.update_button.setIcon(themed_icon("refresh", size=16))
        self.back_button.setIcon(themed_icon("arrow-left", size=16))
        if self._built:
            self.refresh(force=True)
        self.refresh_pins(force=True)

    # --- 開く ---

    def _panel_name(self, entry):
        """そのプラグインで開くパネル(最後に出したもの、無ければこのタブで作れた最初のもの)。"""
        names = [panel.name for panel in entry.panels if panel.name in self.panels]
        last = self._last_panels.get(entry.folder)
        return last if last in names else names[0] if names else None

    def open_tooltip(self, entry):
        """「開く」で開くものの名前(キーも)。開くものが無ければ空。"""
        if entry.status != LOADED:
            return ""  # 読み込みの途中で失敗したもの。登録できた分は「…」から使える
        name = self._panel_name(entry)
        if name is not None:
            return name
        if not entry.menu_actions:
            return ""
        first = entry.menu_actions[0]
        text, shortcut = first.text.replace("&", ""), _shortcut_text(first)
        return f"{text} ({shortcut})" if shortcut else text

    def open_plugin(self, entry):
        """パネルがあればパネル、無ければ最初のメニュー項目。帯の固定・一覧の行・「開く」のどれからも同じものが開く。"""
        name = self._panel_name(entry)
        if name is not None:
            self._app.show_plugin_panel(name)
        elif entry.menu_actions:
            self._app._run_plugin_menu_action(entry.menu_actions[0])

    # --- 帯に固定する ---

    def _can_pin(self, entry):
        return bool(self.open_tooltip(entry))

    def is_pinned(self, entry):
        """利用者が選んでいなければ、パネルを持つものだけ固定する。"""
        return self._can_pin(entry) and _pin_choices(self._app.settings).get(
            entry.folder, self._panel_name(entry) is not None)

    def pin_installed_plugins_once(self):
        """帯ができた版の最初の起動で1回だけ、入っているプラグインを(パネルの無いものも)全部帯に出す。

        利用者が選んだものは変えない。読み込んでいない起動(セーフモード)や1つも読めなかった起動では、次に持ち越す。
        """
        settings = self._app.settings
        records = get_loaded_plugin_records()
        if records is None or app_settings.PLUGIN_RAIL_FIRST_PINS_DONE.read(settings):
            return
        enabled = [r for r in records if not r["disabled"]]
        if enabled and all(r["error"] for r in enabled):
            return
        choices = _pin_choices(settings)
        added = {e.folder: True for e in self._catalog() if self._can_pin(e) and e.folder not in choices}
        if added:
            _write_pin_choices(settings, {**choices, **added})
        app_settings.PLUGIN_RAIL_FIRST_PINS_DONE.write(settings, True)

    def set_pinned(self, entry, pinned):
        _write_pin_choices(self._app.settings, {**_pin_choices(self._app.settings), entry.folder: pinned})
        for page in _plugin_pages():
            page.refresh_pins()

    def refresh_pins(self, force=False):
        """帯の固定を今の状態に合わせる。変わっていなければ何もしない。"""
        entries = self._catalog()
        labels = self._icon_labels(entries)
        pinned = [e for e in entries if self.is_pinned(e)]
        state = [(e.folder, e.title, self.open_tooltip(e), e.icon_path) for e in pinned]
        if state == self._pin_state and not force:
            return
        self._pin_state = state
        self.pins_changed.emit([RailPin(
            e.folder, plugin_rail_icon(e, labels[e.folder], ratio=self.devicePixelRatioF()),
            plain_tooltip(self._pin_tooltip(e)), e.title, self._panel_name(e) is not None) for e in pinned])

    def _pin_tooltip(self, entry):
        shortcut = _shortcut_text(entry.menu_actions[0]) if entry.menu_actions else ""
        return f"{entry.title} ({shortcut})" if shortcut and self._panel_name(entry) is None else entry.title

    def open_folder_plugin(self, folder):
        """帯の固定や、ほかの画面のボタンから開く。使えなければ何もしない。"""
        entry = next((e for e in self._catalog() if e.folder == folder), None)
        if entry is not None and self._can_pin(entry):
            self.open_plugin(entry)

    def has_panel(self, folder):
        return any(p.plugin_name == folder and p.name in self.panels for p in self._app.plugin_api.get_panels())

    def show_pin_menu(self, folder, position):
        """帯の右クリック。固定したものはその行と同じメニュー、「プラグイン」のボタン(folder が空)は出すものの選択。"""
        entry = next((e for e in self._catalog() if e.folder == folder), None)
        self._popup(self.build_row_menu(entry) if entry is not None else self.build_pin_menu(), position)

    def build_pin_menu(self):
        menu = self._new_menu()
        entries = [e for e in self._catalog() if self._can_pin(e)]
        menu.addAction(tr("帯に出すプラグイン") if entries else tr("帯に出せるプラグインはありません")).setEnabled(False)
        for entry in entries:
            action = menu.addAction(entry.title.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(self.is_pinned(entry))
            action.triggered.connect(lambda checked, e=entry: self.set_pinned(e, checked))
        return menu

    # --- 行 ---

    def row_notes(self, entry):
        """名前の下に出す (文, 種類, 行数の上限)。種類は "" / "warning" / "pending"。"""
        notes = []
        if entry.status == FAILED:
            reason, advice = failure_texts(entry)
            notes += [(reason, "warning", 4), (advice, "", 4)]
        elif entry.status == DISABLED or (entry.status == NEW and entry.disabled_next):
            if entry.disabled_next:
                notes.append((tr("無効にしています。右クリックから有効に戻せます。"), "", 3))
        for panel in entry.panels:
            if panel.name in self.panel_errors:
                notes.append((tr("パネル「{name}」を作れませんでした: {error}").format(
                    name=panel.name, error=self.panel_errors[panel.name]), "warning", 3))
        if entry.registration_errors:
            notes.append((tr("追加できなかった機能があります: {error}").format(
                error=_join(e.message for e in entry.registration_errors)), "warning", 3))
        if entry.pending:
            notes.append((self._pending_text(entry), "pending", 2))
        return notes

    def _pending_text(self, entry):
        if entry.disabled_next:
            return tr("次の起動から無効になります。")
        if entry.status in (DISABLED, NEW):
            return tr("次の起動から使えます。")
        if entry.next_version and entry.next_version != entry.version:
            return tr("版 {version} は、次の起動から使われます。").format(version=entry.next_version)
        return tr("入れ直した分は、次の起動から使われます。")

    # --- メニュー ---

    def _popup(self, menu, position):
        # exec() だと閉じるまで戻らず、その間に一覧が作り直されることがある
        menu.popup(position)

    def _new_menu(self):
        if self._menu is not None:
            self._menu.deleteLater()
        self._menu = QMenu(self)
        self._menu.setObjectName("plugin_menu")
        self._menu.keep = []  # サブメニュー(参照が無いと PySide が回収することがある)
        return self._menu

    def build_add_menu(self):
        menu = self._new_menu()
        menu.addAction(tr("zip ファイルを選ぶ...")).triggered.connect(lambda _checked=False: self._install_zip())
        menu.addAction(tr("公開中のプラグインを見る")).triggered.connect(
            lambda _checked=False: self._open_published_page())
        return menu

    def show_row_menu(self, entry, position):
        self._popup(self.build_row_menu(entry), position)

    def build_row_menu(self, entry):
        """そのプラグインが足したもの全部と、プラグイン自体の操作。"""
        menu = self._new_menu()

        def add(target, text, slot, shortcut=""):
            action = target.addAction(f"{text}\t{shortcut}" if shortcut else text)
            action.triggered.connect(lambda _checked=False: slot())

        def plain(text):
            return str(text).replace("&", "&&")

        app = self._app
        for menu_action in entry.menu_actions:
            # 文字はメニューバーと同じく、プラグインが付けたまま(& の指定も同じ意味)。キーの登録はメニューバーの側だけ
            add(menu, menu_action.text, lambda ma=menu_action: app._run_plugin_menu_action(ma),
                _shortcut_text(menu_action))
        for panel in entry.panels:
            if panel.name in self.panels:
                add(menu, tr("パネル「{name}」を表示").format(name=plain(panel.name)),
                    lambda name=panel.name: app.show_plugin_panel(name))
        if entry.processors:
            submenu = menu.addMenu(tr("データ処理"))
            menu.keep += [submenu, submenu.menuAction()]
            for processor in entry.processors:
                add(submenu, plain(processor.name), lambda p=processor: app.plugin_runs.run_processor(p))
        if entry.analyzers:
            submenu = menu.addMenu(tr("解析"))
            menu.keep += [submenu, submenu.menuAction()]
            for analyzer in entry.analyzers:
                add(submenu, plain(analyzer.name), lambda a=analyzer: app.plugin_runs.run_analyzer(a))
        features = feature_lines(entry)
        if features:
            menu.addSeparator()
            for line in features:
                line = self.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, 360)
                menu.addAction(plain(line)).setEnabled(False)

        menu.addSeparator()
        if self._can_pin(entry):
            pinned = self.is_pinned(entry)
            add(menu, tr("帯から外す") if pinned else tr("帯に固定する"), lambda: self.set_pinned(entry, not pinned))
        if entry.directory:
            add(menu, tr("フォルダを開く"), lambda: self._open_folder(entry.directory))
            if entry.disabled_next:
                add(menu, tr("有効にする"), lambda: self.set_disabled(entry, False))
            elif entry.status != NEW:
                add(menu, tr("無効にする"), lambda: self.set_disabled(entry, True))
        return menu

    # --- 操作 ---

    def _install_zip(self):
        from graphica.gui.plugin_install_flow import choose_and_install_zip
        if choose_and_install_zip(self._app) is not None:
            refresh_visible_plugin_pages()

    def set_disabled(self, entry, disabled):
        """環境設定の「プラグイン」タブのチェックと同じ設定を変える(次の起動から効く)。"""
        names = app_settings.disabled_plugin_names(self._app.settings)
        names = names | {entry.folder} if disabled else names - {entry.folder}
        app_settings.DISABLED_PLUGINS.write(self._app.settings, sorted(names))
        refresh_visible_plugin_pages()

    def _open_published_page(self):
        if not QDesktopServices.openUrl(QUrl(PUBLISHED_PLUGINS_URL)):
            notify.warning(self._app, tr("プラグイン"),
                           tr("ブラウザを開けませんでした。次のページを開いてください。") + f"\n\n{PUBLISHED_PLUGINS_URL}")

    def _open_folder(self, directory):
        if not os.path.isdir(directory) or not QDesktopServices.openUrl(QUrl.fromLocalFile(directory)):
            notify.warning(self._app, tr("プラグイン"), tr("フォルダを開けませんでした。") + f"\n\n{directory}")


def add_color_studio_button(app):
    """「プロパティ」の色の欄に、カラースタジオのパネルを開くボタンを足す(入っていて有効なときだけ)。"""
    if not app.plugin_page.has_panel(COLOR_STUDIO_FOLDER):
        return
    app.color_studio_button = _icon_button("palette", tr("カラースタジオを開く"), size=24)
    app.color_studio_button.clicked.connect(
        lambda _checked=False: app.plugin_page.open_folder_plugin(COLOR_STUDIO_FOLDER))
    app._field_icon_buttons[app.color_studio_button] = "palette"  # テーマを替えたときに絵を作り直す
    app.color_picker_widget.add_side_button(app.color_studio_button)


def _pin_choices(settings):
    """帯に出すかどうかを利用者が選んだもの {フォルダ名: bool}。壊れた設定は無かったことにする。"""
    try:
        choices = json.loads(app_settings.PLUGIN_RAIL_PINS.read(settings) or "{}")
    except (TypeError, ValueError):
        return {}
    return {k: v for k, v in choices.items() if isinstance(v, bool)} if isinstance(choices, dict) else {}


def _write_pin_choices(settings, choices):
    app_settings.PLUGIN_RAIL_PINS.write(settings, json.dumps(choices, ensure_ascii=False))


def _plugin_pages():
    return [page for window in QApplication.topLevelWidgets() for page in window.findChildren(PluginPage)]


def refresh_visible_plugin_pages():
    """入れた・更新した・無効にした後に、見えている一覧(ほかのタブの分も)を直す。見えていないものは、見せるときに直る。"""
    for page in _plugin_pages():
        if page.isVisible():
            page.refresh()
