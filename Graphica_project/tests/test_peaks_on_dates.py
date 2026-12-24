"""X が日時のデータの、ピーク検出とピークのラベル付け。"""
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.core.elapsed_time import elapsed_time, time_texts
from graphica.gui.dialogs import PeakSettingsDialog
from graphica.gui.main_window import PlotterApp

STEPS = np.arange(400.0)
# 高い山 100・250 と、100 のすぐ横の低い山 112
SIGNAL = sum(height * np.exp(-((STEPS - center) / 3) ** 2) for center, height in ((100, 1.0), (112, 0.5), (250, 0.7)))


@pytest.fixture
def window():
    return PlotterApp(run_startup_checks=False, tab_id=2)


def use(window, monkeypatch, frequency, distance, start="2025-01-01"):
    """最小の X 距離だけを変えて OK を押したことにする。距離の欄の最初の値と名前を返す。"""
    times = pd.date_range(start, periods=len(STEPS), freq=frequency)
    source = Dataset(name="d", df=pd.DataFrame({"t": times, "y": SIGNAL}), x_col_name="t", y_col_name="y")
    window.add_dataset_with_undo(source)
    window.ui.dataset_list_widget.setCurrentItem(window._get_dataset_tree_item(source))
    seen = {}

    def accept(dialog):
        seen["initial"] = dialog.distance_spinbox.value()
        seen["label"] = dialog.layout().labelForField(dialog.distance_spinbox).text()
        dialog.distance_spinbox.setValue(distance)
        return dialog.DialogCode.Accepted

    monkeypatch.setattr(PeakSettingsDialog, "exec", accept)
    return times, seen


def annotations(window):
    return window.project.all_plot_settings[0]["annotations"]


@pytest.mark.parametrize("frequency, unit, distance, expected", [
    ("D", "日", 5.0, ["2025-04-11", "2025-04-23", "2025-09-08"]),
    ("D", "日", 30.0, ["2025-04-11", "2025-09-08"]),
    ("s", "秒", 5.0, ["00:01:40", "00:01:52", "00:04:10"]),
    ("s", "秒", 30.0, ["00:01:40", "00:04:10"]),
    ("10min", "分", 300.0, ["2025-01-01 16:40", "2025-01-02 17:40"]),
])
def test_labels_are_placed_with_a_minimum_distance(window, monkeypatch, frequency, unit, distance, expected):
    times, seen = use(window, monkeypatch, frequency, distance)
    window.peaks.add_peak_labels()
    assert unit in seen["label"] and seen["initial"] > 0
    labels = annotations(window)
    assert [label["text"] for label in labels] == expected
    rows = [100, 112, 250] if len(expected) == 3 else [100, 250]
    assert [label["xy"][0] for label in labels] == pytest.approx(list(mdates.date2num(times[rows])), abs=1e-6)


def test_peak_positions_stay_dates_and_widths_are_in_the_shown_unit(window, monkeypatch):
    times, _seen = use(window, monkeypatch, "s", 30.0)
    shown = {}
    monkeypatch.setattr("graphica.gui.datasets.operations.peaks.ResultDialog",
                        lambda title, text, parent, csv_data: shown.update(text=text, table=csv_data) or _Window())
    window.peaks.find_peaks()
    found = window.project.datasets[-1]
    assert list(found.x_data) == list(times[[100, 250]].to_numpy())
    assert shown["table"]["FWHM"].to_numpy() == pytest.approx([2 * 3 * np.sqrt(np.log(2))] * 2, rel=0.03)
    assert "秒" in shown["text"] and "00:01:40" in shown["text"]


class _Window:
    def __getattr__(self, _name):
        return lambda *args, **kwargs: None


def test_missing_times_are_left_out():
    times = pd.to_datetime(["2025-01-01", None, "2025-01-03"]).to_numpy()
    elapsed = elapsed_time(times)
    assert elapsed.unit_name == "日" and np.isnan(elapsed.values[1])
    assert list(elapsed.times([0, 2])) == [times[0], times[2]]
    assert elapsed_time(np.array([1.0, 2.0])) is None
    assert elapsed_time(np.array(["a", "b"], dtype=object)) is None


def test_texts_are_as_short_as_the_times_allow():
    assert time_texts(pd.to_datetime(["2025-01-01 10:00", "2025-01-01 11:30"])) == ["10:00", "11:30"]
    assert time_texts(pd.to_datetime(["2025-01-01 10:00:00.250"])) == ["10:00:00.250"]
