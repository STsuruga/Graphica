# tests/test_export_preview_panel.py
"""gui/export_preview_panel.py (ExportPreviewPanel) に対するテスト。

ExportPreviewPanelはmain_windowの実データ(canvas/project/_calculate_size_in_inches)に
依存しているため、標準単体では構築できない。CLAUDE.mdの指示通り、tests/
test_gui_style_regression.pyと同じ「隔離されたQSettingsを使った完全なPlotterAppを
1つ作り、その window.export_preview_panel を使う」パターンを踏襲する。
"""
import matplotlib.figure
import numpy as np
import pandas as pd
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QScrollArea

import graphica.gui.app_settings as app_settings_module
import graphica.gui.export_preview_panel as panel_module
from graphica.gui import dialog_dirs
from graphica.gui.main_window import PlotterApp
from graphica.core.dataset import Dataset


def _make_isolated_plotter_app(tmp_path, monkeypatch):
    """QSettingsを一時ファイルにリダイレクトした状態でPlotterAppを1つ作る
    (tests/test_gui_style_regression.pyの同名ヘルパーと同じパターン)。"""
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


def _make_dataset(name="sample", n_points=6):
    x = np.linspace(0, 10, n_points)
    y = np.sin(x)
    df = pd.DataFrame({"x": x, "y": y})
    return Dataset(name=name, df=df, x_col_name="x", y_col_name="y")


def _populate_sample_plot(window):
    ds = _make_dataset()
    window.project.datasets.append(ds)
    window._update_plot()


def _process_events():
    app = QApplication.instance()
    for _ in range(5):
        app.processEvents()


@pytest.fixture
def window_with_plot(tmp_path, monkeypatch):
    window = _make_isolated_plotter_app(tmp_path, monkeypatch)
    _populate_sample_plot(window)
    window.show_export_preview()
    _process_events()
    return window


def _capture_message_box(monkeypatch):
    calls = {"warning": [], "information": []}
    monkeypatch.setattr(
        QMessageBox, "warning", staticmethod(lambda *a, **k: calls["warning"].append(a))
    )
    monkeypatch.setattr(
        QMessageBox, "information", staticmethod(lambda *a, **k: calls["information"].append(a))
    )
    return calls


# --- _render_preview: 早期returnとプレースホルダー表示 ---

