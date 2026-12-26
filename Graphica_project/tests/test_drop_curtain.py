"""ファイルを窓に重ねたときの幕(gui/drop_curtain.py)のテスト。

ドラッグの知らせは OS と同じ入口(QWindow)に送り、Qt の振り分けも通す。
"""
import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from graphica.gui import app_settings, data_import_flow
from graphica.gui.drop_curtain import describe_drop
from graphica.gui.main_app_window import MainAppWindow

DATA = (".csv", ".txt", ".xlsx")
CENTER = QPoint(600, 400)


@pytest.mark.parametrize("names,accepted,title,detail,files,note", [
    (["測定1.csv"], True, "ここに落として読み込む", "今のグラフにデータを足します", "測定1.csv", ""),
    (["測定1.csv", "b.CSV", "c.xlsx"], True, "ここに落として読み込む", "今のグラフにデータを足します",
     "測定1.csv ほか2件", ""),
    (["a.gra"], True, "ここに落としてプロジェクトを開く", "このタブで開きます", "a.gra", ""),
    (["a.graphica"], True, "ここに落としてプロジェクトを開く", "このタブで開きます", "a.graphica", ""),
    (["d.csv", "a.gra"], True, "ここに落としてプロジェクトを開く", "このタブで開き、データをそのグラフに足します",
     "a.gra ほか1件", ""),
    (["a.gra", "b.gra"], True, "ここに落としてプロジェクトを開く", "このタブで開きます", "a.gra",
     "開けるプロジェクトは1つです。「a.gra」だけを開きます"),
    (["x.pdf", "d.csv"], True, "ここに落として読み込む", "今のグラフにデータを足します", "d.csv",
     "読み込めないファイル 1件は飛ばします"),
    (["x.pdf"], False, "このファイルは読み込めません", "読み込める種類: csv txt xlsx gra graphica", "x.pdf", ""),
    (["old.pkl"], False, "このファイルは読み込めません", "読み込める種類: csv txt xlsx gra graphica", "old.pkl", ""),
])
def test_describe_drop(names, accepted, title, detail, files, note):
    assert describe_drop([f"C:/data/{name}" for name in names], DATA) == (accepted, title, detail, files, note)


def test_describe_drop_folder(tmp_path):
    message = describe_drop([str(tmp_path)], DATA)
    assert not message.accepted
    assert message.title == "フォルダは読み込めません"
    assert message.files == tmp_path.name


@pytest.fixture
def window(qapp):
    settings = app_settings.open_settings()
    app_settings.HAS_SHOWN_WELCOME.write(settings, True)
    settings.sync()
    window = MainAppWindow()
    window.resize(1200, 800)
    window.show()
    qapp.processEvents()
    return window


class _Drag:
    def __init__(self, window, *names):
        self.window = window
        self.mime = QMimeData()
        # Mac では、C: で始まるパスは URL にすると元の文字に戻らない
        self.mime.setUrls([QUrl.fromLocalFile(f"/data/{name}") for name in names])

    def _send(self, event):
        QApplication.sendEvent(self.window.windowHandle(), event)
        return event

    def _event(self, kind, position):
        return kind(position, Qt.DropAction.CopyAction, self.mime, Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier)

    def enter(self, position=CENTER):
        self._send(self._event(QDragEnterEvent, position))
        return self.move(position)

    def move(self, position):
        return self._send(self._event(QDragMoveEvent, position))

    def leave(self):
        self._send(QDragLeaveEvent())

    def drop(self, position=CENTER):
        return self._send(self._event(QDropEvent, QPointF(position)))


def test_dragging_a_file_shows_the_curtain_and_leaving_hides_it(window):
    drag = _Drag(window, "a.csv")
    assert drag.enter().isAccepted()
    curtain = window.drop_curtain
    assert curtain.is_open()
    assert curtain.geometry() == window.rect()
    assert not curtain.grab().isNull()
    drag.leave()
    assert not curtain.isVisible()


def test_curtain_opens_over_an_input_field(window):
    """入力欄は、放っておくとファイルの場所の文字を受け取る。"""
    field = window.tab_widget.currentWidget().dataset_search_edit
    position = field.mapTo(window, field.rect().center())
    drag = _Drag(window, "a.csv")
    drag.enter(position)
    assert window.drop_curtain.is_open()
    drag.leave()


def test_drop_hides_the_curtain_before_opening(window, monkeypatch):
    tab = window.tab_widget.currentWidget()
    seen = []
    monkeypatch.setattr(data_import_flow, "open_files_in_tab",
                        lambda app, paths: seen.append((app, paths, window.drop_curtain.isVisible())))
    drag = _Drag(window, "a.csv", "b.gra")
    drag.enter()
    drag.drop()
    assert seen == [(tab, ["/data/a.csv", "/data/b.gra"], False)]


def test_unreadable_file_is_refused(window, monkeypatch):
    monkeypatch.setattr(data_import_flow, "open_files_in_tab", lambda *_a: pytest.fail("開いてはいけない"))
    drag = _Drag(window, "a.pdf")
    assert not drag.enter().isAccepted()
    assert window.drop_curtain.is_open()
    drag.leave()
    assert not window.drop_curtain.isVisible()


def test_plugin_extensions_are_readable(window, monkeypatch):
    monkeypatch.setattr(data_import_flow, "get_registered_importer_extensions", lambda: [".jdx"])
    assert _Drag(window, "a.jdx").enter().isAccepted()


@pytest.mark.parametrize("urls", [[], ["https://example.com/a.csv"]])
def test_other_drags_do_not_open_the_curtain(window, urls):
    """一覧の並べ替え(URL を持たない)や、ブラウザのリンク。"""
    drag = _Drag(window)
    drag.mime = QMimeData()
    drag.mime.setUrls([QUrl(url) for url in urls])
    drag.enter()
    assert not window.drop_curtain.isVisible()


def test_hiding_the_window_hides_the_curtain(window):
    _Drag(window, "a.csv").enter()
    window.hide()
    window.show()
    assert not window.drop_curtain.isVisible()


def test_a_mouse_move_clears_a_leftover_curtain(window):
    _Drag(window, "a.csv").enter()
    position = QPointF(600, 400)
    QApplication.sendEvent(window.windowHandle(), QMouseEvent(
        QEvent.Type.MouseMove, position, position, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier))
    assert not window.drop_curtain.isVisible()


def test_curtain_follows_the_window_size(window, qapp):
    _Drag(window, "a.csv").enter()
    window.resize(1000, 700)
    qapp.processEvents()
    assert window.drop_curtain.geometry() == window.rect()


def test_a_plugin_widget_that_takes_files_keeps_its_own_drop(window, qapp):
    tab = window.tab_widget.currentWidget()
    panel = QWidget(tab)
    panel.setAcceptDrops(True)
    panel.setGeometry(300, 300, 200, 100)
    panel.show()
    panel.raise_()
    tab._plugin_panels["テスト"] = panel
    drag = _Drag(window, "a.csv")
    drag.enter(QPoint(20, 400))
    assert window.drop_curtain.is_open()
    drag.move(panel.mapTo(window, QPoint(50, 50)))
    assert not window.drop_curtain.isVisible()
    drag.move(QPoint(20, 400))
    assert window.drop_curtain.is_open()
    drag.leave()


def test_the_curtain_opens_on_the_tab_in_front(window, monkeypatch):
    second = window.add_new_project_tab()
    seen = []
    monkeypatch.setattr(data_import_flow, "open_files_in_tab", lambda app, paths: seen.append(app))
    drag = _Drag(window, "a.csv")
    drag.enter()
    drag.drop()
    assert seen == [second]
