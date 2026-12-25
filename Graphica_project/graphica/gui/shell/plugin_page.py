"""左パネルの「プラグイン」のページ。入れているプラグインの一覧と、選んだプラグインのパネルを同じ場所に出す。

一覧の中身(どのプラグインが何を足したか、起動し直すと何が変わるか)は core/plugin_catalog.py が決める。
行から呼ぶ操作は ≡ ▸ プラグイン・環境設定・≡ ▸ ヘルプ と同じもの。
"""
import logging
import os

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QImageReader, QKeySequence, QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from graphica.core.i18n import get_language, tr
from graphica.core.plugin_api import (
    get_loaded_plugin_records, get_plugin_search_dirs, is_safe_mode_enabled,
)
from graphica.core.plugin_catalog import DISABLED, FAILED, LOADED, NEW, build_plugin_catalog
from graphica.core.plugin_manifest import PLUGIN_API_VERSION
from graphica.core.plugin_updates import PUBLISHED_PLUGINS_URL, is_https_url
from graphica.gui import app_settings, motion, notify
from graphica.gui.builders.common import discard_widget
from graphica.gui.shell.dataset_page import LEFT_PANEL_WIDTH
from graphica.gui.shell.icons import themed_icon
from graphica.gui.widgets import ClampedLabel
from graphica.gui.widgets.clamped_label import plain_tooltip

logger = logging.getLogger(__name__)

ICON_SIZE = 28
MAX_ICON_BYTES = 1024 * 1024
MAX_ICON_PIXELS = 2048
_ICON_FORMATS = {".png": b"png", ".jpg": b"jpeg", ".jpeg": b"jpeg"}


def load_plugin_icon(path, size=ICON_SIZE, ratio=1.0):
    """プラグインの絵。読めない・大きすぎるときは None(共通の絵を使う)。

    展開する前に、ファイルの大きさと画素数を確かめる(小さなファイルでも、展開すると巨大になる画像がある)。
    形式は拡張子で決め、中身からは推測させない(中身が SVG などの別の形式のものを読まない)。
    """
    try:
        if not path or not 0 < os.path.getsize(path) <= MAX_ICON_BYTES:
            return None
    except OSError:
        return None
    reader = QImageReader()
    reader.setAutoDetectImageFormat(False)
    reader.setFormat(_ICON_FORMATS.get(os.path.splitext(path)[1].lower(), b"png"))
    reader.setFileName(path)
    full = reader.size()
    if not full.isValid() or max(full.width(), full.height()) > MAX_ICON_PIXELS:
        return None
    pixels = round(size * ratio)
    reader.setScaledSize(full.scaled(pixels, pixels, Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1)))
    image = reader.read()
    if image.isNull():
        logger.info("プラグインの絵を読めません: %s (%s)", path, reader.errorString())
        return None
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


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
    """一覧の1行: 絵、名前、説明、「開く」、「…」。右クリックでも「…」と同じメニューを出す。"""

    def __init__(self, page, entry, parent=None):
        super().__init__(parent)
        self.setObjectName("plugin_row")
        self.setProperty("dimmed", entry.status != LOADED)
        self.entry = entry
        self._page = page
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: page.show_row_menu(entry, self.mapToGlobal(pos)))

        grid = QGridLayout(self)
        grid.setContentsMargins(6, 7, 4, 7)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(2)
        grid.setColumnStretch(1, 1)

        self.icon_label = QLabel()
        self.icon_label.setObjectName("plugin_row_icon")
        self.icon_label.setFixedSize(ICON_SIZE, ICON_SIZE)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._set_icon()
        grid.addWidget(self.icon_label, 0, 0, 2, 1, Qt.AlignmentFlag.AlignTop)

        self.name_label = ClampedLabel(entry.title, max_lines=2)
        self.name_label.set_tooltip_note(_original_name(entry))
        self.name_label.setObjectName("plugin_row_name")
        grid.addWidget(self.name_label, 0, 1, Qt.AlignmentFlag.AlignVCenter)

        buttons = QHBoxLayout()
        buttons.setSpacing(2)
        self.open_button = None
        primary = page.primary_action(entry)
        if primary is not None:
            text, slot, tooltip = primary
            self.open_button = QPushButton(text)
            self.open_button.setObjectName("plugin_row_button")
            self.open_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.open_button.setToolTip(plain_tooltip(tooltip))
            self.open_button.setAccessibleName(f"{text}: {entry.title}")
            self.open_button.clicked.connect(lambda _checked=False: slot())
            buttons.addWidget(self.open_button)
        self.more_button = _icon_button("dots", tr("ほかの操作"), size=26)
        self.more_button.setAccessibleName(f"{tr('ほかの操作')}: {entry.title}")
        self.more_button.clicked.connect(lambda _checked=False: page.show_row_menu(
            entry, self.more_button.mapToGlobal(self.more_button.rect().bottomLeft())))
        buttons.addWidget(self.more_button)
        grid.addLayout(buttons, 0, 2, Qt.AlignmentFlag.AlignTop)

        self.note_labels = []
        row = 1
        for text, kind, max_lines in page.row_notes(entry):
            label = ClampedLabel(text, max_lines=max_lines)
            label.setObjectName("plugin_row_note")
            label.setProperty("kind", kind)
            grid.addWidget(label, row, 1, 1, 2)
            self.note_labels.append(label)
            row += 1

    def _set_icon(self):
        pixmap = load_plugin_icon(self.entry.icon_path, ratio=self.devicePixelRatioF())
        self.has_own_icon = pixmap is not None
        if pixmap is None:
            token = "text_secondary" if self.entry.status == LOADED else "text_muted"
            pixmap = themed_icon("puzzle", size=18, token=token).pixmap(QSize(18, 18))
        self.icon_label.setPixmap(pixmap)

    def note_texts(self):
        return [label.text() for label in self.note_labels]