def test_render_preview_returns_early_when_size_non_positive(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    monkeypatch.setattr(window_with_plot, "_calculate_size_in_inches", lambda opts: (0, 0))

    panel._current_pixmap = "sentinel"  # 早期returnなら書き換わらないことの目印
    panel._render_preview()

    assert panel._current_pixmap == "sentinel"


def test_render_preview_shows_placeholder_when_pixmap_generation_fails(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    monkeypatch.setattr(panel, "_render_full_figure_pixmap", lambda *a, **k: None)

    panel._render_preview()

    assert panel._current_pixmap is None
    assert "プレビューを生成できませんでした" in panel.preview_label.text()


def test_render_preview_success_sets_pixmap_and_clears_placeholder_text(window_with_plot):
    panel = window_with_plot.export_preview_panel

    panel._render_preview()

    assert panel._current_pixmap is not None
    assert not panel._current_pixmap.isNull()
    assert panel.preview_label.text() == ""
    assert panel.preview_label.pixmap() is not None
    assert not panel.preview_label.pixmap().isNull()


# --- resizeEvent: 既存プレビューの再スケール ---

def test_resize_event_rescales_existing_pixmap(window_with_plot):
    panel = window_with_plot.export_preview_panel
    panel._render_preview()
    assert panel._current_pixmap is not None

    panel.resize(panel.width() + 60, panel.height() + 40)
    _process_events()

    pixmap = panel.preview_label.pixmap()
    assert pixmap is not None and not pixmap.isNull()


def test_resize_event_noop_when_no_pixmap_yet(window_with_plot):
    panel = window_with_plot.export_preview_panel
    # 遅い PC では、組み立ての間に待ち時間が過ぎて、もう描かれていることがある
    panel._refresh_timer.stop()
    panel._current_pixmap = None

    panel.resize(panel.width() + 60, panel.height() + 40)  # 例外にならない
    _process_events()


# --- _make_temp_canvas_for_full_figure: プロットが無い場合はNone ---

def test_make_temp_canvas_returns_none_for_free_layout_without_plot_settings(window_with_plot):
    panel = window_with_plot.export_preview_panel
    window_with_plot.project.layout_mode = 'free'
    window_with_plot.project.all_plot_settings = []

    result = panel._make_temp_canvas_for_full_figure(4.0, 3.0, 150)

    assert result is None


def test_make_temp_canvas_returns_none_when_grid_dimensions_zero(window_with_plot):
    panel = window_with_plot.export_preview_panel
    window_with_plot.subplot_rows_spinbox.setRange(0, 10)
    window_with_plot.subplot_rows_spinbox.setValue(0)

    result = panel._make_temp_canvas_for_full_figure(4.0, 3.0, 150)

    assert result is None


def test_make_temp_canvas_returns_canvas_for_valid_grid(window_with_plot):
    panel = window_with_plot.export_preview_panel
    canvas = panel._make_temp_canvas_for_full_figure(4.0, 3.0, 100)
    try:
        assert canvas is not None
    finally:
        if canvas is not None:
            canvas.deleteLater()


# --- _render_full_figure_pixmap ---

def test_render_full_figure_pixmap_returns_none_when_no_plot(window_with_plot):
    panel = window_with_plot.export_preview_panel
    window_with_plot.project.layout_mode = 'free'
    window_with_plot.project.all_plot_settings = []

    assert panel._render_full_figure_pixmap(4.0, 3.0, 100) is None


def test_render_full_figure_pixmap_handles_savefig_exception(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel

    def _raise(*a, **k):
        raise RuntimeError("savefigが失敗した(テスト用)")

    monkeypatch.setattr(matplotlib.figure.Figure, "savefig", _raise)

    assert panel._render_full_figure_pixmap(4.0, 3.0, 100) is None


# --- _render_full_figure_bytes ---

def test_render_full_figure_bytes_png(window_with_plot):
    panel = window_with_plot.export_preview_panel
    data = panel._render_full_figure_bytes(4.0, 3.0, 100, fmt='png', transparent=True)
    assert data is not None
    assert data[:8] == b"\x89PNG\r\n\x1a\n"


def test_render_full_figure_bytes_svg_text_as_path_false(window_with_plot):
    panel = window_with_plot.export_preview_panel
    data = panel._render_full_figure_bytes(
        4.0, 3.0, 100, fmt='svg', transparent=False, svg_text_as_path=False
    )
    assert data is not None
    assert b"<svg" in data or b"<?xml" in data


def test_render_full_figure_bytes_svg_text_as_path_true(window_with_plot):
    panel = window_with_plot.export_preview_panel
    data = panel._render_full_figure_bytes(
        4.0, 3.0, 100, fmt='svg', transparent=False, svg_text_as_path=True
    )
    assert data is not None
    assert b"<svg" in data or b"<?xml" in data


def test_render_full_figure_bytes_returns_none_when_no_plot(window_with_plot):
    panel = window_with_plot.export_preview_panel
    window_with_plot.project.layout_mode = 'free'
    window_with_plot.project.all_plot_settings = []

    assert panel._render_full_figure_bytes(4.0, 3.0, 100, fmt='png', transparent=True) is None


def test_render_full_figure_bytes_handles_savefig_exception(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel

    def _raise(*a, **k):
        raise RuntimeError("savefigが失敗した(テスト用)")

    monkeypatch.setattr(matplotlib.figure.Figure, "savefig", _raise)

    assert panel._render_full_figure_bytes(4.0, 3.0, 100, fmt='png', transparent=True) is None


# --- _on_copy_clicked ---

def test_on_copy_clicked_warns_when_size_non_positive(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    calls = _capture_message_box(monkeypatch)
    monkeypatch.setattr(window_with_plot, "_calculate_size_in_inches", lambda opts: (0, 0))

    panel._on_copy_clicked()

    assert len(calls["warning"]) == 1


def test_on_copy_clicked_png_sets_clipboard_pixmap(window_with_plot):
    panel = window_with_plot.export_preview_panel
    panel.copy_format_combo.setCurrentText("PNG")

    panel._on_copy_clicked()

    pixmap = QApplication.clipboard().pixmap()
    assert pixmap is not None and not pixmap.isNull()


def test_on_copy_clicked_png_always_renders_opaque_regardless_of_transparent_checkbox(window_with_plot, monkeypatch):
    """
    実機フィードバック: 「コピーはできるけど真っ黒な画像が張り付けられる」。
    「背景を透過」は既定でONだが、透過PNGをそのままクリップボードに乗せると
    Qt/macOSのクリップボード連携がアルファチャンネルを正しく引き継がず、
    貼り付け先で真っ黒になっていた(既知のQt/macOSクリップボードの弱点)。
    クリップボードへのコピーに限っては、透過設定に関わらず常に
    transparent=Falseでレンダリングされることを確認する
    (ファイル保存時の透過設定はこの回帰テストの対象外、影響を受けない)。
    """
    panel = window_with_plot.export_preview_panel
    panel.copy_format_combo.setCurrentText("PNG")
    panel.transparent_checkbox.setChecked(True)

    calls = []
    original = panel._render_full_figure_bytes

    def spy(*args, **kwargs):
        calls.append(kwargs.get('transparent'))
        return original(*args, **kwargs)

    monkeypatch.setattr(panel, "_render_full_figure_bytes", spy)

    panel._on_copy_clicked()

    assert calls == [False]


def test_on_copy_clicked_svg_png_fallback_always_renders_opaque(window_with_plot, monkeypatch):
    """SVGコピー時のPNGフォールバックも同様に、常に不透過でレンダリングすること。"""
    panel = window_with_plot.export_preview_panel
    panel.copy_format_combo.setCurrentText("SVG")
    panel.transparent_checkbox.setChecked(True)

    calls = []
    original = panel._render_full_figure_bytes

    def spy(*args, **kwargs):
        calls.append((kwargs.get('fmt'), kwargs.get('transparent')))
        return original(*args, **kwargs)

    monkeypatch.setattr(panel, "_render_full_figure_bytes", spy)

    panel._on_copy_clicked()

    png_calls = [transparent for fmt, transparent in calls if fmt == 'png']
    assert png_calls == [False]


def test_on_copy_clicked_passes_full_resolution_to_render_bytes(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    panel.copy_format_combo.setCurrentText("PNG")
    panel.full_resolution_checkbox.setChecked(True)

    calls = []
    original = panel._render_full_figure_bytes

    def spy(*args, **kwargs):
        calls.append(kwargs.get('full_resolution', False))
        return original(*args, **kwargs)

    monkeypatch.setattr(panel, "_render_full_figure_bytes", spy)

    panel._on_copy_clicked()

    assert calls == [True]


def test_on_copy_clicked_png_none_shows_warning(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    panel.copy_format_combo.setCurrentText("PNG")
    calls = _capture_message_box(monkeypatch)
    monkeypatch.setattr(panel, "_render_full_figure_bytes", lambda *a, **k: None)

    panel._on_copy_clicked()

    assert len(calls["warning"]) == 1


def test_on_copy_clicked_svg_sets_clipboard_mime_data(window_with_plot):
    panel = window_with_plot.export_preview_panel
    panel.copy_format_combo.setCurrentText("SVG")

    panel._on_copy_clicked()

    mime_data = QApplication.clipboard().mimeData()
    assert mime_data.hasFormat("image/svg+xml")


def test_on_copy_clicked_svg_also_sets_png_fallback_image_data(window_with_plot):
    """
    実機フィードバック(「エクスポートのコピーボタンがsvgだとコピーされない」):
    ほとんどのアプリはクリップボードのimage/svg+xmlを認識しないため、SVGを
    選んだ場合もPNG版をsetImageData()経由で併せて持たせ、SVGを解釈できない
    貼り付け先ではPNGとして貼り付けられるようにする。
    """
    panel = window_with_plot.export_preview_panel
    panel.copy_format_combo.setCurrentText("SVG")

    panel._on_copy_clicked()

    mime_data = QApplication.clipboard().mimeData()
    assert mime_data.hasFormat("image/svg+xml")
    assert mime_data.hasImage()
    image = QApplication.clipboard().image()
    assert not image.isNull()


def test_on_copy_clicked_svg_none_shows_warning(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    panel.copy_format_combo.setCurrentText("SVG")
    calls = _capture_message_box(monkeypatch)
    monkeypatch.setattr(panel, "_render_full_figure_bytes", lambda *a, **k: None)

    panel._on_copy_clicked()

    assert len(calls["warning"]) == 1


# --- _on_save_clicked ---

def test_on_save_clicked_warns_when_free_layout_has_no_plots(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    calls = _capture_message_box(monkeypatch)
    dialog_calls = []
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda *a, **k: dialog_calls.append(1) or ("", ""))
    )
    window_with_plot.project.layout_mode = 'free'
    window_with_plot.project.all_plot_settings = []

    panel._on_save_clicked()

    assert len(calls["warning"]) == 1
    assert dialog_calls == []  # ファイルダイアログすら開かれない


def test_on_save_clicked_warns_when_grid_dimensions_zero(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    calls = _capture_message_box(monkeypatch)
    window_with_plot.subplot_rows_spinbox.setRange(0, 10)
    window_with_plot.subplot_rows_spinbox.setValue(0)

    panel._on_save_clicked()

    assert len(calls["warning"]) == 1


def test_on_save_clicked_cancelled_file_dialog_does_nothing(window_with_plot, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))

    panel = window_with_plot.export_preview_panel
    panel._on_save_clicked()  # 例外なく終了(保存されない)


def test_on_save_clicked_saves_png_file(window_with_plot, monkeypatch, tmp_path):
    out_path = str(tmp_path / "out.png")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (out_path, "")))

    panel = window_with_plot.export_preview_panel
    panel._on_save_clicked()

    import os
    assert os.path.exists(out_path)


def test_get_options_includes_full_resolution(window_with_plot):
    panel = window_with_plot.export_preview_panel
    assert panel.get_options()["full_resolution"] is True  # 既定は全点

    panel.full_resolution_checkbox.setChecked(False)
    assert panel.get_options()["full_resolution"] is False


def test_on_save_clicked_passes_full_resolution_to_temp_canvas(window_with_plot, monkeypatch, tmp_path):
    """「フル解像度で保存/コピー」が有効な場合、実際の保存時は
    _make_temp_canvas_for_full_figure()にfull_resolution=Trueが渡ること。"""
    out_path = str(tmp_path / "out.png")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (out_path, "")))
    panel = window_with_plot.export_preview_panel
    panel.full_resolution_checkbox.setChecked(True)

    calls = []
    original = panel._make_temp_canvas_for_full_figure

    def spy(*args, **kwargs):
        calls.append(kwargs.get('full_resolution', False))
        return original(*args, **kwargs)

    monkeypatch.setattr(panel, "_make_temp_canvas_for_full_figure", spy)

    panel._on_save_clicked()

    assert calls == [True]


def test_render_preview_never_uses_full_resolution_regardless_of_checkbox(window_with_plot, monkeypatch):
    """常時更新されるライブプレビューは応答性のため、「フル解像度」チェックが
    入っていても常に間引いたまま(full_resolution=False)描画する。実際の保存/
    コピーとは独立していることを確認する。"""
    panel = window_with_plot.export_preview_panel
    panel.full_resolution_checkbox.setChecked(True)

    calls = []
    original = panel._make_temp_canvas_for_full_figure

    def spy(*args, **kwargs):
        calls.append(kwargs.get('full_resolution', False))
        return original(*args, **kwargs)

    monkeypatch.setattr(panel, "_make_temp_canvas_for_full_figure", spy)

    panel._render_preview()

    assert calls == [False]


def test_on_save_clicked_saves_svg_file_with_text_as_path(window_with_plot, monkeypatch, tmp_path):
    out_path = str(tmp_path / "out.svg")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (out_path, "")))
    panel = window_with_plot.export_preview_panel
    panel.svg_text_as_path_checkbox.setChecked(True)

    panel._on_save_clicked()

    import os
    assert os.path.exists(out_path)


def test_on_save_clicked_temp_canvas_none_after_dialog_shows_warning(window_with_plot, monkeypatch, tmp_path):
    """
    最初のガード(レイアウト/行列数チェック)は通過したが、ファイルダイアログの後で
    改めて_make_temp_canvas_for_full_figure()を呼んだ結果Noneだった場合の
    二重チェック分岐を確認する。
    """
    out_path = str(tmp_path / "out.png")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (out_path, "")))
    calls = _capture_message_box(monkeypatch)

    panel = window_with_plot.export_preview_panel
    monkeypatch.setattr(panel, "_make_temp_canvas_for_full_figure", lambda *a, **k: None)

    panel._on_save_clicked()

    assert len(calls["warning"]) == 1
    import os
    assert not os.path.exists(out_path)


