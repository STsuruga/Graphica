# tests/test_canvas.py
"""gui/canvas.py の純粋なヘルパー関数(凡例順序・目盛りロケータ/フォーマッタ)に対するテスト。"""
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import matplotlib.dates as mdates
from matplotlib.collections import LineCollection
from matplotlib.image import AxesImage
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd
import pytest

from graphica.gui.canvas import (
    _apply_legend_order, _safe_multiple_locator, _apply_nan_policy, _compute_stat_label_text,
    _sci_each_formatter, _apply_tick_format_mode, _apply_tick_decimal_places,
    MplCanvas, _HeadlessRenderCanvas, DEFAULT_POINT_LABEL_MAX_POINTS, MAX_TICKS_PER_AXIS,
    LTTB_DOWNSAMPLE_THRESHOLD, LTTB_DOWNSAMPLE_TARGET_POINTS,
    GRID_2D_MAX_DISPLAY_POINTS_PER_AXIS,
    WATERFALL_DEPTH_SHRINK_MIN_SCALE,
)
from graphica.gui.rendering.annotations import choose_inset_connector_corners
from graphica.core.dataset import Dataset
from mpl_toolkits.axes_grid1.inset_locator import BboxConnector, BboxPatch


# --- _apply_nan_policy(項目C-201: 欠損値の方針設定) ---

def test_apply_nan_policy_gap_returns_data_unchanged():
    x = np.array([1.0, 2.0, np.nan, 4.0])
    y = np.array([10.0, np.nan, 30.0, 40.0])
    new_x, new_y = _apply_nan_policy(x, y, 'gap')
    assert new_x is x
    assert new_y is y


def test_apply_nan_policy_unknown_policy_returns_data_unchanged():
    """将来の後方互換(未知のnan_policy値)は'gap'と同じく何もしない"""
    x = np.array([1.0, np.nan])
    y = np.array([10.0, 20.0])
    new_x, new_y = _apply_nan_policy(x, y, 'some_future_policy')
    assert new_x is x
    assert new_y is y


def test_apply_nan_policy_ffill_forward_fills_both_axes():
    x = np.array([1.0, np.nan, 3.0])
    y = np.array([10.0, 20.0, np.nan])
    new_x, new_y = _apply_nan_policy(x, y, 'ffill')
    np.testing.assert_allclose(new_x, [1.0, 1.0, 3.0])
    np.testing.assert_allclose(new_y, [10.0, 20.0, 20.0])


def test_apply_nan_policy_ffill_leading_nan_stays_nan():
    """先頭がNaNの場合、埋める値が無いためNaNのまま残る(pandasのffillと同じ)"""
    x = np.array([np.nan, 2.0, 3.0])
    y = np.array([np.nan, 20.0, 30.0])
    new_x, new_y = _apply_nan_policy(x, y, 'ffill')
    assert np.isnan(new_x[0])
    assert np.isnan(new_y[0])
    np.testing.assert_allclose(new_x[1:], [2.0, 3.0])


def test_apply_nan_policy_drop_removes_rows_with_either_axis_nan():
    x = np.array([1.0, 2.0, 3.0, 4.0])
    y = np.array([10.0, np.nan, 30.0, np.nan])
    new_x, new_y = _apply_nan_policy(x, y, 'drop')
    np.testing.assert_allclose(new_x, [1.0, 3.0])
    np.testing.assert_allclose(new_y, [10.0, 30.0])


def test_apply_nan_policy_drop_handles_datetime_x_without_error():
    """日付軸(datetime64)のXでもdtype変換エラーにならないこと"""
    x = pd.to_datetime(['2024-01-01', '2024-01-02', 'NaT', '2024-01-04']).to_numpy()
    y = np.array([1.0, np.nan, 3.0, 4.0])
    new_x, new_y = _apply_nan_policy(x, y, 'drop')
    assert len(new_x) == 2  # index1(y=NaN)とindex2(x=NaT)が落ちる
    np.testing.assert_allclose(new_y, [1.0, 4.0])


def test_apply_nan_policy_no_nan_data_unchanged_in_value():
    x = np.array([1.0, 2.0, 3.0])
    y = np.array([10.0, 20.0, 30.0])
    for policy in ('ffill', 'drop'):
        new_x, new_y = _apply_nan_policy(x, y, policy)
        np.testing.assert_allclose(new_x, x)
        np.testing.assert_allclose(new_y, y)


# --- _compute_stat_label_text(項目C-708: 統計値アンカーラベル) ---

def _make_dataset_for_stats(y_values, fit_result=None):
    df = pd.DataFrame({"x": list(range(len(y_values))), "y": y_values})
    return Dataset(name="d", df=df, x_col_name="x", y_col_name="y", fit_result=fit_result)


def test_compute_stat_label_text_none_dataset():
    assert _compute_stat_label_text(None, 'mean') == "平均 = (データセットなし)"


def test_compute_stat_label_text_mean():
    ds = _make_dataset_for_stats([1.0, 2.0, 3.0, 4.0])
    assert _compute_stat_label_text(ds, 'mean') == "平均 = 2.5"


def test_compute_stat_label_text_std():
    ds = _make_dataset_for_stats([1.0, 2.0, 3.0])
    text = _compute_stat_label_text(ds, 'std')
    assert text.startswith("標準偏差 = ")
    np.testing.assert_allclose(float(text.split('= ')[1]), np.std([1.0, 2.0, 3.0], ddof=1))


def test_compute_stat_label_text_std_insufficient_data():
    ds = _make_dataset_for_stats([1.0])
    assert _compute_stat_label_text(ds, 'std') == "標準偏差 = (データ不足)"


def test_compute_stat_label_text_max_min():
    ds = _make_dataset_for_stats([3.0, 1.0, 4.0, 1.5])
    assert _compute_stat_label_text(ds, 'max') == "最大値 = 4"
    assert _compute_stat_label_text(ds, 'min') == "最小値 = 1"


def test_compute_stat_label_text_ignores_nan_values():
    ds = _make_dataset_for_stats([1.0, np.nan, 3.0])
    assert _compute_stat_label_text(ds, 'mean') == "平均 = 2"


def test_compute_stat_label_text_no_data_after_nan_removal():
    ds = _make_dataset_for_stats([np.nan, np.nan])
    assert _compute_stat_label_text(ds, 'mean') == "平均 = (データなし)"


def test_compute_stat_label_text_r_squared_no_fit():
    ds = _make_dataset_for_stats([1.0, 2.0])
    assert _compute_stat_label_text(ds, 'r_squared') == "R² = (フィット未実行)"


def test_compute_stat_label_text_r_squared_with_fit():
    ds = _make_dataset_for_stats([1.0, 2.0], fit_result={'r_squared': 0.98765})
    assert _compute_stat_label_text(ds, 'r_squared') == "R² = 0.9877"


def test_compute_stat_label_text_unknown_stat_key_used_as_title():
    ds = _make_dataset_for_stats([1.0, 2.0])
    assert _compute_stat_label_text(ds, 'unknown_stat') == "unknown_stat = (未対応の統計値)"


# --- _draw_annotations(): 統計値アンカーラベル(項目C-708)の実描画配線 ---

def test_draw_annotations_stat_label_shows_computed_value(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'annotations': [
        {'type': 'stat', 'dataset_id': ds.dataset_id, 'stat': 'mean', 'xy': (0.05, 0.95), 'color': '#000000'}
    ]}
    canvas.redraw_all([ds], 1, 1, [settings])

    artist = canvas._annotation_artists[0][0]
    assert artist.get_text() == _compute_stat_label_text(ds, 'mean')


@pytest.mark.parametrize("annotation", [
    {'type': 'text', 'text': '注目', 'xy': (1.0, 1.0), 'xytext': (1.0, 1.0), 'color': '#000000'},
    {'type': 'arrow', 'text': 'ピーク', 'xy': (1.0, 1.0), 'xytext': (2.0, 2.0), 'color': '#000000'},
    {'type': 'stat', 'stat': 'mean', 'xy': (0.05, 0.95), 'color': '#000000'},
])
def test_draw_annotations_use_japanese_capable_fonts(canvas, annotation):
    """注釈も軸ラベルの既定と同じ日本語の字体の候補で描く(既定の DejaVu Sans だけだと日本語が □ になる)。"""
    from graphica.gui.mathtext_preview import JP_CAPABLE_FONT_FAMILIES

    ds = _make_dataset(3, show_point_labels=False)
    annotation = dict(annotation, dataset_id=ds.dataset_id)
    canvas.redraw_all([ds], 1, 1, [{'annotations': [annotation]}])

    artist = canvas._annotation_artists[0][0]
    assert artist.get_fontfamily() == JP_CAPABLE_FONT_FAMILIES


def test_draw_annotations_stat_label_uses_axes_transform(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'annotations': [
        {'type': 'stat', 'dataset_id': ds.dataset_id, 'stat': 'mean', 'xy': (0.05, 0.95), 'color': '#000000'}
    ]}
    canvas.redraw_all([ds], 1, 1, [settings])

    artist = canvas._annotation_artists[0][0]
    assert artist.get_transform() == canvas.all_axes[0].transAxes


def test_draw_annotations_stat_label_follows_updated_fit_result(canvas):
    """固定テキストではなく、再描画のたびにfit_resultから再計算される
    (フィット結果を更新すると、既存のラベルの表示も自動的に追従する)。"""
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'annotations': [
        {'type': 'stat', 'dataset_id': ds.dataset_id, 'stat': 'r_squared', 'xy': (0.05, 0.95), 'color': '#000000'}
    ]}
    canvas.redraw_all([ds], 1, 1, [settings])
    assert canvas._annotation_artists[0][0].get_text() == "R² = (フィット未実行)"

    ds.fit_result = {'r_squared': 0.5}
    canvas.redraw_all([ds], 1, 1, [settings])
    assert canvas._annotation_artists[0][0].get_text() == "R² = 0.5"


def test_draw_annotations_stat_label_missing_dataset_shows_placeholder(canvas):
    """紐づくデータセットが削除された(datasetsリストに存在しない)場合でも
    例外にならず、プレースホルダ表示になること。"""
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'annotations': [
        {'type': 'stat', 'dataset_id': 'deleted-id', 'stat': 'mean', 'xy': (0.05, 0.95), 'color': '#000000'}
    ]}
    canvas.redraw_all([ds], 1, 1, [settings])
    assert canvas._annotation_artists[0][0].get_text() == "平均 = (データセットなし)"


def test_draw_annotations_stat_label_without_datasets_arg_falls_back(canvas):
    """datasets引数を省略した既存の呼び出し元(後方互換)でも例外にならない"""
    canvas.redraw_all([], 1, 1, [{}])
    settings = {'annotations': [
        {'type': 'stat', 'dataset_id': 'x', 'stat': 'mean', 'xy': (0.05, 0.95), 'color': '#000000'}
    ]}
    canvas._draw_annotations(canvas.all_axes[0], 0, settings)
    assert canvas._annotation_artists[0][0].get_text() == "平均 = (データセットなし)"


# --- _apply_legend_order ---

def test_apply_legend_order_no_order_returns_unchanged():
    lines, labels = _apply_legend_order(['l1', 'l2'], ['A', 'B'], order=None)
    assert lines == ['l1', 'l2']
    assert labels == ['A', 'B']


def test_apply_legend_order_reorders_by_given_order():
    lines, labels = _apply_legend_order(['l1', 'l2', 'l3'], ['A', 'B', 'C'], order=['C', 'A', 'B'])
    assert labels == ['C', 'A', 'B']
    assert lines == ['l3', 'l1', 'l2']


def test_apply_legend_order_unlisted_labels_appended_in_original_order():
    """orderに無いラベル(新規追加されたデータセット等)は、元の描画順のまま末尾に回る"""
    lines, labels = _apply_legend_order(['l1', 'l2', 'l3'], ['A', 'B', 'C'], order=['C'])
    assert labels == ['C', 'A', 'B']
    assert lines == ['l3', 'l1', 'l2']


# --- _safe_multiple_locator ---

def test_safe_multiple_locator_normal_interval_unchanged():
    locator = _safe_multiple_locator(1.0, axis_min=0, axis_max=10)
    assert isinstance(locator, ticker.MultipleLocator)
    assert locator._edge.step == pytest.approx(1.0)


def _ticks_in(locator, vmin, vmax):
    ticks = locator.tick_values(vmin, vmax)
    return ticks[(ticks >= vmin) & (ticks <= vmax)]


def test_safe_multiple_locator_too_fine_interval_is_coarsened():
    """軸範囲に対して目盛りが多すぎる間隔を指定すると、自動的に粗く調整される"""
    locator = _safe_multiple_locator(0.001, axis_min=0, axis_max=1000)
    assert len(_ticks_in(locator, 0, 1000)) <= MAX_TICKS_PER_AXIS + 1


def test_safe_multiple_locator_stays_bounded_when_the_view_is_zoomed_out_later():
    """描いた後にマウスで大きく縮小しても目盛りが増えすぎず、範囲を戻せば設定の間隔に戻る。"""
    locator = _safe_multiple_locator(1.0, axis_min=0, axis_max=10)
    assert len(_ticks_in(locator, -1e6, 1e6)) <= MAX_TICKS_PER_AXIS + 1
    assert list(_ticks_in(locator, 0, 10)) == pytest.approx(list(range(11)))


def test_safe_multiple_locator_zero_range_unchanged():
    locator = _safe_multiple_locator(1.0, axis_min=5, axis_max=5)
    assert locator._edge.step == pytest.approx(1.0)


# --- _sci_each_formatter ---

def test_sci_each_formatter_zero():
    fmt = _sci_each_formatter()
    assert fmt(0) == "0"


def test_sci_each_formatter_positive_value():
    fmt = _sci_each_formatter()
    assert fmt(2.5e8) == r"$2.5\times10^{8}$"


def test_sci_each_formatter_negative_value():
    fmt = _sci_each_formatter()
    assert fmt(-3.0e5) == r"$-3.0\times10^{5}$"


def test_sci_each_formatter_rounding_carries_to_next_exponent():
    """仮数部が丸めで10.0になるケース(例: 9.999e9)は、桁を繰り上げて1.0×10^10に補正する"""
    fmt = _sci_each_formatter()
    assert fmt(9.999e9) == r"$1.0\times10^{10}$"


# --- _apply_tick_format_mode ---

@pytest.fixture
def axis():
    fig, ax = plt.subplots()
    yield ax.xaxis
    plt.close(fig)


def test_apply_tick_format_mode_auto_does_not_change_formatter(axis):
    original_formatter = axis.get_major_formatter()
    _apply_tick_format_mode(axis, mode=0)
    assert axis.get_major_formatter() is original_formatter


def test_apply_tick_format_mode_axis_end_scientific(axis):
    _apply_tick_format_mode(axis, mode=1)
    formatter = axis.get_major_formatter()
    assert isinstance(formatter, ticker.ScalarFormatter)


def test_apply_tick_format_mode_per_tick_scientific(axis):
    _apply_tick_format_mode(axis, mode=2)
    formatter = axis.get_major_formatter()
    assert isinstance(formatter, ticker.FuncFormatter)
    assert formatter(2.5e8) == r"$2.5\times10^{8}$"


def test_apply_tick_format_mode_always_plain(axis):
    _apply_tick_format_mode(axis, mode=3)
    formatter = axis.get_major_formatter()
    assert isinstance(formatter, ticker.ScalarFormatter)
    formatter.set_locs([1e8, 2e8, 3e8])
    label = formatter(2e8)
    assert "10^" not in label


# --- _apply_tick_decimal_places (実機フィードバック: 目盛りの小数点以下桁数) ---

def test_apply_tick_decimal_places_auto_does_not_change_formatter(axis):
    """-1(既定、「自動」)は_apply_tick_format_mode()が設定したフォーマッタを変更しない。"""
    _apply_tick_format_mode(axis, mode=1)
    formatter_after_mode = axis.get_major_formatter()
    _apply_tick_decimal_places(axis, -1)
    assert axis.get_major_formatter() is formatter_after_mode


def test_apply_tick_decimal_places_none_does_not_change_formatter(axis):
    original_formatter = axis.get_major_formatter()
    _apply_tick_decimal_places(axis, None)
    assert axis.get_major_formatter() is original_formatter


def test_apply_tick_decimal_places_zero_formats_as_integer():
    _apply_tick_decimal_places_and_check(0, 3.14159, "3")


def test_apply_tick_decimal_places_two_formats_two_digits():
    _apply_tick_decimal_places_and_check(2, 3.14159, "3.14")


def test_apply_tick_decimal_places_overrides_exponential_format_mode(axis):
    """
    指数表記モード(mode=1)が先に適用されていても、小数点以下桁数が
    明示的に指定されていれば常に固定小数点表記で上書きすること。
    """
    _apply_tick_format_mode(axis, mode=1)
    _apply_tick_decimal_places(axis, 1)
    formatter = axis.get_major_formatter()
    assert isinstance(formatter, ticker.FormatStrFormatter)
    assert formatter(1234.5) == "1234.5"


def _apply_tick_decimal_places_and_check(decimals, value, expected):
    fig, ax = plt.subplots()
    try:
        _apply_tick_decimal_places(ax.xaxis, decimals)
        formatter = ax.xaxis.get_major_formatter()
        assert isinstance(formatter, ticker.FormatStrFormatter)
        assert formatter(value) == expected
    finally:
        plt.close(fig)


# --- データ点ラベルの表示上限(項目105: 大量データでのフリーズ防止) ---

def _make_dataset(n_points, show_point_labels=True):
    df = pd.DataFrame({"x": range(n_points), "y": range(n_points)})
    return Dataset(name="d", df=df, x_col_name="x", y_col_name="y",
                    show_point_labels=show_point_labels)


@pytest.fixture
def canvas():
    c = MplCanvas(width=4, height=3, dpi=80)
    yield c
    plt.close(c.fig)


def test_point_labels_drawn_when_within_limit(canvas):
    canvas.point_label_max_points = 100
    ds = _make_dataset(10)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert len(canvas.all_axes[0].texts) == 10


def test_point_labels_skipped_when_over_limit(canvas):
    """点数がpoint_label_max_pointsを超えるデータセットには、フリーズ防止のためラベルを描画しない"""
    canvas.point_label_max_points = 5
    ds = _make_dataset(10)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert len(canvas.all_axes[0].texts) == 0


def test_point_labels_default_limit_matches_module_constant(canvas):
    assert canvas.point_label_max_points == DEFAULT_POINT_LABEL_MAX_POINTS


def test_point_labels_are_clipped_to_axes(canvas):
    """Text/Annotationは既定でclip_on=False。マスク解除で軸範囲外の点が
    再表示された際、ラベルだけが枠外にはみ出て画像/SVG出力に残るのを防ぐため、
    データ点ラベルは明示的にclip_on=Trueで描画する(マーカー自体は
    Line2D/PathCollectionの既定clip_on=Trueと挙動を揃える)。"""
    canvas.point_label_max_points = 100
    ds = _make_dataset(10)
    canvas.redraw_all([ds], 1, 1, [{}])
    texts = canvas.all_axes[0].texts
    assert len(texts) == 10
    assert all(t.get_clip_on() for t in texts)


# --- SVGエクスポートでのテキスト保持(項目108) ---
# エクスポート/コピー機能は matplotlib.rc_context({'svg.fonttype': 'none'}) を
# 一時的に適用してからSVGを書き出すことで、目盛りの数字や凡例の文字を
# パス(図形)ではなく実際のテキスト要素として出力する。ここではその根幹の
# 仕組み(rc_contextの効果)を、実際に使われるMplCanvasの描画結果で検証する。

def test_svg_export_default_fonttype_does_not_preserve_text_elements(canvas):
    """デフォルト(svg.fonttype='path')では、ラベル文字は<text>要素として出力されない"""
    import io
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.all_axes[0].set_title("Sample Title")

    buf = io.BytesIO()
    canvas.fig.savefig(buf, format="svg")
    svg_text = buf.getvalue().decode("utf-8")
    assert "<text" not in svg_text


def test_svg_export_with_fonttype_none_preserves_text_elements(canvas):
    """svg.fonttype='none'を適用すると、タイトル等の文字が<text>要素として出力される"""
    import io
    import matplotlib as mpl
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.all_axes[0].set_title("Sample Title")

    buf = io.BytesIO()
    with mpl.rc_context({"svg.fonttype": "none"}):
        canvas.fig.savefig(buf, format="svg")
    svg_text = buf.getvalue().decode("utf-8")
    assert "<text" in svg_text


def test_svg_export_with_fonttype_path_outlines_text_elements(canvas):
    """svg.fonttype='path'(項目88)では、文字が<text>要素として出力されない"""
    import io
    import matplotlib as mpl
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.all_axes[0].set_title("Sample Title")

    buf = io.BytesIO()
    with mpl.rc_context({"svg.fonttype": "path"}):
        canvas.fig.savefig(buf, format="svg")
    svg_text = buf.getvalue().decode("utf-8")
    assert "<text" not in svg_text


# --- 軸ラベルの表示/非表示トグル(実機フィードバック、項目127追加分) ---

def test_axis_label_shown_by_default(canvas):
    """今の既定の設定(表示のフラグを含む)で、軸ラベルが出る。"""
    from graphica.core.axis_settings import AXIS_SETTING_DEFAULTS

    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{**AXIS_SETTING_DEFAULTS, 'x_label': 'X軸', 'y_label': 'Y軸'}])
    ax = canvas.all_axes[0]
    assert ax.get_xlabel() == 'X軸'
    assert ax.get_ylabel() == 'Y軸'


def test_axis_label_hidden_when_visible_flag_false(canvas):
    """テキスト(x_label)自体はそのままでも、x_label_visible=Falseなら描画されない。"""
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{'x_label': 'X軸', 'x_label_visible': False, 'y_label': 'Y軸', 'y_label_visible': False}])
    ax = canvas.all_axes[0]
    assert ax.get_xlabel() == ''
    assert ax.get_ylabel() == ''


def test_axis_label_visible_defaults_to_true_for_legacy_settings(canvas):
    """x_label_visible/y_label_visibleキーの無い(この機能追加前の)設定でも、
    従来通りテキストがあればそのまま表示される。"""
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{'x_label': 'X軸', 'y_label': 'Y軸'}])
    ax = canvas.all_axes[0]
    assert ax.get_xlabel() == 'X軸'
    assert ax.get_ylabel() == 'Y軸'


