# テストカバレッジ詳細

計測日: 2026-12-27  
要約は [`COVERAGE.md`](COVERAGE.md)。このファイルも `bash scripts/run_coverage.sh` が自動生成する。
ソースと並べた色付き表示は https://stsuruga.github.io/Graphica/coverage/ (CI が master の push ごとに更新)。

全体: 行 **95.2%** / 分岐 90.0%

## モジュール別

行カバレッジの低い順。「部分分岐」は if の片側しか通っていない分岐の数。

| モジュール | 行数 | 未到達 | 行カバレッジ | 分岐 | 部分分岐 | 分岐カバレッジ |
|---|---:|---:|---:|---:|---:|---:|
| `graphica/__main__.py` | 77 | 53 | 26.4% | 14 | 0 | 0.0% |
| `graphica/gui/render_worker.py` | 114 | 52 | 51.5% | 20 | 5 | 35.0% |
| `graphica/ai/bridge.py` | 63 | 28 | 51.8% | 20 | 2 | 40.0% |
| `graphica/plugins/example_plugin/__init__.py` | 15 | 5 | 64.7% | 2 | 1 | 50.0% |
| `graphica/gui/single_instance.py` | 101 | 21 | 74.4% | 28 | 8 | 57.1% |
| `graphica/core/color_palettes.py` | 23 | 4 | 75.8% | 10 | 4 | 60.0% |
| `graphica/gui/color_picker_widget.py` | 163 | 32 | 77.4% | 32 | 2 | 62.5% |
| `graphica/gui/plugin_update_flow.py` | 129 | 23 | 78.2% | 36 | 11 | 63.9% |
| `graphica/gui/rendering/text_override.py` | 67 | 12 | 80.0% | 38 | 1 | 76.3% |
| `graphica/gui/widgets/eye_toggle.py` | 45 | 8 | 81.6% | 4 | 1 | 75.0% |
| `graphica/gui/file_association.py` | 67 | 12 | 82.3% | 12 | 2 | 83.3% |
| `graphica/gui/widgets/cards.py` | 53 | 9 | 82.5% | 4 | 1 | 75.0% |
| `graphica/gui/tools/pointer.py` | 28 | 4 | 82.6% | 18 | 4 | 77.8% |
| `graphica/gui/tools/region_highlight.py` | 161 | 20 | 84.9% | 58 | 13 | 77.6% |
| `graphica/core/robust_scale.py` | 34 | 3 | 86.4% | 10 | 3 | 70.0% |
| `graphica/gui/shell/layout_popover.py` | 44 | 4 | 87.0% | 2 | 0 | 0.0% |
| `graphica/gui/tools/slice_extraction.py` | 127 | 13 | 88.3% | 36 | 6 | 83.3% |
| `graphica/gui/shell/series_highlight.py` | 206 | 18 | 88.4% | 62 | 7 | 79.0% |
| `graphica/core/label_utils.py` | 12 | 1 | 88.9% | 6 | 1 | 83.3% |
| `graphica/gui/tools/__init__.py` | 28 | 2 | 88.9% | 8 | 2 | 75.0% |
| `graphica/gui/ai_link/server.py` | 291 | 26 | 89.3% | 84 | 14 | 83.3% |
| `graphica/gui/export_settings.py` | 462 | 37 | 89.4% | 150 | 24 | 81.3% |
| `graphica/gui/mathtext_preview.py` | 116 | 11 | 89.4% | 26 | 2 | 84.6% |
| `graphica/gui/mixins/ui_setup_mixin.py` | 128 | 6 | 89.5% | 62 | 14 | 77.4% |
| `graphica/gui/mixins/export_mixin.py` | 308 | 23 | 89.9% | 70 | 13 | 78.6% |
| `graphica/gui/tools/view_navigation.py` | 348 | 22 | 90.3% | 148 | 26 | 82.4% |
| `graphica/gui/panels/axis_settings.py` | 467 | 29 | 90.7% | 114 | 19 | 78.1% |
| `graphica/gui/shell/row_collapse.py` | 122 | 9 | 90.8% | 30 | 5 | 83.3% |
| `graphica/gui/datasets/colors.py` | 142 | 10 | 90.9% | 66 | 5 | 86.4% |
| `graphica/gui/tools/layout_edit.py` | 196 | 11 | 90.9% | 56 | 12 | 78.6% |
| `graphica/gui/widget_translation.py` | 33 | 2 | 91.0% | 34 | 4 | 88.2% |
| `graphica/gui/ai_link/operations.py` | 157 | 8 | 91.1% | 68 | 12 | 82.4% |
| `graphica/gui/motion.py` | 344 | 20 | 91.2% | 90 | 16 | 80.0% |
| `graphica/gui/tools/cursor.py` | 189 | 13 | 91.4% | 78 | 10 | 87.2% |
| `graphica/core/json_utils.py` | 16 | 1 | 91.7% | 8 | 1 | 87.5% |
| `graphica/gui/shell/fit_result_view.py` | 131 | 7 | 91.7% | 26 | 4 | 76.9% |
| `graphica/core/number_reading.py` | 91 | 5 | 91.7% | 30 | 3 | 83.3% |
| `graphica/gui/splash.py` | 60 | 4 | 91.9% | 2 | 1 | 50.0% |
| `graphica/gui/dialogs/appearance.py` | 666 | 41 | 92.1% | 104 | 10 | 80.8% |
| `graphica/core/diagnostics.py` | 58 | 4 | 92.1% | 18 | 2 | 88.9% |
| `graphica/gui/mixins/help_mixin.py` | 148 | 9 | 92.3% | 34 | 3 | 85.3% |
| `graphica/gui/builders/axis_format_sections.py` | 141 | 5 | 92.4% | 44 | 9 | 79.5% |
| `graphica/core/excel_utils.py` | 36 | 2 | 92.6% | 18 | 2 | 88.9% |
| `graphica/gui/datasets/operations/fitting.py` | 327 | 21 | 92.6% | 78 | 9 | 88.5% |
| `graphica/gui/tools/peak_placement.py` | 81 | 6 | 92.7% | 28 | 2 | 92.9% |
| `graphica/gui/data_table_model.py` | 131 | 9 | 92.7% | 60 | 5 | 91.7% |
| `graphica/core/cell_value.py` | 96 | 5 | 92.8% | 42 | 5 | 88.1% |
| `graphica/gui/rendering/log_ticks.py` | 61 | 3 | 92.8% | 22 | 3 | 86.4% |
| `graphica/gui/notify.py` | 28 | 2 | 92.9% | 0 | 0 | — |
| `graphica/core/safe_eval.py` | 128 | 6 | 93.3% | 66 | 7 | 89.4% |
| `graphica/gui/panels/__init__.py` | 22 | 1 | 93.3% | 8 | 1 | 87.5% |
| `graphica/gui/rendering/data_2d.py` | 42 | 3 | 93.3% | 18 | 1 | 94.4% |
| `graphica/gui/tools/manager.py` | 29 | 1 | 93.3% | 16 | 2 | 87.5% |
| `graphica/gui/main_app_window.py` | 287 | 7 | 93.4% | 74 | 17 | 77.0% |
| `graphica/gui/rendering/series_picture.py` | 177 | 7 | 93.4% | 64 | 9 | 85.9% |
| `graphica/core/plugin_updates.py` | 92 | 5 | 93.4% | 30 | 3 | 90.0% |
| `graphica/core/methods_text.py` | 93 | 6 | 93.6% | 48 | 1 | 93.8% |
| `graphica/gui/tools/range_select.py` | 119 | 6 | 93.6% | 38 | 4 | 89.5% |
| `graphica/gui/builders/axis_range_sections.py` | 95 | 3 | 93.7% | 32 | 5 | 84.4% |
| `graphica/core/fit_report.py` | 117 | 5 | 93.8% | 60 | 6 | 90.0% |
| `graphica/core/data_content.py` | 97 | 4 | 93.9% | 50 | 3 | 90.0% |
| `graphica/core/local_polynomial.py` | 42 | 1 | 94.0% | 8 | 2 | 75.0% |
| `graphica/gui/builders/property_sections.py` | 193 | 7 | 94.0% | 58 | 6 | 86.2% |
| `graphica/gui/data_editor.py` | 566 | 27 | 94.0% | 154 | 14 | 89.6% |
| `graphica/gui/tools/annotation.py` | 184 | 7 | 94.1% | 72 | 4 | 88.9% |
| `graphica/gui/shell/subplot_target_bar.py` | 131 | 5 | 94.2% | 24 | 2 | 83.3% |
| `graphica/gui/datasets/fitting.py` | 48 | 2 | 94.2% | 4 | 1 | 75.0% |
| `graphica/gui/mixins/project_io_mixin.py` | 284 | 10 | 94.4% | 108 | 12 | 88.9% |
| `graphica/ai/link_file.py` | 34 | 2 | 94.4% | 2 | 0 | 100.0% |
| `graphica/ai/registration.py` | 32 | 1 | 94.4% | 4 | 1 | 75.0% |
| `graphica/plugin/testing.py` | 18 | 1 | 94.4% | 0 | 0 | — |
| `graphica/core/peak_components.py` | 83 | 3 | 94.5% | 26 | 3 | 88.5% |
| `graphica/gui/drop_curtain.py` | 211 | 8 | 94.5% | 64 | 5 | 89.1% |
| `graphica/core/fit_starts.py` | 195 | 8 | 94.7% | 52 | 3 | 90.4% |
| `graphica/gui/page_preview.py` | 565 | 21 | 94.7% | 100 | 10 | 86.0% |
| `graphica/gui/startup_notice_flow.py` | 111 | 5 | 94.8% | 24 | 2 | 91.7% |
| `graphica/gui/ui_mode.py` | 41 | 0 | 94.9% | 18 | 3 | 83.3% |
| `graphica/gui/font_names.py` | 75 | 5 | 94.9% | 24 | 0 | 100.0% |
| `graphica/gui/datasets/operations/recalculation.py` | 196 | 6 | 95.0% | 66 | 7 | 89.4% |
| `graphica/gui/shell/plugin_icons.py` | 81 | 3 | 95.0% | 20 | 2 | 90.0% |
| `graphica/gui/shell/project_tabs.py` | 73 | 1 | 95.1% | 8 | 3 | 62.5% |
| `graphica/gui/column_alignment.py` | 115 | 4 | 95.4% | 36 | 3 | 91.7% |
| `graphica/gui/send_to_app.py` | 256 | 10 | 95.5% | 56 | 4 | 92.9% |
| `graphica/core/elapsed_time.py` | 35 | 1 | 95.6% | 10 | 1 | 90.0% |
| `graphica/gui/datasets/host.py` | 120 | 4 | 95.7% | 18 | 2 | 88.9% |
| `graphica/gui/widgets/segmented.py` | 210 | 7 | 95.7% | 44 | 4 | 90.9% |
| `graphica/core/peak_areas.py` | 123 | 3 | 95.8% | 42 | 4 | 90.5% |
| `graphica/gui/shell/plugin_page.py` | 538 | 12 | 95.8% | 130 | 14 | 87.7% |
| `graphica/core/row_matching.py` | 34 | 1 | 95.8% | 14 | 1 | 92.9% |
| `graphica/gui/ai_link/notice.py` | 44 | 1 | 95.8% | 4 | 1 | 75.0% |
| `graphica/gui/datasets/property_panel.py` | 399 | 9 | 95.9% | 110 | 12 | 89.1% |
| `graphica/gui/shell/bottom_panel.py` | 354 | 9 | 95.9% | 64 | 8 | 87.5% |
| `graphica/gui/shell/changed_source_marks.py` | 17 | 0 | 96.0% | 8 | 1 | 87.5% |
| `graphica/core/marker_style.py` | 50 | 1 | 96.1% | 26 | 2 | 92.3% |
| `graphica/core/atomic_write.py` | 41 | 2 | 96.1% | 10 | 0 | 100.0% |
| `graphica/plugin/ui.py` | 22 | 0 | 96.2% | 4 | 1 | 75.0% |
| `graphica/gui/export_size.py` | 99 | 2 | 96.2% | 32 | 3 | 90.6% |
| `graphica/gui/panels/dataset_tree.py` | 287 | 5 | 96.3% | 88 | 9 | 89.8% |
| `graphica/gui/minimap_widget.py` | 111 | 5 | 96.3% | 24 | 0 | 100.0% |
| `graphica/gui/data_import_flow.py` | 244 | 5 | 96.3% | 84 | 7 | 91.7% |
| `graphica/gui/widgets/screen_fit_dialog.py` | 104 | 2 | 96.4% | 34 | 3 | 91.2% |
| `graphica/gui/shell/inspector.py` | 149 | 3 | 96.4% | 18 | 3 | 83.3% |
| `graphica/gui/shell/header.py` | 162 | 3 | 96.5% | 10 | 1 | 70.0% |
| `graphica/gui/log_axis_notes.py` | 42 | 1 | 96.6% | 16 | 1 | 93.8% |
| `graphica/gui/workers.py` | 343 | 9 | 96.6% | 124 | 7 | 94.4% |
| `graphica/gui/datasets/overlays.py` | 48 | 2 | 96.7% | 12 | 0 | 100.0% |
| `graphica/core/named_colors.py` | 89 | 2 | 96.7% | 34 | 2 | 94.1% |
| `graphica/gui/shell/start_screen.py` | 216 | 4 | 96.7% | 30 | 4 | 86.7% |
| `graphica/gui/dialogs/data_import.py` | 751 | 20 | 96.8% | 164 | 7 | 94.5% |
| `graphica/gui/dock_layout.py` | 103 | 0 | 96.9% | 24 | 4 | 83.3% |
| `graphica/core/plugin_install.py` | 46 | 1 | 96.9% | 18 | 1 | 94.4% |
| `graphica/core/plugin_catalog.py` | 149 | 3 | 96.9% | 44 | 3 | 93.2% |
| `graphica/gui/dataset_style_icon.py` | 129 | 2 | 96.9% | 34 | 3 | 91.2% |
| `graphica/core/fit_curve.py` | 52 | 1 | 97.0% | 14 | 1 | 92.9% |
| `graphica/gui/datasets/operations/transfer.py` | 237 | 5 | 97.0% | 96 | 3 | 94.8% |
| `graphica/core/dataset.py` | 362 | 7 | 97.1% | 120 | 7 | 94.2% |
| `graphica/gui/project_rendering.py` | 140 | 4 | 97.1% | 34 | 1 | 97.1% |
| `graphica/core/analysis.py` | 987 | 19 | 97.1% | 374 | 20 | 94.7% |
| `graphica/gui/builders/property_widgets.py` | 129 | 2 | 97.2% | 12 | 2 | 83.3% |
| `graphica/core/fit_quality.py` | 173 | 3 | 97.2% | 74 | 4 | 94.6% |
| `graphica/gui/shell/rail.py` | 212 | 3 | 97.2% | 36 | 4 | 88.9% |
| `graphica/gui/rendering/thinning.py` | 112 | 1 | 97.2% | 30 | 3 | 90.0% |
| `graphica/gui/plot_type_drawers.py` | 84 | 2 | 97.2% | 24 | 1 | 95.8% |
| `graphica/gui/project_files.py` | 300 | 8 | 97.2% | 96 | 3 | 96.9% |
| `graphica/gui/main_window.py` | 837 | 17 | 97.3% | 134 | 9 | 93.3% |
| `graphica/core/plugin_manifest.py` | 62 | 2 | 97.4% | 16 | 0 | 100.0% |
| `graphica/gui/shell/empty_state.py` | 128 | 2 | 97.5% | 30 | 2 | 93.3% |
| `graphica/gui/rendering/data_1d.py` | 256 | 5 | 97.5% | 102 | 4 | 96.1% |
| `graphica/gui/dialogs/app.py` | 902 | 11 | 97.5% | 154 | 15 | 90.3% |
| `graphica/gui/builders/common.py` | 105 | 2 | 97.6% | 18 | 1 | 94.4% |
| `graphica/core/script_export.py` | 284 | 4 | 97.6% | 138 | 6 | 95.7% |
| `graphica/gui/icon_utils.py` | 36 | 0 | 97.7% | 8 | 1 | 87.5% |
| `graphica/gui/theme.py` | 316 | 3 | 97.7% | 80 | 6 | 92.5% |
| `graphica/gui/updater.py` | 74 | 2 | 97.7% | 14 | 0 | 100.0% |
| `graphica/ai/protocol.py` | 99 | 1 | 97.7% | 34 | 2 | 94.1% |
| `graphica/gui/dialogs/export.py` | 208 | 3 | 97.8% | 16 | 0 | 87.5% |
| `graphica/gui/datasets/operations/calculations.py` | 206 | 3 | 97.8% | 64 | 3 | 95.3% |
| `graphica/gui/datasets/order.py` | 263 | 2 | 97.8% | 104 | 6 | 94.2% |
| `graphica/gui/menu_bar.py` | 185 | 1 | 98.0% | 62 | 4 | 93.5% |
| `graphica/gui/export_preview_panel.py` | 491 | 4 | 98.0% | 112 | 8 | 92.9% |
| `graphica/gui/widgets/slider_spin.py` | 47 | 0 | 98.0% | 4 | 1 | 75.0% |
| `graphica/core/grid_data.py` | 80 | 1 | 98.1% | 26 | 1 | 96.2% |
| `graphica/gui/axis_bindings.py` | 48 | 0 | 98.1% | 6 | 1 | 83.3% |
| `graphica/gui/mixins/quick_access_mixin.py` | 122 | 0 | 98.2% | 42 | 3 | 92.9% |
| `graphica/core/plugin_api.py` | 232 | 3 | 98.2% | 48 | 2 | 95.8% |
| `graphica/gui/plugin_context.py` | 139 | 2 | 98.2% | 30 | 1 | 96.7% |
| `graphica/core/plugin_testing.py` | 182 | 4 | 98.2% | 46 | 0 | 100.0% |
| `graphica/gui/dialogs/analysis.py` | 908 | 8 | 98.3% | 96 | 9 | 90.6% |
| `graphica/gui/builders/canvas_area.py` | 238 | 2 | 98.5% | 30 | 2 | 93.3% |
| `graphica/gui/theme_color.py` | 61 | 0 | 98.5% | 6 | 1 | 83.3% |
| `graphica/gui/datasets/operations/processing.py` | 279 | 3 | 98.6% | 80 | 2 | 97.5% |
| `graphica/gui/shell/settings_popover.py` | 198 | 2 | 98.6% | 18 | 1 | 94.4% |
| `graphica/gui/rendering/appearance.py` | 273 | 1 | 98.7% | 98 | 4 | 95.9% |
| `graphica/gui/canvas.py` | 379 | 3 | 98.7% | 92 | 3 | 96.7% |
| `graphica/gui/subplot_layout.py` | 77 | 0 | 98.9% | 14 | 1 | 92.9% |
| `graphica/core/commands.py` | 262 | 1 | 99.0% | 46 | 2 | 95.7% |
| `graphica/ai/look_settings.py` | 146 | 1 | 99.1% | 76 | 1 | 98.7% |
| `graphica/models/project.py` | 173 | 1 | 99.1% | 56 | 1 | 98.2% |
| `graphica/core/startup_notice.py` | 178 | 1 | 99.2% | 60 | 1 | 98.3% |
| `graphica/gui/rendering/common.py` | 206 | 1 | 99.2% | 60 | 1 | 98.3% |
| `graphica/gui/rendering/annotations.py` | 219 | 1 | 99.4% | 90 | 1 | 98.9% |
| `graphica/gui/widgets/type_tiles.py` | 149 | 1 | 99.5% | 46 | 0 | 100.0% |
| `graphica/gui/builders/dataset_panel.py` | 407 | 1 | 99.5% | 26 | 1 | 96.2% |
| `graphica/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/ai/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/ai/tools.py` | 15 | 0 | 100.0% | 2 | 0 | 100.0% |
| `graphica/assets/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/assets/icons/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/core/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/core/app_paths.py` | 19 | 0 | 100.0% | 2 | 0 | 100.0% |
| `graphica/core/axis_settings.py` | 25 | 0 | 100.0% | 10 | 0 | 100.0% |
| `graphica/core/bar_layout.py` | 50 | 0 | 100.0% | 18 | 0 | 100.0% |
| `graphica/core/caption_export.py` | 18 | 0 | 100.0% | 6 | 0 | 100.0% |
| `graphica/core/cell_values.py` | 37 | 0 | 100.0% | 14 | 0 | 100.0% |
| `graphica/core/cvd_simulation.py` | 16 | 0 | 100.0% | 2 | 0 | 100.0% |
| `graphica/core/data_fingerprint.py` | 61 | 0 | 100.0% | 28 | 0 | 100.0% |
| `graphica/core/date_reading.py` | 48 | 0 | 100.0% | 10 | 0 | 100.0% |
| `graphica/core/fit_models.py` | 210 | 0 | 100.0% | 46 | 0 | 100.0% |
| `graphica/core/https_context.py` | 21 | 0 | 100.0% | 4 | 0 | 100.0% |
| `graphica/core/i18n.py` | 21 | 0 | 100.0% | 4 | 0 | 100.0% |
| `graphica/core/linear_least_squares.py` | 36 | 0 | 100.0% | 12 | 0 | 100.0% |
| `graphica/core/page_margins.py` | 72 | 0 | 100.0% | 24 | 0 | 100.0% |
| `graphica/core/plugin_context.py` | 29 | 0 | 100.0% | 0 | 0 | — |
| `graphica/core/plugin_types.py` | 85 | 0 | 100.0% | 0 | 0 | — |
| `graphica/core/provenance.py` | 5 | 0 | 100.0% | 0 | 0 | — |
| `graphica/core/render_protocol.py` | 106 | 0 | 100.0% | 30 | 0 | 100.0% |
| `graphica/core/report_export.py` | 17 | 0 | 100.0% | 2 | 0 | 100.0% |
| `graphica/core/sweeps.py` | 47 | 0 | 100.0% | 22 | 0 | 100.0% |
| `graphica/core/translations_en.py` | 1 | 0 | 100.0% | 0 | 0 | — |
| `graphica/core/unit_conversion.py` | 24 | 0 | 100.0% | 6 | 0 | 100.0% |
| `graphica/core/update_check.py` | 37 | 0 | 100.0% | 8 | 0 | 100.0% |
| `graphica/core/update_staleness.py` | 34 | 0 | 100.0% | 6 | 0 | 100.0% |
| `graphica/core/version.py` | 3 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/ai_link/__init__.py` | 1 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/ai_link/preferences_page.py` | 69 | 0 | 100.0% | 4 | 0 | 100.0% |
| `graphica/gui/app_settings.py` | 102 | 0 | 100.0% | 10 | 0 | 100.0% |
| `graphica/gui/binding.py` | 97 | 0 | 100.0% | 30 | 0 | 100.0% |
| `graphica/gui/builders/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/builders/axis_panel.py` | 339 | 0 | 100.0% | 24 | 0 | 100.0% |
| `graphica/gui/color_history.py` | 23 | 0 | 100.0% | 8 | 0 | 100.0% |
| `graphica/gui/crash_handler.py` | 40 | 0 | 100.0% | 6 | 0 | 100.0% |
| `graphica/gui/cvd_preview.py` | 15 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/dataset_bindings.py` | 49 | 0 | 100.0% | 4 | 0 | 100.0% |
| `graphica/gui/datasets/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/datasets/actions_menu.py` | 71 | 0 | 100.0% | 24 | 0 | 100.0% |
| `graphica/gui/datasets/operations/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/datasets/operations/peaks.py` | 83 | 0 | 100.0% | 22 | 0 | 100.0% |
| `graphica/gui/datasets/operations/runner.py` | 88 | 0 | 100.0% | 12 | 0 | 100.0% |
| `graphica/gui/datasets/peaks.py` | 13 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/datasets/plugin_runs.py` | 66 | 0 | 100.0% | 26 | 0 | 100.0% |
| `graphica/gui/datasets/processing.py` | 44 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/datasets/selection_memory.py` | 35 | 0 | 100.0% | 10 | 0 | 100.0% |
| `graphica/gui/datasets/transfer.py` | 23 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/detached_canvas_window.py` | 11 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/dialog_dirs.py` | 71 | 0 | 100.0% | 16 | 0 | 100.0% |
| `graphica/gui/dialogs/__init__.py` | 7 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/dialogs/data_edit.py` | 354 | 0 | 100.0% | 30 | 0 | 100.0% |
| `graphica/gui/export_text_sizes.py` | 25 | 0 | 100.0% | 8 | 0 | 100.0% |
| `graphica/gui/layout_wrappers.py` | 9 | 0 | 100.0% | 6 | 0 | 100.0% |
| `graphica/gui/matplotlib_fixes.py` | 19 | 0 | 100.0% | 4 | 0 | 100.0% |
| `graphica/gui/mixins/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/plugin_install_flow.py` | 14 | 0 | 100.0% | 2 | 0 | 100.0% |
| `graphica/gui/plugin_paths.py` | 13 | 0 | 100.0% | 2 | 0 | 100.0% |
| `graphica/gui/provenance_panel.py` | 48 | 0 | 100.0% | 8 | 0 | 100.0% |
| `graphica/gui/rendering/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/residual_panel.py` | 46 | 0 | 100.0% | 6 | 0 | 100.0% |
| `graphica/gui/resources.py` | 8 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/shell/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/shell/dataset_page.py` | 209 | 0 | 100.0% | 34 | 0 | 100.0% |
| `graphica/gui/shell/icons.py` | 23 | 0 | 100.0% | 6 | 0 | 100.0% |
| `graphica/gui/shell/removal_notice.py` | 61 | 0 | 100.0% | 10 | 0 | 100.0% |
| `graphica/gui/shell/side_pages.py` | 138 | 0 | 100.0% | 14 | 0 | 100.0% |
| `graphica/gui/shell/tab_shell.py` | 45 | 0 | 100.0% | 4 | 0 | 100.0% |
| `graphica/gui/task_runner.py` | 22 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/update_stale_flow.py` | 52 | 0 | 100.0% | 8 | 0 | 100.0% |
| `graphica/gui/visible_only.py` | 34 | 0 | 100.0% | 12 | 0 | 100.0% |
| `graphica/gui/widgets/__init__.py` | 9 | 0 | 100.0% | 0 | 0 | — |
| `graphica/gui/widgets/bottom_notice.py` | 47 | 0 | 100.0% | 8 | 0 | 100.0% |
| `graphica/gui/widgets/clamped_label.py` | 72 | 0 | 100.0% | 12 | 0 | 100.0% |
| `graphica/gui/widgets/color_chips.py` | 75 | 0 | 100.0% | 12 | 0 | 100.0% |
| `graphica/gui/widgets/elided_label.py` | 33 | 0 | 100.0% | 2 | 0 | 100.0% |
| `graphica/gui/widgets/fit_param_table.py` | 70 | 0 | 100.0% | 20 | 0 | 100.0% |
| `graphica/gui/widgets/number_field.py` | 38 | 0 | 100.0% | 2 | 0 | 100.0% |
| `graphica/gui/widgets/plot_type_icons.py` | 51 | 0 | 100.0% | 12 | 0 | 100.0% |
| `graphica/gui/widgets/progress_button.py` | 125 | 0 | 100.0% | 28 | 0 | 100.0% |
| `graphica/gui/widgets/table_columns.py` | 8 | 0 | 100.0% | 4 | 0 | 100.0% |
| `graphica/gui/widgets/update_stale_notice.py` | 54 | 0 | 100.0% | 12 | 0 | 100.0% |
| `graphica/models/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |
| `graphica/plugin/__init__.py` | 6 | 0 | 100.0% | 0 | 0 | — |
| `graphica/sample_data/__init__.py` | 0 | 0 | 100.0% | 0 | 0 | — |

## 未到達の行

テストで一度も実行されなかった行の番号(パス順)。すべて到達しているモジュールは省略。

### `graphica/__main__.py` (53 行)

32-34, 36-38, 44, 53-54, 63, 65-68, 70, 73-74, 76-79, 82, 84-86, 88, 90, 93-94, 96, 98-99, 101-104, 106-107, 109, 111-113, 115, 118-121, 123-126, 128, 130

### `graphica/ai/bridge.py` (28 行)

40-56, 72-73, 75-78, 80-84

### `graphica/ai/link_file.py` (2 行)

53-54

### `graphica/ai/look_settings.py` (1 行)

256

### `graphica/ai/protocol.py` (1 行)

50

### `graphica/ai/registration.py` (1 行)

26

### `graphica/core/analysis.py` (19 行)

256, 292-293, 711, 740, 754, 911, 947, 1019, 1442, 1446, 1542, 1549-1550, 1622, 1673-1676

### `graphica/core/atomic_write.py` (2 行)

52-53

### `graphica/core/cell_value.py` (5 行)

78, 80, 91, 116, 124

### `graphica/core/color_palettes.py` (4 行)

41, 45, 47, 49

### `graphica/core/commands.py` (1 行)

244

### `graphica/core/data_content.py` (4 行)

70, 84, 113-114

### `graphica/core/dataset.py` (7 行)

382, 550-551, 567-568, 595-596

### `graphica/core/diagnostics.py` (4 行)

39-40, 51, 75

### `graphica/core/elapsed_time.py` (1 行)

34

### `graphica/core/excel_utils.py` (2 行)

36, 48

### `graphica/core/fit_curve.py` (1 行)

67

### `graphica/core/fit_quality.py` (3 行)

60, 63, 185

### `graphica/core/fit_report.py` (5 行)

25, 40, 52, 136, 138

### `graphica/core/fit_starts.py` (8 行)

120-121, 195, 257, 259-262

### `graphica/core/grid_data.py` (1 行)

37

### `graphica/core/json_utils.py` (1 行)

24

### `graphica/core/label_utils.py` (1 行)

20

### `graphica/core/local_polynomial.py` (1 行)

16

### `graphica/core/marker_style.py` (1 行)

58

### `graphica/core/methods_text.py` (6 行)

79-83, 87

### `graphica/core/named_colors.py` (2 行)

99, 120

### `graphica/core/number_reading.py` (5 行)

74-76, 100, 132

### `graphica/core/peak_areas.py` (3 行)

106, 109, 116

### `graphica/core/peak_components.py` (3 行)

18, 23, 25

### `graphica/core/plugin_api.py` (3 行)

405, 434-435

### `graphica/core/plugin_catalog.py` (3 行)

138-139, 211

### `graphica/core/plugin_install.py` (1 行)

62

### `graphica/core/plugin_manifest.py` (2 行)

94-95

### `graphica/core/plugin_testing.py` (4 行)

204, 253, 259, 277

### `graphica/core/plugin_updates.py` (5 行)

74, 132-133, 146, 148

### `graphica/core/robust_scale.py` (3 行)

41, 44, 52

### `graphica/core/row_matching.py` (1 行)

46

### `graphica/core/safe_eval.py` (6 行)

82, 88, 97, 107, 136, 147

### `graphica/core/script_export.py` (4 行)

29-30, 319, 324

### `graphica/core/startup_notice.py` (1 行)

207

### `graphica/gui/ai_link/notice.py` (1 行)

53

### `graphica/gui/ai_link/operations.py` (8 行)

42, 66, 73, 114, 127, 137, 158, 180

### `graphica/gui/ai_link/server.py` (26 行)

136-138, 141-145, 157, 169-173, 185, 200, 213, 238-239, 245-247, 262, 374-376

### `graphica/gui/builders/axis_format_sections.py` (5 行)

95, 162, 164, 172, 201

### `graphica/gui/builders/axis_range_sections.py` (3 行)

86, 128, 135

### `graphica/gui/builders/canvas_area.py` (2 行)

122, 332

### `graphica/gui/builders/common.py` (2 行)

158-159

### `graphica/gui/builders/dataset_panel.py` (1 行)

458

### `graphica/gui/builders/property_sections.py` (7 行)

204-206, 229, 245, 262, 270

### `graphica/gui/builders/property_widgets.py` (2 行)

67, 185

### `graphica/gui/canvas.py` (3 行)

99-100, 624

### `graphica/gui/color_picker_widget.py` (32 行)

60, 124-125, 128-129, 131-132, 134-135, 137-139, 141-147, 150, 162-168, 173, 175, 195-197

### `graphica/gui/column_alignment.py` (4 行)

92, 108, 124-125

### `graphica/gui/data_editor.py` (27 行)

265, 416, 419-420, 602-605, 610, 622-623, 631-634, 641-642, 644-645, 647-648, 683-684, 690-691, 704, 739

### `graphica/gui/data_import_flow.py` (5 行)

280, 285, 305-307

### `graphica/gui/data_table_model.py` (9 行)

47, 87-89, 101-102, 108, 144, 161

### `graphica/gui/dataset_style_icon.py` (2 行)

59, 106

### `graphica/gui/datasets/colors.py` (10 行)

54, 63, 94, 115-121

### `graphica/gui/datasets/fitting.py` (2 行)

52-53

### `graphica/gui/datasets/host.py` (4 行)

63, 77, 141, 153

### `graphica/gui/datasets/operations/calculations.py` (3 行)

68, 271, 295

### `graphica/gui/datasets/operations/fitting.py` (21 行)

119-120, 168, 181, 201, 263, 265, 274-276, 286-293, 423-424, 439

### `graphica/gui/datasets/operations/processing.py` (3 行)

207, 358-359

### `graphica/gui/datasets/operations/recalculation.py` (6 行)

61, 84, 114, 197, 212, 272

### `graphica/gui/datasets/operations/transfer.py` (5 行)

196-197, 215-216, 218

### `graphica/gui/datasets/order.py` (2 行)

56, 287

### `graphica/gui/datasets/overlays.py` (2 行)

68-69

### `graphica/gui/datasets/property_panel.py` (9 行)

78, 109, 454, 473, 495, 498-499, 524, 542

### `graphica/gui/dialogs/analysis.py` (8 行)

230, 365-366, 406-409, 1256

### `graphica/gui/dialogs/app.py` (11 行)

383-384, 392-393, 982-983, 1106-1107, 1133-1134, 1202

### `graphica/gui/dialogs/appearance.py` (41 行)

200, 220, 225-228, 395, 534, 538, 545, 549-551, 555-560, 562-570, 575-576, 579-581, 587, 590-591, 649, 774-776, 804

### `graphica/gui/dialogs/data_import.py` (20 行)

74, 77-79, 149-150, 158-160, 163-165, 177, 458, 623-625, 748, 976-977

### `graphica/gui/dialogs/export.py` (3 行)

250, 253-254

### `graphica/gui/drop_curtain.py` (8 行)

106, 164, 185-187, 214, 279, 281

### `graphica/gui/export_preview_panel.py` (4 行)

331, 484, 720-721

### `graphica/gui/export_settings.py` (37 行)

77, 283, 301, 353, 404, 451, 471-472, 476, 497, 500, 505-506, 512-513, 516-517, 541-544, 565-566, 589-590, 599-600, 602-609, 651, 653

### `graphica/gui/export_size.py` (2 行)

73, 142

### `graphica/gui/file_association.py` (12 行)

16-17, 52-53, 58-63, 76, 88

### `graphica/gui/font_names.py` (5 行)

79-81, 101-102

### `graphica/gui/log_axis_notes.py` (1 行)

57

### `graphica/gui/main_app_window.py` (7 行)

81-82, 139, 172, 319, 325, 344

### `graphica/gui/main_window.py` (17 行)

30, 618-619, 630-631, 639-647, 838, 1126, 1206

### `graphica/gui/mathtext_preview.py` (11 行)

42, 93-96, 111-115, 117

### `graphica/gui/menu_bar.py` (1 行)

239

### `graphica/gui/minimap_widget.py` (5 行)

152-154, 166, 168

### `graphica/gui/mixins/export_mixin.py` (23 行)

70-71, 121-122, 126-127, 201-203, 214, 248, 261, 265-267, 278, 287-289, 293, 301-303

### `graphica/gui/mixins/help_mixin.py` (9 行)

78, 147-148, 167-169, 198-200

### `graphica/gui/mixins/project_io_mixin.py` (10 行)

172, 177-178, 230, 233, 251, 378-379, 445-446

### `graphica/gui/mixins/ui_setup_mixin.py` (6 行)

65-66, 90, 95, 108, 110

### `graphica/gui/motion.py` (20 行)

34, 51, 145, 148, 168-170, 270-271, 281-287, 406, 480, 490, 500

### `graphica/gui/notify.py` (2 行)

29, 57

### `graphica/gui/page_preview.py` (21 行)

69, 163, 195, 200, 208-212, 214-215, 228, 261-262, 572, 590, 592-595, 712

### `graphica/gui/panels/__init__.py` (1 行)

42

### `graphica/gui/panels/axis_settings.py` (29 行)

32-33, 37, 82, 128, 275, 282, 309, 417, 496-499, 509-512, 515-518, 565, 568, 583, 587-588, 590-591, 596

### `graphica/gui/panels/dataset_tree.py` (5 行)

157, 217, 221, 251, 286

### `graphica/gui/plot_type_drawers.py` (2 行)

137, 143

### `graphica/gui/plugin_context.py` (2 行)

41, 172

### `graphica/gui/plugin_update_flow.py` (23 行)

30, 57-58, 69, 74-76, 80, 100, 102, 108, 120-121, 145-148, 150, 155-157, 168-169

### `graphica/gui/project_files.py` (8 行)

77-78, 90, 225-226, 305, 416, 418

### `graphica/gui/project_rendering.py` (4 行)

66, 114-116

### `graphica/gui/render_worker.py` (52 行)

33-34, 39-40, 42, 47-50, 52-64, 66-68, 108-114, 118-126, 128, 133, 145, 147-148, 153-154, 156, 160, 162-163

### `graphica/gui/rendering/annotations.py` (1 行)

90

### `graphica/gui/rendering/appearance.py` (1 行)

420

### `graphica/gui/rendering/common.py` (1 行)

337

### `graphica/gui/rendering/data_1d.py` (5 行)

63, 202, 332, 396-397

### `graphica/gui/rendering/data_2d.py` (3 行)

30-32

### `graphica/gui/rendering/log_ticks.py` (3 行)

39, 53, 69

### `graphica/gui/rendering/series_picture.py` (7 行)

61, 127, 177, 215, 224, 226, 235

### `graphica/gui/rendering/text_override.py` (12 行)

50, 80-90

### `graphica/gui/rendering/thinning.py` (1 行)

85

### `graphica/gui/send_to_app.py` (10 行)

51-52, 102-103, 109, 113-115, 159-160

### `graphica/gui/shell/bottom_panel.py` (9 行)

150, 297, 299, 322, 326, 333, 418, 447, 464

### `graphica/gui/shell/empty_state.py` (2 行)

144, 166

### `graphica/gui/shell/fit_result_view.py` (7 行)

38, 53-54, 134-136, 151

### `graphica/gui/shell/header.py` (3 行)

61-63

### `graphica/gui/shell/inspector.py` (3 行)

126, 200, 203

### `graphica/gui/shell/layout_popover.py` (4 行)

55-57, 59

### `graphica/gui/shell/plugin_icons.py` (3 行)

50-51, 106

### `graphica/gui/shell/plugin_page.py` (12 行)

65, 67-69, 169, 351, 516, 567, 580, 586, 671, 676

### `graphica/gui/shell/project_tabs.py` (1 行)

63

### `graphica/gui/shell/rail.py` (3 行)

123, 157, 257

### `graphica/gui/shell/row_collapse.py` (9 行)

61-62, 96, 111-112, 129, 154-155, 167

### `graphica/gui/shell/series_highlight.py` (18 行)

80-88, 124, 127, 131-132, 138, 178, 196, 228, 257

### `graphica/gui/shell/settings_popover.py` (2 行)

224-225

### `graphica/gui/shell/start_screen.py` (4 行)

47-48, 228, 256

### `graphica/gui/shell/subplot_target_bar.py` (5 行)

67, 70-73

### `graphica/gui/single_instance.py` (21 行)

24-28, 52-53, 55-58, 77-81, 97, 104, 114-115, 119

### `graphica/gui/splash.py` (4 行)

80-83

### `graphica/gui/startup_notice_flow.py` (5 行)

92, 151-152, 164-165

### `graphica/gui/theme.py` (3 行)

1601, 1698, 1946

### `graphica/gui/tools/__init__.py` (2 行)

44, 55

### `graphica/gui/tools/annotation.py` (7 行)

118, 191-195, 245

### `graphica/gui/tools/cursor.py` (13 行)

136, 170, 202, 206, 222-223, 230, 235, 255, 294-295, 304, 308

### `graphica/gui/tools/layout_edit.py` (11 行)

70-71, 95, 122, 177, 208, 213, 239, 245, 284, 302

### `graphica/gui/tools/manager.py` (1 行)

73

### `graphica/gui/tools/peak_placement.py` (6 行)

65, 115, 122-123, 132-133

### `graphica/gui/tools/pointer.py` (4 行)

10, 28, 36, 42

### `graphica/gui/tools/range_select.py` (6 行)

76-77, 101, 132, 157, 188

### `graphica/gui/tools/region_highlight.py` (20 行)

85-90, 97, 114, 117, 131-132, 149-150, 158, 165, 171, 179, 205, 214, 218

### `graphica/gui/tools/slice_extraction.py` (13 行)

86-87, 111, 126-127, 135, 145, 162, 180-181, 190-192

### `graphica/gui/tools/view_navigation.py` (22 行)

86, 100, 153, 165, 188, 201, 209, 213, 266, 302, 314, 320, 342, 362, 366, 374, 402, 453-455, 459-460

### `graphica/gui/updater.py` (2 行)

46-47

### `graphica/gui/widget_translation.py` (2 行)

32, 35

### `graphica/gui/widgets/cards.py` (9 行)

63-71

### `graphica/gui/widgets/eye_toggle.py` (8 行)

41, 48-50, 59-60, 63-64

### `graphica/gui/widgets/screen_fit_dialog.py` (2 行)

67, 108

### `graphica/gui/widgets/segmented.py` (7 行)

79, 158-161, 256-257

### `graphica/gui/widgets/type_tiles.py` (1 行)

169

### `graphica/gui/workers.py` (9 行)

44, 81, 141, 235, 285-286, 397-398, 486

### `graphica/models/project.py` (1 行)

50

### `graphica/plugin/testing.py` (1 行)

57

### `graphica/plugins/example_plugin/__init__.py` (5 行)

15, 19-20, 26-27
