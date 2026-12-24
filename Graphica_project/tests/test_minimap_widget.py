# tests/test_minimap_widget.py
"""
項目83「レンジスライダー(ミニマップ)」に対するテスト。

- MinimapWidget単体: データセットの概観描画・SpanSelector選択時のシグナル発火
- PlotterAppへの組み込み: plot_containerのレイアウトへの追加、選択範囲が
  全サブプロットのX軸ズームに反映されること、表示/非表示のQSettings永続化
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from matplotlib.backend_bases import MouseEvent
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

import graphica.gui.app_settings as app_settings_module
from graphica.gui.main_window import PlotterApp
from graphica.gui.minimap_widget import (
    MinimapWidget,
    minimap_colors,
    MINIMAP_DOWNSAMPLE_THRESHOLD,
    MINIMAP_DOWNSAMPLE_TARGET_POINTS,
)
from graphica.core.dataset import Dataset


def _make_dataset(name, n_points=5):
    df = pd.DataFrame({"x": range(n_points), "y": [v * v for v in range(n_points)]})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y")


def _make_large_dataset(name, n_points, sorted_x=True):
    if sorted_x:
        x = np.linspace(0, 100, n_points)
    else:
        rng = np.random.default_rng(0)
        x = rng.uniform(0, 100, n_points)
    y = np.sin(x)
    df = pd.DataFrame({"x": x, "y": y})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y")


def _make_isolated_plotter_app(tmp_path, monkeypatch):
    """QSettingsを一時ファイルにリダイレクトした状態でPlotterAppを1つ作る
    (tests/test_main_window.py の同名ヘルパーと同じパターン)"""
    settings_path = str(tmp_path / "test_settings.ini")

    class IsolatedQSettings(QSettings):
        def __init__(self, *args, **kwargs):
            super().__init__(settings_path, QSettings.Format.IniFormat)

    monkeypatch.setattr(app_settings_module, "QSettings", IsolatedQSettings)
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    window.resize(1100, 500)
    window.show()
    app = QApplication.instance()
    for _ in range(5):
        app.processEvents()
    return window


# --- MinimapWidget単体 ---

@pytest.fixture
def minimap():
    m = MinimapWidget()
    yield m
    plt.close(m.fig)


def test_minimap_refresh_draws_one_line_per_dataset(minimap):
    """refresh() は各データセットにつき1本の折れ線を追加する
    (SpanSelectorのinteractiveハンドルも内部的にax.linesへ追加されるため、
    データセット追加前後の"差分"で数える)。"""
    minimap.refresh([], dark_mode=False)
    baseline = len(minimap.ax.lines)

    datasets = [_make_dataset("a"), _make_dataset("b")]
    minimap.refresh(datasets, dark_mode=False)

    assert len(minimap.ax.lines) - baseline == len(datasets)


def test_minimap_refresh_excludes_hidden_datasets(minimap):
    """データセットの表示/非表示トグル(項目C-907): visible=Falseのデータセットは
    ミニマップの概観描画からも除外され、メインキャンバスと表示が食い違わないこと。"""
    minimap.refresh([], dark_mode=False)
    baseline = len(minimap.ax.lines)

    ds_visible = _make_dataset("visible")
    ds_hidden = _make_dataset("hidden")
    ds_hidden.visible = False
    minimap.refresh([ds_visible, ds_hidden], dark_mode=False)

    assert len(minimap.ax.lines) - baseline == 1


def test_minimap_refresh_skips_2d_grid_datasets(minimap):
    """2Dグリッドデータ(ヒートマップ、項目C-508)はx_data/y_dataが長形式の生の
    列であり、そのままplot()すると意味のない折れ線になるためスキップする
    (ミニマップは概観表示のみを目的とした簡易表示という設計)。"""
    minimap.refresh([], dark_mode=False)
    baseline = len(minimap.ax.lines)

    df = pd.DataFrame({'x': [0.0, 1.0], 'y': [0.0, 1.0], 'z': [1.0, 2.0]})
    ds_2d = Dataset(name="heatmap", df=df, x_col_name='x', y_col_name='y',
                     data_kind='2d_grid', z_col_name='z')
    ds_1d = _make_dataset("line")
    minimap.refresh([ds_2d, ds_1d], dark_mode=False)

    assert len(minimap.ax.lines) - baseline == 1


def test_minimap_refresh_applies_dark_theme_colors(minimap):
    minimap.refresh([_make_dataset("a")], dark_mode=True)
    assert minimap.ax.get_facecolor() == pytest.approx(
        matplotlib.colors.to_rgba(minimap_colors(True)[1])
    )


def test_minimap_refresh_applies_light_theme_colors(minimap):
    minimap.refresh([_make_dataset("a")], dark_mode=False)
    assert minimap.ax.get_facecolor() == pytest.approx(
        matplotlib.colors.to_rgba(minimap_colors(False)[1])
    )


def test_minimap_refresh_does_not_leak_span_selector_event_connections(minimap):
    """
    回帰テスト: refresh() のたびに _create_span_selector() が新しい
    SpanSelector を作るが、古い方の canvas イベント接続(press/motion/
    release)を切断していなかったため、データセット追加やプロット設定変更の
    たびに毎回リークし、1回のドラッグ操作で range_selected がリーク数だけ
    重複発火するようになっていた。複数回 refresh() してもイベント接続数が
    増え続けないことを確認する。
    """
    minimap.refresh([_make_dataset("a")], dark_mode=False)
    counts_after_first = {
        event: len(callbacks)
        for event, callbacks in minimap.callbacks.callbacks.items()
    }

    for _ in range(4):
        minimap.refresh([_make_dataset("a")], dark_mode=False)

    counts_after_many = {
        event: len(callbacks)
        for event, callbacks in minimap.callbacks.callbacks.items()
    }

    assert counts_after_many == counts_after_first


def test_minimap_span_selection_emits_range_selected_signal(minimap):
    minimap.refresh([_make_dataset("a")], dark_mode=False)

    received = []
    minimap.range_selected.connect(lambda xmin, xmax: received.append((xmin, xmax)))

    minimap._on_select(1.5, 3.5)

    assert received == [(1.5, 3.5)]


def test_minimap_span_selection_ignores_zero_width_click(minimap):
    """ドラッグせず単にクリックしただけ(xmin==xmax)の場合は範囲選択とみなさない"""
    received = []
    minimap.range_selected.connect(lambda xmin, xmax: received.append((xmin, xmax)))

    minimap._on_select(2.0, 2.0)

    assert received == []


# --- ミニマップ操作の重さ対策(実機不具合: プロット処理後にドラッグが重い) ---
#
# 根本原因: refresh() が各データセットのx_data/y_dataを間引かずそのまま
# ax.plot() していたため、点数が多いデータセットでは、refresh()のたびに
# 作り直されるSpanSelectorの背景キャプチャ(フル描画)が重くなり、直後の
# ドラッグ操作が重く感じられた。対策: 概観描画用にLTTBで間引く
# (MINIMAP_DOWNSAMPLE_THRESHOLD超のデータセットのみ)。

def test_minimap_refresh_downsamples_large_datasets_for_overview(minimap):
    """点数が閾値を超えるデータセットは、概観描画時に目標点数まで間引かれること
    (間引かないと、データ量に比例してミニマップのフル再描画コストが増え、
    直後のドラッグ操作が重くなる)。"""
    ds = _make_large_dataset("big", MINIMAP_DOWNSAMPLE_THRESHOLD * 50)
    minimap.refresh([ds], dark_mode=False)

    plotted_x = minimap.ax.lines[0].get_xdata()
    assert len(plotted_x) == MINIMAP_DOWNSAMPLE_TARGET_POINTS


def test_minimap_refresh_does_not_downsample_small_datasets(minimap):
    """閾値以下のデータセットは、これまで通り間引かずそのまま描画すること
    (小規模データセットで概観の精度を不要に落とさないため)。"""
    n_points = MINIMAP_DOWNSAMPLE_THRESHOLD - 1
    ds = _make_large_dataset("small", n_points)
    minimap.refresh([ds], dark_mode=False)

    plotted_x = minimap.ax.lines[0].get_xdata()
    assert len(plotted_x) == n_points


def test_minimap_refresh_downsamples_unsorted_large_datasets(minimap):
    """X軸が昇順でない(Scatter等)大規模データセットも、LTTBではなく等間隔間引き
    にフォールバックしつつ、点数は同様に目標点数まで抑えられること。"""
    ds = _make_large_dataset("scattered", MINIMAP_DOWNSAMPLE_THRESHOLD * 10, sorted_x=False)
    minimap.refresh([ds], dark_mode=False)

    plotted_x = minimap.ax.lines[0].get_xdata()
    assert len(plotted_x) <= MINIMAP_DOWNSAMPLE_TARGET_POINTS
    assert len(plotted_x) > 0


def test_minimap_drag_only_emits_range_selected_on_release_not_per_move(minimap):
    """
    回帰テスト: ドラッグ中の各motion_notify_event(マウス移動)のたびに
    range_selectedが発火する(=main_window.pyの_on_minimap_range_selectedが
    毎回呼ばれ、全サブプロットのset_xlim+draw_idleというメインキャンバス側の
    重い処理が走る)実装だと、データ量に関わらずドラッグそのものが重くなる。
    現在の設計(matplotlib SpanSelectorのonselectはbutton_release時のみ発火、
    motion中はblitでの矩形位置更新のみ)がこの性質を保っていることを固定する。
    """
    ds = _make_large_dataset("big", MINIMAP_DOWNSAMPLE_THRESHOLD * 20)
    minimap.refresh([ds], dark_mode=False)
    minimap.resize(600, minimap.height())
    minimap.show()
    app = QApplication.instance()
    for _ in range(5):
        app.processEvents()
    # SpanSelectorが背景キャプチャ済みの状態にしておく(実際の操作フローと同じ)
    minimap.draw()
    for _ in range(5):
        app.processEvents()

    received = []
    minimap.range_selected.connect(lambda xmin, xmax: received.append((xmin, xmax)))

    span = minimap._span_selector
    ax = minimap.ax
    bbox = ax.bbox
    y_px = bbox.y0 + bbox.height * 0.5

    def make_event(frac, name):
        x_px = bbox.x0 + bbox.width * frac
        ev = MouseEvent(name, minimap, x_px, y_px)
        ev.xdata = 100.0 * frac
        ev.ydata = 0.0
        ev.inaxes = ax
        ev.button = 1
        ev.key = None
        return ev

    span.press(make_event(0.2, 'button_press_event'))
    for i in range(50):
        frac = 0.2 + 0.6 * (i / 50)
        span.onmove(make_event(frac, 'motion_notify_event'))
        # ドラッグの途中経過では一度もrange_selectedが発火していないこと
        assert received == []
    span.release(make_event(0.8, 'button_release_event'))

    # release時に一度だけ発火すること
    assert len(received) == 1


# --- PlotterAppへの組み込み ---

def test_minimap_widget_created_and_added_to_plot_container(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)

    assert isinstance(window.minimap, MinimapWidget)
    # グラフのカードの中、キャンバスと同じ列(キャンバスを切り離すときに戻す並び)の、キャンバスより後ろ
    assert window.ui.plot_container.isAncestorOf(window.minimap)
    layout = window._plot_layout
    assert layout.indexOf(window.canvas) < layout.indexOf(window.minimap_separator) < layout.indexOf(window.minimap)


def test_minimap_range_selection_updates_all_subplot_xlims(tmp_path, monkeypatch):
    """ミニマップでのドラッグ選択が、全サブプロットのX軸ズーム範囲に一括反映されること"""
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    window.subplot_rows_spinbox.setValue(1)
    window.subplot_cols_spinbox.setValue(2)

    ds1 = _make_dataset("a")
    ds1.subplot_target = 0
    ds2 = _make_dataset("b")
    ds2.subplot_target = 1
    window.project.datasets.extend([ds1, ds2])
    window._update_plot()

    assert len(window.canvas.all_axes) == 2

    window._on_minimap_range_selected(1.0, 3.0)

    for ax in window.canvas.all_axes:
        assert ax.get_xlim() == pytest.approx((1.0, 3.0))


def test_minimap_range_selection_does_not_trigger_full_redraw(tmp_path, monkeypatch):
    """set_xlim + draw_idle()のみで済ませ、fig.clf()を伴うredraw_all()は呼ばないこと
    (呼ぶとAxesが作り直されて同一性が変わってしまう)。"""
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    ds = _make_dataset("a")
    window.project.datasets.append(ds)
    window._update_plot()

    ax_before = window.canvas.all_axes[0]
    window._on_minimap_range_selected(1.0, 3.0)
    ax_after = window.canvas.all_axes[0]

    assert ax_before is ax_after


def test_minimap_toggle_updates_visibility(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)

    window.minimap_action.setChecked(False)
    assert window.minimap.isVisible() is False
    assert window.minimap_separator.isVisible() is False

    window.minimap_action.setChecked(True)
    assert window.minimap.isVisible() is True
    assert window.minimap_separator.isVisible() is True


def test_minimap_visibility_persists_and_restores_via_qsettings(tmp_path, monkeypatch):
    """表示メニューでの表示/非表示切り替えが、QSettingsの "minimap_visible" キー
    経由で次回起動時のPlotterAppにも復元されること
    (tests/test_main_window.py の snap_to_grid 永続化テストと同じパターン)。"""
    settings_path = str(tmp_path / "test_settings.ini")

    class IsolatedQSettings(QSettings):
        def __init__(self, *args, **kwargs):
            super().__init__(settings_path, QSettings.Format.IniFormat)

    monkeypatch.setattr(app_settings_module, "QSettings", IsolatedQSettings)

    window1 = PlotterApp(run_startup_checks=False, tab_id=2)
    app = QApplication.instance()
    for _ in range(5):
        app.processEvents()

    assert window1.minimap_visible is True  # 既定はON

    window1.minimap_action.setChecked(False)
    assert window1.minimap_visible is False

    window2 = PlotterApp(run_startup_checks=False, tab_id=3)
    for _ in range(5):
        app.processEvents()

    assert window2.minimap_visible is False
    assert window2.minimap_action.isChecked() is False
    assert window2.minimap.isVisible() is False


# --- ミニマップの配色(GUI 刷新の見本 docs/dev/mockups/gui_redesign/ に合わせる) ---

@pytest.mark.parametrize("dark", [False, True])
def test_minimap_colors_follow_the_theme_tokens(dark):
    """図の地はカードの面、軸の地は一段違う面(surface_2)、線と選択範囲はテーマカラー。"""
    from graphica.gui import theme
    tokens = theme.tokens_for(dark, theme.current_theme_color())
    assert minimap_colors(dark) == (tokens["surface"], tokens["surface_2"], tokens["accent"])
    # 周りの面と同じ色にはしない(以前の利用者の要望)
    assert tokens["surface_2"] != tokens["surface"]


def test_minimap_span_follows_a_custom_theme_color(qapp):
    from graphica.gui import theme
    theme.apply_theme(qapp, dark=False, theme_color="#E11D48")
    try:
        assert minimap_colors(False)[2] == theme.current_tokens()["accent"]
    finally:
        theme.apply_theme(qapp, dark=False, theme_color=theme.DEFAULT_THEME_COLOR)


# --- 点で描く種別(v1.4.2: ピーク検出の結果が線で結ばれていた) ---

@pytest.mark.parametrize("plot_type", ["Scatter", "Density Scatter", "Z-Color Scatter"])
def test_minimap_draws_point_types_without_connecting_lines(minimap, plot_type):
    ds = _make_dataset("peaks", n_points=4)
    ds.plot_type = plot_type
    minimap.refresh([ds])
    line = minimap.ax.get_lines()[0]
    assert line.get_linestyle() == "None"
    assert line.get_marker() == "o"


@pytest.mark.parametrize("plot_type", ["Line", "Line+Scatter", "Step", "Area", "Bar"])
def test_minimap_keeps_lines_for_line_types(minimap, plot_type):
    ds = _make_dataset("data", n_points=4)
    ds.plot_type = plot_type
    minimap.refresh([ds])
    line = minimap.ax.get_lines()[0]
    assert line.get_linestyle() == "-"


def test_peak_detection_result_shows_as_points_over_the_source_line(minimap):
    source = _make_dataset("spectrum", n_points=20)
    peaks = Dataset(name="peaks", df=pd.DataFrame({"peak_x": [3.0, 11.0], "peak_y": [9.0, 121.0]}),
                    x_col_name="peak_x", y_col_name="peak_y", plot_type="Scatter",
                    linestyle="None", marker="v")
    minimap.refresh([source, peaks])
    lines = minimap.ax.get_lines()
    assert [line.get_linestyle() for line in lines[:2]] == ["-", "None"]


# --- 本体の図と同じ向き・描き方 ---

def _drag(minimap, start, end):
    """全体図の上を、左端からの割合 start から end までドラッグする。"""
    minimap.draw()
    box = minimap.ax.bbox
    y = box.y0 + box.height * 0.5
    span = minimap._span_selector
    for name, frac in (('button_press_event', start), ('motion_notify_event', end), ('button_release_event', end)):
        event = MouseEvent(name, minimap, box.x0 + box.width * frac, y, button=1)
        {'button_press_event': span.press, 'motion_notify_event': span.onmove,
         'button_release_event': span.release}[name](event)


@pytest.mark.parametrize("reverse", ["invert", "swapped_range"])
def test_minimap_runs_in_the_same_direction_as_an_inverted_axis(tmp_path, monkeypatch, reverse):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    window.project.datasets.append(_make_dataset("a"))
    window._update_plot()
    assert not window.minimap.ax.xaxis_inverted()

    # 描き直さず見た目だけを当て直す経路(軸の設定の変更)
    settings = window.project.all_plot_settings[0]
    if reverse == "invert":
        settings['x_invert'] = True
    else:
        settings.update(x_autoscale=False, x_min=4.0, x_max=0.0)
    window._update_plot_appearance()
    assert window.canvas.all_axes[0].xaxis_inverted()
    assert window.minimap.ax.xaxis_inverted()
    # データを描き直す経路
    window._update_plot()
    assert window.minimap.ax.xaxis_inverted()

    # 左の 1/4 から 1/2 まで = 大きい側。本体は反転したまま、その範囲になる
    _drag(window.minimap, 0.25, 0.5)
    left, right = window.canvas.all_axes[0].get_xlim()
    x_left, x_right = window.minimap.ax.get_xlim()
    assert (left, right) == pytest.approx((x_left + (x_right - x_left) * 0.25, x_left + (x_right - x_left) * 0.5),
                                          abs=0.05)
    assert left > right


def test_minimap_keeps_the_normal_direction_when_only_some_subplots_are_inverted(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    window.subplot_cols_spinbox.setValue(2)
    first, second = _make_dataset("a"), _make_dataset("b")
    second.subplot_target = 1
    window.project.datasets.extend([first, second])
    window.project.all_plot_settings[1]['x_invert'] = True
    window._update_plot()
    assert not window.minimap.ax.xaxis_inverted()

    window._on_minimap_range_selected(1.0, 3.0)
    assert window.canvas.all_axes[0].get_xlim() == pytest.approx((1.0, 3.0))
    assert window.canvas.all_axes[1].get_xlim() == pytest.approx((3.0, 1.0))


def test_minimap_does_not_join_plugin_plot_types_with_a_line(minimap, monkeypatch):
    from graphica.core.plugin_api import GraphicaPluginAPI
    from graphica.gui import minimap_widget as module

    api = GraphicaPluginAPI()
    monkeypatch.setattr(module, "get_plugin_api", lambda: api)
    ds = _make_dataset("peaks")
    ds.plot_type = "sticks"
    # プラグインが無ければ本体も線で描くので、同じく線
    minimap.refresh([ds])
    assert minimap.ax.lines[0].get_linestyle() == '-'

    api._current_plugin_name = "nmr"
    api.register_plot_type("sticks", lambda ds, ax, x, y: ax.vlines(x, 0, y))
    minimap.refresh([ds])
    assert minimap.ax.lines[0].get_linestyle() == 'None'
    assert minimap.ax.lines[0].get_marker() == 'o'
