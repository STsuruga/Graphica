"""データの単位で入れる欄に小さい値を入れると、丸められずに計算・描画・保存まで届く。"""
import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

import graphica.gui.datasets.operations.processing as processing
import graphica.gui.datasets.overlays as overlays
from graphica.core.dataset import Dataset
from graphica.models.project import ProjectModel
from tests.test_dataset_mixin import _make_isolated_plotter_app

UNIT = 1e-9
SMALL = 2.3456789012e-9


def _type(field, text):
    field.lineEdit().selectAll()
    QTest.keyClicks(field.lineEdit(), text)
    QTest.keyClick(field.lineEdit(), Qt.Key.Key_Return)


def _saved(tab, tmp_path):
    path = str(tmp_path / "small.gra")
    tab._sync_project_from_ui()
    tab.project.save_project(path)
    project = ProjectModel()
    project.load_project(path)
    return project


def _answer(monkeypatch, module, name, fill):
    """窓を開く代わりに、欄に入れて OK を押す。"""
    def accept(dialog):
        fill(dialog)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(getattr(module, name), "exec", accept)


@pytest.fixture
def window(tmp_path, monkeypatch):
    tab = _make_isolated_plotter_app(tmp_path, monkeypatch)
    x = np.linspace(1, 5, 41) * UNIT
    _add(tab, Dataset(name="a", df=pd.DataFrame({"x": x, "y": x * 3}), x_col_name="x", y_col_name="y"))
    return tab


def _add(tab, dataset):
    tab._add_dataset(dataset)
    item = tab._get_dataset_tree_item(dataset)
    tab.ui.dataset_list_widget.setCurrentItem(item)
    item.setSelected(True)
    tab.redraw()


def test_normalizing_at_an_x_value(window, monkeypatch, tmp_path):
    def fill(dialog):
        assert dialog.reference_x_spinbox.value() == window.project.datasets[0].x_data[0]
        dialog.mode_combo.setCurrentText(dialog.MODE_X_VALUE)
        _type(dialog.reference_x_spinbox, "2.3456789012e-9")
    _answer(monkeypatch, processing, "NormalizeDatasetDialog", fill)
    window.processing.normalize()
    result = _saved(window, tmp_path).datasets[-1]
    assert np.interp(SMALL, result.x_data, result.y_data) == pytest.approx(1, rel=1e-9)
    assert SMALL in result.provenance["params"].values()


def test_an_evenly_spaced_grid(window, monkeypatch, tmp_path):
    def fill(dialog):
        x = window.project.datasets[0].x_data
        assert (dialog.linspace_start_spinbox.value(), dialog.linspace_stop_spinbox.value()) == (min(x), max(x))
        dialog.source_combo.setCurrentText(dialog.SOURCE_LINSPACE)
        _type(dialog.linspace_start_spinbox, "2.3456789012e-9")
        _type(dialog.linspace_stop_spinbox, "4e-9")
    _answer(monkeypatch, processing, "ResampleDatasetDialog", fill)
    window.processing.resample()
    result = _saved(window, tmp_path).datasets[-1]
    assert (min(result.x_data), max(result.x_data)) == (SMALL, 4e-9)


def test_an_inset(window, monkeypatch, tmp_path):
    def fill(dialog):
        y = window.project.datasets[0].y_data
        assert (dialog.y_min_spinbox.value(), dialog.y_max_spinbox.value()) == (min(y), max(y))
        assert UNIT < dialog.zoom_min_spinbox.value() < dialog.zoom_max_spinbox.value() < 5 * UNIT
        dialog.y_range_checkbox.setChecked(True)
        for field, text in ((dialog.zoom_min_spinbox, "2.3456789012e-9"), (dialog.zoom_max_spinbox, "3e-9"),
                            (dialog.y_min_spinbox, "6e-9"), (dialog.y_max_spinbox, "9.5e-9")):
            _type(field, text)
    _answer(monkeypatch, overlays, "InsetDialog", fill)
    window.overlays.add_inset()
    inset = _saved(window, tmp_path).all_plot_settings[0]["annotations"][0]
    assert (list(inset["zoom_x_range"]), list(inset["zoom_y_range"])) == ([SMALL, 3e-9], [6e-9, 9.5e-9])
    drawn = [ax for ax in window.canvas.all_axes[0].child_axes if ax.get_xlim() == (SMALL, 3e-9)]
    assert len(drawn) == 1 and drawn[0].get_ylim() == (6e-9, 9.5e-9)


def test_the_colour_range_of_a_map(window, tmp_path):
    xx, yy = np.meshgrid(np.arange(6.0), np.arange(5.0))
    df = pd.DataFrame({"x": xx.ravel(), "y": yy.ravel(), "z": (xx + yy).ravel() * UNIT})
    _add(window, Dataset(name="map", df=df, x_col_name="x", y_col_name="y", z_col_name="z", data_kind="2d_grid"))
    window.color_range_auto_checkbox.setChecked(False)
    _type(window.vmax_spinbox, "7e-9")
    _type(window.vmin_spinbox, "2.3456789012e-9")
    assert window.canvas._axis_2d_mappables[0].get_clim() == (SMALL, 7e-9)
    saved = _saved(window, tmp_path).datasets[-1]
    assert (saved.vmin, saved.vmax) == (SMALL, 7e-9)

    # ほかの系列を選んでから戻っても、片方を変えたときに、もう片方が丸めた値に変わらない
    window.ui.dataset_list_widget.setCurrentItem(window._get_dataset_tree_item(window.project.datasets[0]))
    window.ui.dataset_list_widget.setCurrentItem(window._get_dataset_tree_item(window.project.datasets[1]))
    _type(window.vmax_spinbox, "8e-9")
    assert (window.project.datasets[1].vmin, window.project.datasets[1].vmax) == (SMALL, 8e-9)


def test_the_range_of_the_second_y_axis(window, tmp_path):
    x = window.project.datasets[0].x_data
    _add(window, Dataset(name="right", df=pd.DataFrame({"x": x, "y": x}), x_col_name="x", y_col_name="y",
                         use_secondary_y=True))
    secondary = window.canvas.all_secondary_axes[0]
    shown = secondary.get_ylim()
    window.y2_autoscale_checkbox.setChecked(False)
    assert (window.y2_min_spinbox.value(), window.y2_max_spinbox.value()) == pytest.approx(shown, rel=1e-12, abs=0)
    _type(window.y2_min_spinbox, "2.3456789012e-9")
    _type(window.y2_max_spinbox, "4e-9")
    assert window.canvas.all_secondary_axes[0].get_ylim() == (SMALL, 4e-9)
    window.y2_major_tick_mode_combo.setCurrentIndex(1)
    _type(window.y2_major_tick_interval_spinbox, "5e-10")
    settings = _saved(window, tmp_path).all_plot_settings[0]
    assert (settings["y2_min"], settings["y2_max"], settings["y2_major_tick_interval"]) == (SMALL, 4e-9, 5e-10)
    ticks = [t for t in window.canvas.all_secondary_axes[0].get_yticks() if SMALL <= t <= 4e-9]
    assert ticks == pytest.approx([2.5e-9, 3e-9, 3.5e-9, 4e-9], rel=1e-9, abs=0)


@pytest.mark.parametrize("axis", ["x", "y"])
def test_the_waterfall_offset(window, tmp_path, axis):
    window.waterfall_checkbox.setChecked(True)
    _type(getattr(window, f"waterfall_offset_{axis}_spinbox"), "2.5e-9")
    assert getattr(_saved(window, tmp_path).datasets[0], f"waterfall_offset_{axis}") == 2.5e-9