def test_on_save_clicked_handles_savefig_exception(window_with_plot, monkeypatch, tmp_path):
    out_path = str(tmp_path / "out.png")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (out_path, "")))
    calls = _capture_message_box(monkeypatch)

    def _raise(*a, **k):
        raise RuntimeError("savefigが失敗した(テスト用)")

    monkeypatch.setattr(matplotlib.figure.Figure, "savefig", _raise)

    panel = window_with_plot.export_preview_panel
    panel._on_save_clicked()

    assert len(calls["warning"]) == 1
    assert "エクスポート中にエラー" in calls["warning"][0][2]


# --- 単位の切り替え・プレビューの解像度・大きすぎる画像 ---

def _select_unit(panel, unit):
    panel.unit_combo.setCurrentIndex(panel.unit_combo.findData(unit))


def test_switching_unit_converts_width_and_height_instead_of_reinterpreting_them(window_with_plot):
    panel = window_with_plot.export_preview_panel
    before = window_with_plot._calculate_size_in_inches(panel.get_options())

    _select_unit(panel, "センチメートル (cm)")

    assert panel.width_spinbox.value() == pytest.approx(800 / 150 * 2.54, abs=0.01)
    assert window_with_plot._calculate_size_in_inches(panel.get_options()) == pytest.approx(before, rel=1e-3)