# --- グリッド線の詳細カスタマイズ(項目82) ---
# X軸/Y軸・主目盛/補助目盛それぞれに独立した線種・太さ・透過度を設定できることと、
# 設定キーが無い(この機能追加前に保存された)プロジェクトを読み込んでも、
# 従来通りの見た目になることを検証する。

def _minor_gridlines(axis):
    """軸(xaxis/yaxis)の補助目盛グリッド線Line2Dのリストを返す。
    Axis.get_gridlines() は主目盛分しか返さないため、補助目盛側は
    get_minor_ticks() 経由で各Tickの.gridlineを取る。"""
    return [tick.gridline for tick in axis.get_minor_ticks()]


def test_grid_hidden_by_default_when_grid_visible_false(canvas):
    """grid_visible が無い(またはFalseの)設定では、主目盛グリッド線は非表示のまま"""
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert ax.xaxis.get_gridlines()[0].get_visible() is False
    assert ax.yaxis.get_gridlines()[0].get_visible() is False


def test_grid_major_style_defaults_match_previous_hardcoded_appearance():
    """grid_visible=True だが線種/太さ/透過度のキーが無い(旧プロジェクト)場合、
    この機能追加前と同じ見た目(実線・太さ0.8・alpha=1.0)になる(後方互換性)"""
    c = MplCanvas(width=4, height=3, dpi=80)
    ds = _make_dataset(5, show_point_labels=False)
    c.redraw_all([ds], 1, 1, [{'grid_visible': True}])
    ax = c.all_axes[0]
    for gridline in (ax.xaxis.get_gridlines()[0], ax.yaxis.get_gridlines()[0]):
        assert gridline.get_visible() is True
        assert gridline.get_linestyle() == '-'
        assert gridline.get_linewidth() == pytest.approx(0.8)
        assert gridline.get_alpha() == pytest.approx(1.0)
    plt.close(c.fig)


def test_grid_minor_style_defaults_match_previous_hardcoded_appearance():
    """補助グリッドについても同様に、旧来のデフォルト(破線・太さ0.5・alpha=1.0)を再現する"""
    c = MplCanvas(width=4, height=3, dpi=80)
    ds = _make_dataset(5, show_point_labels=False)
    settings = {
        'grid_visible': True, 'minor_grid_visible': True,
        'x_minor_ticks_visible': True, 'x_minor_tick_interval': 0.5,
        'y_minor_ticks_visible': True, 'y_minor_tick_interval': 0.5,
    }
    c.redraw_all([ds], 1, 1, [settings])
    ax = c.all_axes[0]
    for gridline in (_minor_gridlines(ax.xaxis)[0], _minor_gridlines(ax.yaxis)[0]):
        assert gridline.get_visible() is True
        assert gridline.get_linestyle() == '--'
        assert gridline.get_linewidth() == pytest.approx(0.5)
        assert gridline.get_alpha() == pytest.approx(1.0)
    plt.close(c.fig)


def test_grid_custom_style_applies_independently_per_axis_and_major_minor():
    """X/Y軸・主/補助それぞれに指定した独立の線種/太さ/透過度が、
    それぞれ対応するAxesのグリッド線にだけ反映されることを検証する"""
    c = MplCanvas(width=4, height=3, dpi=80)
    ds = _make_dataset(5, show_point_labels=False)
    settings = {
        'grid_visible': True, 'minor_grid_visible': True,
        'x_minor_ticks_visible': True, 'x_minor_tick_interval': 0.5,
        'y_minor_ticks_visible': True, 'y_minor_tick_interval': 0.5,
        'x_major_grid_linestyle': ':', 'x_major_grid_width': 2.0, 'x_major_grid_alpha': 0.3,
        'y_major_grid_linestyle': '-.', 'y_major_grid_width': 1.5, 'y_major_grid_alpha': 0.6,
        'x_minor_grid_linestyle': '--', 'x_minor_grid_width': 0.3, 'x_minor_grid_alpha': 0.2,
        'y_minor_grid_linestyle': ':', 'y_minor_grid_width': 0.4, 'y_minor_grid_alpha': 0.9,
    }
    c.redraw_all([ds], 1, 1, [settings])
    ax = c.all_axes[0]

    x_major = ax.xaxis.get_gridlines()[0]
    assert (x_major.get_linestyle(), x_major.get_linewidth(), x_major.get_alpha()) == (':', pytest.approx(2.0), pytest.approx(0.3))

    y_major = ax.yaxis.get_gridlines()[0]
    assert (y_major.get_linestyle(), y_major.get_linewidth(), y_major.get_alpha()) == ('-.', pytest.approx(1.5), pytest.approx(0.6))

    x_minor = _minor_gridlines(ax.xaxis)[0]
    assert (x_minor.get_linestyle(), x_minor.get_linewidth(), x_minor.get_alpha()) == ('--', pytest.approx(0.3), pytest.approx(0.2))

    y_minor = _minor_gridlines(ax.yaxis)[0]
    assert (y_minor.get_linestyle(), y_minor.get_linewidth(), y_minor.get_alpha()) == (':', pytest.approx(0.4), pytest.approx(0.9))
    plt.close(c.fig)


# --- プロットへのグラデーション適用(項目79) ---
# 線ストロークグラデーション(LineCollection)と塗りグラデーション(imshow+クリップ
# パス)の両方について、gradient_enabled=False(デフォルト)では従来どおりの
# 描画(回帰が無いこと)を、gradient_enabled=True では期待するArtist種別に
# 切り替わることを検証する。

def _make_line_dataset(gradient_enabled=False, gradient_target='line', plot_type='Line'):
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0, 3.0], "y": [0.0, 1.0, 4.0, 9.0]})
    return Dataset(
        name="line_ds", df=df, x_col_name="x", y_col_name="y",
        plot_type=plot_type, color='#112233', gradient_color2='#ffffff',
        gradient_enabled=gradient_enabled, gradient_target=gradient_target,
    )


def _make_area_dataset(gradient_enabled=False, gradient_target='fill'):
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0, 3.0], "y": [1.0, 2.0, 3.0, 2.0]})
    return Dataset(
        name="area_ds", df=df, x_col_name="x", y_col_name="y",
        plot_type='Area', color='#112233', gradient_color2='#ffffff',
        gradient_enabled=gradient_enabled, gradient_target=gradient_target,
    )


def test_gradient_disabled_line_matches_previous_line2d_behavior(canvas):
    """gradient_enabled=False(デフォルト)の 'Line' は、従来どおりLine2Dが1本だけ
    描画される(LineCollectionには切り替わらない、後方互換の回帰確認)"""
    ds = _make_line_dataset(gradient_enabled=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert isinstance(ds.artist, Line2D)
    assert len(ax.lines) == 1
    assert len(ax.collections) == 0


def test_gradient_disabled_area_matches_previous_artist_count(canvas):
    """gradient_enabled=False の 'Area' は、従来どおり fill_between(collection 1つ)
    + 輪郭のLine2D(1本)という組み合わせのまま変わらない"""
    ds = _make_area_dataset(gradient_enabled=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(ax.lines) == 1
    assert len(ax.collections) == 1
    assert len(ax.images) == 0


def test_gradient_line_enabled_uses_linecollection_with_two_color_cmap(canvas):
    """gradient_target='line' で有効化すると、'Line'はLine2DではなくLineCollectionに
    切り替わり、cmapの両端が開始色(color)・終端色(gradient_color2)になる"""
    ds = _make_line_dataset(gradient_enabled=True, gradient_target='line')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]

    assert isinstance(ds.artist, LineCollection)
    assert len(ax.lines) == 0  # 通常のLine2Dとしては描画されない

    cmap = ds.artist.get_cmap()
    start_rgba = cmap(0.0)
    end_rgba = cmap(1.0)
    import matplotlib.colors as mcolors
    assert start_rgba[:3] == pytest.approx(mcolors.to_rgb('#112233'), abs=1e-6)
    assert end_rgba[:3] == pytest.approx(mcolors.to_rgb('#ffffff'), abs=1e-6)

    # 各線分に、線に沿った位置(0〜1)を表す配列が割り当てられている
    array = ds.artist.get_array()
    assert array is not None
    assert len(array) == len(ds.x_data) - 1


def test_gradient_line_enabled_autoscales_axis_to_data_range(canvas):
    """add_collection()経由のLineCollectionでも、通常のax.plot()と同様に
    軸のオートスケールがデータ範囲に追従すること(見落としがちな落とし穴の確認)"""
    ds = _make_line_dataset(gradient_enabled=True, gradient_target='line')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]

    x_min, x_max = ax.get_xlim()
    y_min, y_max = ax.get_ylim()
    assert x_min <= ds.x_data.min() and x_max >= ds.x_data.max()
    assert y_min <= ds.y_data.min() and y_max >= ds.y_data.max()


def test_gradient_target_fill_only_keeps_line_as_plain_line2d(canvas):
    """'Line'に対して(本来意味を持たない)gradient_target='fill'を指定しても
    クラッシュせず、線は従来通りの単色Line2Dのまま描画される(防御的な後方互換)"""
    ds = _make_line_dataset(gradient_enabled=True, gradient_target='fill', plot_type='Line')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert isinstance(ds.artist, Line2D)
    assert len(ax.collections) == 0


def test_gradient_fill_enabled_creates_clipped_imshow(canvas):
    """gradient_target='fill' の 'Area' は、fill_betweenの代わりにクリップパス付きの
    imshow(AxesImage)で塗り領域を描画する"""
    ds = _make_area_dataset(gradient_enabled=True, gradient_target='fill')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]

    assert len(ax.images) == 1
    image = ax.images[0]
    assert isinstance(image, AxesImage)
    assert image.get_clip_path() is not None
    assert ds.artist is image
    # 塗りに使われたのと同じ輪郭線(通常のLine2D、対象='fill'のみなのでグラデーション化されない)も引き続き描画される
    assert len(ax.lines) == 1


def test_gradient_both_target_on_area_creates_gradient_line_and_gradient_fill(canvas):
    """gradient_target='both' の 'Area' は、線・塗りの両方がグラデーション化される"""
    ds = _make_area_dataset(gradient_enabled=True, gradient_target='both')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]

    assert len(ax.images) == 1
    assert ax.images[0].get_clip_path() is not None
    assert len(ax.lines) == 0  # 輪郭線もLineCollection化されるため、Line2Dはゼロ本
    assert any(isinstance(c, LineCollection) for c in ax.collections)


def test_gradient_line_with_single_point_falls_back_to_plain_line(canvas):
    """データ点が1つ以下だとセグメントが作れないため、例外を出さず通常の線として描画する"""
    df = pd.DataFrame({"x": [1.0], "y": [2.0]})
    ds = Dataset(
        name="single", df=df, x_col_name="x", y_col_name="y",
        plot_type='Line', gradient_enabled=True, gradient_target='line',
    )
    canvas.redraw_all([ds], 1, 1, [{}])
    assert isinstance(ds.artist, Line2D)


# --- ウォーターフォールプロット(項目80、項目109で独立フラグに変更) ---
# plot_typeとは独立した waterfall_enabled=True のデータセットだけを対象に、
# 同一サブプロット上でリスト順に0始まりの積み重ねインデックスを振り、X/Yを
# それぞれ (index * waterfall_offset_x, index * waterfall_offset_y) だけずらして
# 描画する。実装は通常の2D Axesの範囲内(mpl_toolkits.mplot3dは使わない疑似3D)。
# plot_typeはLine/Scatter/Line+Scatter/Area/Barのどれでも組み合わせられる。

def _make_waterfall_dataset(name, x, y, offset_x=0.0, offset_y=1.0, plot_type='Line', **kwargs):
    df = pd.DataFrame({"x": x, "y": y})
    return Dataset(
        name=name, df=df, x_col_name="x", y_col_name="y",
        plot_type=plot_type, color='#112233', waterfall_enabled=True,
        waterfall_offset_x=offset_x, waterfall_offset_y=offset_y, **kwargs
    )


def test_waterfall_zero_offset_matches_plain_line_position(canvas):
    """offset=(0,0)の単独ウォーターフォール有効データセットは、積み重ね
    インデックス0番目として何もずらされないため、通常の'Line'と同じ位置に
    描画される(回帰防止のためのベースライン確認)。"""
    x, y = [0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0]
    ds_line = Dataset(name="line", df=pd.DataFrame({"x": x, "y": y}),
                       x_col_name="x", y_col_name="y", plot_type='Line', color='#112233')
    ds_waterfall = _make_waterfall_dataset("wf", x, y, offset_x=0.0, offset_y=0.0)

    canvas.redraw_all([ds_line], 1, 1, [{}])
    line_x, line_y = list(ds_line.artist.get_xdata()), list(ds_line.artist.get_ydata())

    canvas.redraw_all([ds_waterfall], 1, 1, [{}])
    assert isinstance(ds_waterfall.artist, Line2D)
    assert list(ds_waterfall.artist.get_xdata()) == pytest.approx(line_x)
    assert list(ds_waterfall.artist.get_ydata()) == pytest.approx(line_y)


def test_waterfall_two_datasets_shift_by_stacking_index(canvas):
    """ウォーターフォール有効な2件のデータセットは、リスト順で0,1のインデックスを
    振られ、2件目はX方向に1*offset_x、Y方向に1*offset_yだけずれた位置に描画される。"""
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    ds0 = _make_waterfall_dataset("wf0", x, y, offset_x=1.0, offset_y=2.0)
    ds1 = _make_waterfall_dataset("wf1", x, y, offset_x=1.0, offset_y=2.0)

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])

    assert list(ds0.artist.get_xdata()) == pytest.approx(x)
    assert list(ds0.artist.get_ydata()) == pytest.approx(y)
    assert list(ds1.artist.get_xdata()) == pytest.approx([v + 1.0 for v in x])
    assert list(ds1.artist.get_ydata()) == pytest.approx([v + 2.0 for v in y])


# --- Dataset.nan_policy の描画への反映(項目C-201、_draw_dataでの実配線) ---

def test_draw_data_default_nan_policy_gap_leaves_nan_in_drawn_line(canvas):
    """既定'gap'は導入前からの挙動そのまま(NaNが描画データにも残る、
    matplotlibが自然に線を切る)。"""
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0, 3.0], "y": [0.0, np.nan, 2.0, 3.0]})
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y", plot_type='Line', color='#112233')

    canvas.redraw_all([ds], 1, 1, [{}])

    assert len(ds.artist.get_xdata()) == 4
    assert np.isnan(ds.artist.get_ydata()[1])


def test_draw_data_nan_policy_drop_removes_nan_points_from_drawn_line(canvas):
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0, 3.0], "y": [0.0, np.nan, 2.0, 3.0]})
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y", plot_type='Line', color='#112233',
                 nan_policy='drop')

    canvas.redraw_all([ds], 1, 1, [{}])

    assert list(ds.artist.get_xdata()) == pytest.approx([0.0, 2.0, 3.0])
    assert list(ds.artist.get_ydata()) == pytest.approx([0.0, 2.0, 3.0])


def test_draw_data_nan_policy_ffill_fills_drawn_line():
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0], "y": [1.0, np.nan, 3.0]})
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y", plot_type='Line', color='#112233',
                 nan_policy='ffill')
    c = MplCanvas(width=4, height=3, dpi=80)
    try:
        c.redraw_all([ds], 1, 1, [{}])
        assert list(ds.artist.get_ydata()) == pytest.approx([1.0, 1.0, 3.0])
    finally:
        plt.close(c.fig)


def test_draw_data_nan_policy_does_not_mutate_underlying_dataset_data(canvas):
    """nan_policyは描画専用の変換であり、Dataset.x_data/y_data(フィット等の
    他の消費者が使う生データ)自体は変更されないこと。"""
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0, 3.0], "y": [0.0, np.nan, 2.0, 3.0]})
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y", plot_type='Line', color='#112233',
                 nan_policy='drop')

    canvas.redraw_all([ds], 1, 1, [{}])

    assert len(ds.y_data) == 4
    assert np.isnan(ds.y_data[1])


def test_waterfall_non_waterfall_datasets_unaffected_and_excluded_from_index(canvas):
    """同じサブプロットにウォーターフォール無効のデータセットが混在していても、
    積み重ねインデックスの計算には参加せず、位置も一切ずらされない。有効な
    データセット側のインデックス付番も、無効なデータセットを無視して有効な
    もの同士だけの順序で振られる。"""
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    ds_line = Dataset(name="line", df=pd.DataFrame({"x": x, "y": y}),
                       x_col_name="x", y_col_name="y", plot_type='Line', color='#445566')
    ds_wf0 = _make_waterfall_dataset("wf0", x, y, offset_x=1.0, offset_y=2.0)
    ds_wf1 = _make_waterfall_dataset("wf1", x, y, offset_x=1.0, offset_y=2.0)

    # 無効なデータセットをリストの先頭・間に挟んでも結果が変わらないこと
    canvas.redraw_all([ds_line, ds_wf0, ds_wf1], 1, 1, [{}])

    assert list(ds_line.artist.get_xdata()) == pytest.approx(x)
    assert list(ds_line.artist.get_ydata()) == pytest.approx(y)
    # wf0 は0番目のまま(lineに割り込まれてもインデックスは変わらない)
    assert list(ds_wf0.artist.get_xdata()) == pytest.approx(x)
    assert list(ds_wf0.artist.get_ydata()) == pytest.approx(y)
    # wf1 は1番目
    assert list(ds_wf1.artist.get_xdata()) == pytest.approx([v + 1.0 for v in x])
    assert list(ds_wf1.artist.get_ydata()) == pytest.approx([v + 2.0 for v in y])


def test_waterfall_combines_with_scatter_plot_type(canvas):
    """項目109: ウォーターフォールはplot_typeとは独立したフラグなので、
    'Scatter'と組み合わせても(マーカー描画のまま)ずらされて描画される。"""
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    from matplotlib.collections import PathCollection
    ds = _make_waterfall_dataset("wf_scatter", x, y, offset_x=1.0, offset_y=2.0,
                                  plot_type='Scatter')

    canvas.redraw_all([ds], 1, 1, [{}])

    assert isinstance(ds.artist, PathCollection)
    offsets = ds.artist.get_offsets()
    assert list(offsets[:, 0]) == pytest.approx(x)  # index 0 → シフト無し
    assert list(offsets[:, 1]) == pytest.approx(y)


def test_waterfall_combines_with_line_plus_scatter_plot_type(canvas):
    """項目109: 'Line+Scatter'と組み合わせても、線+マーカーの両方が
    積み重ねインデックス分ずれた位置に描画される。"""
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    ds0 = _make_waterfall_dataset("wf0", x, y, offset_x=1.0, offset_y=2.0,
                                   plot_type='Line+Scatter')
    ds1 = _make_waterfall_dataset("wf1", x, y, offset_x=1.0, offset_y=2.0,
                                   plot_type='Line+Scatter')

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])

    assert isinstance(ds0.artist, Line2D)
    assert list(ds0.artist.get_xdata()) == pytest.approx(x)
    assert list(ds1.artist.get_xdata()) == pytest.approx([v + 1.0 for v in x])
    assert list(ds1.artist.get_ydata()) == pytest.approx([v + 2.0 for v in y])
    # linestyle/markerも通常通り指定・反映できる(専用種別ではなくなったため)
    assert ds1.artist.get_linestyle() == '-'


def test_waterfall_with_category_x_axis_does_not_crash(canvas):
    """文字列カテゴリX軸(Barの主要用途)にウォーターフォールを適用すると、
    以前はds.x_data(文字列のobject配列)に数値のXオフセットを加算しようとして
    TypeErrorでredraw_all全体がクラッシュしていた(過去の見落とし)。カテゴリ軸
    ではXオフセットをスキップし、Yオフセットのみ適用することで、縦方向の
    積み重ね表示自体は維持しつつクラッシュを防ぐ。"""
    x, y = ['a', 'b', 'c'], [1.0, 2.0, 3.0]
    ds0 = Dataset(name="wf0", df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y",
                   plot_type='Bar', color='#112233', waterfall_enabled=True,
                   waterfall_offset_x=1.0, waterfall_offset_y=2.0)
    ds1 = Dataset(name="wf1", df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y",
                   plot_type='Bar', color='#334455', waterfall_enabled=True,
                   waterfall_offset_x=1.0, waterfall_offset_y=2.0)

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])  # 例外が出なければOK

    ax = canvas.all_axes[0]
    assert len(ax.patches) == 6  # 2データセット x 3カテゴリ = 6本の棒


def test_grid_minor_hidden_when_minor_grid_visible_false():
    """主グリッドはONでも補助グリッドがOFFなら、補助目盛グリッド線は表示されない
    (X/Y独立カスタマイズ導入後も、この既存の on/off 挙動は変わらない)"""
    c = MplCanvas(width=4, height=3, dpi=80)
    ds = _make_dataset(5, show_point_labels=False)
    settings = {
        'grid_visible': True, 'minor_grid_visible': False,
        'x_minor_ticks_visible': True, 'x_minor_tick_interval': 0.5,
        'y_minor_ticks_visible': True, 'y_minor_tick_interval': 0.5,
    }
    c.redraw_all([ds], 1, 1, [settings])
    ax = c.all_axes[0]
    assert _minor_gridlines(ax.xaxis)[0].get_visible() is False
    assert _minor_gridlines(ax.yaxis)[0].get_visible() is False
    plt.close(c.fig)


# --- 誤差の表示形式(項目C-502: エラーバー/誤差バンド/両方) ---
# matplotlibの errorbar(fmt='none') 自体もキャップ/バー用のLineCollectionを
# ax.collectionsに追加するため、fill_between(PolyCollection)の有無は
# 型で区別する。

from matplotlib.collections import PolyCollection


def _make_dataset_with_yerr(error_display='bar'):
    df = pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [10.0, 20.0, 30.0], "yerr": [1.0, 2.0, 1.5]})
    return Dataset(name="d", df=df, x_col_name="x", y_col_name="y", y_err_col_name="yerr",
                    error_display=error_display)


