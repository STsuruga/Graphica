"""描く役の中身(gui/project_rendering.py): 書き出しと同じ絵か、返す値が正しいか、失敗を黙っていないか。"""
import dataclasses
import os
import sys

import numpy as np
import pandas as pd
import pytest
from matplotlib.text import Text
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import check_render_worker as checker  # noqa: E402

import graphica.core.plugin_api as plugin_api  # noqa: E402
from graphica.core.dataset import Dataset  # noqa: E402
from graphica.core.render_protocol import RenderError, RenderRequest  # noqa: E402
from graphica.gui import project_rendering  # noqa: E402
from graphica.gui.export_preview_panel import draw_whole_figure  # noqa: E402
from graphica.gui.export_settings import save_figure  # noqa: E402
from graphica.gui.main_window import PlotterApp  # noqa: E402
from graphica.gui.rendering.text_override import TextOverride  # noqa: E402
from graphica.models.project import ProjectModel  # noqa: E402

SAMPLES = checker.PROTOCOL_DIR / "samples"
DRAWN_SAMPLES = ["line", "heatmap", "japanese_math", "panels"]
MM = checker.MM_PER_INCH


def _request(sample, folder, fmt="png", **changes):
    path = sample if os.path.isabs(str(sample)) else SAMPLES / f"{sample}.gra"
    outputs = changes.pop("outputs", None) or ((fmt, str(folder / f"out.{fmt}")),)
    return RenderRequest(**{"id": 1, "project": str(path), "size_mm": (120.0, 90.0), "outputs": outputs, "dpi": 150, **changes})


def _render(request):
    return list(project_rendering.render_request(request))


def _error(request):
    with pytest.raises(RenderError) as error:
        _render(request)
    assert not any(os.path.exists(target) for _fmt, target in request.outputs)
    return error.value


def _saved(tmp_path, project, name="project.gra"):
    path = tmp_path / name
    project.save_project(str(path))
    return path


def _line_project(**attributes):
    dataset = Dataset(name="d", df=pd.DataFrame({"x": [0.0, 1.0, 2.0], "y": [1.0, 3.0, 2.0]}), x_col_name="x", y_col_name="y")
    for key, value in attributes.items():
        setattr(dataset, key, value)
    project = ProjectModel()
    project.datasets, project.all_plot_settings = [dataset], [{}]
    return project


@pytest.mark.parametrize("sample", DRAWN_SAMPLES)
def test_the_png_is_the_same_as_the_app_exports(sample, tmp_path):
    """アプリで開いて、エクスポートのタブと同じ関数で書き出したものと、1画素も違わない。"""
    request = _request(sample, tmp_path)
    _render(request)
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    window._load_project_from_path(request.project, add_to_recent=False)
    width, height = (side / MM for side in request.size_mm)
    canvas = draw_whole_figure(window, width, height, request.dpi, full_resolution=True, visible_range=True)
    exported = tmp_path / "exported.png"
    save_figure(canvas.fig, str(exported), "png", dpi=request.dpi, transparent=False)
    assert checker.same_picture(exported, request.outputs[0][1])


@pytest.mark.parametrize("sample", DRAWN_SAMPLES)
def test_later_formats_do_not_change_the_picture(sample, tmp_path):
    first = _request(sample, tmp_path, outputs=(("png", str(tmp_path / "first.png")),))
    last = _request(sample, tmp_path, outputs=(
        ("svg", str(tmp_path / "a.svg")), ("pdf", str(tmp_path / "a.pdf")), ("png", str(tmp_path / "last.png"))))
    _render(first)
    assert [output.format for output in _render(last)] == ["svg", "pdf", "png"]
    assert checker.same_picture(tmp_path / "first.png", tmp_path / "last.png")


def test_a_picture_that_does_not_fit_is_the_same_in_any_order(tmp_path):
    small = {"size_mm": (18.0, 14.0)}
    first = _request("line", tmp_path, outputs=(("png", str(tmp_path / "first.png")),), **small)
    last = _request("line", tmp_path, outputs=(("pdf", str(tmp_path / "a.pdf")), ("png", str(tmp_path / "last.png"))), **small)
    (alone,) = _render(first)
    _pdf, after = _render(last)
    assert checker.same_picture(tmp_path / "first.png", tmp_path / "last.png")
    assert alone == after
    assert [warning["code"] for warning in alone.warnings][-1] == "size_changed"
    with Image.open(tmp_path / "first.png") as image:
        assert [side / 150 * MM for side in image.size] == pytest.approx(alone.size_mm, abs=0.2)


def test_the_frames_are_where_the_axes_are_drawn(tmp_path):
    """返した枠の4辺が、書き出した絵の軸の線の上にある。"""
    request = _request("panels", tmp_path, dpi=300)
    (output,) = _render(request)
    assert output.size_mm == [120.0, 90.0] and output.warnings == [] and len(output.frames_mm) == 4
    with Image.open(request.outputs[0][1]) as image:
        dark = np.asarray(image.convert("L")) < 128
    per_mm = 300 / MM
    for x, y, width, height in output.frames_mm:
        left, top, right, bottom = (round(value * per_mm) for value in (x, y, x + width, y + height))
        for column in (left, right):
            assert max(dark[top:bottom, column + shift].mean() for shift in (-1, 0, 1)) > 0.95
        for row in (top, bottom):
            assert max(dark[row + shift, left:right].mean() for shift in (-1, 0, 1)) > 0.95
    # 左上から右へ、次の段へ
    lefts, tops = zip(*(frame[:2] for frame in output.frames_mm))
    assert lefts[0] < lefts[1] and tops[0] < tops[2]


