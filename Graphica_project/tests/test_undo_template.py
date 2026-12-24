"""書式テンプレートの適用を、1回の「元に戻す」で戻せる(信頼性ボード V-64)。"""
import copy

import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from tests.test_dataset_mixin import _make_isolated_plotter_app

STYLE = {"title": "テンプレートの題", "x_autoscale": False, "x_min": 2.0, "x_max": 4.0, "grid_visible": True,
         "spine_width": 3.0}
TEMPLATES = {
    "now": {"format_version": 1, "subplot_styles": [STYLE], "dataset_styles": [{"color": "#cc0000", "linewidth": 4.0}]},
    "before C-806": {"plot_settings": STYLE},
}


@pytest.fixture
def window(tmp_path, monkeypatch):
    tab = _make_isolated_plotter_app(tmp_path, monkeypatch)
    tab.subplot_cols_spinbox.setValue(2)
    x = np.arange(1.0, 6.0)
    for index in range(2):
        tab.dataset_order.append(Dataset(name=f"d{index}", df=pd.DataFrame({"x": x, "y": x}), x_col_name="x",
                                         y_col_name="y", subplot_target=index), None)
    tab.ui.title_text_edit.setText("自分の題")
    tab.redraw()
    tab.undo_stack.clear()
    return tab


def _state(tab):
    return (copy.deepcopy(tab.project.all_plot_settings), tab._gather_settings_from_ui(),
            [(ds.color, ds.linewidth) for ds in tab.project.datasets],
            [(ax.get_title(), ax.get_xlim(), ax.lines[0].get_color()) for ax in tab.canvas.all_axes])


@pytest.mark.parametrize("with_content", [False, True])
@pytest.mark.parametrize("name", TEMPLATES)
def test_one_undo_takes_back_the_template(window, name, with_content):
    before = _state(window)
    assert window._apply_plot_template(copy.deepcopy(TEMPLATES[name]), with_content)
    after = _state(window)
    assert after != before
    assert window.undo_stack.count() == 1

    window.undo_stack.undo()
    assert _state(window) == before
    window.undo_stack.redo()
    assert _state(window) == after


def test_a_template_that_changes_nothing_is_not_an_undo_step(window):
    template = TEMPLATES["now"]
    window._apply_plot_template(copy.deepcopy(template))
    window._apply_plot_template(copy.deepcopy(template))
    assert window.undo_stack.count() == 1


def test_the_default_template_of_a_new_tab_is_not_an_undo_step(window):
    with window.panels["axis_settings"].without_undo():
        window._apply_plot_template(copy.deepcopy(TEMPLATES["now"]))
    assert window.undo_stack.count() == 0


def test_a_line_turned_into_bars_gets_the_bar_width_of_new_bars(window):
    """種類を棒に変えたときと同じ幅にする。Undo では幅の指定も戻る。"""
    window._apply_plot_template({"format_version": 1, "subplot_styles": [{"grid_visible": True}],
                                 "dataset_styles": [{"plot_type": "Bar"}]})
    assert [(ds.plot_type, ds.bar_width_from_spacing) for ds in window.project.datasets] == [("Bar", True)] * 2
    window.undo_stack.undo()
    assert [(ds.plot_type, ds.bar_width_from_spacing) for ds in window.project.datasets] == [("Line", False)] * 2


def test_the_panel_shows_the_look_of_the_template(window):
    dataset = window.project.datasets[0]
    window.ui.dataset_list_widget.setCurrentItem(window._get_dataset_tree_item(dataset))
    window._apply_plot_template({"format_version": 1, "subplot_styles": [{"grid_visible": True}],
                                 "dataset_styles": [{"linewidth": 5.0}]})
    assert dataset.linewidth == window.ui.linewidth_spinbox.value() == 5.0
    window.undo_stack.undo()
    assert dataset.linewidth == window.ui.linewidth_spinbox.value() != 5.0
