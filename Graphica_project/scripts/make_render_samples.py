"""
描く役(--render-worker)の約束に添える見本のプロジェクトを作る(docs/render_protocol/samples/)。

    python scripts/make_render_samples.py

どれも計算で作ったデータで、実際の測定ではない。何度作っても同じ中身になる(ID を固定し、値を丸める)。
"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SAMPLES_DIR = ROOT / "docs" / "render_protocol" / "samples"


def _dataset(number, name, columns, **attributes):
    import numpy as np
    import pandas as pd
    from graphica.core.dataset import Dataset
    # 計算の最後の桁は PC で違うので丸める
    df = pd.DataFrame({key: np.round(np.asarray(values, dtype=float), 4) for key, values in columns.items()})
    names = list(df.columns)
    dataset = Dataset(name=name, df=df, x_col_name=names[0], y_col_name=names[1])
    dataset.dataset_id = f"sample{number}"
    for key, value in {'marker': 'None', **attributes}.items():
        setattr(dataset, key, value)
    return dataset


def _project(datasets, settings, rows=1, cols=1, panel_labels=False):
    from graphica.gui.mathtext_preview import JP_CAPABLE_FONT_FAMILIES
    from graphica.models.project import ProjectModel
    # アプリが保存する書体と同じ形。先頭から順に、その文字を持つ書体で描かれる
    font = {'family': list(JP_CAPABLE_FONT_FAMILIES), 'size': 10, 'weight': 'normal', 'style': 'normal'}
    project = ProjectModel()
    project.datasets = datasets
    project.all_plot_settings = [
        {'tick_font': font, 'axis_label_font': font, 'legend_font': font, **values} for values in settings]
    project.layout_rows, project.layout_cols = rows, cols
    project.panel_labels_enabled = panel_labels
    return project


def line():
    import numpy as np
    x = np.linspace(0, 10, 201)
    return _project([
        _dataset(1, "damped", {'time': x, 'signal': np.exp(-x / 4) * np.cos(3 * x)}),
        _dataset(2, "envelope", {'time': x, 'signal': np.exp(-x / 4)}, color='#d62728', linestyle='--'),
    ], [{'title': 'Damped oscillation', 'x_label': 'Time (s)', 'y_label': 'Signal (a.u.)'}])


def heatmap():
    import numpy as np
    x, y = (grid.ravel() for grid in np.meshgrid(np.linspace(-3, 3, 31), np.linspace(-2, 2, 21)))
    return _project([
        _dataset(1, "map", {'x': x, 'y': y, 'z': 1000 * np.exp(-x ** 2 - y ** 2)}, data_kind='2d_grid', z_col_name='z'),
    ], [{'x_label': 'X (mm)', 'y_label': 'Y (mm)', 'colorbar_label': 'Counts'}])


def japanese_math():
    import numpy as np
    x = np.linspace(1, 9, 33)
    note = {'type': 'text', 'text': '最大値', 'xy': [5.0, 1.2e5], 'color': '#000000'}
    return _project([
        _dataset(1, "測定した値", {'x': x, 'y': 2.4e5 * np.exp(-(x - 5) ** 2 / 3)}, plot_type='Scatter', marker='o'),
    ], [{'title': '強度の変化', 'x_label': r'距離 $r^{2}$ (nm$^{2}$)', 'y_label': r'強度 $I_{\mathrm{max}}$',
         'annotations': [note]}])


def panels():
    import numpy as np
    x = np.linspace(0, 2 * np.pi, 101)
    curves = [np.sin(x), np.cos(x), np.sin(x) ** 2, np.sin(2 * x) * 100]
    return _project(
        [_dataset(i + 1, f"curve {i + 1}", {'x': x, 'y': y}, subplot_target=i) for i, y in enumerate(curves)],
        [{'x_label': 'x', 'y_label': f'y{i + 1}'} for i in range(4)], rows=2, cols=2, panel_labels=True)


def needs_plugin():
    project = line()
    # どのプラグインも登録していない種類
    project.datasets[0].plot_type = 'Render protocol sample'
    return project


def main():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    for make in (line, heatmap, japanese_math, panels, needs_plugin):
        make().save_project(str(SAMPLES_DIR / f"{make.__name__}.gra"))
    text = (SAMPLES_DIR / "line.gra").read_text(encoding='utf-8')
    (SAMPLES_DIR / "broken.gra").write_bytes(text[:400].encode('utf-8'))
    too_new = {**json.loads(text), 'format_version': 9999}
    (SAMPLES_DIR / "too_new.gra").write_bytes(json.dumps(too_new, ensure_ascii=False).encode('utf-8'))


if __name__ == "__main__":
    main()