def test_output_size_label_shows_the_image_size(window_with_plot):
    panel = window_with_plot.export_preview_panel
    assert panel.output_size_label.text() == "画像にすると 約 800 × 600 px"


def test_preview_of_a_large_figure_is_rendered_at_a_reduced_dpi(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    _select_unit(panel, "インチ (in)")
    panel.width_spinbox.setValue(12)
    panel.height_spinbox.setValue(9)
    seen = []
    monkeypatch.setattr(panel, "_render_full_figure_pixmap", lambda w, h, dpi: seen.append((w, h, dpi)))

    panel._render_preview()

    (width_in, height_in, dpi), = seen
    assert dpi < 150
    assert width_in * dpi <= panel.preview_label.width() * 2 + 1
    assert height_in * dpi <= panel.preview_label.height() * 2 + 1


def test_preview_of_a_huge_figure_is_not_drawn(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    _select_unit(panel, "センチメートル (cm)")
    panel.width_spinbox.setValue(800)
    panel.height_spinbox.setValue(600)
    rendered = []
    monkeypatch.setattr(panel, "_render_full_figure_pixmap", lambda *a: rendered.append(a))

    panel._render_preview()

    assert rendered == []
    assert "プレビューを表示しません" in panel.preview_label.text()


def test_preview_of_a_small_figure_keeps_the_export_dpi(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    _select_unit(panel, "インチ (in)")
    panel.width_spinbox.setValue(0.5)
    panel.height_spinbox.setValue(0.5)
    seen = []
    monkeypatch.setattr(panel, "_render_full_figure_pixmap", lambda w, h, dpi: seen.append(dpi))

    panel._render_preview()

    assert seen == [150]


def _make_too_large(panel):
    _select_unit(panel, "インチ (in)")
    panel.dpi_spinbox.setValue(1200)
    panel.width_spinbox.setValue(100)  # 120,000 px


def test_copy_refuses_an_image_too_large_to_draw(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    _make_too_large(panel)
    calls = _capture_message_box(monkeypatch)
    rendered = []
    monkeypatch.setattr(panel, "_render_full_figure_bytes", lambda *a, **k: rendered.append(a))

    panel._on_copy_clicked()

    assert rendered == []
    assert len(calls["warning"]) == 1


def test_save_refuses_an_image_too_large_to_draw_before_asking_for_a_file(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    _make_too_large(panel)
    _capture_message_box(monkeypatch)
    asked = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: asked.append(a) or ("", "")))

    panel._on_save_clicked()

    assert asked == []


# --- 表示中の範囲で書き出す ---

def _zoom_main_view(window):
    ax = window.canvas.all_axes[0]
    ax.set_xlim(2.0, 4.0)
    window.view_navigation.remember_view(0, ['x'])


def test_visible_range_is_on_by_default_and_in_the_options(window_with_plot):
    panel = window_with_plot.export_preview_panel
    assert panel.visible_range_checkbox.isChecked()
    assert panel.get_options()["visible_range"] is True


def test_temp_canvas_uses_the_range_zoomed_on_the_plot(window_with_plot):
    window = window_with_plot
    _zoom_main_view(window)
    canvas = window.export_preview_panel._make_temp_canvas_for_full_figure(4, 3, 50)
    assert canvas.all_axes[0].get_xlim() == pytest.approx((2.0, 4.0))


def test_unchecking_uses_the_range_from_the_settings(window_with_plot):
    window = window_with_plot
    _zoom_main_view(window)
    window.export_preview_panel.visible_range_checkbox.setChecked(False)
    canvas = window.export_preview_panel._make_temp_canvas_for_full_figure(4, 3, 50)
    assert canvas.all_axes[0].get_xlim() != pytest.approx((2.0, 4.0))


def test_preview_does_not_change_the_plot_s_recorded_range(window_with_plot):
    window = window_with_plot
    _zoom_main_view(window)
    before = dict(window.canvas.view_overrides[0])
    window.export_preview_panel._make_temp_canvas_for_full_figure(4, 3, 50)
    assert window.canvas.view_overrides[0] == before


def test_changing_the_view_refreshes_the_preview(window_with_plot, monkeypatch):
    window = window_with_plot
    calls = []
    monkeypatch.setattr(window.export_preview_panel, "refresh_preview", lambda: calls.append(1))
    nav = window.view_navigation
    _zoom_main_view(window)
    nav.forget_view(0, ['x'])
    nav.forget_all_views()
    assert len(calls) == 3


def test_toggling_the_checkbox_refreshes_the_preview(window_with_plot, monkeypatch):
    panel = window_with_plot.export_preview_panel
    calls = []
    monkeypatch.setattr(panel, "_refresh_timer", type("T", (), {"start": lambda self: calls.append(1)})())
    panel.visible_range_checkbox.setChecked(False)
    assert calls == [1]


# --- 「コピー」と「名前を付けて保存」が、処理の様子を自分で見せる ---

@pytest.fixture
def shown_panel(window_with_plot, monkeypatch):
    """ボタンが見えるまで下に送ったタブ。窓の知らせは panel.told に入る。"""
    window = window_with_plot
    window.resize(1300, 900)
    panel = window.export_preview_panel
    page = panel.parentWidget()
    while not isinstance(page, QScrollArea):
        page = page.parentWidget()
    for _ in range(100):
        page.ensureWidgetVisible(panel.save_button)
        if panel.save_button.is_on_screen() and panel.copy_button.is_on_screen():
            break
        QTest.qWait(20)
    assert panel.save_button.is_on_screen() and panel.copy_button.is_on_screen()
    panel.told = []
    monkeypatch.setattr(panel_module.motion, "toast", lambda _widget, text: panel.told.append(text))
    return panel


def _watch_drawing(panel, monkeypatch, button):
    """図を描いている間のボタンの文字を集める。"""
    seen = []
    real = panel._make_temp_canvas_for_output

    def draw(*args, **kwargs):
        seen.append(button.text())
        return real(*args, **kwargs)
    monkeypatch.setattr(panel, "_make_temp_canvas_for_output", draw)
    return seen


@pytest.mark.parametrize("fmt", ["PNG", "SVG"])
def test_the_copy_button_tells_that_it_copied(shown_panel, monkeypatch, fmt):
    panel, button = shown_panel, shown_panel.copy_button
    panel.copy_format_combo.setCurrentText(fmt)
    panel.main_window.statusBar().clearMessage()
    button._done_timer.setInterval(100)
    seen, places = _watch_drawing(panel, monkeypatch, button), [w.geometry() for w in (button, panel.save_button)]
    button.click()
    assert set(seen) == {"コピー中..."}
    assert (button.text(), button.look.before, button.property("showsDone")) == ("コピー済み", "check", True)
    assert panel.told == [] and panel.main_window.statusBar().currentMessage() == ""
    QApplication.processEvents()
    assert [w.geometry() for w in (button, panel.save_button)] == places
    QTest.qWait(300)
    assert (button.text(), button.look.before, button.property("showsDone")) == ("コピー", "copy", False)


def test_the_save_button_tells_that_it_saved(shown_panel, monkeypatch, tmp_path):
    panel, button = shown_panel, shown_panel.save_button
    path = str(tmp_path / "a.png")
    while_asking = []
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (while_asking.append(button.text()), (path, ""))[1])
    seen = _watch_drawing(panel, monkeypatch, button)
    button.click()
    assert while_asking == ["名前を付けて保存..."] and seen == ["保存しています..."]
    assert button.text() == "保存しました" and panel.told == []
    assert path in panel.main_window.statusBar().currentMessage()  # 保存先は、下の帯だけが伝える


@pytest.mark.parametrize("stop", ["cancel", "size", "fail"])
def test_nothing_is_called_done_when_it_was_not(shown_panel, monkeypatch, tmp_path, stop):
    panel = shown_panel
    messages = _capture_message_box(monkeypatch)
    path = tmp_path / "a.png"
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: ("" if stop == "cancel" else str(path), ""))
    monkeypatch.setattr(panel_module, "confirm_output_size", lambda *a, **k: stop != "size")

    def fail(*_args, **_kwargs):
        raise OSError("書けない")
    if stop == "fail":
        monkeypatch.setattr(panel_module, "save_figure", fail)
        monkeypatch.setattr(panel, "_render_full_figure_bytes", lambda *a, **k: None)
    panel.save_button.click()
    assert panel.save_button.text() == "名前を付けて保存..." and not path.exists()
    if stop != "cancel":
        panel.copy_button.click()
        assert panel.copy_button.text() == "コピー"
    assert panel.told == [] and len(messages["warning"]) == (2 if stop == "fail" else 0)


def test_an_unexpected_error_puts_the_button_back(shown_panel, monkeypatch):
    def fail(*_args, **_kwargs):
        raise RuntimeError("想定外")
    monkeypatch.setattr(shown_panel, "_render_full_figure_bytes", fail)
    with pytest.raises(RuntimeError):
        shown_panel._on_copy_clicked()
    assert shown_panel.copy_button.text() == "コピー"


def test_the_menu_and_a_hidden_button_keep_the_notice(shown_panel, monkeypatch, tmp_path):
    panel = shown_panel
    panel.copy_to_clipboard()
    assert panel.told == ["コピーしました"] and panel.copy_button.text() == "コピー"
    monkeypatch.setattr(dialog_dirs, "get_save_file_name", lambda *a, **k: (str(tmp_path / "a.png"), ""))
    panel.main_window.inspector.show_page("axes")
    QApplication.processEvents()
    panel._on_save_clicked()
    assert panel.told == ["コピーしました", "書き出しました"] and panel.save_button.text() == "名前を付けて保存..."