def _poly_collections(ax):
    return [c for c in ax.collections if isinstance(c, PolyCollection)]


def test_error_display_bar_draws_errorbar_but_no_band(canvas):
    ds = _make_dataset_with_yerr(error_display='bar')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(ax.containers) == 1  # errorbar
    assert _poly_collections(ax) == []  # fill_between(誤差バンド)無し


def test_error_display_band_draws_fill_between_but_no_errorbar(canvas):
    ds = _make_dataset_with_yerr(error_display='band')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(ax.containers) == 0
    assert len(_poly_collections(ax)) == 1  # fill_between


def test_error_display_both_draws_errorbar_and_band(canvas):
    ds = _make_dataset_with_yerr(error_display='both')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(ax.containers) == 1
    assert len(_poly_collections(ax)) == 1


def test_error_band_fill_between_covers_y_plus_minus_yerr(canvas):
    ds = _make_dataset_with_yerr(error_display='band')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    band = _poly_collections(ax)[0]
    path = band.get_paths()[0]
    ys = path.vertices[:, 1]
    # y ± yerr = [9,21], [18,22], [28.5,31.5] の範囲に収まっているはず
    assert ys.min() == pytest.approx(9.0)
    assert ys.max() == pytest.approx(31.5)


def test_error_display_without_error_columns_draws_neither(canvas):
    """X/Y誤差列が未設定なら、error_displayの値に関わらず何も描画しない"""
    df = pd.DataFrame({"x": [1.0, 2.0], "y": [10.0, 20.0]})
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y", error_display='both')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(ax.containers) == 0
    assert len(ax.collections) == 0


# --- 曲線フィットの信頼帯・予測帯(項目C-405) ---

def _make_fit_dataset_with_band(fit_band_display="confidence"):
    df = pd.DataFrame({
        "x_fit": [0.0, 1.0, 2.0],
        "y_fit": [1.0, 2.0, 3.0],
        "y_lower": [0.5, 1.5, 2.5],
        "y_upper": [1.5, 2.5, 3.5],
    })
    return Dataset(name="Fit (d)", df=df, x_col_name="x_fit", y_col_name="y_fit",
                    fit_band_display=fit_band_display)


def test_fit_band_display_confidence_draws_fill_between(canvas):
    ds = _make_fit_dataset_with_band(fit_band_display="confidence")
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(_poly_collections(ax)) == 1


def test_fit_band_display_none_draws_no_band(canvas):
    ds = _make_fit_dataset_with_band(fit_band_display=None)
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert _poly_collections(ax) == []


def test_fit_band_display_set_but_columns_missing_draws_no_band():
    """fit_band_displayが設定されていても、実際にy_lower/y_upper列が無い
    (古いプロジェクトファイル等)場合は描画をスキップし、KeyErrorで落ちない。"""
    df = pd.DataFrame({"x_fit": [0.0, 1.0], "y_fit": [1.0, 2.0]})
    ds = Dataset(name="Fit (d)", df=df, x_col_name="x_fit", y_col_name="y_fit",
                 fit_band_display="confidence")
    c = MplCanvas()
    c.redraw_all([ds], 1, 1, [{}])
    ax = c.all_axes[0]
    assert _poly_collections(ax) == []
    plt.close(c.fig)


def test_fit_band_fill_between_covers_lower_to_upper(canvas):
    ds = _make_fit_dataset_with_band(fit_band_display="prediction")
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    band = _poly_collections(ax)[0]
    ys = band.get_paths()[0].vertices[:, 1]
    assert ys.min() == pytest.approx(0.5)
    assert ys.max() == pytest.approx(3.5)


def test_error_display_defaults_to_bar():
    ds = Dataset(name="d", df=pd.DataFrame({'x': [1], 'y': [1]}), x_col_name='x', y_col_name='y')
    assert ds.error_display == 'bar'


# --- パネルラベルの自動採番(項目C-712) ---

def test_panel_label_for_index_single_letters():
    assert MplCanvas._panel_label_for_index(0) == 'a'
    assert MplCanvas._panel_label_for_index(1) == 'b'
    assert MplCanvas._panel_label_for_index(25) == 'z'


def test_panel_label_for_index_double_letters_after_z():
    assert MplCanvas._panel_label_for_index(26) == 'aa'
    assert MplCanvas._panel_label_for_index(27) == 'ab'
    assert MplCanvas._panel_label_for_index(51) == 'az'
    assert MplCanvas._panel_label_for_index(52) == 'ba'


def test_redraw_all_draws_panel_labels_when_enabled(canvas):
    ds0 = _make_dataset(3, show_point_labels=False)
    ds1 = Dataset(name="d2", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0, ds1], 1, 2, [{}, {}], panel_labels_enabled=True)
    texts0 = [t.get_text() for t in canvas.all_axes[0].texts]
    texts1 = [t.get_text() for t in canvas.all_axes[1].texts]
    assert "(a)" in texts0
    assert "(b)" in texts1


def test_redraw_all_omits_panel_labels_when_disabled(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}], panel_labels_enabled=False)
    assert list(canvas.all_axes[0].texts) == []


def test_redraw_all_panel_labels_default_to_disabled(canvas):
    """panel_labels_enabled引数を省略した既存の呼び出し(後方互換)では描画されない"""
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert list(canvas.all_axes[0].texts) == []


# --- 項目C-601: 軸共有(sharex/sharey) ---

def test_redraw_all_share_x_axis_links_axes_and_hides_inner_labels(canvas):
    ds0 = _make_dataset(3, show_point_labels=False)
    ds1 = Dataset(name="d2", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0, ds1], 2, 1, [{}, {}], share_x_axis=True)
    ax0, ax1 = canvas.all_axes
    assert ax0.get_shared_x_axes().joined(ax0, ax1)
    # 上段(row 0, 最下行ではない)はX軸目盛りラベルが隠れる
    assert ax0.xaxis.get_tick_params()['labelbottom'] is False
    # 最下行(row 1)はラベルを維持する
    assert ax1.xaxis.get_tick_params()['labelbottom'] is True


def test_redraw_all_share_y_axis_links_axes_and_hides_inner_labels(canvas):
    ds0 = _make_dataset(3, show_point_labels=False)
    ds1 = Dataset(name="d2", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0, ds1], 1, 2, [{}, {}], share_y_axis=True)
    ax0, ax1 = canvas.all_axes
    assert ax0.get_shared_y_axes().joined(ax0, ax1)
    # 左列(col 0)はラベルを維持する
    assert ax0.yaxis.get_tick_params()['labelleft'] is True
    # 右列(col 1, 最左列ではない)はY軸目盛りラベルが隠れる
    assert ax1.yaxis.get_tick_params()['labelleft'] is False


def test_redraw_all_share_axis_default_disabled_no_linking(canvas):
    ds0 = _make_dataset(3, show_point_labels=False)
    ds1 = Dataset(name="d2", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0, ds1], 1, 2, [{}, {}])
    ax0, ax1 = canvas.all_axes
    assert not ax0.get_shared_x_axes().joined(ax0, ax1)
    assert not ax0.get_shared_y_axes().joined(ax0, ax1)
    assert ax0.xaxis.get_tick_params()['labelbottom'] is True
    assert ax1.yaxis.get_tick_params()['labelleft'] is True


# --- 項目C-602: 単位変換の第2X軸 ---

def test_redraw_all_adds_secondary_x_axis_when_source_and_target_units_set(canvas):
    ds = Dataset(name="d", df=pd.DataFrame({"x": [400.0, 500.0, 600.0], "y": [1.0, 2.0, 3.0]}),
                 x_col_name="x", y_col_name="y")
    settings = {'x_secondary_axis_source_unit': 'nm', 'x_secondary_axis_target_unit': 'eV'}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    secondary_axes = [child for child in ax.child_axes if child.get_xlabel() == 'eV(エネルギー)']
    assert len(secondary_axes) == 1