def _icon_button(icon_name, tooltip, size=28):
    button = QPushButton()
    button.setProperty("iconOnly", True)
    button.setProperty("ghostButton", True)
    button.setProperty("iconName", icon_name)
    button.setFixedSize(size, size)
    button.setIconSize(QSize(16, 16))
    button.setIcon(themed_icon(icon_name, size=16))
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class PluginPage(QWidget):
    """一覧(list_view)と、パネル(panel_view)のどちらかを出す。パネルの部品は作ったまま持ち続ける。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.setObjectName("side_page")
        self.setFixedWidth(LEFT_PANEL_WIDTH)
        self._app = app
        self.panels = {}
        self.panel_errors = {}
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
        head.setContentsMargins(14, 0, 10, 0)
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
        foot_layout.setContentsMargins(8, 6, 8, 6)
        self.update_button = QPushButton(tr("更新を確認..."))
        self.update_button.setObjectName("side_page_row")
        self.update_button.setIconSize(QSize(16, 16))
        self.update_button.setIcon(themed_icon("refresh", size=16))
        self.update_button.setFixedHeight(32)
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
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(10)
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
        head.setContentsMargins(8, 0, 10, 0)
        head.setSpacing(6)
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

    def show_list(self):
        self.refresh()
        self._switch_view(self.list_view)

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
        entries = build_plugin_catalog(self._app.plugin_api, get_loaded_plugin_records(), get_plugin_search_dirs(),
                                       app_settings.disabled_plugin_names(self._app.settings), get_language())
        if self._built and not force and entries == self.entries:
            return
        self._built = True
        self.entries = entries
        position = self.scroll.verticalScrollBar().value()
        while self._body.count() > 1:  # 最後は伸びる余白
            discard_widget(self._body.takeAt(0).widget())
        self.rows = []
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

    def _add_rows(self, title, entries):
        if not entries:
            return
        if title is not None:
            label = QLabel(tr(title))
            label.setObjectName("side_page_section")
            self._body.insertWidget(self._body.count() - 1, label)
        for entry in entries:
            row = PluginRow(self, entry)
            self._body.insertWidget(self._body.count() - 1, row)
            self.rows.append(row)

    def refresh_icons(self):
        for button in (self.add_button, self.empty_add_button):
            button.setIcon(themed_icon("plus", size=14, token="on_accent"))
        self.update_button.setIcon(themed_icon("refresh", size=16))
        self.back_button.setIcon(themed_icon("arrow-left", size=16))
        if self._built:
            self.refresh(force=True)

    def primary_action(self, entry):
        """行のボタンの (文字, 押したときの動き, ツールチップ)。開くものが無ければ None。"""
        if entry.status != LOADED:
            return None  # 読み込みの途中で失敗したもの。登録できた分は「…」から使える
        if entry.menu_actions:
            first = entry.menu_actions[0]
            tooltip = first.text.replace("&", "")
            shortcut = _shortcut_text(first)
            return (tr("開く"), lambda: self._app._run_plugin_menu_action(first),
                    f"{tooltip} ({shortcut})" if shortcut else tooltip)
        name = next((panel.name for panel in entry.panels if panel.name in self.panels), None)
        return None if name is None else (tr("表示"), lambda: self.show_panel(name), name)

    def row_notes(self, entry):
        """名前の下に出す (文, 種類, 行数の上限)。種類は "" / "warning" / "pending"。"""
        notes = []
        if entry.status == FAILED:
            reason, advice = failure_texts(entry)
            notes += [(reason, "warning", 4), (advice, "", 4)]
        elif entry.status == DISABLED or (entry.status == NEW and entry.disabled_next):
            if entry.disabled_next:
                notes.append((tr("無効にしています。右クリックから有効に戻せます。"), "", 3))
        elif entry.description:
            notes.append((entry.description, "", 1))
        if entry.status == LOADED:
            shortcut = _shortcut_text(entry.menu_actions[0]) if entry.menu_actions else ""
            if shortcut:
                notes.append((shortcut, "", 1))
            if self.primary_action(entry) is None:
                notes += self._feature_notes(entry)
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

    def _feature_notes(self, entry):
        lines = feature_lines(entry)
        if entry.processors or entry.analyzers:
            names = _join([p.name for p in entry.processors] + [a.name for a in entry.analyzers])
            lines.insert(0, tr("「…」から使えます: {names}").format(names=names))
        return [(line, "", 2) for line in lines]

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
            lambda _checked=False: self._open_url(PUBLISHED_PLUGINS_URL))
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
                    lambda name=panel.name: self.show_panel(name))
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
        if entry.page_url:
            add(menu, tr("紹介ページを開く"), lambda: self._open_url(entry.page_url))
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

    def _open_url(self, url):
        if is_https_url(url) and not QDesktopServices.openUrl(QUrl(url)):
            notify.warning(self._app, tr("プラグイン"), tr("ブラウザを開けませんでした。次のページを開いてください。") + f"\n\n{url}")

    def _open_folder(self, directory):
        if not os.path.isdir(directory) or not QDesktopServices.openUrl(QUrl.fromLocalFile(directory)):
            notify.warning(self._app, tr("プラグイン"), tr("フォルダを開けませんでした。") + f"\n\n{directory}")


def refresh_visible_plugin_pages():
    """入れた・更新した・無効にした後に、見えている一覧(ほかのタブの分も)を直す。見えていないものは、見せるときに直る。"""
    for window in QApplication.topLevelWidgets():
        for page in window.findChildren(PluginPage):
            if page.isVisible():
                page.refresh()
