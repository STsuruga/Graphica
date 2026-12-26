"""ダイアログの高さ: 低い画面でも、窓が画面に入り、下のボタンが見えていること。中身が増えたあとも同じ。"""
import numpy as np
import pandas as pd
import pytest
from dialog_cases import dialog_factories
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QAbstractItemView, QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QListWidget, QPushButton, QTableWidget

import graphica.gui.dialogs as dialogs
from graphica.core import i18n
from graphica.core.dataset import Dataset
from graphica.core.fit_models import CUSTOM_FORMULA_LABEL
from graphica.core.startup_notice import MAX_TEXT_LENGTH, MAX_TEXT_LINES, MAX_TITLE_LENGTH
from graphica.gui import theme
from graphica.gui.data_editor import DataEditorDialog
from graphica.gui.widgets.screen_fit_dialog import ScreenFitDialog, ScrollPage

# 窓に使える高さ: 画面の高さを拡大率で割り、タスクバー(48)と窓の枠(31)を引いたもの。左から 768 の 150・125%、1080 の 150%、
# 768 の 100%、1080 の 125・100%
ROOMS = [433, 535, 641, 689, 785, 1001]
TALL = 1400


class _Screen:
    def __init__(self, room):
        self._room = room

    def availableGeometry(self):
        return QRect(0, 0, 1920, self._room)


@pytest.fixture
def show(qapp):
    theme.apply_theme(qapp, dark=False)

    def show_(dialog, room):
        dialog.screen = lambda: _Screen(room)
        dialog.show()
        _settle()
        return dialog

    return show_


def _settle():
    for _ in range(4):
        QApplication.processEvents()


def _is_inside(widget, kind):
    while widget is not None:
        if isinstance(widget, kind):
            return True
        widget = widget.parentWidget()
    return False


def _rect_in(widget, ancestor):
    return QRect(widget.mapTo(ancestor, QPoint(0, 0)), widget.size())


def _check(dialog, room):
    """窓が画面に入る高さで、スクロールしないボタンが全部見えていて、中身の右端も切れていない。"""
    _settle()
    name = type(dialog).__name__
    assert dialog.frameGeometry().height() <= room, name
    buttons = [b for b in dialog.findChildren(QPushButton) if b.isVisible() and not _is_inside(b, ScrollPage)]
    assert buttons or name == "CommandPaletteDialog", name
    for button in buttons:
        assert dialog.rect().contains(_rect_in(button, dialog)), (name, button.text())
    for page in dialog.findChildren(ScrollPage):
        assert not page.isVisible() or page.widget().width() <= page.viewport().width(), name


def _bar(dialog):
    return dialog.findChild(ScrollPage).verticalScrollBar()


def _reach_everything(dialog):
    """スクロールすれば、どの欄も全部見えるところまで行ける。"""
    page = dialog.findChild(ScrollPage)
    fields = [w for kind in (QComboBox, QAbstractSpinBox, QLineEdit, QPushButton) for w in page.widget().findChildren(kind)
              if w.isVisible() and not _is_inside(w, QAbstractItemView)]
    assert fields
    for field in fields:
        page.verticalScrollBar().setValue(field.mapTo(page.widget(), QPoint(0, 0)).y())
        assert page.viewport().rect().contains(_rect_in(field, page.viewport())), type(field).__name__


@pytest.mark.parametrize("room", ROOMS)
def test_every_dialog_opens_inside_the_screen(show, tmp_path, room):
    for factory in dialog_factories(tmp_path).values():
        dialog = show(factory(), room)
        _check(dialog, room)
        dialog.close()


def test_every_dialog_fits_its_height_to_the_screen():
    for name in dialogs.__all__:
        assert issubclass(getattr(dialogs, name), ScreenFitDialog), name
    assert issubclass(DataEditorDialog, ScreenFitDialog)


def _uneven_csv(tmp_path):
    """見出しが足りず、日付と数値の書き方も決まらない CSV。注意の文と欄が全部出る。"""
    path = tmp_path / "uneven.csv"
    path.write_text("x,y\n" + "\n".join(f'{i},{i}/3,03/0{1 + i % 9}/2025,"1,234"' for i in range(40)), encoding="utf-8")
    return dialogs.ColumnPreviewDialog(pd.read_csv(path), path.name, file_path=str(path))