@pytest.mark.parametrize("sample, code", [("broken", "project_broken"), ("too_new", "project_too_new"),
                                          ("needs_plugin", "plugin_missing"), ("no_such_file", "project_broken")])
def test_a_project_that_cannot_be_drawn_is_an_error(sample, code, tmp_path):
    assert _error(_request(sample, tmp_path)).code == code


def test_a_project_without_subplots_is_broken(tmp_path):
    project = _line_project()
    project.layout_rows = 0
    assert _error(_request(_saved(tmp_path, project), tmp_path)).code == "project_broken"


def test_a_hidden_dataset_does_not_need_its_plugin(tmp_path):
    project = _line_project(plot_type="Not installed", visible=False)
    assert len(_render(_request(_saved(tmp_path, project), tmp_path))) == 1


def test_a_plugin_that_fails_is_an_error(tmp_path, monkeypatch):
    def drawer(dataset, ax, x, y):
        raise RuntimeError("boom")

    api = plugin_api.GraphicaPluginAPI()
    api.register_plot_type("Broken", drawer)
    monkeypatch.setattr(plugin_api, "_singleton_api", api)
    error = _error(_request(_saved(tmp_path, _line_project(plot_type="Broken")), tmp_path))
    assert error.code == "render_failed" and "boom" in error.message


def test_what_is_drawn_in_another_way_becomes_a_warning(tmp_path):
    project = _line_project()
    project.all_plot_settings = [{"annotations": [{"type": "arrow", "text": "a"}]}]
    (output,) = _render(_request(_saved(tmp_path, project), tmp_path))
    assert [warning["code"] for warning in output.warnings] == ["annotation_not_drawn"]


@pytest.mark.parametrize("attributes, code", [
    ({"smoothing": True, "x": [1.0, 1.0, 1.0]}, "not_smoothed"),
    ({"plot_type": "Density Scatter", "x": [1.0, 1.0, 1.0]}, "single_color"),
    ({"data_kind": "2d_grid"}, "map_without_data"),
])
def test_data_drawn_in_another_way_becomes_a_warning(attributes, code, tmp_path):
    attributes = dict(attributes)
    x = attributes.pop("x", None)
    project = _line_project(**attributes)
    if x is not None:
        project.datasets[0].df["x"] = x
    (output,) = _render(_request(_saved(tmp_path, project), tmp_path))
    assert code in [warning["code"] for warning in output.warnings]


def test_a_character_no_font_has_becomes_a_warning(tmp_path):
    project = _line_project()
    project.all_plot_settings = [{"title": "a\U0010fffdb"}]
    (output,) = _render(_request(_saved(tmp_path, project), tmp_path))
    assert [warning["code"] for warning in output.warnings] == ["glyph_missing"]


def test_a_failed_write_names_the_format_and_leaves_nothing(tmp_path, monkeypatch):
    def no_space(target, data):
        raise OSError("disk full")

    monkeypatch.setattr(project_rendering, "write_bytes_atomically", no_space)
    error = _error(_request("line", tmp_path))
    assert (error.code, error.output) == ("render_failed", "png")
    assert list(tmp_path.iterdir()) == []


def test_a_picture_too_large_to_draw_is_refused(tmp_path):
    assert _error(_request("line", tmp_path, size_mm=(1e6, 10.0))).code == "bad_request"


def test_the_project_file_is_not_changed(tmp_path):
    path = _saved(tmp_path, _line_project())
    before = path.read_bytes(), path.stat().st_mtime_ns
    _render(_request(path, tmp_path, font_pt=8, font="DejaVu Sans"))
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


@pytest.mark.parametrize("rows, cols, count, active", [(2, 2, 1, 0), (1, 2, 4, 3), (2, 2, 3, 1), (1, 1, 0, 0)])
def test_a_project_whose_settings_do_not_match_the_grid_is_settled_like_in_the_window(rows, cols, count, active, tmp_path):
    project = _line_project(subplot_target=3)
    project.all_plot_settings = [{"title": f"t{i}", "annotations": [{"type": "text", "text": "a", "xy": [0, 0]}]}
                                 for i in range(count)]
    project.layout_rows, project.layout_cols, project.active_axis_index = rows, cols, active
    path = _saved(tmp_path, project)
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    window._load_project_from_path(str(path), add_to_recent=False)
    if count == 0:
        with pytest.raises(RenderError):
            project_rendering.load_project(str(path))
        return
    settled = project_rendering.load_project(str(path))
    assert [s.get("title", "") for s in settled.all_plot_settings] == [s["title"] for s in window.project.all_plot_settings]
    assert [s["annotations"] for s in settled.all_plot_settings] == [
        s["annotations"] for s in window.project.all_plot_settings]
    assert settled.datasets[0].subplot_target == window.project.datasets[0].subplot_target