def test_redraw_all_omits_secondary_x_axis_when_units_not_set(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert ax.child_axes == []


def test_redraw_all_omits_secondary_x_axis_when_source_and_target_equal(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'x_secondary_axis_source_unit': 'nm', 'x_secondary_axis_target_unit': 'nm'}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    assert ax.child_axes == []


def test_redraw_all_omits_secondary_x_axis_when_only_one_unit_set(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'x_secondary_axis_source_unit': 'nm', 'x_secondary_axis_target_unit': 'none'}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    assert ax.child_axes == []


def test_redraw_all_skips_secondary_x_axis_when_range_includes_zero(canvas):
    """波長0nm相当はnm<->eV等の変換でinf/nanになりmatplotlibが例外を投げるため、
    そのケースでは第2X軸自体を追加せず、メインの描画は正常に完了すること
    (X軸範囲が0を含む場合のクラッシュ回避、実データでautoscaleが0始まりに
    なるのは珍しくない)。"""
    ds = Dataset(name="d", df=pd.DataFrame({"x": [0.0, 100.0, 200.0], "y": [1.0, 2.0, 3.0]}),
                 x_col_name="x", y_col_name="y")
    settings = {'x_secondary_axis_source_unit': 'nm', 'x_secondary_axis_target_unit': 'eV'}
    result = canvas.redraw_all([ds], 1, 1, [settings])  # 例外が出なければOK
    assert result is not None
    ax = canvas.all_axes[0]
    assert ax.child_axes == []


def test_secondary_x_axis_uses_bounded_locator_for_extreme_converted_range(canvas):
    """
    実機フィードバック(ログで確認): matplotlib.ticker "Locator attempting to
    generate N ticks...exceeds Locator.MAXTICKS"警告。nm<->cm^-1/Hz等の
    反比例変換では、主軸側は常識的な範囲でも第2X軸側の値域が桁違いに広がる
    ことがあり、既定のAutoLocatorに任せきりだと極端に多い目盛りを生成しようと
    していた。MaxNLocatorを明示していることで、変換後の値域がどれだけ
    極端でも目盛り本数が妥当な範囲に収まることを確認する。
    """
    ds = Dataset(name="d", df=pd.DataFrame({"x": [1.0, 1000.0], "y": [1.0, 2.0]}),
                 x_col_name="x", y_col_name="y")
    settings = {'x_secondary_axis_source_unit': 'nm', 'x_secondary_axis_target_unit': 'Hz'}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    secondary_ax = [child for child in ax.child_axes if child.get_xlabel() == 'Hz(周波数)'][0]
    locator = secondary_ax.xaxis.get_major_locator()
    assert isinstance(locator, ticker.MaxNLocator)
    tick_values = locator.tick_values(*secondary_ax.get_xlim())
    assert len(tick_values) <= 20


def test_secondary_x_axis_ticks_reflect_converted_values(canvas):
    ds = Dataset(name="d", df=pd.DataFrame({"x": [400.0, 500.0, 600.0], "y": [1.0, 2.0, 3.0]}),
                 x_col_name="x", y_col_name="y")
    settings = {'x_secondary_axis_source_unit': 'nm', 'x_secondary_axis_target_unit': 'eV'}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    secondary_ax = [child for child in ax.child_axes if child.get_xlabel() == 'eV(エネルギー)'][0]
    from graphica.core.unit_conversion import convert_x_axis_unit
    primary_xlim = ax.get_xlim()
    expected = convert_x_axis_unit(np.array(primary_xlim), 'nm', 'eV')
    np.testing.assert_allclose(sorted(secondary_ax.get_xlim()), sorted(expected), rtol=1e-6)


# --- 項目C-003フェーズ1: update_single_axis (1つのAxesだけの軽量再描画) ---

def test_update_single_axis_does_not_touch_other_axes_identity(canvas):
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    ds1 = Dataset(name="d1", df=pd.DataFrame({"x": [1, 2], "y": [5, 6]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0, ds1], 1, 2, [{}, {}])
    ax1_before = canvas.all_axes[1]

    canvas.update_single_axis(0, [ds0, ds1], {}, rows=1, cols=2)

    assert canvas.all_axes[1] is ax1_before
    assert len(canvas.all_axes[1].lines) == 1  # 他のAxesの中身も無傷


def test_update_single_axis_redraws_the_target_axis_data(canvas):
    ds = Dataset(name="d", df=pd.DataFrame({"x": [1, 2, 3], "y": [4, 5, 6]}), x_col_name="x", y_col_name="y")
    canvas.redraw_all([ds], 1, 1, [{}])
    assert len(canvas.all_axes[0].lines) == 1

    ds.df = pd.DataFrame({"x": [1, 2, 3, 4], "y": [4, 5, 6, 7]})
    canvas.update_single_axis(0, [ds], {}, rows=1, cols=1)

    line = canvas.all_axes[0].lines[0]
    assert len(line.get_xdata()) == 4


def test_update_single_axis_no_op_for_out_of_range_index(canvas):
    ds = Dataset(name="d", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y")
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.update_single_axis(5, [ds], {}, rows=1, cols=1)  # 例外が出なければOK


def test_update_single_axis_rebuilds_twinx_without_duplicating_it(canvas):
    ds_primary = Dataset(name="p", df=pd.DataFrame({"x": [1, 2], "y": [1, 2]}), x_col_name="x", y_col_name="y")
    ds_secondary = Dataset(name="s", df=pd.DataFrame({"x": [1, 2], "y": [10, 20]}), x_col_name="x", y_col_name="y",
                           use_secondary_y=True)
    canvas.redraw_all([ds_primary, ds_secondary], 1, 1, [{}])
    assert canvas.all_secondary_axes[0] is not None
    secondary_before = canvas.all_secondary_axes[0]

    canvas.update_single_axis(0, [ds_primary, ds_secondary], {}, rows=1, cols=1)

    assert canvas.all_secondary_axes[0] is not None
    assert canvas.all_secondary_axes[0] is not secondary_before  # 作り直された
    assert len(canvas.fig.axes) == 2  # 副軸が積み重なっていない


def test_update_single_axis_removes_secondary_axis_when_no_longer_needed(canvas):
    ds = Dataset(name="d", df=pd.DataFrame({"x": [1, 2], "y": [1, 2]}), x_col_name="x", y_col_name="y",
                 use_secondary_y=True)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert canvas.all_secondary_axes[0] is not None

    ds.use_secondary_y = False
    canvas.update_single_axis(0, [ds], {}, rows=1, cols=1)

    assert canvas.all_secondary_axes[0] is None
    assert len(canvas.fig.axes) == 1


def test_update_single_axis_preserves_shared_axis_inner_label_hiding(canvas):
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    ds1 = Dataset(name="d1", df=pd.DataFrame({"x": [1, 2], "y": [5, 6]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0, ds1], 2, 1, [{}, {}], share_x_axis=True)
    assert canvas.all_axes[0].xaxis.get_tick_params()['labelbottom'] is False

    # ax.cla()がtick_paramsをリセットするため、update_single_axis側で
    # 再適用されないとラベルが復活してしまう(share_x_axis=Trueを渡し忘れた
    # 場合の回帰を検知する)。
    canvas.update_single_axis(0, [ds0, ds1], {}, rows=2, cols=1, share_x_axis=True)
    assert canvas.all_axes[0].xaxis.get_tick_params()['labelbottom'] is False


def test_update_single_axis_free_layout_cols_zero_does_not_crash(canvas):
    """自由配置レイアウトではcols=0が渡されうる(行/列の概念が無いため)。
    _apply_shared_axis_tick_visibility内のdivmod(axis_index, cols)が
    ZeroDivisionErrorを起こさないことを確認する。"""
    ds = Dataset(name="d", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y")
    canvas.redraw_all([ds], 0, 0, [{'free_rect': (0.1, 0.1, 0.8, 0.8)}], layout_mode='free')
    canvas.update_single_axis(0, [ds], {}, rows=0, cols=0)  # 例外が出なければOK


# --- 項目C-003フェーズ2: update_all_axes_appearance_and_data
#     (パネルラベル/ダークモード切替のような、全Axesを均一に触るが軸の
#     所属自体は変えないトリガー専用の軽量な全体更新) ---

def test_update_all_axes_appearance_and_data_does_not_recreate_axes(canvas):
    """redraw_all()と異なりfig.clf()を経由しないため、Axesオブジェクト自体の
    アイデンティティは呼び出し前後で変わらない。"""
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    ds1 = Dataset(name="d1", df=pd.DataFrame({"x": [1, 2], "y": [5, 6]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0, ds1], 1, 2, [{}, {}])
    axes_before = list(canvas.all_axes)

    canvas.update_all_axes_appearance_and_data([ds0, ds1], 1, 2, [{}, {}])

    assert canvas.all_axes[0] is axes_before[0]
    assert canvas.all_axes[1] is axes_before[1]


def test_update_all_axes_appearance_and_data_redraws_every_axis(canvas):
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    ds1 = Dataset(name="d1", df=pd.DataFrame({"x": [1, 2], "y": [5, 6]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0, ds1], 1, 2, [{}, {}])

    ds0.df = pd.DataFrame({"x": [1, 2, 3], "y": [3, 4, 5]})
    ds1.df = pd.DataFrame({"x": [1, 2, 3], "y": [5, 6, 7]})
    canvas.update_all_axes_appearance_and_data([ds0, ds1], 1, 2, [{}, {}])

    assert len(canvas.all_axes[0].lines[0].get_xdata()) == 3
    assert len(canvas.all_axes[1].lines[0].get_xdata()) == 3


def test_update_all_axes_appearance_and_data_returns_secondary_visible_global(canvas):
    ds_primary = Dataset(name="p", df=pd.DataFrame({"x": [1, 2], "y": [1, 2]}), x_col_name="x", y_col_name="y")
    ds_secondary = Dataset(name="s", df=pd.DataFrame({"x": [1, 2], "y": [10, 20]}), x_col_name="x", y_col_name="y",
                           use_secondary_y=True)
    canvas.redraw_all([ds_primary, ds_secondary], 1, 1, [{}])

    result = canvas.update_all_axes_appearance_and_data([ds_primary, ds_secondary], 1, 1, [{}])

    assert result is True
    assert canvas.all_secondary_axes[0] is not None


def test_update_all_axes_appearance_and_data_draws_panel_labels_when_enabled(canvas):
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    ds1 = Dataset(name="d1", df=pd.DataFrame({"x": [1, 2], "y": [5, 6]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0, ds1], 1, 2, [{}, {}])

    canvas.update_all_axes_appearance_and_data([ds0, ds1], 1, 2, [{}, {}], panel_labels_enabled=True)

    texts0 = [t.get_text() for t in canvas.all_axes[0].texts]
    texts1 = [t.get_text() for t in canvas.all_axes[1].texts]
    assert "(a)" in texts0
    assert "(b)" in texts1


def test_update_all_axes_appearance_and_data_sets_facecolor_from_dark_mode(canvas):
    import matplotlib.colors as mcolors
    from graphica.gui.canvas import DARK_FIGURE_FACECOLOR
    ds = Dataset(name="d", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y")
    canvas.redraw_all([ds], 1, 1, [{}])

    canvas.dark_mode = True
    canvas.update_all_axes_appearance_and_data([ds], 1, 1, [{}])

    assert canvas.fig.get_facecolor() == pytest.approx(mcolors.to_rgba(DARK_FIGURE_FACECOLOR))


def test_update_all_axes_appearance_and_data_skips_tight_layout_for_free_layout(canvas, monkeypatch):
    """自由配置レイアウトではredraw_all()同様tight_layout()を呼ばない
    (呼ばれたら例外を投げるモックで検知する)。"""
    ds = Dataset(name="d", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y")
    canvas.redraw_all([ds], 0, 0, [{'free_rect': (0.1, 0.1, 0.8, 0.8)}], layout_mode='free')
    monkeypatch.setattr(
        canvas.fig, "tight_layout",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("tight_layout should not be called for free layout")),
    )
    canvas.update_all_axes_appearance_and_data([ds], 0, 0, [{'free_rect': (0.1, 0.1, 0.8, 0.8)}], layout_mode='free')


def test_update_all_axes_appearance_and_data_swallows_tight_layout_value_error(canvas, monkeypatch):
    ds = Dataset(name="d", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y")
    canvas.redraw_all([ds], 1, 1, [{}])
    monkeypatch.setattr(
        canvas.fig, "tight_layout",
        lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")),
    )
    canvas.update_all_axes_appearance_and_data([ds], 1, 1, [{}])  # 例外が伝播しなければOK


def test_update_all_axes_appearance_and_data_skips_axes_without_matching_settings(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 2, [{}])
    assert len(canvas.all_axes) == 2

    canvas.update_all_axes_appearance_and_data([ds], 1, 2, [{}])

    assert len(canvas.all_axes) == 2  # 引き続き2枚のまま(作り直されていない)


# --- 項目C-003フェーズ3b: add_free_axis/remove_last_free_axis
#     (自由配置レイアウトのサブプロット追加/削除専用の軽量パス) ---

def test_add_free_axis_appends_new_axis_without_touching_existing_ones(canvas):
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    canvas.redraw_all([ds0], 0, 0, [{'free_rect': (0.1, 0.1, 0.4, 0.4)}], layout_mode='free')
    axis0_before = canvas.all_axes[0]

    canvas.add_free_axis([ds0], {'free_rect': (0.55, 0.55, 0.4, 0.4)})

    assert len(canvas.all_axes) == 2
    assert canvas.all_axes[0] is axis0_before
    assert canvas.all_secondary_axes[1] is None
    assert len(canvas.axis_is_date_x) == 2
    assert len(canvas.axis_is_category_x) == 2


def test_add_free_axis_draws_data_for_datasets_targeting_new_index(canvas):
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    ds1 = Dataset(name="d1", df=pd.DataFrame({"x": [1, 2], "y": [5, 6]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all([ds0], 0, 0, [{'free_rect': (0.1, 0.1, 0.4, 0.4)}], layout_mode='free')

    canvas.add_free_axis([ds0, ds1], {'free_rect': (0.55, 0.55, 0.4, 0.4)})

    assert len(canvas.all_axes[1].lines) == 1


def test_add_free_axis_draws_panel_label_when_enabled(canvas):
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    canvas.redraw_all([ds0], 0, 0, [{'free_rect': (0.1, 0.1, 0.4, 0.4)}], layout_mode='free')

    canvas.add_free_axis([ds0], {'free_rect': (0.55, 0.55, 0.4, 0.4)}, panel_labels_enabled=True)

    texts = [t.get_text() for t in canvas.all_axes[1].texts]
    assert "(b)" in texts


def test_remove_last_free_axis_removes_only_the_last_axis(canvas):
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    ds1 = Dataset(name="d1", df=pd.DataFrame({"x": [1, 2], "y": [5, 6]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    canvas.redraw_all(
        [ds0, ds1], 0, 0,
        [{'free_rect': (0.1, 0.1, 0.4, 0.4)}, {'free_rect': (0.55, 0.55, 0.4, 0.4)}],
        layout_mode='free',
    )
    axis0_before = canvas.all_axes[0]

    canvas.remove_last_free_axis([ds0, ds1])

    assert len(canvas.all_axes) == 1
    assert canvas.all_axes[0] is axis0_before
    assert len(canvas.fig.axes) == 1


def test_remove_last_free_axis_removes_secondary_axis_too(canvas):
    ds_primary = Dataset(name="p", df=pd.DataFrame({"x": [1, 2], "y": [1, 2]}), x_col_name="x", y_col_name="y",
                         subplot_target=0)
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=1)
    ds_secondary = Dataset(name="s", df=pd.DataFrame({"x": [1, 2], "y": [10, 20]}), x_col_name="x", y_col_name="y",
                           subplot_target=1, use_secondary_y=True)
    canvas.redraw_all(
        [ds_primary, ds0, ds_secondary], 0, 0,
        [{'free_rect': (0.1, 0.1, 0.4, 0.4)}, {'free_rect': (0.55, 0.55, 0.4, 0.4)}],
        layout_mode='free',
    )
    assert canvas.all_secondary_axes[1] is not None

    canvas.remove_last_free_axis([ds_primary, ds0, ds_secondary])

    assert len(canvas.all_axes) == 1
    assert len(canvas.fig.axes) == 1  # 副軸も一緒に取り除かれている


def test_remove_last_free_axis_cleans_up_annotation_state_for_removed_index(canvas):
    ds0 = Dataset(name="d0", df=pd.DataFrame({"x": [1, 2], "y": [3, 4]}), x_col_name="x", y_col_name="y",
                  subplot_target=0)
    settings1 = {
        'free_rect': (0.55, 0.55, 0.4, 0.4),
        'annotations': [{'type': 'text', 'xy': (1, 1), 'text': 'hi'}],
    }
    canvas.redraw_all([ds0], 0, 0, [{'free_rect': (0.1, 0.1, 0.4, 0.4)}, settings1], layout_mode='free')
    assert 1 in canvas._annotation_artists

    canvas.remove_last_free_axis([ds0])

    assert 1 not in canvas._annotation_artists


def test_remove_last_free_axis_noop_when_no_axes(canvas):
    canvas.remove_last_free_axis([])  # 例外が出なければOK
    assert canvas.all_axes == []


# --- グラフの配色: ダークは gui/theme.py のトークンと連動、ライトは書き出す図の見た目なので固定 ---

# GUI 刷新の前のトークンの値。UI の配色を変えても、ライトで書き出す図は変わらない
_FROZEN_LIGHT_FIGURE_COLORS = {
    'LIGHT_FIGURE_FACECOLOR': '#FFFFFF', 'LIGHT_AXES_FACECOLOR': '#FFFFFF', 'LIGHT_TEXT_COLOR': '#1B1F1E',
    'LIGHT_LEGEND_FACECOLOR': '#EEF0F3', 'LIGHT_LEGEND_EDGECOLOR': '#C9CDCB', 'LIGHT_GRID_COLOR': '#C9CDCB',
}


def test_light_figure_colors_are_frozen():
    from graphica.gui.rendering import common
    for name, value in _FROZEN_LIGHT_FIGURE_COLORS.items():
        assert getattr(common, name) == value, name

def test_figure_and_axes_facecolor_constants_match_theme_surface_token():
    from graphica.gui.canvas import (
        LIGHT_FIGURE_FACECOLOR, LIGHT_AXES_FACECOLOR,
        DARK_FIGURE_FACECOLOR, DARK_AXES_FACECOLOR,
    )
    from graphica.gui.theme import LIGHT_TOKENS, DARK_TOKENS

    assert LIGHT_FIGURE_FACECOLOR == LIGHT_AXES_FACECOLOR == LIGHT_TOKENS['surface']
    assert DARK_FIGURE_FACECOLOR == DARK_TOKENS['surface']
    assert DARK_AXES_FACECOLOR == DARK_TOKENS['surface']


def test_text_color_constants_match_theme_text_primary_token():
    from graphica.gui.canvas import LIGHT_TEXT_COLOR, DARK_TEXT_COLOR
    from graphica.gui.theme import DARK_TOKENS

    assert LIGHT_TEXT_COLOR == _FROZEN_LIGHT_FIGURE_COLORS['LIGHT_TEXT_COLOR']
    assert DARK_TEXT_COLOR == DARK_TOKENS['text_primary']


def test_legend_color_constants_match_theme_surface2_and_border_strong_tokens():
    from graphica.gui.canvas import (
        LIGHT_LEGEND_FACECOLOR, LIGHT_LEGEND_EDGECOLOR,
        DARK_LEGEND_FACECOLOR, DARK_LEGEND_EDGECOLOR,
    )
    from graphica.gui.theme import DARK_TOKENS

    assert LIGHT_LEGEND_FACECOLOR == _FROZEN_LIGHT_FIGURE_COLORS['LIGHT_LEGEND_FACECOLOR']
    assert LIGHT_LEGEND_EDGECOLOR == _FROZEN_LIGHT_FIGURE_COLORS['LIGHT_LEGEND_EDGECOLOR']
    assert DARK_LEGEND_FACECOLOR == DARK_TOKENS['surface_2']
    assert DARK_LEGEND_EDGECOLOR == DARK_TOKENS['border_strong']


def test_axes_facecolor_follows_dark_mode_flag(canvas):
    from graphica.gui.theme import LIGHT_TOKENS, DARK_TOKENS
    import matplotlib.colors as mcolors

    ds = _make_dataset(3, show_point_labels=False)

    canvas.dark_mode = False
    canvas.redraw_all([ds], 1, 1, [{}])
    assert canvas.all_axes[0].get_facecolor() == pytest.approx(
        mcolors.to_rgba(LIGHT_TOKENS['surface'])
    )

    canvas.dark_mode = True
    canvas.redraw_all([ds], 1, 1, [{}])
    assert canvas.all_axes[0].get_facecolor() == pytest.approx(
        mcolors.to_rgba(DARK_TOKENS['surface'])
    )


def test_grid_lines_use_theme_border_strong_color(canvas):
    """
    以前グリッド線の色はmatplotlibの既定値(rcParams、テーマと無関係な固定の
    薄灰色)任せだった。border_strongトークンを明示的に使うことを確認する。
    """
    from graphica.gui.theme import DARK_TOKENS
    import matplotlib.colors as mcolors

    ds = _make_dataset(3, show_point_labels=False)

    canvas.dark_mode = False
    canvas.redraw_all([ds], 1, 1, [{'grid_visible': True}])
    gridline = canvas.all_axes[0].xaxis.get_gridlines()[0]
    assert mcolors.to_rgba(gridline.get_color()) == pytest.approx(
        mcolors.to_rgba(_FROZEN_LIGHT_FIGURE_COLORS['LIGHT_GRID_COLOR'])
    )

    canvas.dark_mode = True
    canvas.redraw_all([ds], 1, 1, [{'grid_visible': True}])
    gridline = canvas.all_axes[0].xaxis.get_gridlines()[0]
    assert mcolors.to_rgba(gridline.get_color()) == pytest.approx(
        mcolors.to_rgba(DARK_TOKENS['border_strong'])
    )


# ============================================================================
# 以下、カバレッジギャップ埋め (missing lines) のための追加テスト。
# ============================================================================

def _make_secondary_dataset(name="sec", use_secondary_y=True):
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0], "y": [1.0, 2.0, 3.0]})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y",
                    use_secondary_y=use_secondary_y, plot_type='Line')


# --- redraw_all(): 早期returnとsettings不足時のスキップ ---

def test_redraw_all_returns_false_and_does_nothing_when_subplot_count_zero(canvas):
    result = canvas.redraw_all([], 0, 0, [])
    assert result is False
    assert canvas.all_axes == []


def test_redraw_all_skips_axes_without_matching_settings(canvas):
    """all_plot_settingsがサブプロット数より少ない場合、余った軸には
    データ描画・外観適用のどちらも行われずスキップされる(continue分岐)。"""
    import matplotlib.colors as mcolors
    from graphica.gui.theme import DARK_TOKENS
    canvas.dark_mode = True
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 2, [{}])
    assert len(canvas.all_axes) == 2
    assert canvas.all_axes[0].get_facecolor() == pytest.approx(mcolors.to_rgba(DARK_TOKENS['surface']))
    # 2つ目の軸は_apply_appearanceが呼ばれないため、ダークトークンの背景色になっていない
    assert canvas.all_axes[1].get_facecolor() != pytest.approx(mcolors.to_rgba(DARK_TOKENS['surface']))
    assert len(canvas.all_axes[1].lines) == 0


def test_redraw_all_returns_true_and_creates_secondary_axis_when_dataset_uses_secondary_y(canvas):
    ds = _make_secondary_dataset()
    result = canvas.redraw_all([ds], 1, 1, [{}])
    assert result is True
    assert canvas.all_secondary_axes[0] is not None


# --- redraw_all(): データセットの表示/非表示トグル (項目C-907) ---

def test_redraw_all_excludes_hidden_dataset_from_axes(canvas):
    """visible=Falseのデータセットは描画対象から除外され、Axesにも
    line/artistが残らない(データそのものは削除されず保持されたまま)。"""
    ds_visible = _make_dataset(3, show_point_labels=False)
    ds_visible.name = "visible_ds"
    ds_hidden = _make_dataset(3, show_point_labels=False)
    ds_hidden.name = "hidden_ds"
    ds_hidden.visible = False

    canvas.redraw_all([ds_visible, ds_hidden], 1, 1, [{}])

    assert ds_visible.artist is not None
    # 非表示のデータセットは描画自体が行われないため、artistは更新されずNoneのまま
    assert ds_hidden.artist is None
    assert len(canvas.all_axes[0].lines) == 1


def test_redraw_all_all_datasets_hidden_draws_nothing(canvas):
    """全データセットが非表示の場合でも、subplot_count>0であればAxes自体は
    作られる(空のグラフになるだけでクラッシュしない)。"""
    ds = _make_dataset(3, show_point_labels=False)
    ds.visible = False

    result = canvas.redraw_all([ds], 1, 1, [{}])

    assert len(canvas.all_axes) == 1
    assert len(canvas.all_axes[0].lines) == 0
    assert result is False


def test_redraw_all_missing_visible_attr_defaults_to_shown(canvas):
    """visible属性がインスタンスの__dict__に無い(この機能追加前のpickleを模倣)
    Datasetでも、redraw_all側のgetattr(ds, 'visible', True)フォールバックにより
    通常通り描画される(後方互換の保険。実際にはDataset.__setstate__/from_dict
    側でも既に補われるが、canvas.py単体としての安全網も確認する)。"""
    ds = _make_dataset(3, show_point_labels=False)
    del ds.__dict__['visible']

    canvas.redraw_all([ds], 1, 1, [{}])

    assert len(canvas.all_axes[0].lines) == 1


def test_redraw_all_swallows_tight_layout_value_error(canvas, monkeypatch):
    ds = _make_dataset(3, show_point_labels=False)
    monkeypatch.setattr(
        canvas.fig, "tight_layout",
        lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")),
    )
    # 例外が伝播せず正常に完了することを確認する
    canvas.redraw_all([ds], 1, 1, [{}])


def test_update_appearance_only_swallows_tight_layout_value_error(canvas, monkeypatch):
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    monkeypatch.setattr(
        canvas.fig, "tight_layout",
        lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")),
    )
    # 例外が伝播せず正常に完了することを確認する
    canvas.update_appearance_only([{}])


# --- tight_layout()のFileNotFoundError(実機フィードバック: 環境依存の
#     フォント欠落によるクラッシュ)を3箇所とも吸収することの回帰テスト ---

def test_redraw_all_swallows_tight_layout_file_not_found_error(canvas, monkeypatch):
    """
    実機フィードバック(ログで確認): 一部環境ではmatplotlib自体のインストールが
    不完全でフォールバック用フォント(LastResortHE-Regular.ttf)が欠落しており、
    tight_layout()がFileNotFoundErrorで失敗してアプリ全体がクラッシュしていた。
    """
    ds = _make_dataset(3, show_point_labels=False)
    monkeypatch.setattr(
        canvas.fig, "tight_layout",
        lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("LastResortHE-Regular.ttf")),
    )
    canvas.redraw_all([ds], 1, 1, [{}])


def test_update_appearance_only_swallows_tight_layout_file_not_found_error(canvas, monkeypatch):
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    monkeypatch.setattr(
        canvas.fig, "tight_layout",
        lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("LastResortHE-Regular.ttf")),
    )
    canvas.update_appearance_only([{}])


def test_update_all_axes_appearance_and_data_swallows_tight_layout_file_not_found_error(canvas, monkeypatch):
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    monkeypatch.setattr(
        canvas.fig, "tight_layout",
        lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("LastResortHE-Regular.ttf")),
    )
    canvas.update_all_axes_appearance_and_data([ds], 1, 1, [{}])


# --- _safe_draw(): self.draw()の例外を握りつぶさず必ずログに残す(実機調査) ---

def test_safe_draw_swallows_exception_and_does_not_propagate(canvas, monkeypatch):
    """
    実機調査(macOSの一部環境で、X/Y軸のmin/max変更が反映されないバグ):
    matplotlibのdraw_idle()経由の描画は、matplotlib自身の内部で例外を
    traceback.print_exc()だけで握りつぶしており(コンソールを持たない
    windowedビルドでは行き場がなくログにも残らない)、直接呼んでいる
    self.draw()にはそれすら無かった。_safe_draw()に統一し、例外が
    起きても最低限アプリを止めず、こちらのloggerには必ず記録されることを
    確認する。
    """
    monkeypatch.setattr(canvas, "draw", lambda: (_ for _ in ()).throw(FileNotFoundError("boom")))
    canvas._safe_draw()  # 例外が伝播しなければOK


def test_safe_draw_logs_the_exception(canvas, monkeypatch, caplog):
    monkeypatch.setattr(canvas, "draw", lambda: (_ for _ in ()).throw(FileNotFoundError("boom")))
    with caplog.at_level("ERROR"):
        canvas._safe_draw()
    assert any("boom" in record.message or "描画" in record.message for record in caplog.records)


def test_safe_draw_calls_draw_normally_when_no_exception(canvas):
    calls = []
    canvas.draw = lambda: calls.append(1)
    canvas._safe_draw()
    assert calls == [1]


def test_redraw_all_uses_safe_draw_and_does_not_crash_when_draw_fails(canvas, monkeypatch):
    ds = _make_dataset(3, show_point_labels=False)
    monkeypatch.setattr(canvas, "draw", lambda: (_ for _ in ()).throw(FileNotFoundError("boom")))
    canvas.redraw_all([ds], 1, 1, [{}])  # 例外が伝播しなければOK


def test_update_appearance_only_uses_safe_draw_and_does_not_crash_when_draw_fails(canvas, monkeypatch):
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    monkeypatch.setattr(canvas, "draw", lambda: (_ for _ in ()).throw(FileNotFoundError("boom")))
    canvas.update_appearance_only([{}])  # 例外が伝播しなければOK


def test_update_all_axes_appearance_and_data_uses_safe_draw_and_does_not_crash_when_draw_fails(canvas, monkeypatch):
    ds = _make_dataset(3, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    monkeypatch.setattr(canvas, "draw", lambda: (_ for _ in ()).throw(FileNotFoundError("boom")))
    canvas.update_all_axes_appearance_and_data([ds], 1, 1, [{}])  # 例外が伝播しなければOK


# --- _draw_annotations(): 削除失敗/描画失敗が例外を伝播させない ---

def test_draw_annotations_remove_failure_is_swallowed(canvas):
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [{'type': 'text', 'text': 'hello', 'xy': (0, 0), 'color': '#000000'}]}
    canvas.redraw_all([ds], 1, 1, [settings])
    artist = canvas._annotation_artists[0][0]
    artist.remove = lambda: (_ for _ in ()).throw(ValueError("cannot remove"))
    # 前回分の削除に失敗しても、例外を伝播させず描き直しが続行される
    canvas._draw_annotations(canvas.all_axes[0], 0, settings)


def test_draw_annotations_exception_during_draw_is_logged_and_skipped(canvas, caplog):
    ds = _make_dataset(2, show_point_labels=False)
    # 'xy'キーの無いarrow注釈はann['xy']でKeyErrorになるが、except Exceptionで
    # 捕捉されログに残るだけで、例外は伝播せず他の描画に影響しない。
    settings = {'annotations': [{'type': 'arrow', 'text': 'bad'}]}
    with caplog.at_level("ERROR"):
        canvas.redraw_all([ds], 1, 1, [settings])
    assert canvas._annotation_artists[0] == []


# --- _draw_annotations(): 矢印のバリエーション拡張(項目C-703) ---

def _arrow_annotation(arrow_style=None, arrow_curvature=None, extra=None):
    ann = {'type': 'arrow', 'text': 'a', 'xy': (1.0, 1.0), 'xytext': (2.0, 2.0), 'color': '#000000'}
    if arrow_style is not None:
        ann['arrow_style'] = arrow_style
    if arrow_curvature is not None:
        ann['arrow_curvature'] = arrow_curvature
    if extra:
        ann.update(extra)
    return ann


def test_draw_annotations_arrow_default_style_is_single_arrowstyle(canvas):
    """arrow_styleキーの無い(追加前からの)既存の保存済み注釈は、追加前と
    同じ片矢印('->') になる後方互換の回帰テスト。"""
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [_arrow_annotation()]}
    canvas.redraw_all([ds], 1, 1, [settings])
    artist = canvas._annotation_artists[0][0]
    from matplotlib.patches import ArrowStyle
    assert isinstance(artist.arrow_patch.get_arrowstyle(), ArrowStyle.CurveB)


def test_draw_annotations_arrow_double_style_uses_double_headed_arrowstyle(canvas):
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [_arrow_annotation(arrow_style='double')]}
    canvas.redraw_all([ds], 1, 1, [settings])
    artist = canvas._annotation_artists[0][0]
    from matplotlib.patches import ArrowStyle
    assert isinstance(artist.arrow_patch.get_arrowstyle(), ArrowStyle.CurveAB)


def test_draw_annotations_arrow_bracket_style_uses_bracket_arrowstyle(canvas):
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [_arrow_annotation(arrow_style='bracket')]}
    canvas.redraw_all([ds], 1, 1, [settings])
    artist = canvas._annotation_artists[0][0]
    from matplotlib.patches import ArrowStyle
    assert isinstance(artist.arrow_patch.get_arrowstyle(), ArrowStyle.BracketAB)


def test_draw_annotations_arrow_unknown_style_falls_back_to_single(canvas):
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [_arrow_annotation(arrow_style='bogus')]}
    canvas.redraw_all([ds], 1, 1, [settings])
    artist = canvas._annotation_artists[0][0]
    from matplotlib.patches import ArrowStyle
    assert isinstance(artist.arrow_patch.get_arrowstyle(), ArrowStyle.CurveB)


def test_draw_annotations_arrow_curvature_zero_uses_no_connectionstyle(canvas):
    """曲率0.0(既定)は直線のまま(connectionstyle未指定=matplotlib既定のarc3,rad=0)。"""
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [_arrow_annotation(arrow_curvature=0.0)]}
    canvas.redraw_all([ds], 1, 1, [settings])
    # 例外なく描画できることの確認(connectionstyleオブジェクトの内部構造の
    # 直接比較はmatplotlibのバージョン間で不安定なため避ける)。
    assert len(canvas._annotation_artists[0]) == 1


def test_draw_annotations_arrow_nonzero_curvature_sets_connectionstyle(canvas):
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [_arrow_annotation(arrow_curvature=0.3)]}
    canvas.redraw_all([ds], 1, 1, [settings])
    artist = canvas._annotation_artists[0][0]
    from matplotlib.patches import ConnectionStyle
    assert isinstance(artist.arrow_patch.get_connectionstyle(), ConnectionStyle.Arc3)


def test_draw_annotations_arrow_removed_and_redrawn_on_redraw(canvas):
    """再描画のたびに前回分を削除してから描き直す(vspan/hspanと同じパターン)。"""
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [_arrow_annotation(arrow_style='double')]}
    canvas.redraw_all([ds], 1, 1, [settings])
    first_artist = canvas._annotation_artists[0][0]
    canvas.redraw_all([ds], 1, 1, [settings])
    second_artist = canvas._annotation_artists[0][0]
    assert first_artist is not second_artist
    assert len(canvas._annotation_artists[0]) == 1


# --- _draw_annotations(): 領域ハイライト(vspan/hspan、項目C-701) ---

def test_draw_annotations_vspan_creates_axvspan_patch(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'annotations': [{'type': 'vspan', 'range': (1.0, 3.0), 'color': '#F2A72B', 'alpha': 0.18}]}
    canvas.redraw_all([ds], 1, 1, [settings])

    ax = canvas.all_axes[0]
    assert len(canvas._annotation_artists[0]) == 1
    patch = canvas._annotation_artists[0][0]
    assert patch in ax.patches
    assert patch.get_x() == pytest.approx(1.0)
    assert patch.get_x() + patch.get_width() == pytest.approx(3.0)


def test_draw_annotations_hspan_creates_axhspan_patch(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'annotations': [{'type': 'hspan', 'range': (2.0, 5.0), 'color': '#F2A72B', 'alpha': 0.18}]}
    canvas.redraw_all([ds], 1, 1, [settings])

    ax = canvas.all_axes[0]
    patch = canvas._annotation_artists[0][0]
    assert patch in ax.patches
    assert patch.get_y() == pytest.approx(2.0)
    assert patch.get_y() + patch.get_height() == pytest.approx(5.0)


