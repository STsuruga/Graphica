"""全部のダイアログの作り方。画面の記録と、画面の高さのテストが使う。"""
import numpy as np
import pandas as pd
from PySide6.QtGui import QColor, QImage

from graphica.core.version import __version__


def dialog_factories(tmp_path):
    """ダイアログのクラスの名前 -> 作る関数。"""
    from PySide6.QtCore import QSettings

    import graphica.gui.dialogs as d
    from graphica.core.page_margins import MarginPreset, PageMargins

    df = pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [4.0, 5.0, 6.0], "label": ["a", "b", "c"]})
    columns = list(df.columns)
    image = QImage(30, 20, QImage.Format.Format_ARGB32)
    image.fill(QColor("#c83c3c"))

    def actions():
        return []

    return {
        "AboutDialog": lambda: d.AboutDialog(),
        "AiPermissionDialog": lambda: d.AiPermissionDialog("Claude", "無題のプロジェクト"),
        "ArrowAnnotationDialog": lambda: d.ArrowAnnotationDialog(),
        "AutosaveHistoryDialog": lambda: d.AutosaveHistoryDialog([]),
        "BaselineCorrectionDialog": lambda: d.BaselineCorrectionDialog("ds", 0.0, 10.0),
        "BatchExportDialog": lambda: d.BatchExportDialog(2),
        "CVDSimulationDialog": lambda: d.CVDSimulationDialog(image),
        "CalcHelpDialog": lambda: d.CalcHelpDialog(),
        "CaptionGeneratorDialog": lambda: d.CaptionGeneratorDialog("caption", "fig:1"),
        "ColorPaletteDialog": lambda: d.ColorPaletteDialog({"p": ["#ff0000", "#00ff00"]}, "p"),
        "ColumnCalculatorDialog": lambda: d.ColumnCalculatorDialog(columns),
        "ColumnPreviewDialog": lambda: d.ColumnPreviewDialog(df, "data.csv"),
        "ColumnStringOpsDialog": lambda: d.ColumnStringOpsDialog(columns),
        "ColumnTypeDialog": lambda: d.ColumnTypeDialog(df),
        "ColumnVisibilityDialog": lambda: d.ColumnVisibilityDialog(columns, ["label"]),
        "CommandPaletteDialog": lambda: d.CommandPaletteDialog(actions),
        "CumulativeIntegralDialog": lambda: d.CumulativeIntegralDialog("ds"),
        "DatasetArithmeticDialog": lambda: d.DatasetArithmeticDialog("a", "b"),
        "DuplicateXDialog": lambda: d.DuplicateXDialog("ds", 3),
        "ExcelMultiSheetDialog": lambda: d.ExcelMultiSheetDialog(["Sheet1", "Sheet2"]),
        "FindReplaceDialog": lambda: d.FindReplaceDialog(columns),
        "FitDialog": lambda: d.FitDialog(x_min=0.0, x_max=10.0),
        "FolderImportDialog": lambda: d.FolderImportDialog(str(tmp_path), ["a.csv", "b.txt"]),
        "HelpDialog": lambda: d.HelpDialog(),
        "HistogramKDEDialog": lambda: d.HistogramKDEDialog("ds", columns, "y"),
        "InsetDialog": lambda: d.InsetDialog(0.0, 10.0, 2.0, 4.0),
        "IntervalIntegralDialog": lambda: d.IntervalIntegralDialog("ds", 0.0, 10.0),
        "LabelEditDialog": lambda: d.LabelEditDialog("x ($\\mu$m)", "X軸ラベル", [("α", r"\alpha"), ("β", r"\beta")]),
        "LegendOrderDialog": lambda: d.LegendOrderDialog(["a", "b", "c"]),
        "MultiPeakFitDialog": lambda: d.MultiPeakFitDialog(x_data=np.arange(5.0), y_data=np.arange(5.0)),
        "NamedColorManagerDialog": lambda: d.NamedColorManagerDialog(QSettings("Graphica", "Graphica")),
        "NamedColorPickerDialog": lambda: d.NamedColorPickerDialog(QSettings("Graphica", "Graphica")),
        "NewDatasetDialog": lambda: d.NewDatasetDialog(),
        "NormalizeDatasetDialog": lambda: d.NormalizeDatasetDialog("ds", 0.0, 10.0),
        "OutlierDetectionDialog": lambda: d.OutlierDetectionDialog("ds"),
        "PageMarginManagerDialog": lambda: d.PageMarginManagerDialog(
            [MarginPreset("要旨", PageMargins(20, 25, 30, 20))], lambda _presets: None),
        "PeakSettingsDialog": lambda: d.PeakSettingsDialog(),
        "PluginParamDialog": lambda: d.PluginParamDialog(
            "設定", [{"name": "n", "type": "int", "default": 3, "label": "回数"},
                     {"name": "k", "type": "choice", "choices": ["a", "b"], "default": "b"},
                     {"name": "f", "type": "bool", "default": True, "label": "有効"}]),
        "PluginUpdatesDialog": lambda: d.PluginUpdatesDialog(
            [{"folder": "mass_spec", "name": "Mass Spec Pack", "current": "0.2.0", "latest": "1.0.0",
              "html_url": "https://example.invalid/release", "body": "- note", "zip": {}}]),
        "PreferencesDialog": lambda: d.PreferencesDialog(False, 5),
        "QuickAccessManagerDialog": lambda: d.QuickAccessManagerDialog(actions, lambda *_: False, lambda *_: None),
        "ReplicateErrorDialog": lambda: d.ReplicateErrorDialog(columns),
        "ResampleDatasetDialog": lambda: d.ResampleDatasetDialog("ds", ["other"], 0.0, 10.0),
        "ResultDialog": lambda: d.ResultDialog("結果", "本文\n2行目"),
        "RowFilterDialog": lambda: d.RowFilterDialog(columns),
        "SavGolDialog": lambda: d.SavGolDialog("ds", 11),
        "ShortcutsDialog": lambda: d.ShortcutsDialog(actions),
        "TextAnnotationDialog": lambda: d.TextAnnotationDialog(),
        "NoticeDialog": lambda: d.NoticeDialog("見本のお知らせ", "1行目\n2行目"),
        "UpdateDialog": lambda: d.UpdateDialog(
            # 今の版はアプリの版を渡す(記録では <VERSION> に置き換わるので、版を上げても基準が変わらない)
            {'tag_name': 'v9.9.9', 'body': '- note'}, __version__, 'installer', True),
        "WelcomeDialog": lambda: d.WelcomeDialog(recent_files=[]),
        "XAxisAlignmentDialog": lambda: d.XAxisAlignmentDialog("a", "b"),
    }
