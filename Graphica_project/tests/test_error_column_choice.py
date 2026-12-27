"""誤差列の欄の「なし」。表示は言語に合わせて変わるが、判定にも保存にも、その文字を使わない。"""
import pandas as pd
import pytest

from graphica.core import i18n
from graphica.core.dataset import Dataset
from graphica.gui import app_settings
from graphica.gui.main_window import PlotterApp


@pytest.fixture(params=[("ja", "(なし)"), ("en", "(None)")], ids=["ja", "en"])
def language(request, qapp):
    code, no_column = request.param
    previous = i18n.get_language()
    # 窓は作るときに設定の言語へ合わせる(設定はテストごとに空の一時ファイル)
    app_settings.LANGUAGE.write(app_settings.open_settings(), code)
    i18n.set_language(code)
    yield no_column
    i18n.set_language(previous)


@pytest.fixture
def window(language):
    w = PlotterApp(run_startup_checks=False, tab_id=2)
    yield w
    w.close()


def _add(window, **columns):
    df = pd.DataFrame({"x": [1.0, 2.0], "y": [3.0, 4.0], "err": [0.1, 0.2], **columns})
    dataset = Dataset(name="a", df=df, x_col_name="x", y_col_name="y")
    window.add_dataset(dataset)
    return dataset


def _combo(window, axis):
    return getattr(window, f"{axis}_err_col_combo")


@pytest.mark.parametrize("axis", ["x", "y"])
def test_choose_clear_undo_save_and_reopen(window, language, axis, tmp_path):
    dataset = _add(window)
    combo, attribute = _combo(window, axis), f"{axis}_err_col_name"
    assert combo.itemText(0) == language and combo.currentIndex() == 0

    combo.setCurrentText("err")
    assert getattr(dataset, attribute) == "err"
    chosen = str(tmp_path / "chosen.gra")
    window._save_project_to_path(chosen)

    combo.setCurrentIndex(0)
    assert getattr(dataset, attribute) is None
    cleared = str(tmp_path / "cleared.gra")
    window._save_project_to_path(cleared)
    window.undo_stack.undo()
    assert combo.currentText() == "err"

    for path, value, shown in ((chosen, "err", "err"), (cleared, None, language)):
        window._load_project_from_path(path)
        dataset, = window.project.datasets
        window.ui.dataset_list_widget.setCurrentItem(window.dataset_order.item_for(dataset))
        assert getattr(dataset, attribute) == value
        assert combo.currentText() == shown
        assert language not in open(path, encoding="utf-8").read()


def test_a_column_named_like_the_no_column_choice(window, language):
    """「(なし)」「(None)」という名前の列も、列として選べる。"""
    dataset = _add(window, **{language: [0.3, 0.4]})
    combo = window.y_err_col_combo
    column = combo.count() - 1
    assert combo.itemText(column) == language
    combo.setCurrentIndex(column)
    assert dataset.y_err_col_name == language
    window.property_panel.update_ui_state()
    assert combo.currentIndex() == column
    combo.setCurrentIndex(0)
    assert dataset.y_err_col_name is None