def test_draw_annotations_region_highlight_uses_missing_key_fallback_defaults(canvas):
    """'color'/'alpha'キーが無い(将来の後方互換)場合でも、フォールバック値で
    落ちずに描画されること。"""
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [{'type': 'vspan', 'range': (0.0, 1.0)}]}
    canvas.redraw_all([ds], 1, 1, [settings])
    assert len(canvas._annotation_artists[0]) == 1


def test_draw_annotations_region_highlight_removed_on_redraw(canvas):
    """再描画のたびに前回分を削除してから描き直す(重複描画しない)。"""
    ds = _make_dataset(2, show_point_labels=False)
    settings = {'annotations': [{'type': 'vspan', 'range': (0.0, 1.0), 'color': '#F2A72B', 'alpha': 0.18}]}
    canvas.redraw_all([ds], 1, 1, [settings])
    canvas.redraw_all([ds], 1, 1, [settings])

    ax = canvas.all_axes[0]
    assert len(canvas._annotation_artists[0]) == 1
    assert sum(1 for p in ax.patches if p is canvas._annotation_artists[0][0]) == 1


# --- _draw_annotations(): インセット(拡大図、項目138、C-711) ---

def _make_inset_dataset(n_points=20):
    df = pd.DataFrame({"x": list(range(n_points)), "y": [i * i for i in range(n_points)]})
    return Dataset(name="d", df=df, x_col_name="x", y_col_name="y", color="#112233")


def test_draw_annotations_inset_creates_child_axes(canvas):
    ds = _make_inset_dataset()
    settings = {'annotations': [{'type': 'inset', 'corner': '右上', 'size': 0.4,
                                  'zoom_x_range': (5, 10), 'color': '#000000'}]}
    canvas.redraw_all([ds], 1, 1, [settings])

    ax = canvas.all_axes[0]
    assert len(ax.child_axes) == 1
    assert len(canvas._annotation_artists[0]) == 4  # inset_ax + mark_insetの3要素


def test_draw_annotations_inset_sets_zoomed_xlim(canvas):
    ds = _make_inset_dataset()
    settings = {'annotations': [{'type': 'inset', 'corner': '右上', 'size': 0.4,
                                  'zoom_x_range': (5, 10), 'color': '#000000'}]}
    canvas.redraw_all([ds], 1, 1, [settings])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert inset_ax.get_xlim() == pytest.approx((5, 10))


def test_draw_annotations_inset_plots_only_data_within_zoom_range(canvas):
    ds = _make_inset_dataset()
    settings = {'annotations': [{'type': 'inset', 'corner': '右上', 'size': 0.4,
                                  'zoom_x_range': (5, 10), 'color': '#000000'}]}
    canvas.redraw_all([ds], 1, 1, [settings])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert len(inset_ax.lines) == 1
    xdata = inset_ax.lines[0].get_xdata()
    assert xdata.min() >= 5 and xdata.max() <= 10


def test_draw_annotations_inset_removed_on_redraw(canvas):
    """再描画のたびに前回分(inset_ax含む)を削除してから描き直す(重複しない)。"""
    ds = _make_inset_dataset()
    settings = {'annotations': [{'type': 'inset', 'corner': '右上', 'size': 0.4,
                                  'zoom_x_range': (5, 10), 'color': '#000000'}]}
    canvas.redraw_all([ds], 1, 1, [settings])
    canvas.redraw_all([ds], 1, 1, [settings])

    ax = canvas.all_axes[0]
    assert len(ax.child_axes) == 1


def test_draw_annotations_inset_ignores_datasets_from_other_subplots(canvas):
    ds0 = _make_inset_dataset()
    ds1 = Dataset(name="other", df=pd.DataFrame({"x": [100, 200], "y": [1, 2]}),
                  x_col_name="x", y_col_name="y", subplot_target=1)
    settings0 = {'annotations': [{'type': 'inset', 'corner': '右上', 'size': 0.4,
                                   'zoom_x_range': (5, 10), 'color': '#000000'}]}
    canvas.redraw_all([ds0, ds1], 1, 2, [settings0, {}])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert len(inset_ax.lines) == 1  # ds1(別サブプロット)は含まれない


def test_draw_annotations_inset_handles_no_points_in_range_without_crashing(canvas):
    ds = _make_inset_dataset()
    settings = {'annotations': [{'type': 'inset', 'corner': '右上', 'size': 0.4,
                                  'zoom_x_range': (1000, 2000), 'color': '#000000'}]}
    canvas.redraw_all([ds], 1, 1, [settings])  # 例外にならないこと

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert len(inset_ax.lines) == 0


# --- 拡大図の Y 範囲と引き出し線の角 ---

def _inset_settings(corner='右上', zoom_x_range=(5, 10), **extra):
    ann = {'type': 'inset', 'corner': corner, 'size': 0.4, 'zoom_x_range': zoom_x_range, 'color': '#000000'}
    ann.update(extra)
    return {'annotations': [ann]}


def _inset_connectors(canvas):
    inset_ax = canvas.all_axes[0].child_axes[0]
    return inset_ax, [p for p in canvas._annotation_artists[0] if isinstance(p, BboxConnector)]


def test_inset_y_range_inside_parent_is_left_to_autoscale(canvas):
    """親の Y 範囲に収まっていれば、自動の範囲(y=25..100 に 5% の余白)のまま。"""
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [_inset_settings()])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert inset_ax.get_autoscaley_on()
    assert inset_ax.get_ylim() == pytest.approx((25 - 3.75, 100 + 3.75))


def test_inset_y_range_is_clipped_to_parent_y_range(canvas):
    """親の Y 範囲が狭いと、印す四角が親の外へはみ出さないよう拡大図の Y 範囲を切り詰める。"""
    settings = _inset_settings()
    settings.update({'y_autoscale': False, 'y_min': 30, 'y_max': 90})
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [settings])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert inset_ax.get_ylim() == pytest.approx((30, 90))


def test_inset_y_range_left_alone_when_zoomed_data_is_outside_parent(canvas):
    """拡大範囲の点がすべて親の範囲外なら、点が見えるよう自動の範囲のまま。"""
    settings = _inset_settings()
    settings.update({'y_autoscale': False, 'y_min': 200, 'y_max': 300})
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [settings])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert inset_ax.get_ylim() == pytest.approx((25 - 3.75, 100 + 3.75))


def test_inset_stored_y_range_is_used_as_is(canvas):
    settings = _inset_settings(zoom_y_range=(10, 500))
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [settings])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert inset_ax.get_ylim() == pytest.approx((10, 500))


def test_inset_clip_follows_parent_y_range_on_appearance_only_redraw(canvas):
    """見た目だけの描き直しで親の Y 範囲が変わったら、注釈を使い回さず切り詰め直す。"""
    ds = _make_inset_dataset()
    settings = _inset_settings()
    canvas.redraw_all([ds], 1, 1, [settings])
    settings.update({'y_autoscale': False, 'y_min': 30, 'y_max': 90})

    canvas.update_appearance_only([settings], datasets=[ds])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert inset_ax.get_ylim() == pytest.approx((30, 90))


def test_inset_upper_right_over_box_below_left_keeps_default_corners(canvas):
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [_inset_settings()])

    _, connectors = _inset_connectors(canvas)
    assert [c.loc1 for c in connectors] == [2, 4]


def test_inset_upper_left_beside_box_uses_corners_that_do_not_cross(canvas):
    """拡大図が左上・四角が右なら、上は右上どうし・下は左下どうしを結ぶ((2, 4) だと拡大図を横切る)。"""
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [_inset_settings(corner='左上', zoom_x_range=(14, 18))])

    _, connectors = _inset_connectors(canvas)
    assert [c.loc1 for c in connectors] == [1, 3]


def test_inset_stored_corners_override_automatic_choice(canvas):
    settings = _inset_settings(corner='左上', zoom_x_range=(14, 18), loc1=3, loc2=4)
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [settings])

    _, connectors = _inset_connectors(canvas)
    assert [c.loc1 for c in connectors] == [3, 4]


@pytest.mark.parametrize("box, inset, expected", [
    ((0.3, 0.1, 0.5, 0.3), (0.55, 0.55, 0.95, 0.95), (2, 4)),   # 拡大図が右上
    ((0.6, 0.1, 0.8, 0.3), (0.05, 0.55, 0.45, 0.95), (1, 3)),   # 拡大図が左上
    ((0.6, 0.6, 0.8, 0.8), (0.05, 0.05, 0.45, 0.45), (2, 4)),   # 拡大図が左下
    ((0.1, 0.6, 0.3, 0.8), (0.55, 0.05, 0.95, 0.45), (1, 3)),   # 拡大図が右下
    ((0.7, 0.05, 0.8, 0.15), (0.55, 0.55, 0.95, 0.95), (3, 4)),  # 四角が拡大図より狭く真下
    ((0.6, 0.6, 0.9, 0.9), (0.55, 0.55, 0.95, 0.95), (2, 4)),   # 重なっている
])
def test_choose_inset_connector_corners(box, inset, expected):
    assert choose_inset_connector_corners(box, inset) == expected


def _segment_crosses_rect(p, q, rect):
    x_lo, x_hi = sorted((rect[0], rect[2]))
    y_lo, y_hi = sorted((rect[1], rect[3]))
    for t in np.linspace(0.0, 1.0, 401)[1:-1]:
        x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
        if x_lo + 1e-6 < x < x_hi - 1e-6 and y_lo + 1e-6 < y < y_hi - 1e-6:
            return True
    return False


def test_chosen_inset_corners_never_cross_either_rect():
    """重ならない配置なら、選んだ角の線はどちらの四角も横切らない。"""
    rng = np.random.default_rng(0)
    checked = 0
    while checked < 300:
        bx, by = rng.uniform(0, 0.8, 2)
        box = (bx, by, bx + rng.uniform(0.02, 0.4), by + rng.uniform(0.02, 0.4))
        ix, iy = rng.uniform(0, 0.6, 2)
        size = rng.uniform(0.15, 0.4)
        inset = (ix, iy, ix + size, iy + size)
        if box[0] < inset[2] and inset[0] < box[2] and box[1] < inset[3] and inset[1] < box[3]:
            continue
        checked += 1
        loc1, loc2 = choose_inset_connector_corners(box, inset)
        box_x0, box_y0, box_x1, box_y1 = box
        box_corners = {1: (box_x1, box_y1), 2: (box_x0, box_y1), 3: (box_x0, box_y0), 4: (box_x1, box_y0)}
        inset_corners = {1: (inset[2], inset[3]), 2: (inset[0], inset[3]),
                         3: (inset[0], inset[1]), 4: (inset[2], inset[1])}
        for loc in (loc1, loc2):
            p, q = box_corners[loc], inset_corners[loc]
            assert not _segment_crosses_rect(p, q, box), (box, inset, loc)
            assert not _segment_crosses_rect(p, q, inset), (box, inset, loc)


def _corner_side(point, extents):
    x_lo, x_hi = sorted((extents[0], extents[2]))
    y_lo, y_hi = sorted((extents[1], extents[3]))
    return (point[0] == pytest.approx(x_hi), point[1] == pytest.approx(y_hi))


@pytest.mark.parametrize("x_invert, y_invert", [(False, False), (True, False), (False, True), (True, True)])
def test_drawn_inset_connectors_join_matching_corners_without_crossing(canvas, x_invert, y_invert):
    """
    実際に描いた線(画面の座標)で確かめる。拡大図も親に合わせて反転するので、四角の角の番号は見た目と入れ替わるが、
    線は見た目で同じ向きの角どうしを結び、どちらの四角も横切らない。
    """
    settings = _inset_settings(corner='左上', zoom_x_range=(14, 18) if not x_invert else (0, 4))
    settings.update({'x_invert': x_invert, 'y_invert': y_invert})
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [settings])

    inset_ax, connectors = _inset_connectors(canvas)
    box = next(p for p in canvas._annotation_artists[0] if isinstance(p, BboxPatch)).bbox
    inset_extents, box_extents = tuple(inset_ax.bbox.extents), tuple(box.extents)
    assert len(connectors) == 2
    for connector in connectors:
        start, end = connector.get_path().vertices[[0, -1]]
        assert _corner_side(start, inset_extents) == _corner_side(end, box_extents)
        for rect in (inset_extents, box_extents):
            assert not _segment_crosses_rect(start, end, rect)


@pytest.mark.parametrize("key, axis_name", [("x_invert", "xaxis"), ("y_invert", "yaxis")])
def test_inset_follows_parent_inversion(canvas, key, axis_name):
    settings = _inset_settings()
    settings[key] = True
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [settings])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert getattr(inset_ax, axis_name).get_inverted()
    assert inset_ax.get_xlim() == pytest.approx((10, 5) if key == "x_invert" else (5, 10))


def test_inset_y_range_is_still_clipped_when_parent_is_inverted(canvas):
    settings = _inset_settings()
    settings.update({'y_autoscale': False, 'y_min': 30, 'y_max': 90, 'y_invert': True})
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [settings])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert inset_ax.get_ylim() == pytest.approx((90, 30))


@pytest.mark.parametrize("key, getter", [("x_log", "get_xscale"), ("y_log", "get_yscale")])
def test_inset_follows_parent_log_scale(canvas, key, getter):
    df = pd.DataFrame({"x": np.arange(1, 21, dtype=float), "y": np.arange(1, 21, dtype=float) ** 2})
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y")
    settings = _inset_settings(zoom_x_range=(5, 10))
    settings[key] = True
    canvas.redraw_all([ds], 1, 1, [settings])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert getattr(inset_ax, getter)() == "log"


def test_inset_stays_linear_and_upright_for_a_plain_parent(canvas):
    canvas.redraw_all([_make_inset_dataset()], 1, 1, [_inset_settings()])

    inset_ax = canvas.all_axes[0].child_axes[0]
    assert (inset_ax.get_xscale(), inset_ax.get_yscale()) == ("linear", "linear")
    assert not inset_ax.xaxis.get_inverted() and not inset_ax.yaxis.get_inverted()


# --- 拡大図の第2 Y 軸 ---

def _secondary_case(canvas, y2_settings=None, zoom_x_range=(5, 10), primary=True):
    datasets = []
    if primary:
        datasets.append(_make_inset_dataset())
    df = pd.DataFrame({"x": list(range(20)), "y": [1000.0 + 50 * i for i in range(20)]})
    datasets.append(Dataset(name="s", df=df, x_col_name="x", y_col_name="y", color="#aa0000", use_secondary_y=True))
    settings = _inset_settings(zoom_x_range=zoom_x_range)
    settings.update(y2_settings or {})
    canvas.redraw_all(datasets, 1, 1, [settings])
    inset_ax, inset_secondary = canvas.all_axes[0].child_axes
    return inset_ax, inset_secondary


def _height_in(axes, y):
    return axes.transAxes.inverted().transform(axes.transData.transform((0.5 * sum(axes.get_xlim()), y)))[1]


def test_inset_draws_secondary_datasets_on_its_own_right_axis(canvas):
    inset_ax, inset_secondary = _secondary_case(canvas)

    assert [line.get_color() for line in inset_ax.lines] == ["#112233"]
    assert [line.get_color() for line in inset_secondary.lines] == ["#aa0000"]
    assert inset_secondary.yaxis.get_ticks_position() == "right"
    assert not inset_secondary.xaxis.get_visible()
    assert inset_secondary.get_xlim() == pytest.approx(inset_ax.get_xlim())
    assert len(canvas._annotation_artists[0]) == 5  # 拡大図 + 第2 Y 軸 + mark_inset の3要素


@pytest.mark.parametrize("y2_settings", [{}, {"y2_invert": True}, {"y2_log": True},
                                         {"y2_autoscale": False, "y2_min": 900, "y2_max": 3000}])
def test_inset_secondary_points_sit_where_they_sit_in_the_parent(canvas, y2_settings):
    """第2 Y 軸の値は、拡大図の中でも、親の図で同じ高さにある第1 Y 軸の値と同じ高さに描かれる。"""
    inset_ax, inset_secondary = _secondary_case(canvas, y2_settings)
    ax, parent_secondary = canvas.all_axes[0], canvas.all_secondary_axes[0]

    for y2 in (1300.0, 1450.0):
        display = parent_secondary.transData.transform((5.0, y2))
        y1 = ax.transData.inverted().transform(display)[1]
        assert _height_in(inset_secondary, y2) == pytest.approx(_height_in(inset_ax, y1))


def test_inset_y_range_covers_secondary_only_data(canvas):
    """範囲内が第2 Y 軸のデータだけでも、拡大図の範囲はそのデータに合わせる(既定の 0〜1 のままにしない)。"""
    inset_ax, inset_secondary = _secondary_case(canvas, primary=False)

    lo, hi = inset_secondary.get_ylim()
    assert lo <= 1250 and hi >= 1500
    assert hi - lo < 400


def test_inset_without_secondary_data_in_range_adds_no_right_axis(canvas):
    df = pd.DataFrame({"x": [100.0, 200.0], "y": [1.0, 2.0]})
    other = Dataset(name="s", df=df, x_col_name="x", y_col_name="y", use_secondary_y=True)
    canvas.redraw_all([_make_inset_dataset(), other], 1, 1, [_inset_settings()])

    assert len(canvas.all_axes[0].child_axes) == 1


def test_inset_secondary_axis_does_not_pile_up_on_single_axis_redraw(canvas):
    """軸だけの描き直し(cla())でも、拡大図の第2 Y 軸は親の子の軸なので一緒に消え、積み重ならない。"""
    _secondary_case(canvas)
    datasets = [_make_inset_dataset()]
    df = pd.DataFrame({"x": list(range(20)), "y": [1000.0 + 50 * i for i in range(20)]})
    datasets.append(Dataset(name="s", df=df, x_col_name="x", y_col_name="y", use_secondary_y=True))

    canvas.update_single_axis(0, datasets, _inset_settings())
    canvas.update_single_axis(0, datasets, _inset_settings())

    assert len(canvas.all_axes[0].child_axes) == 2
    assert len(canvas.fig.axes) == 2  # 親と、親の第2 Y 軸だけ(拡大図の軸は子の軸)


def test_inset_render_key_changes_with_parent_secondary_limits(canvas):
    _secondary_case(canvas)
    ax, parent_secondary = canvas.all_axes[0], canvas.all_secondary_axes[0]
    settings = _inset_settings()
    before = canvas._annotation_render_key(0, settings, [], False, parent_ax=ax)

    parent_secondary.set_ylim(0, 5000)

    assert canvas._annotation_render_key(0, settings, [], False, parent_ax=ax) != before


def test_inset_render_key_changes_with_parent_limits(canvas):
    ds = _make_inset_dataset()
    settings = _inset_settings()
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    before = canvas._annotation_render_key(0, settings, [ds], False, parent_ax=ax)

    ax.set_ylim(30, 90)

    assert canvas._annotation_render_key(0, settings, [ds], False, parent_ax=ax) != before


# --- _enable_element_picking(): BarContainerのpatches個別ピッカー設定 ---

def test_bar_plot_type_enables_picking_on_each_patch(canvas):
    from matplotlib.container import BarContainer
    df = pd.DataFrame({"x": ["a", "b", "c"], "y": [1, 2, 3]})
    ds = Dataset(name="bar_ds", df=df, x_col_name="x", y_col_name="y", plot_type='Bar', color='#112233')
    canvas.redraw_all([ds], 1, 1, [{}])
    assert isinstance(ds.artist, BarContainer)
    for patch in ds.artist.patches:
        assert patch.get_picker() == 5


# --- 階段プロット(項目113、C-503) ---

def test_step_plot_type_uses_steps_post_drawstyle(canvas):
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0, 3.0], "y": [0.0, 1.0, 4.0, 9.0]})
    ds = Dataset(name="step_ds", df=df, x_col_name="x", y_col_name="y", plot_type='Step', color='#112233')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(ax.lines) == 1
    assert ax.lines[0].get_drawstyle() == 'steps-post'


def test_step_plot_type_icon_shows_line_preview():
    from graphica.gui.dataset_style_icon import make_dataset_style_icon
    df = pd.DataFrame({"x": [0.0, 1.0], "y": [0.0, 1.0]})
    ds = Dataset(name="step_ds", df=df, x_col_name="x", y_col_name="y", plot_type='Step', color='#112233')
    icon = make_dataset_style_icon(ds)  # 例外が出なければOK(Line同様プレビューに線を描く)
    assert icon is not None


# --- 2D密度散布図(項目117、C-507) ---

def test_density_scatter_colors_points_by_local_density(canvas):
    rng = np.random.default_rng(0)
    x = np.concatenate([rng.normal(0, 0.2, 30), rng.normal(5, 0.2, 5)])
    y = np.concatenate([rng.normal(0, 0.2, 30), rng.normal(5, 0.2, 5)])
    ds = Dataset(name="density_ds", df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y",
                 plot_type='Density Scatter', color='#112233')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(ax.collections) >= 1
    array = ds.artist.get_array()
    assert array is not None
    assert len(array) == len(x)
    # 密集しているクラスタの点の方が、離れた少数の点より密度が高いはず
    assert array[:30].mean() > array[30:].mean()


def test_density_scatter_falls_back_to_plain_scatter_for_too_few_points(canvas):
    df = pd.DataFrame({"x": [0.0, 1.0], "y": [0.0, 1.0]})
    ds = Dataset(name="density_ds", df=df, x_col_name="x", y_col_name="y",
                 plot_type='Density Scatter', color='#112233')
    canvas.redraw_all([ds], 1, 1, [{}])  # 例外にならないこと
    ax = canvas.all_axes[0]
    assert len(ax.collections) >= 1


def test_density_scatter_falls_back_to_plain_scatter_for_singular_covariance(canvas):
    """全点が同一座標だと共分散行列が特異になりgaussian_kdeが失敗するため、
    通常のScatter(単色)にフォールバックしてクラッシュしないこと。"""
    df = pd.DataFrame({"x": [1.0, 1.0, 1.0], "y": [2.0, 2.0, 2.0]})
    ds = Dataset(name="density_ds", df=df, x_col_name="x", y_col_name="y",
                 plot_type='Density Scatter', color='#112233')
    canvas.redraw_all([ds], 1, 1, [{}])  # 例外にならないこと
    ax = canvas.all_axes[0]
    assert len(ax.collections) >= 1