# --- 文字の大きさと書体 ---

def _drawn(sample, tmp_path, **changes):
    request = _request(sample, tmp_path, **changes)
    project = project_rendering.load_project(request.project)
    return project_rendering._draw(project, request, project_rendering._text_override(request))[0]


def _visible_texts(canvas):
    canvas.draw()
    return [text for text in canvas.fig.findobj(Text) if text.get_visible() and text.get_text().strip()]


@pytest.mark.parametrize("sample", DRAWN_SAMPLES)
def test_every_named_text_gets_the_asked_size_and_font(sample, tmp_path):
    canvas = _drawn(sample, tmp_path, font_pt=7.5, font="DejaVu Serif")
    annotations = {text for ax in canvas.all_axes for text in ax.texts}
    named = [text for text in _visible_texts(canvas) if text not in annotations]
    assert len(named) > 5
    for text in named:
        assert text.get_fontsize() == 7.5, text
        assert "DejaVu Serif" in text.get_fontfamily(), text
    for ax in canvas.all_axes:
        assert not ax.get_title() or ax.title in named
        assert ax.xaxis.label in named and ax.yaxis.label in named
        if ax.get_legend() is not None:
            assert set(ax.get_legend().get_texts()) <= set(named)
    if sample == "heatmap":
        assert any(text.get_text() == "Counts" for text in named)


@pytest.mark.parametrize("settings", [
    {"x_secondary_axis_source_unit": "nm", "x_secondary_axis_target_unit": "cm-1"},
    {"x_log": True, "x_minor_ticks_visible": True, "x_log_minor_labels": True},
    {"y2_label": "Y2"},
])
def test_ticks_outside_the_font_settings_get_the_asked_size_and_font(settings, tmp_path):
    """上の第2X軸、補助目盛りの数字、目盛りの桁(1e8)、第2Y軸。"""
    project = _line_project(use_secondary_y="y2_label" in settings)
    project.datasets[0].df = pd.DataFrame({"x": [300.0, 500.0, 800.0], "y": [1e8, 3e8, 2e8]})
    project.all_plot_settings = [settings]
    canvas = _drawn(_saved(tmp_path, project), tmp_path, font_pt=5.5, font="DejaVu Serif")
    texts = _visible_texts(canvas)
    assert "1e8" in [text.get_text() for text in texts]
    assert {(text.get_fontsize(), text.get_fontfamily()[0]) for text in texts} == {(5.5, "DejaVu Serif")}


def test_other_texts_keep_their_ratio_to_the_axis_labels(tmp_path):
    def sizes(**changes):
        return [text.get_fontsize() for ax in _drawn("panels", tmp_path, **changes).all_axes for text in ax.texts]

    assert sizes(font_pt=5) == pytest.approx([size / 2 for size in sizes()])
    assert sizes(font="DejaVu Serif") == sizes()


def test_a_font_without_japanese_uses_others_only_where_needed(tmp_path):
    (output,) = _render(_request("japanese_math", tmp_path, font="DejaVu Serif", font_pt=8))
    assert "DejaVu Serif" in output.fonts and len(output.fonts) > 1
    assert "glyph_missing" not in [warning["code"] for warning in output.warnings]


def test_lines_and_markers_keep_their_size(tmp_path):
    def widths(**changes):
        return [(line.get_linewidth(), line.get_markersize())
                for ax in _drawn("panels", tmp_path, **changes).all_axes for line in ax.lines]

    assert widths(font_pt=20) == widths()


def test_the_margins_follow_the_text(tmp_path):
    (small,), (large,) = (_render(_request("line", tmp_path, font_pt=size)) for size in (6, 16))
    assert large.frames_mm[0][2] < small.frames_mm[0][2]


@pytest.mark.parametrize("sample", DRAWN_SAMPLES)
def test_asking_for_the_size_in_the_project_changes_nothing(sample, tmp_path):
    """見本はどの文字も 10 pt なので、10 pt を頼んでも、省いても、同じ絵になる。"""
    plain = _request(sample, tmp_path, outputs=(("png", str(tmp_path / "plain.png")),))
    sized = dataclasses.replace(plain, outputs=(("png", str(tmp_path / "sized.png")),), font_pt=10.0)
    _render(plain)
    _render(sized)
    assert checker.same_picture(tmp_path / "plain.png", tmp_path / "sized.png")


def test_the_override_leaves_the_settings_alone():
    settings = {"tick_font": {"family": ["DejaVu Sans"], "size": 10}, "title": "t"}
    changed = TextOverride(size=6, family="DejaVu Serif").settings(settings)
    assert settings == {"tick_font": {"family": ["DejaVu Sans"], "size": 10}, "title": "t"}
    assert changed["tick_font"]["size"] == 6 and changed["tick_font"]["family"][0] == "DejaVu Serif"


def test_an_unknown_font_is_an_error(tmp_path):
    assert _error(_request("line", tmp_path, font="No Such Typeface")).code == "font_missing"
