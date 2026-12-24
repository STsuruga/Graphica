"""描いた図と書き出した図が、データどおりであること(利用者から見た性質)。"""
import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.gui import dialog_dirs, export_preview_panel
from graphica.gui.main_window import PlotterApp


@pytest.fixture
def window(qapp):
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    window.resize(1100, 700)
    window.show()
    qapp.processEvents()
    return window


def _add(window, x, y, name="data", **attributes):
    ds = Dataset(name=name, df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y")
    for key, value in attributes.items():
        setattr(ds, key, value)
    window.project.datasets.append(ds)
    window._update_plot()
    return ds


def _dense(count=60_000):
    x = np.linspace(0.0, 100.0, count)
    return x, np.sin(x)


# --- 書き出しは全点 ---

@pytest.fixture
def saved_figures(monkeypatch):
    """save_figure() に渡った図の、線の点数。"""
    counts = []
    real = export_preview_panel.save_figure

    def spy(fig, *args, **kwargs):
        counts.append([len(line.get_xdata()) for line in fig.axes[0].lines])
        return real(fig, *args, **kwargs)

    monkeypatch.setattr(export_preview_panel, "save_figure", spy)
    return counts


def test_saved_and_copied_figures_keep_every_point_by_default(window, saved_figures, monkeypatch, tmp_path):
    x, y = _dense()
    _add(window, x, y)
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (str(tmp_path / "out.png"), ""))
    window.export_preview_panel.save_to_chosen_file()
    window.export_preview_panel.copy_to_clipboard()
    assert saved_figures == [[len(x)], [len(x)]]


def test_batch_export_keeps_every_point_by_default(qapp):
    from graphica.gui.dialogs import BatchExportDialog
    dialog = BatchExportDialog(1)
    assert dialog.full_resolution_checkbox.isChecked()


def test_the_preview_says_when_it_shows_fewer_points(window):
    panel = window.export_preview_panel
    _add(window, [0.0, 1.0, 2.0], [0.0, 1.0, 0.0])
    panel._render_preview()
    assert panel.thinned_label.isHidden()

    x, y = _dense()
    _add(window, x, y)
    panel._render_preview()
    assert not panel.thinned_label.isHidden()
    says_saved_in_full = panel.thinned_label.text()
    panel.full_resolution_checkbox.setChecked(False)
    assert panel.thinned_label.text() != says_saved_in_full


def test_the_preview_says_when_a_2d_map_is_thinned(window):
    grid = np.arange(600.0)
    x, y = np.meshgrid(grid, [0.0, 1.0, 2.0])
    ds = Dataset(name="map", df=pd.DataFrame({"x": x.ravel(), "y": y.ravel(), "z": (x + y).ravel()}),
                 x_col_name="x", y_col_name="y", z_col_name="z", data_kind="2d_grid")
    window.project.datasets.append(ds)
    window._update_plot()
    window.export_preview_panel._render_preview()
    assert not window.export_preview_panel.thinned_label.isHidden()