def test_density_scatter_icon_shows_marker_preview():
    from graphica.gui.dataset_style_icon import make_dataset_style_icon
    df = pd.DataFrame({"x": [0.0, 1.0], "y": [0.0, 1.0]})
    ds = Dataset(name="density_ds", df=df, x_col_name="x", y_col_name="y",
                 plot_type='Density Scatter', color='#112233')
    icon = make_dataset_style_icon(ds)  # 例外が出なければOK
    assert icon is not None


# --- _add_gradient_fill(): X/Y範囲が潰れるケースの補正 ---

def test_add_gradient_fill_handles_all_x_equal(canvas):
    ax = canvas.fig.add_subplot(1, 1, 1)
    im = canvas._add_gradient_fill(ax, [2.0, 2.0, 2.0], [1.0, 2.0, 3.0], '#112233', '#ffffff', 0.5, baseline=0.0)
    assert im is not None


def test_add_gradient_fill_handles_all_y_equal_to_baseline(canvas):
    ax = canvas.fig.add_subplot(1, 1, 1)
    im = canvas._add_gradient_fill(ax, [0.0, 1.0, 2.0], [0.0, 0.0, 0.0], '#112233', '#ffffff', 0.5, baseline=0.0)
    assert im is not None


# --- ウォーターフォールのベースライン計算: 空データセットはスキップされる ---

def test_waterfall_baseline_calculation_skips_dataset_with_empty_data(canvas):
    df_empty = pd.DataFrame({"x": pd.Series([], dtype=float), "y": pd.Series([], dtype=float)})
    ds_empty = Dataset(name="empty_wf", df=df_empty, x_col_name="x", y_col_name="y",
                        plot_type='Line', waterfall_enabled=True, waterfall_offset_y=1.0)
    df_data = pd.DataFrame({"x": [0.0, 1.0], "y": [1.0, 2.0]})
    ds_data = Dataset(name="data_wf", df=df_data, x_col_name="x", y_col_name="y",
                       plot_type='Line', waterfall_enabled=True, waterfall_offset_y=1.0)
    # 空のデータセットが混ざっていてもベースライン計算がクラッシュしない
    canvas.redraw_all([ds_empty, ds_data], 1, 1, [{}])
    assert len(ds_data.artist.get_xdata()) == 2


# --- _apply_appearance()を通じたX軸/Y軸独立の小数点以下桁数(実機フィードバック) ---

def test_apply_appearance_x_and_y_tick_decimals_are_independent(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{'x_tick_decimals': 1, 'y_tick_decimals': 3}])
    ax = canvas.all_axes[0]
    assert ax.xaxis.get_major_formatter()(3.14159) == "3.1"
    assert ax.yaxis.get_major_formatter()(3.14159) == "3.142"


def test_apply_appearance_tick_decimals_default_leaves_formatter_unchanged(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    from matplotlib.ticker import FormatStrFormatter
    assert not isinstance(ax.xaxis.get_major_formatter(), FormatStrFormatter)
    assert not isinstance(ax.yaxis.get_major_formatter(), FormatStrFormatter)


# --- ウォーターフォールのzorderが軸の枠線/目盛を隠さないこと(実機フィードバック) ---

def test_waterfall_zorder_stays_below_default_spine_and_tick_zorder(canvas):
    """
    実機フィードバック(バグ報告): 「ウォーターフォール適用すると枠とかメモリが
    隠れる」。以前は積み重ね数に比例して際限なく大きくなるzorderを使っていた
    ため、トレースが数件あるだけでオクルージョン用fill_betweenのzorderが
    matplotlib既定のスパインzorder(2.5)・目盛zorder(約2.01)を超え、背景色の
    塗りつぶしがそれらを覆い隠していた。トレース本体・オクルージョン用
    fill_betweenの両方のzorderが、トレース数によらず常にそれらを下回ることを
    確認する。
    """
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    datasets = [_make_waterfall_dataset(f"wf{i}", x, y, offset_x=0.5, offset_y=1.0) for i in range(6)]

    canvas.redraw_all(datasets, 1, 1, [{}])

    ax = canvas.all_axes[0]
    spine_zorder = ax.spines['bottom'].get_zorder()
    tick_zorder = ax.xaxis.get_major_ticks()[0].tick1line.get_zorder()
    safe_ceiling = min(spine_zorder, tick_zorder)

    for ds in datasets:
        assert ds.artist.get_zorder() < safe_ceiling
    for collection in ax.collections:  # fill_between()が積むPolyCollection群
        assert collection.get_zorder() < safe_ceiling


def test_waterfall_zorder_preserves_relative_stacking_order(canvas):
    """積み重ねインデックスが小さい(手前の)トレースほど高いzorderを持ち、
    その相対順序がzorderの正規化後も保たれることを確認する。"""
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    datasets = [_make_waterfall_dataset(f"wf{i}", x, y, offset_x=0.5, offset_y=1.0) for i in range(4)]

    canvas.redraw_all(datasets, 1, 1, [{}])

    zorders = [ds.artist.get_zorder() for ds in datasets]
    assert zorders == sorted(zorders, reverse=True)  # 先頭(手前)ほど高い


# --- ウォーターフォールのオクルージョンON/OFF切り替え(実機フィードバック) ---

def test_waterfall_occlusion_enabled_draws_background_fill(canvas):
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    ds0 = _make_waterfall_dataset("wf0", x, y, waterfall_occlusion_enabled=True)
    ds1 = _make_waterfall_dataset("wf1", x, y, waterfall_occlusion_enabled=True)

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])

    ax = canvas.all_axes[0]
    assert len(ax.collections) > 0  # fill_between()によるPolyCollectionが存在する


def test_waterfall_occlusion_disabled_skips_background_fill(canvas):
    """実機フィードバック: 「手前が奥を隠す(オクルージョン)はon/off切り替え
    可能にして」。waterfall_occlusion_enabled=Falseならfill_betweenを描かない。"""
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    ds0 = _make_waterfall_dataset("wf0", x, y, waterfall_occlusion_enabled=False)
    ds1 = _make_waterfall_dataset("wf1", x, y, waterfall_occlusion_enabled=False)

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])

    ax = canvas.all_axes[0]
    assert len(ax.collections) == 0


def test_waterfall_occlusion_toggle_is_per_dataset(canvas):
    """オクルージョンのON/OFFは他の設定と同じくデータセット単位のため、
    同じ軸内で混在させた場合も個別に反映される。"""
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    ds0 = _make_waterfall_dataset("wf0", x, y, waterfall_occlusion_enabled=True)
    ds1 = _make_waterfall_dataset("wf1", x, y, waterfall_occlusion_enabled=False)

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])

    ax = canvas.all_axes[0]
    assert len(ax.collections) == 1  # ds0の分だけfill_betweenが描かれる


# --- ウォーターフォールの斜向/立体風トグル(項目120、C-514) ---

def test_waterfall_depth_shrink_disabled_by_default_keeps_full_amplitude(canvas):
    """既定(waterfall_depth_shrink_enabled=False)では、積み重ねインデックスに
    関わらずY振幅は等倍のまま(従来通り)であること。"""
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    ds0 = _make_waterfall_dataset("wf0", x, y, offset_x=0.0, offset_y=2.0)
    ds1 = _make_waterfall_dataset("wf1", x, y, offset_x=0.0, offset_y=2.0)

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])

    assert list(ds0.artist.get_ydata()) == pytest.approx(y)
    assert list(ds1.artist.get_ydata()) == pytest.approx([v + 2.0 for v in y])


def test_waterfall_depth_shrink_enabled_reduces_amplitude_of_deeper_traces(canvas):
    """waterfall_depth_shrink_enabled=Trueでは、積み重ねインデックスが大きい
    (奥にある)トレースほどY振幅が縮小される。手前(インデックス0)は縮小率1.0
    (従来通り)のまま、以降はwaterfall_depth_shrink_ratio(1ステップあたりの
    縮小率)に従って段階的に縮小される。"""
    x, y = [0.0, 1.0, 2.0], [2.0, 4.0, 6.0]
    ratio = 0.03
    ds0 = _make_waterfall_dataset(
        "wf0", x, y, offset_x=0.0, offset_y=10.0,
        waterfall_depth_shrink_enabled=True, waterfall_depth_shrink_ratio=ratio)
    ds1 = _make_waterfall_dataset(
        "wf1", x, y, offset_x=0.0, offset_y=10.0,
        waterfall_depth_shrink_enabled=True, waterfall_depth_shrink_ratio=ratio)

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])

    # インデックス0(手前)は縮小されない
    assert list(ds0.artist.get_ydata()) == pytest.approx(y)
    # インデックス1(奥)はwaterfall_depth_shrink_ratio分だけ振幅が縮み、
    # その上でオフセットが足される
    expected_scale = 1.0 - ratio
    expected_y1 = [v * expected_scale + 10.0 for v in y]
    assert list(ds1.artist.get_ydata()) == pytest.approx(expected_y1)


def test_waterfall_depth_shrink_ratio_is_configurable_per_dataset(canvas):
    """項目120フォローアップ: waterfall_offset_x/yと同様、縮小率自体も
    ユーザーがスピンボックスで直接指定できる数値であること
    (固定の縮小率ではなく、waterfall_depth_shrink_ratioの値が反映される)。"""
    x, y = [0.0, 1.0, 2.0], [2.0, 4.0, 6.0]
    ds0 = _make_waterfall_dataset(
        "wf0", x, y, offset_x=0.0, offset_y=10.0,
        waterfall_depth_shrink_enabled=True, waterfall_depth_shrink_ratio=0.2)
    ds1 = _make_waterfall_dataset(
        "wf1", x, y, offset_x=0.0, offset_y=10.0,
        waterfall_depth_shrink_enabled=True, waterfall_depth_shrink_ratio=0.2)

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])

    expected_y1 = [v * (1.0 - 0.2) + 10.0 for v in y]
    assert list(ds1.artist.get_ydata()) == pytest.approx(expected_y1)


def test_waterfall_depth_shrink_scale_clamped_to_minimum(canvas):
    """縮小率が大きい/トレース数が多い場合でも、縮小率がWATERFALL_DEPTH_SHRINK_MIN_SCALE
    未満(振幅が潰れて見えなくなる/反転する)にはならないこと。"""
    x, y = [0.0, 1.0, 2.0], [1.0, 2.0, 3.0]
    n = 50  # ratio=0.03換算で通常なら負になる件数
    datasets = [
        _make_waterfall_dataset(f"wf{i}", x, y, offset_x=0.0, offset_y=0.0,
                                 waterfall_depth_shrink_enabled=True,
                                 waterfall_depth_shrink_ratio=0.03)
        for i in range(n)
    ]

    canvas.redraw_all(datasets, 1, 1, [{}])

    last_ds = datasets[-1]
    expected_y = [v * WATERFALL_DEPTH_SHRINK_MIN_SCALE for v in y]
    assert list(last_ds.artist.get_ydata()) == pytest.approx(expected_y)


def test_waterfall_depth_shrink_toggle_is_per_dataset(canvas):
    """奥行き効果のON/OFFも他の設定と同じくデータセット単位のため、
    同じ軸内で混在させた場合も個別に反映される。"""
    x, y = [0.0, 1.0, 2.0], [2.0, 4.0, 6.0]
    ds0 = _make_waterfall_dataset(
        "wf0", x, y, offset_x=0.0, offset_y=10.0, waterfall_depth_shrink_enabled=True)
    ds1 = _make_waterfall_dataset(
        "wf1", x, y, offset_x=0.0, offset_y=10.0, waterfall_depth_shrink_enabled=False)

    canvas.redraw_all([ds0, ds1], 1, 1, [{}])

    # ds0(インデックス0)はどちらにせよ縮小なし
    assert list(ds0.artist.get_ydata()) == pytest.approx(y)
    # ds1(インデックス1、waterfall_depth_shrink_enabled=False)は縮小されない
    assert list(ds1.artist.get_ydata()) == pytest.approx([v + 10.0 for v in y])


# --- 平滑化 (CubicSpline): 成功時/失敗時のフォールバック経路 ---

def _make_smoothing_dataset(x, y, smoothing=True, gradient_enabled=False,
                             gradient_target='line', plot_type='Line', smoothing_method='cubic_spline'):
    df = pd.DataFrame({"x": x, "y": y})
    return Dataset(name="smooth_ds", df=df, x_col_name="x", y_col_name="y", plot_type=plot_type,
                    color='#112233', gradient_color2='#ffffff', smoothing=smoothing,
                    smoothing_method=smoothing_method,
                    gradient_enabled=gradient_enabled, gradient_target=gradient_target)


def test_smoothing_success_draws_cubicspline_curve_without_gradient(canvas):
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0])
    canvas.redraw_all([ds], 1, 1, [{}])
    assert isinstance(ds.artist, Line2D)
    # 元の4点を全部通り、間を細かく補間する
    assert len(ds.artist.get_xdata()) >= 1000
    assert set(zip([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0])) <= {
        (x, round(y, 9)) for x, y in ds.artist.get_xydata()}


@pytest.mark.parametrize("method", ["cubic_spline", "moving_average", "median", "gaussian"])
def test_smoothing_never_draws_fewer_points_than_the_data(canvas, method):
    x = np.linspace(0, 10, 3000)
    ds = _make_smoothing_dataset(x, np.sin(x), smoothing_method=method)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert set(x) <= set(ds.artist.get_xdata())


def test_smoothed_curve_keeps_a_sharp_peak(canvas):
    x = np.linspace(0, 10, 3000)
    y = np.exp(-((x - x[1234]) / 0.01) ** 2)
    ds = _make_smoothing_dataset(x, y)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.artist.get_ydata().max() == pytest.approx(1.0)


def test_smoothing_is_calculated_on_every_point_even_when_the_screen_is_thinned(canvas, small_lttb):
    """間引いた点から計算すると、移動平均の幅が広がったのと同じことになり、曲線の形が変わる。"""
    rng = np.random.default_rng(0)
    x = np.linspace(0, 10, small_lttb.threshold * 5)
    ds = _make_smoothing_dataset(x, np.sin(x) + rng.normal(0, 0.3, len(x)), smoothing_method='moving_average')
    canvas.redraw_all([ds], 1, 1, [{}], full_resolution=True)
    full = dict(zip(*ds.artist.get_data()))
    canvas.redraw_all([ds], 1, 1, [{}])
    thinned = dict(zip(*ds.artist.get_data()))
    assert len(full) == len(x) and len(thinned) == small_lttb.target
    assert thinned.items() <= full.items()


def test_smoothing_not_applied_for_scatter_plot_type(canvas):
    """平滑化は「線で結んだ曲線」を滑らかにする機能のためScatterには適用しない
    (過去はplot_typeを問わず適用し、Scatterのマーカーが平滑化した線に丸ごと
    置き換わってしまう実害があったため修正)。"""
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0], plot_type='Scatter')
    canvas.redraw_all([ds], 1, 1, [{}])
    assert hasattr(ds.artist, 'get_offsets')  # PathCollection(通常のScatter)のまま
    assert len(ds.artist.get_offsets()) == 4  # 元のデータ点数のまま(平滑化されていない)


def test_smoothing_not_applied_for_bar_plot_type(canvas):
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0], plot_type='Bar')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(ax.patches) == 4  # 通常のBarのまま(4本の棒)


def test_smoothing_not_applied_for_area_plot_type(canvas):
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0], plot_type='Area')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert _poly_collections(ax) != []  # fill_between(Areaの塗りつぶし)が描画されている


def test_smoothing_disables_picking_on_smoothed_artist(canvas):
    """平滑化曲線(元データと1:1対応しないCubicSpline補間点)は、
    データカーソルのクリック選択が誤った/無関係な行を指してしまうため、
    ピッカー自体を有効化しない(cursor_mixin._on_pickに到達させない)。"""
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0])
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.artist.get_picker() is None


def test_non_smoothed_line_keeps_picking_enabled(canvas):
    """平滑化していない通常のLineは、これまで通りクリック選択が有効。"""
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0], smoothing=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.artist.get_picker() == 5


def test_smoothed_dataset_registered_in_non_pickable_dataset_ids(canvas):
    """平滑化曲線のdataset_idは_non_pickable_dataset_idsに登録される
    (cursor_mixin.pyの「データカーソルモード」ON操作が、この集合を見て
    一括set_picker(5)の対象から除外するために参照する)。"""
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0])
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id in canvas._non_pickable_dataset_ids


def test_non_pickable_dataset_ids_cleared_when_smoothing_disabled_on_redraw(canvas):
    """平滑化をOFFに戻して再描画すると、_non_pickable_dataset_idsから
    そのdataset_idが取り除かれる(古い状態が残ってピッカーが永久に無効化
    されたままにならないこと)。"""
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0])
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id in canvas._non_pickable_dataset_ids

    ds.smoothing = False
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id not in canvas._non_pickable_dataset_ids
    assert ds.artist.get_picker() == 5


def test_non_pickable_dataset_ids_cleared_on_full_redraw(canvas):
    """redraw_all()の冒頭で_non_pickable_dataset_idsが全クリアされる
    (downsample_index_map等の他の再描画状態と同じ扱い)。"""
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0])
    canvas.redraw_all([ds], 1, 1, [{}])
    assert canvas._non_pickable_dataset_ids  # 空でないことを確認

    canvas.redraw_all([], 1, 1, [{}])  # 全データセット削除後の再描画
    assert canvas._non_pickable_dataset_ids == set()


def test_smoothing_cubicspline_failure_keeps_picking_enabled(canvas):
    """CubicSpline失敗時のフォールバック(元データ点のまま描画)は、平滑化された
    わけではないので通常通りクリック選択を有効にしてよい。"""
    ds = _make_smoothing_dataset([0.0, 0.0, 1.0, 2.0], [0.0, 1.0, 2.0, 3.0])
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.artist.get_picker() == 5


def test_smoothing_success_with_gradient_uses_linecollection(canvas):
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0],
                                  gradient_enabled=True, gradient_target='line')
    canvas.redraw_all([ds], 1, 1, [{}])
    assert isinstance(ds.artist, LineCollection)


def test_smoothing_success_with_line_plus_scatter_overlays_markers(canvas):
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0], plot_type='Line+Scatter')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert isinstance(ds.artist, Line2D)  # 平滑化した線
    assert len(ax.collections) >= 1  # 元データ点のscatterマーカーも重ねて描画される


def test_smoothing_cubicspline_failure_falls_back_to_plain_line(canvas):
    """xに重複値があるとCubicSplineがValueErrorを送出し、平滑化なしのプロットにフォールバックする"""
    ds = _make_smoothing_dataset([0.0, 0.0, 1.0, 2.0], [0.0, 1.0, 2.0, 3.0])
    canvas.redraw_all([ds], 1, 1, [{}])
    assert isinstance(ds.artist, Line2D)
    assert len(ds.artist.get_xdata()) == 4  # 元のデータ点数のまま(平滑化されていない)


def test_smoothing_cubicspline_failure_with_gradient_falls_back_to_gradient_line(canvas):
    ds = _make_smoothing_dataset([0.0, 0.0, 1.0, 2.0], [0.0, 1.0, 2.0, 3.0],
                                  gradient_enabled=True, gradient_target='line')
    canvas.redraw_all([ds], 1, 1, [{}])
    assert isinstance(ds.artist, LineCollection)
    assert len(ds.artist.get_array()) == 3  # 元の4点、3セグメント分(平滑化前のまま)


def test_line_plus_scatter_gradient_non_smoothed_overlays_scatter_on_gradient_line(canvas):
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0], [0.0, 1.0, 2.0], smoothing=False,
                                  gradient_enabled=True, gradient_target='both', plot_type='Line+Scatter')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert isinstance(ds.artist, LineCollection)
    assert len(ax.lines) == 0  # 通常のLine2Dは使わない
    from matplotlib.collections import PathCollection
    assert any(isinstance(c, PathCollection) for c in ax.collections)  # マーカーのscatter


# --- 平滑化の手法(項目C-304): moving_average/median/gaussian ---

def test_smoothing_method_default_is_cubic_spline_and_unchanged_behavior():
    """smoothing_methodを省略した既存コードパスは従来通りCubicSpline(200点補間)になる"""
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0])
    assert ds.smoothing_method == 'cubic_spline'


def test_smoothing_method_moving_average_keeps_original_point_count(canvas):
    """移動平均/中央値/ガウシアンはCubicSplineと異なり200点へ補間せず、実データ点数のまま描画する"""
    x = list(np.linspace(0, 10, 30))
    y = list(np.sin(np.linspace(0, 10, 30)))
    ds = _make_smoothing_dataset(x, y, smoothing_method='moving_average')
    canvas.redraw_all([ds], 1, 1, [{}])
    assert isinstance(ds.artist, Line2D)
    assert len(ds.artist.get_xdata()) == 30


def test_smoothing_method_median_keeps_original_point_count(canvas):
    x = list(np.linspace(0, 10, 30))
    y = list(np.sin(np.linspace(0, 10, 30)))
    ds = _make_smoothing_dataset(x, y, smoothing_method='median')
    canvas.redraw_all([ds], 1, 1, [{}])
    assert len(ds.artist.get_xdata()) == 30


def test_smoothing_method_gaussian_keeps_original_point_count(canvas):
    x = list(np.linspace(0, 10, 30))
    y = list(np.sin(np.linspace(0, 10, 30)))
    ds = _make_smoothing_dataset(x, y, smoothing_method='gaussian')
    canvas.redraw_all([ds], 1, 1, [{}])
    assert len(ds.artist.get_xdata()) == 30


def test_smoothing_method_moving_average_disables_picking_like_cubic_spline(canvas):
    """平滑化された曲線はどの手法でも、元データと1:1対応しない/しても
    ソート順が入れ替わりうるため、クリック選択は一律で無効化する(cubic_splineと
    同じ扱い)。"""
    x = list(np.linspace(0, 10, 30))
    y = list(np.sin(np.linspace(0, 10, 30)))
    ds = _make_smoothing_dataset(x, y, smoothing_method='moving_average')
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.artist.get_picker() is None


