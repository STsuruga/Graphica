"""同じ X の棒グラフが2系列以上あるとき、重ねずに横に並べる。"""
import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.gui.canvas import MplCanvas


@pytest.fixture
def canvas():
    return MplCanvas(width=5, height=4, dpi=80)


def bars(x, y, name="d", **kwargs):
    df = pd.DataFrame({"x": x, "y": y, "e": np.full(len(y), 0.1)})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y", **{'plot_type': "Bar", **kwargs})


def spans(ds):
    return [(round(b.get_x(), 6), round(b.get_x() + b.get_width(), 6)) for b in ds.artist.patches]


X_KINDS = {
    "numbers": [0.0, 1.0, 2.0],
    "categories": ["a", "b", "c"],
    "dates": pd.date_range("2024-01-01", periods=3).to_numpy(),
}


@pytest.mark.parametrize("kind", X_KINDS)
def test_two_series_stand_side_by_side_inside_the_width_of_one(canvas, kind):
    a, b, alone = bars(X_KINDS[kind], [1, 2, 3], "a"), bars(X_KINDS[kind], [3, 2, 1], "b"), bars(X_KINDS[kind], [1, 2, 3])
    canvas.redraw_all([alone], 1, 1, [{}])
    whole = spans(alone)
    canvas.redraw_all([a, b], 1, 1, [{}])
    for (a0, a1), (b0, b1), (left, right) in zip(spans(a), spans(b), whole, strict=True):
        assert a0 == pytest.approx(left) and b1 == pytest.approx(right)
        assert a1 == pytest.approx(b0) and a1 - a0 == pytest.approx(0.4)
    low, high = canvas.all_axes[0].get_xlim()
    assert low <= whole[0][0] and high >= whole[-1][1]


def test_bars_that_never_meet_stay_where_they_were(canvas):
    a, b = bars([0.0, 1.0], [1, 2]), bars([10.0, 11.0], [3, 4])
    canvas.redraw_all([a, b], 1, 1, [{}])
    assert spans(a) == [(-0.4, 0.4), (0.6, 1.4)] and spans(b) == [(9.6, 10.4), (10.6, 11.4)]


def test_hidden_bars_other_types_and_waterfall_take_no_place(canvas):
    a = bars([0.0, 1.0], [1, 2])
    others = [bars([0.0, 1.0], [1, 2], visible=False), bars([0.0, 1.0], [1, 2], plot_type="Line"),
              bars([0.0, 1.0], [1, 2], waterfall_enabled=True, waterfall_offset_x=5.0)]
    canvas.redraw_all([a, *others], 1, 1, [{}])
    assert spans(a) == [(-0.4, 0.4), (0.6, 1.4)]


def test_close_x_values_do_not_run_into_the_next_group(canvas):
    a, b, c = (bars([0.0, 0.1, 0.2], [1, 2, 3], name) for name in "abc")
    canvas.redraw_all([a, b, c], 1, 1, [{}])
    assert spans(c)[0][1] <= spans(a)[1][0]


def test_x_values_that_differ_only_by_rounding_are_the_same_place(canvas):
    a, b = bars([0.1, 0.2, 0.3], [1, 2, 3]), bars([0.1, 0.2, 0.1 + 0.2], [1, 2, 3])
    canvas.redraw_all([a, b], 1, 1, [{}])
    assert [bar.get_width() for bar in b.artist.patches] == pytest.approx([0.04] * 3)


def test_the_second_y_axis_shares_the_places(canvas):
    a, b = bars([0.0, 1.0], [1, 2]), bars([0.0, 1.0], [100, 200], use_secondary_y=True)
    canvas.redraw_all([a, b], 1, 1, [{}])
    assert spans(a)[0][1] == pytest.approx(spans(b)[0][0])


@pytest.mark.parametrize("kind", X_KINDS)
def test_errors_labels_and_highlights_follow_the_moved_bars(canvas, kind):
    a = bars(X_KINDS[kind], [1, 2, 3], "a")
    b = bars(X_KINDS[kind], [3, 2, 1], "b", y_err_col_name="e", show_point_labels=True)
    canvas.redraw_all([a, b], 1, 1, [{}])
    ax = canvas.all_axes[0]
    centers = [(left + right) / 2 for left, right in spans(b)]
    error_lines = ax.containers[-1].lines[2][0]
    assert [s[0][0] for s in error_lines.get_segments()] == pytest.approx(centers)
    assert [t.xy[0] for t in ax.texts] == pytest.approx(centers)
    canvas.set_highlighted_points(b, [1])
    assert canvas._highlight_artists[b.dataset_id].get_offsets()[0][0] == pytest.approx(centers[1])
    x, y = canvas.display_to_data(b, centers[1], 2.0)
    assert (x, y) == (pytest.approx(ax.convert_xunits(b.x_data)[1]), 2.0)


def test_removing_one_series_gives_the_other_the_full_width_again(canvas):
    a, b = bars([0.0, 1.0], [1, 2]), bars([0.0, 1.0], [3, 4])
    canvas.redraw_all([a, b], 1, 1, [{}])
    canvas.update_single_axis(0, [a], {})
    assert spans(a) == [(-0.4, 0.4), (0.6, 1.4)]
