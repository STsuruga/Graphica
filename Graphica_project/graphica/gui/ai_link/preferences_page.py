"""環境設定の「AI 連携」のタブ。値の入力と表示だけで、保存は環境設定を開いた側が行う。"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel,
                               QPlainTextEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget)

from graphica.ai.registration import AI_CLIENTS
from graphica.core.i18n import tr
from graphica.gui import app_settings


def _hint(text):
    label = QLabel(text)
    label.setProperty("hint", True)
    label.setWordWrap(True)
    return label


class AiPreferencesPage(QWidget):
    def __init__(self, enabled=False, scope=app_settings.AI_SCOPE_OVERVIEW, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)

        link_group = QGroupBox(tr("AI 連携"))
        link_layout = QVBoxLayout(link_group)
        self.enabled_checkbox = QCheckBox(tr("AI のアプリからの操作を受け付ける"))
        self.enabled_checkbox.setChecked(bool(enabled))
        link_layout.addWidget(self.enabled_checkbox)
        link_layout.addWidget(_hint(tr(
            "Claude などの AI に言葉で頼んで、開いているグラフの見た目を変えられます。つながるのはこの PC の中だけです。"
            "AI の変更は「元に戻す」で戻せます。")))
        layout.addWidget(link_group)

        scope_group = QGroupBox(tr("AI に見せる範囲"))
        scope_layout = QVBoxLayout(scope_group)
        self.overview_radio = QRadioButton(tr("概要だけ"))
        self.image_radio = QRadioButton(tr("グラフの画像まで"))
        self._scope_buttons = QButtonGroup(self)
        for button, text in (
                (self.overview_radio, tr("データと列の名前、点の数、最小と最大、見た目の設定を見せます。"
                                         "AI がグラフの画像を求めたときは、そのつど確認します。")),
                (self.image_radio, tr("グラフの画像も、確認なしで見せます。"))):
            self._scope_buttons.addButton(button)
            scope_layout.addWidget(button)
            scope_layout.addWidget(_hint(text))
        (self.image_radio if scope == app_settings.AI_SCOPE_IMAGE else self.overview_radio).setChecked(True)
        scope_layout.addWidget(_hint(tr(
            "※ AI に見せた内容は、その AI の会社のサーバーに送られます。ファイルを読める AI(Claude Code など)は、"
            "この設定に関係なく、元のデータファイルを直接開けます。")))
        layout.addWidget(scope_group)

        register_group = QGroupBox(tr("AI のアプリへの登録"))
        register_layout = QVBoxLayout(register_group)
        row = QHBoxLayout()
        self.client_combo = QComboBox()
        for client in AI_CLIENTS:
            self.client_combo.addItem(tr(client.name), client.key)
        self.copy_button = QPushButton(tr("コピー"))
        self.copy_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.copy_button.clicked.connect(self._on_copy)
        row.addWidget(self.client_combo, 1)
        row.addWidget(self.copy_button)
        register_layout.addLayout(row)
        self.registration_text = QPlainTextEdit()
        self.registration_text.setReadOnly(True)
        self.registration_text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.registration_text.setFixedHeight(120)
        register_layout.addWidget(self.registration_text)
        self.registration_hint = _hint("")
        register_layout.addWidget(self.registration_hint)
        layout.addWidget(register_group)
        layout.addStretch()

        self.client_combo.currentIndexChanged.connect(self._show_client)
        self._show_client()

    def _show_client(self, *_args):
        client = AI_CLIENTS[self.client_combo.currentIndex()]
        self.registration_text.setPlainText(client.text())
        self.registration_hint.setText(tr(client.hint))
        self.copy_button.setText(tr("コピー"))

    def _on_copy(self):
        QApplication.clipboard().setText(self.registration_text.toPlainText())
        self.copy_button.setText(tr("コピーしました"))

    def is_enabled(self):
        return self.enabled_checkbox.isChecked()

    def scope(self):
        return app_settings.AI_SCOPE_IMAGE if self.image_radio.isChecked() else app_settings.AI_SCOPE_OVERVIEW