def _largest_notice(_tmp_path):
    image = QImage(1600, 900, QImage.Format.Format_ARGB32)
    image.fill(QColor("#c83c3c"))
    line = "あ" * (MAX_TEXT_LENGTH // MAX_TEXT_LINES - 1)
    return dialogs.NoticeDialog("お" * MAX_TITLE_LENGTH, "\n".join([line] * MAX_TEXT_LINES), image=image)


def _multi_peak(_tmp_path):
    x = np.arange(20.0)
    return dialogs.MultiPeakFitDialog(x_data=x, y_data=x, initial_guesses=[{"center": i} for i in range(6)])


def _result_with_residuals(_tmp_path):
    x = np.arange(20.0)
    return dialogs.ResultDialog("結果", "本文\n" * 30, csv_data=pd.DataFrame({"x": x}), residual_x=x, residual_y=x)


def _data_editor(_tmp_path):
    df = pd.DataFrame({"x": np.arange(50.0), "y": np.arange(50.0)})
    return DataEditorDialog(Dataset(df=df, name="a", x_col_name="x", y_col_name="y"))


def _plugin_params(_tmp_path, count=15):
    return dialogs.PluginParamDialog("設定", [{"name": f"p{i}", "type": "int"} for i in range(count)])


def _choose_custom_formula(dialog):
    dialog.fit_type_combo.setCurrentText(CUSTOM_FORMULA_LABEL)
    dialog.custom_formula_edit.setText("a*exp(-b*x)+c+d^2+foo(x)")


# 名前 -> (窓を作る関数, 開いたあとで中身を増やす操作)
GROWN = {
    "多峰分離の係数の表": (_multi_peak, lambda d: d.param_checkbox.setChecked(True)),
    "カスタム数式": (lambda _p: dialogs.FitDialog(x_min=0.0, x_max=10.0), _choose_custom_formula),
    "列の選択の固定長": (_uneven_csv, lambda d: d.fixed_width_checkbox.setChecked(True)),
    "列の選択の注意": (_uneven_csv, lambda d: d.y_col_combo.setCurrentIndex(3)),
    "バッチエクスポートのファイル": (lambda _p: dialogs.BatchExportDialog(12), lambda d: d.mode_combo.setCurrentIndex(1)),
    "プラグインの設定": (_plugin_params, None),
    "いちばん大きいお知らせ": (_largest_notice, None),
    "残差のある結果": (_result_with_residuals, None),
    "最近使ったファイルのあるようこそ": (
        lambda _p: dialogs.WelcomeDialog(recent_files=[f"C:/{i}.gra" for i in range(10)]), None),
    "データエディタ": (_data_editor, lambda d: d.data_changed_note.show()),
}


@pytest.mark.parametrize("room", ROOMS)
@pytest.mark.parametrize("name", GROWN)
def test_buttons_stay_on_the_screen_after_the_contents_grow(show, monkeypatch, tmp_path, name, room):
    monkeypatch.setattr("graphica.gui.notify.warning", lambda *args: None)
    factory, grow = GROWN[name]
    dialog = show(factory(tmp_path), room)
    _check(dialog, room)
    if grow is not None:
        # 画面の下のほうに置いてあっても、伸びた分だけ上へ動く
        dialog.move(0, max(0, room - dialog.frameGeometry().height()))
        grow(dialog)
        _check(dialog, room)
        assert dialog.frameGeometry().top() >= 0 and dialog.frameGeometry().bottom() < room
    if dialog.findChild(ScrollPage) is not None and not isinstance(dialog, dialogs.NoticeDialog):
        _reach_everything(dialog)


@pytest.mark.parametrize("language", ["ja", "en"])
@pytest.mark.parametrize("room", ROOMS)
def test_the_notice_checkbox_stays_beside_the_buttons(show, tmp_path, room, language):
    before = i18n.get_language()
    i18n.set_language(language)
    try:
        dialog = show(_largest_notice(tmp_path), room)
    finally:
        i18n.set_language(before)
    box, buttons = dialog.dont_show_again_checkbox, (dialog.details_button, dialog.close_button)
    assert not _is_inside(box, ScrollPage) and box.width() >= box.sizeHint().width()
    assert dialog.rect().contains(_rect_in(box, dialog))
    assert all(_rect_in(box, dialog).right() < _rect_in(b, dialog).left() for b in buttons)


def test_tables_stay_readable_while_the_page_scrolls(show, tmp_path):
    for name, height in (("多峰分離の係数の表", 110), ("カスタム数式", 130), ("列の選択の注意", 150),
                         ("バッチエクスポートのファイル", 110)):
        factory, grow = GROWN[name]
        dialog = show(factory(tmp_path), ROOMS[0])
        grow(dialog)
        _settle()
        assert _bar(dialog).maximum() > 0
        views = [v for kind in (QTableWidget, QListWidget) for v in dialog.findChildren(kind) if v.isVisible()]
        assert views and all(view.height() >= height for view in views), name


@pytest.mark.parametrize("name", [n for n in GROWN if n not in ("残差のある結果", "最近使ったファイルのあるようこそ", "データエディタ")])
def test_nothing_scrolls_on_a_tall_screen(show, monkeypatch, tmp_path, name):
    monkeypatch.setattr("graphica.gui.notify.warning", lambda *args: None)
    factory, grow = GROWN[name]
    dialog = show(factory(tmp_path), TALL)
    if grow is not None:
        grow(dialog)
        _settle()
    assert _bar(dialog).maximum() == 0


def test_a_shrunk_window_grows_only_when_the_contents_grow(show, tmp_path):
    dialog = show(_multi_peak(tmp_path), TALL)
    dialog.resize(dialog.width(), 300)
    dialog.component_combo.setCurrentIndex(1)
    _settle()
    assert dialog.height() == 300
    assert _bar(dialog).maximum() > 0
    assert dialog.findChild(ScrollPage).widget().width() <= dialog.findChild(ScrollPage).viewport().width()
    dialog.move(0, TALL - 100)  # 自分で画面の下へずらした窓は、中身が増えないかぎり動かさない
    dialog.component_combo.setCurrentIndex(0)
    _settle()
    assert dialog.y() == TALL - 100
    dialog.param_checkbox.setChecked(True)
    _settle()
    assert _bar(dialog).maximum() == 0
    assert dialog.frameGeometry().bottom() < TALL


def test_the_first_field_is_selected_when_opened(show, tmp_path):
    dialog = show(_plugin_params(tmp_path, 3), TALL)
    dialog.activateWindow()
    _settle()
    assert dialog.focusWidget() is dialog.findChildren(QAbstractSpinBox)[0]
