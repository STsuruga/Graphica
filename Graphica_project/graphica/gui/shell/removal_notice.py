"""一覧から消した直後に、画面の下に出す「…を削除しました [元に戻す]」。

戻すのは Undo の履歴だけ。ボタンが効くのはその削除が履歴の一番上にある間で、ほかの操作・Undo・別のプロジェクトを
開く・タブを替えるなどのどれかがあれば、知らせごと消す(押したときに違う操作を戻さないため)。
"""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton

from graphica.core.i18n import tr
from graphica.gui.widgets.bottom_notice import BottomNotice
from graphica.gui.widgets.elided_label import ElidedLabel


class RemovalNotice(BottomNotice):
    MAX_WIDTH = 560

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("removal_notice")
        self.label = ElidedLabel(parent=self)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.undo_button = QPushButton(tr("元に戻す"), self)
        # 打鍵の途中に出ても、入力先を奪わない
        self.undo_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(12)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.undo_button)

    def size_in(self, room):
        return super().size_in(min(room, self.MAX_WIDTH))


class RemovalAnnouncer(QObject):
    """1つのタブの知らせ。出すのは announce()、消すのは履歴とタブの変化を見て自分で決める。"""

    def __init__(self, app):
        super().__init__(app)
        self._app = app
        self._notice = None
        self._command = None
        app.undo_stack.indexChanged.connect(self._on_history_changed)
        # ファイルの読み込みやフォルダの移動は履歴に載らない。その後で削除を戻すと、データセットの並びが食い違う
        list_model = app.ui.dataset_list_widget.model()
        list_model.rowsInserted.connect(self.dismiss)
        list_model.rowsRemoved.connect(self.dismiss)
        app.installEventFilter(self)

    def announce(self, text):
        """直前に履歴へ積んだ削除を知らせる。"""
        if self._notice is None:
            self._notice = RemovalNotice(self._app.window())
            self._notice.undo_button.clicked.connect(self._undo)
            # 知らせはウィンドウの子なので、タブを閉じただけでは消えない
            self.destroyed.connect(self._notice.deleteLater)
        self._command = self._latest_command()
        self._notice.label.setText(text)
        self._notice.show_notice()

    def dismiss(self, *_args):
        self._command = None
        if self._notice is not None:
            self._notice.hide()

    def _latest_command(self):
        stack = self._app.undo_stack
        return stack.command(stack.index() - 1) if stack.index() > 0 else None

    def _is_latest(self):
        return self._command is not None and self._latest_command() is self._command

    def _on_history_changed(self, _index):
        if not self._is_latest():
            self.dismiss()

    def _undo(self):
        latest = self._is_latest()
        self.dismiss()
        if latest:
            self._app.undo_stack.undo()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Hide and not event.spontaneous():
            self.dismiss()
        return False
