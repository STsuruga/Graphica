"""出力した Python スクリプトの図が、画面の図と同じか。同じに描けないものは、黙って省かずに断る。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from matplotlib.colors import to_rgba_array

from graphica.core.dataset import Dataset
from graphica.core.script_export import UnsupportedInScript, generate_python_script, unsupported_in_script
from graphica.gui.canvas import MplCanvas
from graphica.models.project import ProjectModel

X = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
Y = np.array([2.0, 5.0, 3.0, 8.0, 4.0])


def dataset(name="a", x=X, y=Y, **kwargs):
    df = pd.DataFrame({"x": x, "y": y, "z": np.linspace(0, 1, len(y)), "e": np.full(len(y), 0.1)})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y", **kwargs)


def grid_map(**kwargs):
    xx, yy = np.meshgrid(np.arange(6.0), np.arange(5.0))
    df = pd.DataFrame({"x": xx.ravel(), "y": yy.ravel(), "z": np.sin(xx + yy).ravel()})
    return Dataset(name="map", df=df, x_col_name="x", y_col_name="y", z_col_name="z", data_kind="2d_grid", **kwargs)


def project_of(datasets, *settings, rows=1, cols=1, **attributes):
    project = ProjectModel()
    project.datasets = datasets
    project.all_plot_settings = list(settings) or [{}]
    project.layout_rows, project.layout_cols = rows, cols
    for name, value in attributes.items():
        setattr(project, name, value)
    return project


def screen_figure(project, view_overrides=None):
    canvas = MplCanvas(width=6, height=4, dpi=80)
    canvas.view_overrides = view_overrides or {}
    canvas.redraw_all(project.datasets, project.layout_rows, project.layout_cols, project.all_plot_settings,
                      layout_mode=project.layout_mode, share_x_axis=project.share_x_axis,
                      share_y_axis=project.share_y_axis, full_resolution=True)
    return canvas.fig


def script_figure(project, view_limits=None):
    plt.close('all')
    exec(compile(generate_python_script(project, view_limits), '<generated>', 'exec'), {})
    figure = plt.gcf()
    figure.canvas.draw()
    return figure


def numbers(values):
    # NaN どうしは等しくならないので、文字にして比べる
    return np.round(np.ma.filled(np.ma.asarray(values, dtype=float), np.nan), 9).astype(str).tolist()


def describe(figure):
    """見え方を決めるもの。文字のフォント・目盛・枠線のような細部は比べない(スクリプトの先頭で断っている)。"""
    described = []
    for ax in figure.axes:
        described.append({
            "xlim": numbers(ax.get_xlim()), "ylim": numbers(ax.get_ylim()),
            "scales": (ax.get_xscale(), ax.get_yscale()),
            "texts": (ax.get_title(), ax.get_xlabel(), ax.get_ylabel()),
            "lines": [(numbers(line.get_xydata()), to_rgba_array(line.get_color()).tolist(), line.get_linestyle(),
                       line.get_linewidth(), line.get_marker(), line.get_markersize(), line.get_drawstyle(),
                       line.get_alpha()) for line in ax.lines],
            "patches": [(numbers(patch.get_bbox().get_points()), patch.get_facecolor()) for patch in ax.patches],
            "collections": [(type(c).__name__, numbers(c.get_offsets()), numbers(c.get_facecolor()),
                             numbers(c.get_edgecolor()), [numbers(p.vertices) for p in c.get_paths()][:50],
                             c.get_array() is not None and numbers(c.get_array()), c.get_clim())
                            for c in ax.collections],
        })
    # 第2Y軸だけのとき、画面は凡例を第2Y軸に付ける。どちらに付いても見え方は同じ
    legends = [([t.get_text() for t in legend.get_texts()], legend.get_frame_on(), legend._ncols, str(legend._loc))
               for legend in (ax.get_legend() for ax in figure.axes) if legend]
    return [*described, {"legends": legends}]


TWO = {"x_label": "t", "y_label": "v", "title": "図"}
CASES = {
    "line": project_of([dataset(color="#ff0000", linestyle="--", linewidth=2.5, alpha=0.5)], TWO),
    "margin": project_of([dataset()], {"y_autoscale_margin": True}),
    "scatter": project_of([dataset(plot_type="Scatter", marker="s")]),
    "line and scatter": project_of([dataset(plot_type="Line+Scatter")]),
    "area": project_of([dataset(plot_type="Area"), dataset("b", y=-Y, plot_type="Area")], {"y_autoscale_margin": True}),
    "step": project_of([dataset(plot_type="Step")]),
    "colour by column": project_of([dataset(plot_type="Z-Color Scatter", z_col_name="z")]),
    "one bar series": project_of([dataset(plot_type="Bar")], {"y_autoscale_margin": True}),
    "one bar series, wide steps": project_of([dataset(x=X * 10, plot_type="Bar", bar_width_from_spacing=True)]),
    "bars side by side, narrow steps": project_of(
        [dataset(name, x=X / 10, plot_type="Bar", bar_width_from_spacing=True) for name in "ab"]),
    "bars by the hour": project_of([dataset(x=pd.date_range("2024-01-01 06:00", periods=5, freq="h"), plot_type="Bar",
                                            bar_width_from_spacing=True)]),
    "bars side by side": project_of([dataset(plot_type="Bar"), dataset("b", y=Y[::-1], plot_type="Bar"),
                                     dataset("c", plot_type="Line")]),
    "category bars": project_of([dataset(x=list("pqrst"), plot_type="Bar"),
                                 dataset("b", x=list("pqrst"), plot_type="Bar")], {"x_log": True, "x_autoscale": False}),
    "dates": project_of([dataset(x=pd.date_range("2024-01-01 06:00", periods=5, freq="h"))]),
    "gaps": project_of([dataset(y=[1.0, np.nan, 3.0, 4.0, 5.0])]),
    "log and invert": project_of([dataset()], {"x_log": True, "y_log": True, "x_invert": True}),
    "manual range": project_of([dataset()], {"x_autoscale": False, "x_min": 4, "x_max": 2, "y_autoscale": False,
                                             "y_min": 0, "y_max": 10}),
    "second y axis": project_of([dataset(), dataset("b", y=Y * 100, use_secondary_y=True)],
                                {"y2_label": "right", "y2_log": True, "legend_columns": 2, "legend_frame_visible": False}),
    "legend order": project_of([dataset(), dataset("b", legend_label="B!"), dataset("c", hide_from_legend=True)],
                               {"legend_order": ["B!", "a"], "legend_loc": "upper left"}),
    "only second y": project_of([dataset(use_secondary_y=True)]),
    "masked and hidden": project_of([dataset(masked_row_indices=[1]), dataset("b", visible=False)]),
    "maps": project_of([dataset(), grid_map(), grid_map(subplot_target=1, map_display_mode="contour_filled"),
                        grid_map(subplot_target=2, map_display_mode="contour"),
                        grid_map(subplot_target=3, map_display_mode="heatmap_contour", vmin=-0.5, vmax=0.5)],
                       {}, {"y_autoscale_margin": True}, {"y_autoscale_margin": True}, {}, rows=2, cols=2),
    "shared axes": project_of([dataset(), dataset("b", x=X * 3, y=Y * 2, subplot_target=1)], {}, {}, cols=2,
                              share_x_axis=True, share_y_axis=True),
    "shared and inverted": project_of([dataset(), dataset("b", x=X * 3, y=Y * 2, subplot_target=1)],
                                      {"x_invert": True, "y_invert": True}, {"x_invert": True, "y_invert": True},
                                      cols=2, share_x_axis=True, share_y_axis=True),
    "shared, only the first inverted": project_of([dataset(), dataset("b", x=X * 3, subplot_target=1)],
                                                  {"x_invert": True}, {}, rows=2, share_x_axis=True),
    "free layout": project_of([dataset(), dataset("b", subplot_target=1)], {"free_rect": [0.1, 0.1, 0.3, 0.8]},
                              {"free_rect": [0.5, 0.1, 0.4, 0.8]}, layout_mode="free"),
}


@pytest.mark.parametrize("case", CASES)
def test_the_script_draws_the_same_figure_as_the_screen(case):
    screen, script = describe(screen_figure(CASES[case])), describe(script_figure(CASES[case]))
    assert len(script) == len(screen)
    for on_screen, in_script in zip(screen, script, strict=True):
        for part in on_screen:
            assert in_script[part] == on_screen[part], part


def test_a_range_changed_with_the_mouse_is_kept():
    from graphica.gui.rendering.appearance import range_signature
    project = project_of([dataset(), dataset("b", use_secondary_y=True)])
    limits = {"x": (4.0, 2.0), "y": (0.0, 9.0), "y2": (1.0, 7.0)}
    screen = screen_figure(project, {0: {key: (value, range_signature({}, key)) for key, value in limits.items()}})
    script = script_figure(project, {0: limits})
    assert [(a.get_xlim(), a.get_ylim()) for a in script.axes] == [(a.get_xlim(), a.get_ylim()) for a in screen.axes]


@pytest.mark.parametrize("change", [
    dict(plot_type="Density Scatter"), dict(plot_type="FromPlugin"), dict(y_err_col_name="e"), dict(x_err_col_name="e"),
    dict(gradient_enabled=True), dict(waterfall_enabled=True), dict(smoothing=True), dict(show_point_labels=True),
    dict(nan_policy="drop", y=[1.0, np.nan, 3.0, 4.0, 5.0]),
])
def test_what_the_script_cannot_draw_is_refused_by_name(change):
    project = project_of([dataset("ok"), dataset("spectrum", **change)])
    with pytest.raises(UnsupportedInScript) as refused:
        generate_python_script(project)
    assert len(refused.value.reasons) == 1 and "spectrum" in refused.value.reasons[0]
    project.datasets[1].visible = False
    generate_python_script(project)


def test_settings_that_do_nothing_here_are_not_refused():
    quiet = [dataset(nan_policy="drop"), dataset("s", plot_type="Scatter", smoothing=True, gradient_enabled=True)]
    assert unsupported_in_script(project_of(quiet)) == []


@pytest.mark.parametrize("project", [
    project_of([dataset()], {"annotations": [{"type": "text", "x": 1, "y": 1, "text": "!"}]}),
    project_of([dataset()], {"x_secondary_axis_source_unit": "nm", "x_secondary_axis_target_unit": "eV"}),
    project_of([dataset()], panel_labels_enabled=True),
])
def test_parts_of_the_figure_that_would_be_missing_are_refused(project):
    with pytest.raises(UnsupportedInScript):
        generate_python_script(project)
