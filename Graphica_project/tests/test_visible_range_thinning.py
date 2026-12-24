"""点の多い線は、画面では見えている範囲に合わせて間引く。拡大すると元の点で描かれる。"""
import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.gui.canvas import MplCanvas, _HeadlessRenderCanvas
from graphica.gui.rendering import common

N = 5000


@pytest.fixture(autouse=True)
def small_limits(monkeypatch):
    monkeypatch.setattr(common, 'LTTB_DOWNSAMPLE_THRESHOLD', 400)
    monkeypatch.setattr(common, 'LTTB_DOWNSAMPLE_TARGET_POINTS', 90)


@pytest.fixture(params=[MplCanvas, _HeadlessRenderCanvas])
def canvas(request):
    return request.param(width=5, height=4, dpi=80)


def make(x=None, name="big", **kwargs):
    x = np.arange(N, dtype=float) if x is None else x
    rng = np.random.default_rng(1)
    df = pd.DataFrame({"x": x, "y": 5 + rng.normal(0, 1, N), "e": np.full(N, 0.2)})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y", **{'plot_type': "Line", **kwargs})


def drawn_between(ds, low, high):
    x = np.asarray(ds.artist.get_xdata(orig=False), dtype=float)
    return x[(x >= low) & (x <= high)]


def test_zooming_in_draws_every_original_point(canvas):
    ds = make()
    canvas.redraw_all([ds], 1, 1, [{}])
    assert len(ds.artist.get_xdata()) == 90
    canvas.all_axes[0].set_xlim(1000.5, 1300.5)
    canvas.draw()
    assert list(drawn_between(ds, 1000.5, 1300.5)) == list(range(1001, 1301))
    assert ds.dataset_id not in canvas.thinned_dataset_ids
    canvas.all_axes[0].set_xlim(0, N)
    canvas.draw()
    assert ds.dataset_id in canvas.thinned_dataset_ids


def test_a_manual_range_is_drawn_with_every_point_from_the_start(canvas):
    ds = make()
    settings = {'x_autoscale': False, 'x_min': 2000, 'x_max': 2200}
    canvas.redraw_all([ds], 1, 1, [settings])
    assert list(drawn_between(ds, 2000, 2200)) == list(range(2000, 2201))


def test_a_wide_zoom_still_has_enough_points(canvas):
    ds = make()
    canvas.redraw_all([ds], 1, 1, [{}])
    for low, high in ((1000, 3000), (1500, 2500), (4000, 6000), (0, 5000)):
        canvas.all_axes[0].set_xlim(low, high)
        canvas.draw()
        assert len(drawn_between(ds, low, high)) >= 55


def test_a_zoom_keeps_the_peaks_and_the_gaps(canvas):
    ds = make()
    ds.df.loc[1777, "y"], ds.df.loc[2222, "y"], ds.df.loc[1500:1502, "y"] = 50.0, -50.0, np.nan
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.all_axes[0].set_xlim(1000, 3000)
    canvas.draw()
    assert ds.dataset_id in canvas.thinned_dataset_ids
    x, y = ds.artist.get_data()
    assert {1777, 2222} <= set(x)
    assert np.isnan(y[(x >= 1500) & (x <= 1502)]).any()


def test_the_whole_view_and_small_moves_do_not_choose_again(canvas):
    ds = make()
    canvas.redraw_all([ds], 1, 1, [{}])
    first = ds.artist
    canvas.draw()
    assert ds.artist is first
    ax = canvas.all_axes[0]
    ax.set_xlim(1000, 1100)
    canvas.draw()
    zoomed = ds.artist
    for step in range(0, 90, 10):
        ax.set_xlim(1000 + step, 1100 + step)
        canvas.draw()
    assert ds.artist is zoomed


def test_choosing_again_changes_nothing_else_on_the_axis(canvas):
    before, ds = make(name="behind", color="#ff0000"), make(y_err_col_name="e", error_display="both")
    after = make(name="front", color="#00ff00", plot_type="Scatter")
    canvas.redraw_all([before, ds, after], 1, 1, [{}])
    ax = canvas.all_axes[0]
    kinds = [type(a) for a in ax._children]
    containers, ylim, follows = len(ax.containers), ax.get_ylim(), ax.get_autoscaley_on()
    labels = [t.get_text() for t in ax.get_legend().get_texts()]
    ds.artist.set_picker(False)
    ax.set_xlim(100, 200)
    canvas.draw()
    assert [type(a) for a in ax._children] == kinds
    assert len(ax.containers) == containers
    assert ax.get_xlim() == (100, 200) and ax.get_ylim() == ylim
    assert ax.get_autoscaley_on() == follows and ds.artist.get_picker() is False
    assert [t.get_text() for t in ax.get_legend().get_texts()] == labels


def test_the_click_settings_and_the_row_of_a_point_stay_right(canvas):
    ds = make()
    ds.masked_row_indices = {3, 4, 5}
    canvas.redraw_all([ds], 1, 1, [{}])
    ds.artist.set_picker(12)
    canvas.all_axes[0].set_xlim(700, 800)
    canvas.draw()
    assert ds.artist.get_picker() == 12
    index_map = canvas.downsample_index_map[ds.dataset_id]
    assert list(ds.visible_df["x"].to_numpy()[index_map]) == list(ds.artist.get_xdata())
    assert list(ds.visible_df["y"].to_numpy()[index_map]) == list(ds.artist.get_ydata())


@pytest.mark.parametrize("method", ["cubic_spline", "moving_average", "median", "gaussian"])
def test_a_smoothed_curve_is_refined_too(canvas, method):
    ds = make(smoothing=True, smoothing_method=method)
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.all_axes[0].set_xlim(1000, 1100)
    canvas.draw()
    assert list(drawn_between(ds, 1000, 1100)) == list(range(1000, 1101))
    assert ds.artist.get_picker() is None


def test_dates_waterfall_and_the_second_y_axis_are_refined(canvas):
    dates = make(x=pd.date_range("2024-01-01", periods=N, freq="h").to_numpy(), subplot_target=0)
    front = make(name="f", subplot_target=1, waterfall_enabled=True, waterfall_offset_x=50.0)
    back = make(name="b", subplot_target=1, waterfall_enabled=True, waterfall_offset_x=50.0)
    second = make(name="s", subplot_target=1, use_secondary_y=True)
    canvas.redraw_all([dates, front, back, second], 1, 2, [{}, {}])
    low, high = 19800.0, 19804.0
    canvas.all_axes[0].set_xlim(low, high)
    canvas.all_axes[1].set_xlim(1000, 1100)
    canvas.draw()
    assert len(drawn_between(dates, low, high)) == 97
    for ds in (front, back, second):
        assert len(drawn_between(ds, 1000, 1100)) == 101


def test_a_removed_dataset_does_not_come_back(canvas):
    ds, other = make(), make(name="other", plot_type="Scatter")
    canvas.redraw_all([ds, other], 1, 1, [{}])
    canvas.update_single_axis(0, [other], {})
    canvas.all_axes[0].set_xlim(100, 200)
    canvas.draw()
    assert not canvas.all_axes[0].lines
    assert canvas.thinned_series == {} and ds.dataset_id not in canvas.thinned_dataset_ids


def test_full_resolution_is_never_thinned(canvas):
    ds = make()
    canvas.redraw_all([ds], 1, 1, [{}], full_resolution=True)
    canvas.all_axes[0].set_xlim(100, 200)
    canvas.draw()
    assert len(ds.artist.get_xdata()) == N
