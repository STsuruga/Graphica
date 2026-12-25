# Graphica

[日本語](README.md) | **English**

**A desktop app for turning CSV/Excel measurement data into publication-quality plots.**
Curve fitting, peak detection, baseline correction and other analyses are built in, so the whole workflow from raw
data to a finished figure stays in one place. Free and open source (MIT), for Windows and macOS.

**Website**: https://stsuruga.github.io/Graphica/

[![Release](https://img.shields.io/github/v/release/STsuruga/Graphica)](https://github.com/STsuruga/Graphica/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Coverage report](https://img.shields.io/badge/coverage-report-brightgreen.svg)](https://stsuruga.github.io/Graphica/coverage/)

![Graphica main window](https://github.com/STsuruga/Graphica/raw/master/Graphica_project/docs/images/main_window.png)

> **Language note**: Graphica's interface is Japanese by default. The main menus and key dialogs are available in
> English — see [Switching the interface to English](#switching-the-interface-to-english). The detailed user manual
> ([Wiki](https://github.com/STsuruga/Graphica/wiki)) is currently written in Japanese.

---

## Features

**One window, two views**
- **Simple** shows only the essentials (columns, plot type icons, color, line style and width); **Advanced** adds
  every setting, a labeled tool bar above the plot, and a bottom panel with a data table, fit results, residuals,
  processing history and a log. Switching never changes your data or settings.
- A left rail for datasets, analysis, annotations, plugins and layout; an inspector on the right with properties,
  axes, legend and a live export preview
- Light and dark themes, and a theme color of your choice (adjusted automatically when a color would be hard to read)

**Importing data**
- CSV and text files (`.csv` / `.txt`) with automatic detection of encoding (UTF-8, Shift_JIS, …) and delimiter
  (comma, tab, semicolon, whitespace)
- Excel workbooks (`.xlsx` / `.xls`), including choosing sheets or importing several at once
- Drag and drop, paste from the clipboard, and batch import from a folder

**Building plots**
- Line, scatter, area, bar, step, density scatter and color-by-value scatter plots
- Error bars or error bands, a secondary Y axis, logarithmic and reversed axes, and a unit-converted top X axis
  (nm / eV / cm⁻¹ / Hz)
- Multiple subplots in a grid or free layout, with automatic panel labels ((a), (b), (c), …)
- Waterfall (stacked) display, gradients, and 2D maps as heatmaps or contour plots
- Fine control over ticks, grids, fonts, legends and mathtext labels
- Named colors, so the same sample keeps the same color across figures

**Processing and analysis**
- Normalization, Savitzky–Golay smoothing and differentiation (also for unevenly spaced X), baseline correction, interval and cumulative
  integration, resampling onto a common X grid, outlier detection and masking
- Curve fitting with many built-in models or your own formula, parameter bounds and fixed values, confidence and
  prediction bands, and a residual plot
- Fits and derived datasets are marked when the data they were calculated from has changed since, and one button recalculates them with the same settings
- Multi-peak fitting with peaks placed by clicking on the plot, peak detection (starting settings chosen from the peak widths and noise; rows in any order; the two ways of a cyclic sweep are measured separately; overlapping peaks are cut at the valley and marked) and automatic peak labels (each just above its own trace, with a selectable number of decimals)
- Summary statistics, histograms / KDE, arithmetic between datasets, and mean ± SD from replicate measurements
- A column calculator for deriving new columns from expressions

**Finishing and exporting**
- Text and arrow annotations, highlighted regions, insets, and a color-vision-deficiency preview
- Export to PNG, TIFF, JPEG, PDF (with embedded TrueType fonts), SVG and EPS, with a live export preview; batch export
  (PNG, PDF, SVG); printing
- Place the graph on a page (A3–A5, B4, B5) or a slide to choose its export size, with or without scaling the text,
  and with page margins you can save by name
- Export the figure as a standalone Python (matplotlib) script, generate LaTeX/Word captions, or an HTML/PDF report
  that records the processing steps

**Working safely**
- Project files (`.gra`, JSON; the older `.graphica` name still opens) that keep data, folders and plot settings
- Undo/redo, autosave with multiple generations, crash recovery, and a prompt before closing with unsaved changes
- Plugins that add importers, exporters, processing steps, fit functions, panels and plot types

## Download and install

Download the zip for your OS from [the latest release](https://github.com/STsuruga/Graphica/releases/latest).
No installation is needed.

- **Windows**: Extract the zip and run `Graphica.exe`.
  Because the executable is not code-signed, Windows SmartScreen may show "Windows protected your PC". Click
  **More info** and then **Run anyway**.
- **macOS** (Apple Silicon): Extract the zip and move `Graphica.app` to the Applications folder.
  Because the app is not signed, **Gatekeeper blocks a plain double-click the first time**.
  On macOS 15 or later, try to open it once, dismiss the warning, then click **Open Anyway** in System Settings > Privacy & Security.
  On macOS 14 or earlier, right-click (or Control-click) it and choose Open. Intel Macs are not supported by the prebuilt app; run from source
  instead.

### Switching the interface to English

1. Click **⚙** at the bottom of the left rail and choose **環境設定... (Preferences...)**, or open **≡ ▸ 編集 (Edit) ▸ 環境設定...**.
2. On the **一般** (General) tab, set **言語** (Language) to **English**.
3. Click OK and restart Graphica.

Translation currently covers the main menus, buttons and key dialogs; some less common dialogs remain in Japanese.

## Install with pip

With Python 3.10 or later you can install from PyPI; the dependencies come along (a virtual environment is
recommended so they do not clash with other software).

```
pip install graphica-plot
graphica
```

`graphica` starts without a console window. Use `python -m graphica` to see the log in a console. Add `--upgrade` to
update; `pip uninstall graphica-plot` removes it. It cannot share an environment with the unrelated `graphica` package
on PyPI.

The latest unreleased version installs from GitHub:
`pip install "git+https://github.com/STsuruga/Graphica.git#subdirectory=Graphica_project"`

## Run from source

Python 3.11 or later is required (`requirements.txt` pins the versions Graphica is tested with).

```
git clone https://github.com/STsuruga/Graphica.git
cd Graphica/Graphica_project
pip install -r requirements.txt
python main.py
```

`python main.py --safe-mode` (or `Graphica.exe --safe-mode`) starts without loading any plugins, which is useful when
a plugin prevents Graphica from starting.

## Tests

The suite has about 3,000 pytest tests covering data processing, fitting, undo/redo, project save/load, and the GUI
wiring and rendering (run headless).

```
cd Graphica_project
pytest tests/test_dataset.py              # a single file
bash scripts/run_tests_chunked.sh         # the whole suite (about 5 minutes on 4 cores)
```

Do not run the whole suite as a single `pytest` process: GUI tests accumulate Qt/matplotlib resources and slow down
progressively, so the script runs each file in its own process. The latest coverage report for `master` is published
at https://stsuruga.github.io/Graphica/coverage/.

## Plugins

Plugins can add data importers and exporters, processing and analysis steps, fit functions, panels and plot types.
Install a plugin zip from **Preferences**, on the **プラグイン** (Plugins) tab, with the **プラグインをインストール...** (Install plugin) button — these labels are not translated yet. The plugin is extracted into
`%LOCALAPPDATA%\Graphica\plugins` on Windows. To write your own, see
[`Graphica_project/docs/plugin_development.md`](Graphica_project/docs/plugin_development.md) (Japanese) and the example
repository [graphica-plugin-element-constants](https://github.com/STsuruga/graphica-plugin-element-constants).

## Contributing and support

- **Bug reports and feature requests**: [open an issue](https://github.com/STsuruga/Graphica/issues/new/choose).
  English is welcome. For bugs, attaching the zip from **Help ▸ 診断情報をエクスポート...** (Export diagnostics)
  helps a lot; check it first, as it contains local folder names.
- **Contributing**: see [CONTRIBUTING.md](CONTRIBUTING.md) (Japanese) for setup, testing and the codebase's pitfalls.
- **Security issues**: please report them privately as described in [SECURITY.md](SECURITY.md).
- **Code of conduct**: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- **Changes**: [CHANGELOG.md](CHANGELOG.md) (Japanese).

## License

Graphica is released under the [MIT License](LICENSE).

The distributed executables bundle third-party libraries, including **Qt / PySide6 under the LGPL v3**. See
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for the full list and the conditions for redistribution.
