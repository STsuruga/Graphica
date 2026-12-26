"""一覧の行に触れたとき、グラフのその系列だけを浮かせる(gui/shell/series_highlight.py)。"""
import numpy as np
import pandas as pd
import pytest
from matplotlib.backends.backend_agg import RendererAgg
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from graphica.core.dataset import COLOR_BY_COLUMN_PLOT_TYPE, Dataset
from graphica.gui.main_window import PlotterApp
from graphica.gui.rendering import series_picture
from graphica.gui.rendering.common import drawn_artists


@pytest.fixture
def window():
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    window.resize(1100, 700)
    window.show()
    _settle()
    return window


def _settle():
    for _ in range(5):
        QApplication.processEvents()


def _dataset(name, points=40, center=5.0, **attributes):
    x = np.linspace(0.0, 10.0, points)
    df = pd.DataFrame({'x': x, 'y': np.exp(-(x - center) ** 2), 'z': x, 'e': np.full(points, 0.1)})
    return Dataset(name=name, df=df, x_col_name='x', y_col_name='y', **attributes)


def _add(window, *datasets, folder=None):
    with window.deferred_redraw():
        for dataset in datasets:
            window.add_dataset(dataset, folder)
    _settle()
    return datasets


def _mouse(window, kind, position, buttons=Qt.MouseButton.NoButton):
    viewport = window.ui.dataset_list_widget.viewport()
    event = QMouseEvent(kind, QPointF(position), QPointF(viewport.mapToGlobal(position)), Qt.MouseButton.NoButton,
                        buttons, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(viewport, event)


def _touch_item(window, item, buttons=Qt.MouseButton.NoButton):
    """待ち時間を飛ばして、行に触れた後の状態にする。"""
    _mouse(window, QEvent.Type.MouseMove, window.ui.dataset_list_widget.visualItemRect(item).center(), buttons)
    highlight = window.series_highlight
    if highlight._timer.isActive():
        highlight._timer.stop()
        highlight._show_for_row()


def _touch(window, dataset, **kwargs):
    _touch_item(window, window.dataset_order.item_for(dataset), **kwargs)


def _leave(window):
    QApplication.sendEvent(window.ui.dataset_list_widget.viewport(), QEvent(QEvent.Type.Leave))


def _shown(window):
    ids = window.series_highlight.shown_dataset_ids()
    return None if ids is None else [ds.name for ds in window.project.datasets if ds.dataset_id in ids]


def _picture(window, *datasets):
    """図と同じ大きさの、datasets だけの絵(画素)。"""
    width, height = (int(v) for v in window.canvas.fig.bbox.size)
    drawn = series_picture.picture_of(window.canvas, datasets, RendererAgg(width, height, window.canvas.fig.dpi))
    if drawn is None:
        return None
    whole = np.zeros((height, width, 4), dtype=np.uint8)
    rows, columns = drawn.pixels.shape[:2]
    whole[drawn.top:drawn.top + rows, drawn.left:drawn.left + columns] = drawn.pixels
    return whole


def _screen(window):
    return np.asarray(window.canvas.buffer_rgba()).copy()


def _draw_alone(window, dataset):
    """その系列だけを、ほかの部品と枠を隠して実際に描いた画面(白い地)。"""
    canvas = window.canvas
    keep = {id(artist) for ax in series_picture._drawn_axes(canvas) for artist in drawn_artists(ax, dataset.dataset_id)}
    hidden = []
    for ax in series_picture._drawn_axes(canvas):
        for artist in ax.get_children():
            if id(artist) not in keep and artist.get_visible() and artist is not ax.patch:
                artist.set_visible(False)
                hidden.append(artist)
    canvas.figure.draw(canvas.get_renderer())
    alone = _screen(window)
    for artist in hidden:
        artist.set_visible(True)
    return alone


# --- 出す・消す ---

def test_touching_a_row_lifts_only_that_series_and_leaving_puts_it_back(window):
    a, b = _add(window, _dataset('a'), _dataset('b', center=7))
    _touch(window, a)
    assert _shown(window) == ['a']
    assert window.series_highlight._overlay.isVisible()
    _touch(window, b)
    assert _shown(window) == ['b']
    _leave(window)
    assert _shown(window) is None
    assert not window.series_highlight._overlay.isVisible()


def test_passing_over_a_row_shows_nothing_yet(window):
    a, _b = _add(window, _dataset('a'), _dataset('b'))
    position = window.ui.dataset_list_widget.visualItemRect(window.dataset_order.item_for(a)).center()
    _mouse(window, QEvent.Type.MouseMove, position)
    assert _shown(window) is None
    assert window.series_highlight._timer.isActive()
    _leave(window)
    assert not window.series_highlight._timer.isActive()


def test_blank_part_of_the_list_shows_nothing(window):
    a, _b = _add(window, _dataset('a'), _dataset('b'))
    _touch(window, a)
    viewport = window.ui.dataset_list_widget.viewport()
    _mouse(window, QEvent.Type.MouseMove, QPoint(5, viewport.height() - 2))
    assert window.ui.dataset_list_widget.itemAt(QPoint(5, viewport.height() - 2)) is None
    assert _shown(window) is None


def test_nothing_happens_with_a_single_series(window):
    a, b = _add(window, _dataset('a'), _dataset('b'))
    b.visible = False
    window.redraw()
    _touch(window, a)
    assert _shown(window) is None


def test_hidden_series_and_maps_are_not_lifted(window):
    hidden, map_2d, _line, _line2 = _add(
        window, _dataset('hidden', visible=False), _dataset('map', data_kind='2d_grid', z_col_name='z'),
        _dataset('line'), _dataset('line2'))
    _touch(window, hidden)
    assert _shown(window) is None
    _touch(window, map_2d)
    assert _shown(window) is None


def test_folder_lifts_every_series_in_it(window):
    folder = window._add_dataset_folder_item('F')
    _add(window, _dataset('a'), _dataset('b'), folder=folder)
    _add(window, _dataset('c'))
    _touch_item(window, folder)
    assert _shown(window) == ['a', 'b']


def test_folder_holding_every_series_does_nothing(window):
    folder = window._add_dataset_folder_item('F')
    _add(window, _dataset('a'), _dataset('b'), folder=folder)
    _touch_item(window, folder)
    assert _shown(window) is None


def test_dragging_a_row_shows_nothing(window):
    a, b = _add(window, _dataset('a'), _dataset('b'))
    _touch(window, a)
    _touch(window, b, buttons=Qt.MouseButton.LeftButton)
    assert _shown(window) is None


@pytest.mark.parametrize('mode', ['cursor', 'annotation', 'range_select', 'region_highlight'])
def test_nothing_while_a_tool_is_in_use(window, mode):
    a, _b = _add(window, _dataset('a'), _dataset('b'))
    getattr(window, f'_toggle_{mode}_mode')(True)
    _touch(window, a)
    assert _shown(window) is None


def test_nothing_while_a_redraw_is_waiting_then_it_comes_back(window):
    a, _b = _add(window, _dataset('a'), _dataset('b'))
    window.canvas.draw_idle()
    _touch(window, a)
    assert _shown(window) is None
    _settle()
    assert window.series_highlight._timer.isActive()


def test_redraw_drops_the_picture_and_shows_a_new_one(window):
    a, _b = _add(window, _dataset('a'), _dataset('b'))
    _touch(window, a)
    window.canvas.draw()
    assert _shown(window) is None
    assert not window.series_highlight._overlay.isVisible()
    assert not window.series_highlight._pictures
    window.series_highlight._show_for_row()
    assert _shown(window) == ['a']


def test_removing_the_touched_series_is_safe(window):
    a, _b, _c = _add(window, _dataset('a'), _dataset('b'), _dataset('c'))
    _touch(window, a)
    window.remove_dataset_items_with_undo([window.dataset_order.item_for(a)])
    _settle()
    window.series_highlight._show_for_row()
    assert _shown(window) != ['a']


def test_overlay_lets_the_mouse_through_and_follows_the_detached_canvas(window):
    a, _b = _add(window, _dataset('a'), _dataset('b'))
    window._detach_canvas()
    _settle()
    window.canvas.draw()
    _touch(window, a)
    overlay = window.series_highlight._overlay
    assert overlay.isVisible() and overlay.window() is window._canvas_detach_window
    assert overlay.size() == window.canvas.size()
    assert window.canvas.childAt(window.canvas.rect().center()) is None


# --- 図とプロジェクトを変えない ---

def test_figure_undo_and_saved_mark_do_not_change(window):
    a, _b = _add(window, _dataset('a', points=6000, plot_type='Scatter', marker='o'), _dataset('b'))
    window._remember_saved_content()
    before, steps = _screen(window), window.undo_stack.count()
    draws = []
    window.canvas.mpl_connect('draw_event', draws.append)
    _touch(window, a)
    assert _shown(window) == ['a']
    assert draws == []
    np.testing.assert_array_equal(_screen(window), before)
    assert len(a.artist.get_offsets()) == 6000
    assert window.undo_stack.count() == steps
    assert not window.has_unsaved_changes()
    window.canvas.draw()
    np.testing.assert_array_equal(_screen(window), before)


def test_saved_picture_has_neither_veil_nor_lifted_series(window, tmp_path):
    from graphica.gui.export_settings import save_figure
    a, _b = _add(window, _dataset('a'), _dataset('b', center=7))
    plain, touched = tmp_path / 'plain.png', tmp_path / 'touched.png'
    save_figure(window.canvas.fig, str(plain), 'png', dpi=100, transparent=False)
    # 書き出しの後は、次に画面へ出すときに図が描き直される
    window.canvas.update()
    _settle()
    _touch(window, a)
    assert _shown(window) == ['a']
    save_figure(window.canvas.fig, str(touched), 'png', dpi=100, transparent=False)
    assert plain.read_bytes() == touched.read_bytes()


# --- 絵 ---

CASES = {
    'line': {}, 'dashed': {'linestyle': '--'}, 'marker': {'plot_type': 'Line+Scatter', 'marker': 's'},
    'scatter': {'plot_type': 'Scatter', 'marker': 'o'}, 'area': {'plot_type': 'Area'}, 'step': {'plot_type': 'Step'},
    'bar': {'plot_type': 'Bar'}, 'error_bar': {'y_err_col_name': 'e'},
    'error_band': {'y_err_col_name': 'e', 'error_display': 'band'}, 'secondary': {'use_secondary_y': True},
    'mapped': {'plot_type': COLOR_BY_COLUMN_PLOT_TYPE, 'z_col_name': 'z', 'marker': 'o'},
    'gradient': {'gradient_enabled': True}, 'smoothed': {'smoothing': True},
}


@pytest.mark.parametrize('attributes', CASES.values(), ids=CASES)
def test_picture_is_exactly_the_drawn_series(window, attributes):
    """どの描き方でも、図の中のその系列と同じ場所・同じ色(半透明の縁の丸め分だけ違う)。"""
    target, _other = _add(window, _dataset('a', color='#d62728', **attributes), _dataset('b', center=7))
    picture = _picture(window, target).astype(float)
    alone = _draw_alone(window, target)[..., :3].astype(float)
    alpha = picture[..., 3:] / 255
    on_white = picture[..., :3] * alpha + 255 * (1 - alpha)
    assert alpha.max() > 0
    # 枠の外の地の色は図の色なので、軸の中だけを比べる
    box, height = window.canvas.all_axes[0].bbox, picture.shape[0]
    inside = np.s_[int(height - box.y1) + 2:int(height - box.y0) - 2, int(box.x0) + 2:int(box.x1) - 2]
    assert np.abs(on_white[inside] - alone[inside]).max() <= 6


def test_picture_has_the_size_the_figure_is_drawn_at(window):
    """図の高さが計算の誤差で 426.9999… になっても、絵と幕は 1 ピクセルもずれない。"""
    a, _b = _add(window, _dataset('a'), _dataset('b'))
    figure = window.canvas.fig
    figure.set_size_inches(6.8, 4.2699999999999996, forward=False)
    figure.set_dpi(99.99999999999999)
    window.canvas.draw()
    assert int(figure.bbox.height) == 426
    _touch(window, a)
    renderer, drawn = window.series_highlight._renderer, window.canvas.get_renderer()
    assert (renderer.width, renderer.height) == (drawn.width, drawn.height) == (680, 427)


def test_waterfall_series_is_lifted_where_it_is_drawn_without_hiding_others(window):
    _front, back = _add(window, *(
        _dataset(name, waterfall_enabled=True, waterfall_offset_x=0.5, waterfall_offset_y=0.8) for name in 'ab'))
    ax = window.canvas.all_axes[0]
    artists = drawn_artists(ax, back.dataset_id)
    assert [type(artist).__name__ for artist in artists] == ['Line2D']
    assert artists[0].get_ydata().min() >= 0.8


def test_part_outside_the_range_is_cut_at_the_frame(window):
    target, _other = _add(window, _dataset('a'), _dataset('b'))
    ax = window.canvas.all_axes[0]
    ax.set_xlim(4, 6)
    ax.set_ylim(0.2, 0.5)
    window.canvas.draw()
    alpha = _picture(window, target)[..., 3]
    height = alpha.shape[0]
    rows, columns = np.nonzero(alpha)
    assert columns.min() >= ax.bbox.x0 - 1 and columns.max() <= ax.bbox.x1 + 1
    assert rows.min() >= height - ax.bbox.y1 - 1 and rows.max() <= height - ax.bbox.y0 + 1


def test_other_subplots_are_veiled_too(window):
    window.subplot_cols_spinbox.setValue(2)
    a, _b = _add(window, _dataset('a'), _dataset('b', subplot_target=1))
    _touch(window, a)
    assert _shown(window) == ['a']
    assert len(window.series_highlight._overlay._veils) == 2


def test_inset_shows_the_same_series_and_hides_the_line_behind_it(window):
    window.project.all_plot_settings[0]['annotations'] = [
        {'type': 'inset', 'corner': '右上', 'size': 0.4, 'zoom_x_range': (0, 1)}]
    # 拡大図の後ろを通り、拡大図の範囲(X が 0〜1)では低いところにある線
    target, other = _add(window, _dataset('a', center=8), _dataset('b', center=0))
    (inset,) = [child for child in window.canvas.all_axes[0].child_axes if hasattr(child, 'series_lines')]
    assert [dataset_id for dataset_id, _line in inset.series_lines] == [target.dataset_id, other.dataset_id]
    alpha = _picture(window, target)[..., 3]
    box, height = inset.bbox, alpha.shape[0]
    middle = height - (box.y0 + box.y1) / 2
    upper_half = alpha[int(height - box.y1) + 2:int(middle), int(box.x0) + 2:int(box.x1) - 2]
    lower_half = alpha[int(middle):int(height - box.y0) + 2, int(box.x0) + 2:int(box.x1) - 2]
    assert not upper_half.any()
    assert lower_half.any()


# --- 画面を待たせない ---

def test_scatter_is_thinned_only_in_the_picture(window, monkeypatch):
    monkeypatch.setattr(series_picture, 'MAX_POINTS', 50)
    target, _other = _add(window, _dataset('a', points=1000, plot_type='Scatter', marker='o', color='#d62728'),
                          _dataset('b'))
    (artist,) = drawn_artists(window.canvas.all_axes[0], target.dataset_id)
    (light,) = series_picture._lighten(window.canvas.all_axes[0], [artist], 50)
    assert len(light.get_offsets()) == 50
    assert len(artist.get_offsets()) == 1000
    assert _picture(window, target).any()


def test_thinned_mapped_points_keep_their_own_colors(window):
    target, _other = _add(window, _dataset('a', points=2000, plot_type=COLOR_BY_COLUMN_PLOT_TYPE, z_col_name='z',
                                           marker='o'), _dataset('b'))
    ax = window.canvas.all_axes[0]
    (artist,) = drawn_artists(ax, target.dataset_id)
    (light,) = series_picture._lighten(ax, [artist], 5000)
    offsets, values = np.asarray(light.get_offsets()), np.asarray(light.get_array())
    assert len(offsets) == series_picture.MAX_MAPPED_POINTS
    np.testing.assert_allclose(values, offsets[:, 0])   # Z の列は X と同じ値
    assert artist.get_array().size == 2000


def test_zoomed_scatter_keeps_every_visible_point(window):
    target, _other = _add(window, _dataset('a', points=1000, plot_type='Scatter', marker='o'), _dataset('b'))
    ax = window.canvas.all_axes[0]
    ax.set_xlim(4.0, 4.2)
    window.canvas.draw()
    (artist,) = drawn_artists(ax, target.dataset_id)
    (light,) = series_picture._lighten(ax, [artist], 50)
    x = np.asarray(artist.get_offsets())[:, 0]
    assert len(light.get_offsets()) == np.count_nonzero((x >= 4.0) & (x <= 4.2))


def test_markers_on_a_line_are_thinned_but_the_line_is_not(window):
    target, _other = _add(window, _dataset('a', points=300, plot_type='Line+Scatter', marker='o'), _dataset('b'))
    ax = window.canvas.all_axes[0]
    (artist,) = drawn_artists(ax, target.dataset_id)
    (light,) = series_picture._lighten(ax, [artist], 50)
    assert np.count_nonzero(light.get_markevery()) == 50
    assert len(light.get_xdata()) == 300
    assert artist.get_markevery() is None


def test_many_bars_are_drawn_as_one_part(window):
    target, _other = _add(window, _dataset('a', points=100, plot_type='Bar', color='#d62728'), _dataset('b'))
    ax = window.canvas.all_axes[0]
    (joined,) = series_picture._lighten(ax, drawn_artists(ax, target.dataset_id), 5000)
    assert len(joined.get_paths()) == 100
    assert _picture(window, target).any()


def test_series_that_would_keep_the_user_waiting_is_left_as_it_is(window, monkeypatch):
    a, b = _add(window, _dataset('a'), _dataset('b'))
    monkeypatch.setattr(series_picture, 'BUDGET_MS', 0.0)
    _touch(window, a)
    assert _shown(window) is None
    monkeypatch.setattr(series_picture, 'BUDGET_MS', 1000.0)
    _touch(window, b)
    assert _shown(window) == ['b']


def test_huge_line_is_refused_without_measuring_it(window, monkeypatch):
    target, _other = _add(window, _dataset('a'), _dataset('b'))
    monkeypatch.setattr(series_picture, '_MAX_MEASURED_VERTICES', 10)
    monkeypatch.setattr(series_picture, '_stroke_cost', lambda *a: pytest.fail('測ってはいけない'))
    assert _picture(window, target) is None


def test_same_series_reuses_its_picture(window, monkeypatch):
    a, b = _add(window, _dataset('a'), _dataset('b'))
    drawn = []
    original = series_picture.picture_of
    monkeypatch.setattr(series_picture, 'picture_of',
                        lambda canvas, datasets, renderer: drawn.append(1) or original(canvas, datasets, renderer))
    for dataset in (a, b, a, b):
        _touch(window, dataset)
    assert len(drawn) == 2
    window.canvas.draw()
    _touch(window, a)
    assert len(drawn) == 3


def test_a_part_that_cannot_be_drawn_only_skips_the_effect(window, monkeypatch):
    a, _b = _add(window, _dataset('a'), _dataset('b'))
    (artist,) = drawn_artists(window.canvas.all_axes[0], a.dataset_id)
    monkeypatch.setattr(artist, 'draw', lambda renderer: 1 / 0)
    _touch(window, a)
    assert _shown(window) is None