def test_smoothing_method_unknown_falls_back_to_cubic_spline(canvas):
    """未知のsmoothing_method(将来の非互換値等)はcubic_splineにフォールバックする"""
    ds = _make_smoothing_dataset([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 4.0, 9.0], smoothing_method='bogus')
    canvas.redraw_all([ds], 1, 1, [{}])
    assert len(ds.artist.get_xdata()) >= 1000


def test_area_gradient_target_line_only_uses_plain_fill_between_not_gradient_fill(canvas):
    ds = _make_area_dataset(gradient_enabled=True, gradient_target='line')
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert len(ax.images) == 0  # 塗りはグラデーション化されない(通常のfill_between)
    assert any(isinstance(c, LineCollection) for c in ax.collections)  # 輪郭線はグラデーション化される
    from matplotlib.collections import PolyCollection
    assert any(isinstance(c, PolyCollection) for c in ax.collections)  # fill_betweenの塗り


# --- set_highlighted_points(): データ⇔グラフの双方向ハイライト ---

def test_set_highlighted_points_removes_previous_artist_on_second_call(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.set_highlighted_points(ds, [0, 1])
    first_artist = canvas._highlight_artists[ds.dataset_id]
    canvas.set_highlighted_points(ds, [2, 3])
    second_artist = canvas._highlight_artists[ds.dataset_id]
    assert first_artist is not second_artist


def test_set_highlighted_points_remove_failure_is_swallowed(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.set_highlighted_points(ds, [0, 1])
    old_artist = canvas._highlight_artists[ds.dataset_id]
    old_artist.remove = lambda: (_ for _ in ()).throw(ValueError("boom"))
    # 削除に失敗しても例外を伝播させず、新しいハイライトに切り替えられる
    canvas.set_highlighted_points(ds, [2])
    assert ds.dataset_id in canvas._highlight_artists


def test_set_highlighted_points_empty_indices_clears_highlight_without_error(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.set_highlighted_points(ds, [0, 1])
    canvas.set_highlighted_points(ds, [])
    assert ds.dataset_id not in canvas._highlight_artists


def test_set_highlighted_points_axis_index_out_of_range_is_noop(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    ds.subplot_target = 5  # all_axesの範囲外
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.set_highlighted_points(ds, [0])
    assert ds.dataset_id not in canvas._highlight_artists


def test_set_highlighted_points_on_secondary_axis(canvas):
    ds = _make_secondary_dataset(name="sec")
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.set_highlighted_points(ds, [0])
    assert ds.dataset_id in canvas._highlight_artists
    secondary_ax = canvas.all_secondary_axes[0]
    assert canvas._highlight_artists[ds.dataset_id] in secondary_ax.collections


def test_set_highlighted_points_index_conversion_exception_is_swallowed(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    # ハッシュ不可な要素(リスト)を渡すと `idx in visible_index` でTypeErrorになるが、
    # 例外を伝播させず単に何もハイライトしない扱いになる。
    canvas.set_highlighted_points(ds, [[1, 2]])
    assert ds.dataset_id not in canvas._highlight_artists


def test_set_highlighted_points_draws_scatter_with_expected_positions(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    canvas.set_highlighted_points(ds, [1, 3])
    artist = canvas._highlight_artists[ds.dataset_id]
    offsets = artist.get_offsets()
    assert list(offsets[:, 0]) == pytest.approx([1.0, 3.0])
    assert list(offsets[:, 1]) == pytest.approx([1.0, 3.0])


# --- _draw_point_labels(): 引数省略時のデフォルト、カスタム列、NaNスキップ ---

def test_draw_point_labels_defaults_to_dataset_xy_when_args_omitted(canvas):
    ds = _make_dataset(3, show_point_labels=True)
    ax = canvas.fig.add_subplot(1, 1, 1)
    canvas._draw_point_labels(ax, ds)  # x_data/y_dataを省略 → ds.x_data/ds.y_dataを使う
    assert len(ax.texts) == 3


def test_draw_point_labels_uses_custom_column_and_skips_empty_text(canvas):
    df = pd.DataFrame({
        "x": [0.0, 1.0, 2.0],
        "y": [0.0, 1.0, 2.0],
        "label": ["foo", None, "baz"],
    })
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y",
                 show_point_labels=True, point_label_col_name="label")
    ax = canvas.fig.add_subplot(1, 1, 1)
    canvas._draw_point_labels(ax, ds, x_data=ds.x_data, y_data=ds.y_data)
    texts = [t.get_text() for t in ax.texts]
    # NaN(None)のラベル値は空文字列になり描画がスキップされる(2番目の点)
    assert texts == ["foo", "baz"]


def test_draw_point_labels_skips_nan_coordinates(canvas):
    df = pd.DataFrame({"x": [0.0, float('nan'), 2.0], "y": [0.0, 1.0, 2.0]})
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y", show_point_labels=True)
    ax = canvas.fig.add_subplot(1, 1, 1)
    canvas._draw_point_labels(ax, ds, x_data=ds.x_data, y_data=ds.y_data)
    assert len(ax.texts) == 2  # X座標がNaNの点はスキップされる


# --- _apply_appearance(): 手動軸範囲・日付軸・カテゴリ軸・目盛り間隔 ---

def test_apply_appearance_manual_xlim_when_x_autoscale_false(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'x_autoscale': False, 'x_min': -5, 'x_max': 15}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    assert ax.get_xlim() == pytest.approx((-5, 15))


def test_apply_appearance_manual_ylim_when_y_autoscale_false(canvas):
    ds = _make_dataset(3, show_point_labels=False)
    settings = {'y_autoscale': False, 'y_min': -5, 'y_max': 15}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    assert ax.get_ylim() == pytest.approx((-5, 15))


def test_apply_appearance_date_x_axis_uses_autodate_locator_and_concise_formatter(canvas):
    dates = pd.date_range("2024-01-01", periods=5, freq="D")
    df = pd.DataFrame({"x": dates, "y": [1, 2, 3, 4, 5]})
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y")
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert isinstance(ax.xaxis.get_major_locator(), mdates.AutoDateLocator)
    assert isinstance(ax.xaxis.get_major_formatter(), mdates.ConciseDateFormatter)
    assert isinstance(ax.xaxis.get_minor_locator(), ticker.NullLocator)


def test_apply_appearance_category_x_axis_preserves_matplotlib_auto_locator(canvas):
    df = pd.DataFrame({"x": ["a", "b", "c"], "y": [1, 2, 3]})
    ds = Dataset(name="d", df=df, x_col_name="x", y_col_name="y", plot_type='Bar')
    canvas.redraw_all([ds], 1, 1, [{'x_major_tick_mode': 1, 'x_major_tick_interval': 2}])
    ax = canvas.all_axes[0]
    # 数値専用のx_major_tick_mode=1を指定していても、カテゴリ軸ではmatplotlibが
    # 自動設定したLocator/Formatterがそのまま使われ、MultipleLocatorには上書きされない
    assert not isinstance(ax.xaxis.get_major_locator(), ticker.MultipleLocator)
    assert isinstance(ax.xaxis.get_minor_locator(), ticker.NullLocator)


def test_apply_appearance_manual_major_tick_interval_for_x_and_y(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    settings = {
        'x_major_tick_mode': 1, 'x_major_tick_interval': 2,
        'y_major_tick_mode': 1, 'y_major_tick_interval': 3,
    }
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    x_locator = ax.xaxis.get_major_locator()
    y_locator = ax.yaxis.get_major_locator()
    assert isinstance(x_locator, ticker.MultipleLocator)
    assert x_locator._edge.step == pytest.approx(2)
    assert isinstance(y_locator, ticker.MultipleLocator)
    assert y_locator._edge.step == pytest.approx(3)


# --- _apply_appearance(): 対数軸の補助目盛り高度制御(項目C-604) ---

def _make_positive_dataset(n_points):
    """対数軸のテスト用に、X/Yとも0を含まない正の値のデータセットを作る"""
    df = pd.DataFrame({"x": range(1, n_points + 1), "y": range(1, n_points + 1)})
    return Dataset(name="d", df=df, x_col_name="x", y_col_name="y", show_point_labels=False)


def test_apply_appearance_log_axis_minor_ticks_default_uses_auto_subs(canvas):
    ds = _make_positive_dataset(5)
    settings = {'x_log': True, 'x_minor_ticks_visible': True}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    x_minor_locator = ax.xaxis.get_minor_locator()
    assert isinstance(x_minor_locator, ticker.LogLocator)
    # subs='auto'は既定のLogLocatorの初期化パラメータのまま(明示的な数列に置き換えない)
    assert x_minor_locator._subs == 'auto'
    # ラベルは既定で非表示(NullFormatter)
    assert isinstance(ax.xaxis.get_minor_formatter(), ticker.NullFormatter)


def test_apply_appearance_log_axis_minor_ticks_all_subs_shows_2_to_9(canvas):
    ds = _make_positive_dataset(5)
    settings = {'x_log': True, 'x_minor_ticks_visible': True, 'x_log_minor_subs': 'all'}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    x_minor_locator = ax.xaxis.get_minor_locator()
    assert isinstance(x_minor_locator, ticker.LogLocator)
    assert tuple(x_minor_locator._subs) == (2, 3, 4, 5, 6, 7, 8, 9)


def test_apply_appearance_log_axis_minor_ticks_few_subs(canvas):
    ds = _make_positive_dataset(5)
    settings = {'y_log': True, 'y_minor_ticks_visible': True, 'y_log_minor_subs': 'few'}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    y_minor_locator = ax.yaxis.get_minor_locator()
    assert isinstance(y_minor_locator, ticker.LogLocator)
    assert tuple(y_minor_locator._subs) == (2, 5)


def test_apply_appearance_log_axis_minor_tick_labels_enabled_uses_sci_notation_formatter(canvas):
    ds = _make_positive_dataset(5)
    settings = {
        'x_log': True, 'x_minor_ticks_visible': True, 'x_log_minor_labels': True,
    }
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    assert isinstance(ax.xaxis.get_minor_formatter(), ticker.LogFormatterSciNotation)


def test_apply_appearance_log_axis_minor_ticks_disabled_uses_null_locator(canvas):
    """補助目盛表示チェックがOFFなら、対数軸であってもNullLocatorのまま(既存の挙動)"""
    ds = _make_positive_dataset(5)
    settings = {'x_log': True, 'x_minor_ticks_visible': False}
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    assert isinstance(ax.xaxis.get_minor_locator(), ticker.NullLocator)


def test_apply_appearance_linear_axis_minor_ticks_unaffected_by_log_minor_settings(canvas):
    """回帰テスト: x_logがFalse(通常の線形軸)なら、x_log_minor_subs等の値に
    関わらず従来通りMultipleLocatorが使われる(対数軸専用の分岐に入らない)。"""
    ds = _make_dataset(5, show_point_labels=False)
    settings = {
        'x_minor_ticks_visible': True, 'x_minor_tick_interval': 0.5,
        'x_log_minor_subs': 'all', 'x_log_minor_labels': True,
    }
    canvas.redraw_all([ds], 1, 1, [settings])
    ax = canvas.all_axes[0]
    assert isinstance(ax.xaxis.get_minor_locator(), ticker.MultipleLocator)


# --- _apply_appearance(): 目盛(目盛線本体)・目盛数値の表示/非表示切り替え ---

def test_apply_appearance_ticks_visible_default_shows_ticks_and_labels(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{}])
    ax = canvas.all_axes[0]
    assert ax.xaxis._major_tick_kw.get('tick1On', True) is True
    assert ax.xaxis._major_tick_kw.get('label1On', True) is True


def test_apply_appearance_ticks_visible_false_hides_tick_marks_but_not_labels(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{'ticks_visible': False}])
    ax = canvas.all_axes[0]
    assert ax.xaxis._major_tick_kw.get('tick1On') is False
    assert ax.yaxis._major_tick_kw.get('tick1On') is False
    assert ax.xaxis._major_tick_kw.get('label1On', True) is True


def test_apply_appearance_tick_labels_visible_false_hides_numbers_but_not_marks(canvas):
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{'tick_labels_visible': False}])
    ax = canvas.all_axes[0]
    assert ax.xaxis._major_tick_kw.get('label1On') is False
    assert ax.yaxis._major_tick_kw.get('label1On') is False
    assert ax.xaxis._major_tick_kw.get('tick1On', True) is True


def test_apply_appearance_ticks_visible_true_does_not_override_shared_axis_label_hiding(canvas):
    """
    tick_labels_visible=True(既定)であっても、軸共有(share_x_axis)が
    内側のサブプロットの目盛数値を隠した結果を上書きしないことを確認する
    回帰テスト。_apply_shared_axis_tick_visibility()は_apply_appearance()の
    「後」に適用される(redraw_all()側の呼び出し順)ことで、この優先順位を
    保証している。
    """
    ds = _make_dataset(5, show_point_labels=False)
    settings = [{'tick_labels_visible': True}, {'tick_labels_visible': True}]
    canvas.redraw_all([ds], 2, 1, settings, share_x_axis=True)
    # 2行1列レイアウトでshare_x_axis=Trueの場合、_apply_shared_axis_tick_visibilityは
    # 最下行以外(=1行目、axis_index 0)のX軸目盛数値を隠す仕様のため、
    # 「軸共有の対象になる側で実際に隠れていること」を確認する。
    first_ax = canvas.all_axes[0]
    assert first_ax.xaxis._major_tick_kw.get('label1On') is False


def test_apply_appearance_re_enabling_tick_visibility_after_disabling_actually_restores_it(canvas):
    """
    実機フィードバック(バグ報告): 「目盛と数字の表示非表示がちゃんと
    切り替わらない」。ax.tick_params()が設定した値はax.cla()を挟んでも
    保持され続けるため、「Falseの時だけ明示的に隠す」実装では、一度
    非表示にしてから再度表示に戻しても反映されなかった。同じAxesを
    使い回すupdate_appearance_only()(項目C-003の軽量再描画パス、実際に
    このバグが起きたのはこの経路)で、非表示→表示の順に設定し直すと
    正しく復元されることを確認する。
    """
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{'x_ticks_visible': False, 'x_tick_labels_visible': False}])
    ax = canvas.all_axes[0]
    assert ax.xaxis._major_tick_kw.get('tick1On') is False
    assert ax.xaxis._major_tick_kw.get('label1On') is False

    # 同じAxesを使い回す軽量パスで、今度は表示に戻す
    canvas.update_appearance_only([{'x_ticks_visible': True, 'x_tick_labels_visible': True}])

    assert ax.xaxis._major_tick_kw.get('tick1On') is True
    assert ax.xaxis._major_tick_kw.get('label1On') is True


def test_update_appearance_only_reapplies_shared_axis_tick_suppression(canvas):
    """
    update_appearance_only()もredraw_all()と同様、_apply_appearance()の後に
    軸共有による目盛数値抑制を再適用することを確認する(以前はこの経路に
    軸共有の再適用が無く、軽量再描画のたびに内側の目盛数値が復活して
    しまう可能性があった)。
    """
    ds = _make_dataset(5, show_point_labels=False)
    settings = [{}, {}]
    canvas.redraw_all([ds], 2, 1, settings, share_x_axis=True)
    first_ax = canvas.all_axes[0]
    assert first_ax.xaxis._major_tick_kw.get('label1On') is False

    canvas.update_appearance_only(settings, rows=2, cols=1, share_x_axis=True)

    assert first_ax.xaxis._major_tick_kw.get('label1On') is False


def test_apply_appearance_x_and_y_tick_visibility_are_independent(canvas):
    """実機フィードバック: 「X軸Y軸一括じゃなくてそれぞれで設定できるように」。"""
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{
        'x_ticks_visible': False, 'x_tick_labels_visible': True,
        'y_ticks_visible': True, 'y_tick_labels_visible': False,
    }])
    ax = canvas.all_axes[0]
    assert ax.xaxis._major_tick_kw.get('tick1On') is False
    assert ax.xaxis._major_tick_kw.get('label1On') is True
    assert ax.yaxis._major_tick_kw.get('tick1On') is True
    assert ax.yaxis._major_tick_kw.get('label1On') is False


def test_apply_appearance_falls_back_to_legacy_combined_tick_visibility_keys(canvas):
    """
    後方互換: v1.3.2で保存されたプロジェクト(軸共通のticks_visible/
    tick_labels_visibleキーのみ)を読み込んだ場合、その値がX/Y両方に
    適用されること。
    """
    ds = _make_dataset(5, show_point_labels=False)
    canvas.redraw_all([ds], 1, 1, [{'ticks_visible': False, 'tick_labels_visible': False}])
    ax = canvas.all_axes[0]
    assert ax.xaxis._major_tick_kw.get('tick1On') is False
    assert ax.xaxis._major_tick_kw.get('label1On') is False
    assert ax.yaxis._major_tick_kw.get('tick1On') is False
    assert ax.yaxis._major_tick_kw.get('label1On') is False


# --- _apply_appearance(): 凡例(第2Y軸のみ/主+第2Y軸結合/非表示時の削除) ---

def test_apply_appearance_legend_shows_secondary_only_when_no_primary_data(canvas):
    ds = _make_secondary_dataset(name="sec")
    canvas.redraw_all([ds], 1, 1, [{'legend_visible': True}])
    secondary_ax = canvas.all_secondary_axes[0]
    legend = secondary_ax.get_legend()
    assert legend is not None
    assert [t.get_text() for t in legend.get_texts()] == ['sec']


def test_apply_appearance_legend_combines_primary_and_secondary_when_both_present(canvas):
    df = pd.DataFrame({"x": [0.0, 1.0, 2.0], "y": [1.0, 2.0, 3.0]})
    ds_primary = Dataset(name="prim", df=df, x_col_name="x", y_col_name="y", plot_type='Line')
    ds_secondary = _make_secondary_dataset(name="sec")
    canvas.redraw_all([ds_primary, ds_secondary], 1, 1, [{'legend_visible': True}])
    ax = canvas.all_axes[0]
    legend = ax.get_legend()
    assert legend is not None
    labels = {t.get_text() for t in legend.get_texts()}
    assert labels == {"prim", "sec"}


def test_apply_appearance_legend_removed_from_secondary_axis_when_visible_false(canvas):
    ds = _make_secondary_dataset(name="sec")
    canvas.redraw_all([ds], 1, 1, [{}])  # legend_visibleは既定でTrue
    secondary_ax = canvas.all_secondary_axes[0]
    assert secondary_ax.get_legend() is not None
    canvas.update_appearance_only([{'legend_visible': False}])
    assert secondary_ax.get_legend() is None


# --- 表示用ダウンサンプリング(LTTB、項目C-1001) ---

def _make_large_dataset(n, plot_type="Line", **kwargs):
    x = np.arange(n, dtype=float)
    y = np.sin(x / 100.0)
    return Dataset(name="big", df=pd.DataFrame({"x": x, "y": y}),
                    x_col_name="x", y_col_name="y", plot_type=plot_type, **kwargs)


def test_downsampling_applied_above_threshold_for_line(canvas):
    ds = _make_large_dataset(LTTB_DOWNSAMPLE_THRESHOLD + 1)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id in canvas.downsample_index_map
    assert len(ds.artist.get_xdata()) == LTTB_DOWNSAMPLE_TARGET_POINTS


def test_downsampling_not_applied_below_threshold(canvas):
    ds = _make_large_dataset(LTTB_DOWNSAMPLE_THRESHOLD - 1)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id not in canvas.downsample_index_map
    assert len(ds.artist.get_xdata()) == LTTB_DOWNSAMPLE_THRESHOLD - 1


def test_downsampling_not_applied_for_scatter(canvas):
    """LTTBは「線で結んだ形状」を保つアルゴリズムであり、点の疎密自体が情報
    であるScatterに適用すると実際のデータ密度分布が失われるため、Scatterは
    間引き対象から除外する(過去はScatterも対象に含めていたが設計上の
    見落としだったため修正)。"""
    n = LTTB_DOWNSAMPLE_THRESHOLD + 1
    ds = _make_large_dataset(n, plot_type="Scatter")
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id not in canvas.downsample_index_map
    assert len(ds.artist.get_offsets()) == n


def test_downsampling_not_applied_for_line_plus_scatter(canvas):
    """Line+Scatterもマーカーの疎密が情報のため、Scatterと同様に間引き対象外。"""
    n = LTTB_DOWNSAMPLE_THRESHOLD + 1
    ds = _make_large_dataset(n, plot_type="Line+Scatter")
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id not in canvas.downsample_index_map
    assert len(ds.artist.get_xdata()) == n


def test_full_resolution_bypasses_line_downsampling(canvas):
    """full_resolution=Trueが指定された場合、Lineでも点数によらず全点描画する
    (エクスポート時の「フル解像度」オプション用)。"""
    n = LTTB_DOWNSAMPLE_THRESHOLD + 1
    ds = _make_large_dataset(n)
    canvas.redraw_all([ds], 1, 1, [{}], full_resolution=True)
    assert ds.dataset_id not in canvas.downsample_index_map
    assert len(ds.artist.get_xdata()) == n


@pytest.fixture
def small_lttb(monkeypatch):
    """間引きの閾値と目標点数を小さくする(本物の 2 万点では、棒やラベルを 1 つずつ描くだけで十数秒かかる)。"""
    from graphica.gui.rendering import data_1d
    monkeypatch.setattr(data_1d, 'LTTB_DOWNSAMPLE_THRESHOLD', 200)
    monkeypatch.setattr(data_1d, 'LTTB_DOWNSAMPLE_TARGET_POINTS', 60)
    return SimpleNamespace(threshold=200, target=60)


def test_point_labels_aligned_with_lttb_downsampled_points(canvas, small_lttb):
    """point_label_max_pointsがLTTB_DOWNSAMPLE_THRESHOLDより大きい値に設定
    されている場合(環境設定で変更可能)、LTTB間引きとポイントラベルが同時に
    適用されうる。間引き後の点数(x_data/y_data)とラベル値(元々visible_df
    基準のフルサイズ)の長さが揃っていないと、zip()が短い方で打ち切られ
    「間引き後のi番目の点」に「元データi番目の行の値」という無関係なラベルが
    付いてしまう実害があった。既知の平面 y = 2x のデータで、各点のラベルが
    間引き後もその点自身のY値(=2倍の関係)のまま保たれることを確認する。"""
    canvas.point_label_max_points = small_lttb.threshold + 100
    n = small_lttb.threshold + 1
    x = np.arange(n, dtype=float)
    y = x * 2.0
    ds = Dataset(name="labeled_big", df=pd.DataFrame({"x": x, "y": y}),
                 x_col_name="x", y_col_name="y", plot_type="Line", show_point_labels=True)
    canvas.redraw_all([ds], 1, 1, [{}])

    assert ds.dataset_id in canvas.downsample_index_map  # 実際に間引きが発生した前提の確認
    ax = canvas.all_axes[0]
    labels = [t for t in ax.texts]
    assert len(labels) == small_lttb.target
    for t in labels:
        px, py = t.xy
        # ラベル文字列は".4g"(有効数字4桁)で丸められるため、相対誤差を広めに取る
        assert float(t.get_text()) == pytest.approx(py, rel=1e-3)  # ラベル値は自分自身の位置のY値と一致


def test_downsampling_not_applied_to_bar_plot_type(canvas, small_lttb):
    """Bar/Areaは1本1本・塗り形状の意味が変わるため、点数が多くても間引かない。"""
    n = small_lttb.threshold + 1
    x = np.arange(n, dtype=float)
    y = np.abs(np.sin(x / 100.0))
    ds = Dataset(name="bars", df=pd.DataFrame({"x": x, "y": y}),
                 x_col_name="x", y_col_name="y", plot_type="Bar")
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id not in canvas.downsample_index_map


def test_downsampling_skipped_for_non_monotonic_x(canvas):
    """Xが昇順でない(LTTBの前提を満たさない)場合は、形状を誤って変えないよう
    安全側に倒して間引かない。"""
    n = LTTB_DOWNSAMPLE_THRESHOLD + 1
    rng = np.random.default_rng(0)
    x = rng.uniform(0, 100, size=n)  # 昇順ではないランダムなX
    y = np.sin(x)
    ds = Dataset(name="scrambled", df=pd.DataFrame({"x": x, "y": y}),
                 x_col_name="x", y_col_name="y", plot_type="Line")
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id not in canvas.downsample_index_map
    assert len(ds.artist.get_xdata()) == n


def test_downsampling_index_map_cleared_between_redraws(canvas):
    """前回の描画でダウンサンプリングされていたデータセットが削除された後、
    downsample_index_mapに古いエントリが残り続けない(fig.clf()と同様に
    redraw_all冒頭でクリアされる)ことを確認する。"""
    ds = _make_large_dataset(LTTB_DOWNSAMPLE_THRESHOLD + 1)
    canvas.redraw_all([ds], 1, 1, [{}])
    assert ds.dataset_id in canvas.downsample_index_map

    small_ds = _make_dataset(10)
    canvas.redraw_all([small_ds], 1, 1, [{}])
    assert ds.dataset_id not in canvas.downsample_index_map
    assert small_ds.dataset_id not in canvas.downsample_index_map


def test_downsampled_dataset_with_error_bars_does_not_crash_on_length_mismatch(canvas):
    """項目C-1001のerrorbar描画箇所の回帰テスト: plot_x_data/plot_y_dataが
    間引かれる一方でds.y_err_data(常にフルサイズ)をそのまま渡すと、
    matplotlib.errorbarが長さ不一致で例外を投げる。同じインデックスで
    誤差列も間引かれ、クラッシュせず描画できることを確認する。"""
    n = LTTB_DOWNSAMPLE_THRESHOLD + 1
    x = np.arange(n, dtype=float)
    y = np.sin(x / 100.0)
    yerr = np.full(n, 0.1)
    ds = Dataset(
        name="big_with_err", df=pd.DataFrame({"x": x, "y": y, "yerr": yerr}),
        x_col_name="x", y_col_name="y", y_err_col_name="yerr",
        plot_type="Line", error_display="both",
    )
    canvas.redraw_all([ds], 1, 1, [{}])  # 例外が出なければOK
    assert ds.dataset_id in canvas.downsample_index_map


# --- _HeadlessRenderCanvas (項目C-004フェーズ5a: Qt非依存のバッチエクスポート用キャンバス) ---

def test_headless_render_canvas_redraw_and_savefig_on_gui_thread(tmp_path):
    """GUIスレッド上でも、MplCanvasと同じdescribe/appearanceロジック
    (_CanvasDrawingMixin経由)がQtに依存せず動作すること。"""
    ds = _make_dataset(5, show_point_labels=False)
    c = _HeadlessRenderCanvas()
    is_secondary_visible = c.redraw_all([ds], 1, 1, [{}])
    assert is_secondary_visible is False
    assert len(c.all_axes) == 1

    out_path = tmp_path / "headless.png"
    c.fig.savefig(str(out_path))
    assert out_path.exists()
    assert out_path.stat().st_size > 0
    plt.close(c.fig)


def test_headless_render_canvas_works_off_gui_thread(tmp_path):
    """バッチエクスポートの実スレッド化(項目C-004フェーズ5b)の前提条件:
    _HeadlessRenderCanvasはQWidgetのサブクラスではないため、GUIスレッド外の
    素のthreading.Thread上で構築・redraw_all・savefig()しても安全であること。"""
    import threading

    ds = _make_dataset(5, show_point_labels=False)
    out_path = tmp_path / "headless_thread.png"
    errors = []

    def _worker():
        try:
            c = _HeadlessRenderCanvas()
            c.redraw_all([ds], 1, 1, [{}])
            c.fig.savefig(str(out_path))
            plt.close(c.fig)
        except Exception as e:
            errors.append(e)

    thread = threading.Thread(target=_worker)
    thread.start()
    thread.join(timeout=30)

    assert not thread.is_alive()
    assert errors == []
    assert out_path.exists()
    assert out_path.stat().st_size > 0


# =============================================================================
# 2Dマップ(ヒートマップ、項目C-508)
# =============================================================================

def _make_2d_dataset(name="heatmap", nx=4, ny=3, **overrides):
    xs = np.linspace(0.0, 3.0, nx)
    ys = np.linspace(0.0, 2.0, ny)
    x, y, z = [], [], []
    for yi in ys:
        for xi in xs:
            x.append(xi)
            y.append(yi)
            z.append(xi + yi)
    df = pd.DataFrame({'x': x, 'y': y, 'z': z})
    kwargs = dict(name=name, df=df, x_col_name='x', y_col_name='y',
                  data_kind='2d_grid', z_col_name='z')
    kwargs.update(overrides)
    return Dataset(**kwargs)


def test_redraw_all_draws_heatmap_as_quadmesh():
    from matplotlib.collections import QuadMesh
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])
    ax = c.all_axes[0]

    meshes = [coll for coll in ax.collections if isinstance(coll, QuadMesh)]
    assert len(meshes) == 1
    assert ds.artist is meshes[0]
    plt.close(c.fig)


def test_heatmap_mesh_uses_dataset_colormap_and_alpha():
    ds = _make_2d_dataset(colormap='plasma', alpha=0.6)
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    assert ds.artist.get_cmap().name == 'plasma'
    assert ds.artist.get_alpha() == pytest.approx(0.6)
    plt.close(c.fig)


def test_heatmap_respects_explicit_vmin_vmax():
    ds = _make_2d_dataset(vmin=-10.0, vmax=10.0)
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    assert ds.artist.norm.vmin == pytest.approx(-10.0)
    assert ds.artist.norm.vmax == pytest.approx(10.0)
    plt.close(c.fig)


def test_heatmap_auto_vmin_vmax_from_data_when_unset():
    ds = _make_2d_dataset()  # z = x + y, x in [0,3], y in [0,2] -> z in [0,5]
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    assert ds.artist.norm.vmin == pytest.approx(0.0)
    assert ds.artist.norm.vmax == pytest.approx(5.0)
    plt.close(c.fig)


def test_heatmap_registers_mappable_for_colorbar():
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    assert 0 in c._axis_2d_mappables
    assert c._axis_2d_mappables[0] is ds.artist
    plt.close(c.fig)


def test_heatmap_mappable_cleared_when_dataset_removed():
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])
    assert 0 in c._axis_2d_mappables

    c.redraw_all([], 1, 1, [{}])
    assert 0 not in c._axis_2d_mappables
    plt.close(c.fig)


def test_heatmap_coexists_with_1d_line_dataset_on_same_axis():
    """将来のC-511(1Dスライス抽出)がヒートマップに重ねて線を描く想定の土台確認:
    2Dデータセットと1Dデータセットを同じサブプロットに置いても両方描画される。"""
    ds_2d = _make_2d_dataset(subplot_target=0)
    ds_1d = Dataset(
        name="slice", df=pd.DataFrame({'x': [0.0, 1.0, 2.0], 'y': [1.0, 2.0, 3.0]}),
        x_col_name='x', y_col_name='y', subplot_target=0,
    )
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds_2d, ds_1d], 1, 1, [{}])
    ax = c.all_axes[0]

    from matplotlib.collections import QuadMesh
    assert any(isinstance(coll, QuadMesh) for coll in ax.collections)
    assert len(ax.get_lines()) == 1
    plt.close(c.fig)


def test_2d_dataset_does_not_go_through_1d_downsampling_or_smoothing():
    """2DデータセットのZ列は長形式のためx_data/y_dataをそのまま1D描画すると
    無意味になる。_draw_dataが2Dデータセットを1D経路(Line描画)から
    確実に除外していることを、通常のLineとして描かれていないことで確認する。"""
    ds = _make_2d_dataset(nx=5, ny=5)
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])
    ax = c.all_axes[0]

    assert len(ax.get_lines()) == 0
    plt.close(c.fig)


def test_heatmap_large_grid_is_decimated_for_display():
    n = GRID_2D_MAX_DISPLAY_POINTS_PER_AXIS + 200
    xs = np.linspace(0.0, 1.0, n)
    ys = np.linspace(0.0, 1.0, 5)
    x, y, z = [], [], []
    for yi in ys:
        for xi in xs:
            x.append(xi)
            y.append(yi)
            z.append(xi + yi)
    df = pd.DataFrame({'x': x, 'y': y, 'z': z})
    ds = Dataset(name="big", df=df, x_col_name='x', y_col_name='y',
                 data_kind='2d_grid', z_col_name='z')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    assert ds.artist.get_array().shape[1] <= GRID_2D_MAX_DISPLAY_POINTS_PER_AXIS
    plt.close(c.fig)


def test_heatmap_full_resolution_bypasses_grid_decimation():
    """full_resolution=Trueが指定された場合、Line用LTTBと同様に2Dグリッドの
    間引き(GRID_2D_MAX_DISPLAY_POINTS_PER_AXIS)も無視して全解像度で描画する
    (エクスポート時の「フル解像度」オプションが2Dマップにも一貫して効くように
    するための修正、以前は_draw_2d_dataにfull_resolutionが渡っておらず
    このオプションが2Dマップには効かなかった)。"""
    n = GRID_2D_MAX_DISPLAY_POINTS_PER_AXIS + 200
    xs = np.linspace(0.0, 1.0, n)
    ys = np.linspace(0.0, 1.0, 5)
    x, y, z = [], [], []
    for yi in ys:
        for xi in xs:
            x.append(xi)
            y.append(yi)
            z.append(xi + yi)
    df = pd.DataFrame({'x': x, 'y': y, 'z': z})
    ds = Dataset(name="big", df=df, x_col_name='x', y_col_name='y',
                 data_kind='2d_grid', z_col_name='z')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}], full_resolution=True)

    assert ds.artist.get_array().shape[1] == n
    plt.close(c.fig)


def test_heatmap_with_no_valid_z_grid_draws_nothing_and_does_not_crash():
    df = pd.DataFrame({'x': [np.nan, np.nan], 'y': [1.0, 2.0], 'z': [1.0, 2.0]})
    ds = Dataset(name="bad", df=df, x_col_name='x', y_col_name='y',
                 data_kind='2d_grid', z_col_name='z')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])  # 例外を投げないこと

    assert 0 not in c._axis_2d_mappables
    plt.close(c.fig)


def test_heatmap_invalid_colormap_skips_dataset_without_crashing():
    ds = _make_2d_dataset(colormap='not_a_real_colormap')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])  # 例外を投げないこと

    assert ds.artist is None
    assert 0 not in c._axis_2d_mappables
    plt.close(c.fig)


def test_update_single_axis_also_draws_heatmap():
    """項目C-003(軽量再描画)経由でも2Dマップが描画されること。"""
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])
    c.update_single_axis(0, [ds], {}, rows=1, cols=1)

    from matplotlib.collections import QuadMesh
    ax = c.all_axes[0]
    assert any(isinstance(coll, QuadMesh) for coll in ax.collections)
    plt.close(c.fig)


def _colorbar_axes(fig):
    return [a for a in fig.axes if a.get_label() == '<colorbar>']


# --- カラーバー(項目C-501) ---

def test_colorbar_shown_by_default_when_heatmap_present():
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    assert len(_colorbar_axes(c.fig)) == 1
    plt.close(c.fig)


def test_colorbar_absent_when_no_heatmap():
    ds = Dataset(name="line", df=pd.DataFrame({'x': [0.0, 1.0], 'y': [1.0, 2.0]}),
                 x_col_name='x', y_col_name='y')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    assert len(_colorbar_axes(c.fig)) == 0
    plt.close(c.fig)


def test_colorbar_can_be_disabled_via_settings():
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{'colorbar_enabled': False}])

    assert len(_colorbar_axes(c.fig)) == 0
    plt.close(c.fig)


def test_colorbar_label_applied():
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{'colorbar_label': '強度 (a.u.)'}])

    cbar_axes = _colorbar_axes(c.fig)
    assert len(cbar_axes) == 1
    assert cbar_axes[0].get_ylabel() == '強度 (a.u.)' or cbar_axes[0].get_xlabel() == '強度 (a.u.)'
    plt.close(c.fig)


def test_colorbar_position_bottom_uses_horizontal_orientation():
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{'colorbar_position': 'bottom'}])

    cbar_axes = _colorbar_axes(c.fig)
    assert len(cbar_axes) == 1
    # 水平配置のカラーバーは横に長い(幅>高さ)
    bbox = cbar_axes[0].get_position()
    assert bbox.width > bbox.height
    plt.close(c.fig)


def test_colorbar_invalid_position_falls_back_to_right():
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{'colorbar_position': 'not_a_real_position'}])

    assert len(_colorbar_axes(c.fig)) == 1  # 例外を投げず、既定(right)にフォールバック
    plt.close(c.fig)


def test_colorbar_invalid_width_fraction_falls_back_to_default():
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{'colorbar_width_fraction': 'not_a_number'}])

    assert len(_colorbar_axes(c.fig)) == 1
    plt.close(c.fig)


def test_colorbar_removed_when_heatmap_dataset_removed():
    ds = _make_2d_dataset()
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])
    assert len(_colorbar_axes(c.fig)) == 1

    c.redraw_all([], 1, 1, [{}])
    assert len(_colorbar_axes(c.fig)) == 0
    plt.close(c.fig)


def test_colorbar_one_per_subplot_with_multiple_heatmaps():
    ds0 = _make_2d_dataset(name="a", subplot_target=0)
    ds1 = _make_2d_dataset(name="b", subplot_target=1)
    c = MplCanvas(width=6, height=3, dpi=80)
    c.redraw_all([ds0, ds1], 1, 2, [{}, {}])

    assert len(_colorbar_axes(c.fig)) == 2
    plt.close(c.fig)


def test_heatmap_scattered_data_falls_back_to_interpolated_grid():
    rng = np.random.default_rng(0)
    x = rng.uniform(0, 10, size=50)
    y = rng.uniform(0, 10, size=50)
    z = x + y
    df = pd.DataFrame({'x': x, 'y': y, 'z': z})
    ds = Dataset(name="scattered", df=df, x_col_name='x', y_col_name='y',
                 data_kind='2d_grid', z_col_name='z', grid_resolution=[20, 20])
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    from matplotlib.collections import QuadMesh
    ax = c.all_axes[0]
    assert any(isinstance(coll, QuadMesh) for coll in ax.collections)
    plt.close(c.fig)


# --- 等高線図(項目C-509) ---

def test_contour_mode_draws_lines_not_quadmesh():
    from matplotlib.collections import QuadMesh
    from matplotlib.contour import QuadContourSet
    ds = _make_2d_dataset(map_display_mode='contour', color='#ff0000')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])
    ax = c.all_axes[0]

    assert not any(isinstance(coll, QuadMesh) for coll in ax.collections)
    assert isinstance(ds.artist, QuadContourSet)
    plt.close(c.fig)


def test_contour_mode_does_not_register_colorbar_mappable():
    ds = _make_2d_dataset(map_display_mode='contour')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    assert 0 not in c._axis_2d_mappables
    assert len(_colorbar_axes(c.fig)) == 0
    plt.close(c.fig)


def test_contour_filled_mode_uses_colormap_and_registers_colorbar():
    ds = _make_2d_dataset(map_display_mode='contour_filled', colormap='plasma')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])

    assert 0 in c._axis_2d_mappables
    assert len(_colorbar_axes(c.fig)) == 1
    assert ds.artist.get_cmap().name == 'plasma'
    plt.close(c.fig)


def test_heatmap_contour_mode_draws_both_mesh_and_lines():
    from matplotlib.collections import QuadMesh
    ds = _make_2d_dataset(map_display_mode='heatmap_contour')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])
    ax = c.all_axes[0]

    assert any(isinstance(coll, QuadMesh) for coll in ax.collections)
    assert 0 in c._axis_2d_mappables  # カラーバー用のmappableはpcolormesh側
    plt.close(c.fig)


def test_contour_levels_setting_is_respected():
    """例外を投げずにcontour_levelsの値を使って描画できること
    (具体的な等高線本数の厳密検証はmatplotlib内部実装に依存するため行わない)。"""
    ds = _make_2d_dataset(map_display_mode='contour', contour_levels=3)
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])  # 例外を投げないこと
    plt.close(c.fig)


def test_invalid_map_display_mode_falls_back_to_heatmap():
    from matplotlib.collections import QuadMesh
    ds = _make_2d_dataset(map_display_mode='not_a_real_mode')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])
    ax = c.all_axes[0]

    assert any(isinstance(coll, QuadMesh) for coll in ax.collections)
    plt.close(c.fig)


def test_contour_mode_with_invalid_grid_does_not_crash():
    df = pd.DataFrame({'x': [np.nan, np.nan], 'y': [1.0, 2.0], 'z': [1.0, 2.0]})
    ds = Dataset(name="bad", df=df, x_col_name='x', y_col_name='y',
                 data_kind='2d_grid', z_col_name='z', map_display_mode='contour')
    c = MplCanvas(width=4, height=3, dpi=80)
    c.redraw_all([ds], 1, 1, [{}])  # 例外を投げないこと

    assert ds.artist is None
    plt.close(c.fig)


# --- 対数の軸の目盛 ---

def _numbers_in_view(ax, name):
    ax.figure.canvas.draw()
    axis = getattr(ax, f"{name}axis")
    low, high = sorted(getattr(ax, f"get_{name}lim")())
    return [label.get_text() for value, label in zip(axis.get_ticklocs(), axis.get_ticklabels())
            if low * (1 - 1e-9) <= value <= high * (1 + 1e-9) and label.get_text()]


def _log_axis(canvas, y_range, **settings):
    ds = Dataset(name="d", df=pd.DataFrame({"x": np.linspace(1, 9, 30), "y": np.linspace(*y_range, 30)}),
                 x_col_name="x", y_col_name="y")
    canvas.redraw_all([ds], 1, 1, [{"y_log": True, **settings}])
    return canvas.all_axes[0]


@pytest.mark.parametrize("y_range", [(1, 1e4), (1, 10), (3, 40), (30, 70), (22, 28), (22.3, 22.9), (2e-7, 8e-7),
                                     (3e5, 7e6), (1e-12, 1e12), (100, 100.001)])
def test_log_axis_has_numbers_in_any_range(canvas, y_range):
    numbers = _numbers_in_view(_log_axis(canvas, y_range), "y")
    assert 2 <= len(numbers) <= 11
    assert len(set(numbers)) == len(numbers)


def test_log_axis_numbers_are_plain_or_powers_of_ten(canvas):
    assert _numbers_in_view(_log_axis(canvas, (1, 1000)), "y") == [
        rf"$\mathdefault{{10^{{{n}}}}}$" for n in range(4)]
    assert _numbers_in_view(_log_axis(canvas, (3, 40)), "y") == ["5", "10", "20"]
    assert _numbers_in_view(_log_axis(canvas, (3e6, 4e7)), "y") == [
        rf"$\mathdefault{{{n}}}$" for n in (r"5\times10^{6}", r"1\times10^{7}", r"2\times10^{7}")]


def test_log_axis_numbers_follow_a_zoom(canvas):
    ax = _log_axis(canvas, (1, 1e4))
    ax.set_ylim(30, 70)
    assert _numbers_in_view(ax, "y") == ["30", "40", "50", "60", "70"]


def test_log_axis_keeps_a_chosen_interval_only_when_it_gives_enough_ticks(canvas):
    interval = {"y_major_tick_mode": 1, "y_major_tick_interval": 25.0}
    assert _numbers_in_view(_log_axis(canvas, (10, 120), **interval), "y") == ["25", "50", "75", "100"]
    interval["y_major_tick_interval"] = 5000.0
    assert len(_numbers_in_view(_log_axis(canvas, (1, 1000), **interval), "y")) == 4


def test_secondary_axes_on_a_log_scale_have_numbers(canvas):
    ds = Dataset(name="d", df=pd.DataFrame({"x": np.linspace(400, 800, 30), "y": np.linspace(30, 70, 30)}),
                 x_col_name="x", y_col_name="y")
    ds.use_secondary_y = True
    canvas.redraw_all([ds], 1, 1, [{
        "y2_log": True, "x_log": True, "x_secondary_axis_source_unit": "nm", "x_secondary_axis_target_unit": "eV"}])
    assert _numbers_in_view(canvas.all_secondary_axes[0], "y") == ["30", "40", "50", "60", "70"]
    top = canvas.all_axes[0].child_axes[0]
    assert len(_numbers_in_view(top, "x")) >= 2
