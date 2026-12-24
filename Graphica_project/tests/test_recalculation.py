"""元のデータが変わった結果を、同じ設定で計算し直す (V-62)。"""
import copy

import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QMessageBox

from graphica.core.analysis import calculate_curve_fit, calculate_multi_peak_fit
from graphica.core.data_fingerprint import changed_sources
from graphica.core.dataset import Dataset
from graphica.gui.datasets.operations import fitting, recalculation
from graphica.gui.datasets.operations.calculations import CALCULATIONS, derived, split_groups
from graphica.gui.datasets.operations.recalculation import (can_recalculate, changes_to_apply, datasets_to_recalculate,
                                                            recalculate)
from tests.test_dataset_mixin import _make_isolated_plotter_app

LINE = "線形 (y = ax + b)"


def _source(y=None, **columns):
    x = np.linspace(0, 10, 41)
    df = pd.DataFrame({"x": x, "y": 2 * x + 1 + 0.1 * np.sin(7 * x) if y is None else y, **columns})
    return Dataset(name="元", df=df, x_col_name="x", y_col_name="y")


def _fit_of(source, fit_type=LINE, sigma=None, x_range=None, band_type=None, loss="linear", absolute_sigma=True, **settings):
    fit = calculate_curve_fit(source.x_data, source.y_data, fit_type, sigma=sigma, x_range=x_range, loss=loss,
                              absolute_sigma=absolute_sigma, **settings)
    return fitting.dataset_from_fit(
        source, fit, fit_type, None, sigma, x_range, settings.get("p0_overrides"), settings.get("fixed_params"),
        settings.get("bounds"), band_type, loss, "curve_fit", fitting.count_excluded_points(source))[0]


def _multi_peak_of(source, n_guesses=((3, 5, 1), (7, 3, 1)), **conditions):
    guesses = [{"center": c, "height": h, "width": w} for c, h, w in n_guesses]
    fit = calculate_multi_peak_fit(source.x_data, source.y_data, "gaussian", guesses, baseline_type="linear")
    return fitting.multi_peak_datasets(source, fit, conditions, True)


def _peaks(x, scale=1.0, shift=0.0):
    return scale * (5 * np.exp(-(x - 3 - shift) ** 2 / 0.8) + 3 * np.exp(-(x - 7 - shift) ** 2 / 0.8)) + 0.2 + 0.05 * x


def _change(dataset, column="y", by=1.5):
    dataset.df[column] = dataset.df[column] * by
    dataset.invalidate_visible_df_cache()


def _recalculated(dataset, datasets):
    """計算し直した属性を写した控え。{dataset_id: Dataset}"""
    made = {}
    for target, values in changes_to_apply(recalculate(datasets_to_recalculate(dataset, datasets), datasets), datasets)[0]:
        made[target.dataset_id] = copy.copy(target)
        for name, value in values.items():
            setattr(made[target.dataset_id], name, value)
    return made


# --- 計算 ---

@pytest.mark.parametrize("settings", [
    {},
    {"x_range": (2.0, 8.0), "band_type": "confidence"},
    {"fixed_params": {"b": 1.0}, "loss": "soft_l1"},
    {"bounds": {"a": (0.0, 2.5)}, "p0_overrides": {"a": 1.0}, "band_type": "prediction"},
])
def test_a_fit_is_repeated_with_its_own_settings(settings):
    source = _source()
    fitted = _fit_of(source, **settings)
    _change(source)
    made = _recalculated(fitted, [source, fitted])[fitted.dataset_id]
    expected = _fit_of(source, **settings)
    assert made.fit_result == expected.fit_result != fitted.fit_result
    assert made.fit_info == expected.fit_info and made.fit_band_display == expected.fit_band_display
    pd.testing.assert_frame_equal(made.df, expected.df)
    assert changed_sources(fitted, [source]) == ["元"] and changed_sources(made, [source]) == []


@pytest.mark.parametrize("absolute_sigma", [True, False])
def test_a_weighted_fit_uses_the_errors_again(absolute_sigma):
    source = _source(err=np.linspace(0.1, 1, 41))
    source.y_err_col_name = "err"
    fitted = _fit_of(source, sigma=source.y_err_data, absolute_sigma=absolute_sigma)
    _change(source, "err", by=np.linspace(3, 1, 41))
    made = _recalculated(fitted, [source, fitted])[fitted.dataset_id]
    assert made.fit_result == _fit_of(source, sigma=source.y_err_data, absolute_sigma=absolute_sigma).fit_result
    source.y_err_col_name = None
    with pytest.raises(ValueError, match="誤差の列が無い"):
        recalculate([fitted], [source, fitted])


def test_all_parts_of_a_multi_peak_fit_change_together():
    source = _source(_peaks(np.linspace(0, 10, 41)))
    parts = _multi_peak_of(source)
    source.df["y"] = _peaks(source.df["x"], 2.0, 0.2)
    source.invalidate_visible_df_cache()
    for clicked in parts:
        made = _recalculated(clicked, [source, *parts])
        assert set(made) == {part.dataset_id for part in parts}
        total = made[parts[0].dataset_id]
        for part in parts:
            assert changed_sources(made[part.dataset_id], [source]) == []
            assert made[part.dataset_id].provenance["params"].get("component") == part.provenance["params"].get("component")
        np.testing.assert_allclose(total.fit_result["params"][:6:3], [10, 6], rtol=1e-3)


_PARAMS = {
    "arithmetic": {"operation_symbol": "A - B", "error_propagated": False},
    "xaxis_alignment": {}, "mean_sd": {},
    "normalize": {"mode": "max", "reference_x": None},
    "savgol": {"window_length": 7, "polyorder": 2, "deriv": 0},
    "baseline_als": {"lam": 1e4, "p": 0.01},
    "baseline_polynomial": {"degree": 2},
    "baseline_rubberband": {},
    "baseline_manual": {"anchor_x_text": "0, 5, 10", "method": "linear"},
    "cumulative_integral": {"method": "trapezoid"},
    "split_by_column": {"split_column": "group", "group_value": "1"},
    "resample": {"method": "linear", "extrapolate": False},
    "histogram": {"column": "y", "bins": 8, "density": False},
    "kde": {"column": "y", "n_points": 50},
    "average_duplicate_x": {},
    "2d_slice": {"start": [0.0, 0.5], "end": [3.0, 0.5], "n_points": 20},
}


def test_every_calculation_has_a_case():
    assert set(_PARAMS) == set(CALCULATIONS)


@pytest.mark.parametrize("operation", sorted(_PARAMS))
def test_every_processing_can_be_repeated(operation):
    params = _PARAMS[operation]
    if operation == "normalize":
        from graphica.gui.dialogs import NormalizeDatasetDialog
        params = {**params, "mode": NormalizeDatasetDialog.MODE_MAX}
    if operation == "2d_slice":
        gx, gy = np.meshgrid(np.arange(4.0), np.arange(3.0))
        source = Dataset(name="元", df=pd.DataFrame({"x": gx.ravel(), "y": gy.ravel(), "z": (gx + gy).ravel()}),
                         x_col_name="x", y_col_name="y", z_col_name="z", data_kind="2d_grid")
    else:
        source = _source(_peaks(np.linspace(0, 10, 41)), group=np.arange(41) % 2)
    other = _source(_peaks(np.linspace(0, 10, 41)) + 1)
    sources = [source, other] if operation in ("arithmetic", "xaxis_alignment", "mean_sd") else [source]
    grid = np.linspace(1, 9, 17)
    result = Dataset(name="結果", **derived(operation, params, sources, grid))
    assert can_recalculate(result)
    _change(source, source.z_col_name or "y")
    datasets = [*sources, result]
    made = _recalculated(result, datasets)[result.dataset_id]
    expected = derived(operation, params, sources, grid)
    pd.testing.assert_frame_equal(made.df, expected["df"])
    assert made.provenance["params"] == expected["provenance"]["params"]
    assert made.provenance["source_fingerprints"] == expected["provenance"]["source_fingerprints"]
    if operation != "xaxis_alignment":  # ずれの大きさは、Y を定数倍しても同じ
        assert not made.df.equals(result.df)
    assert changed_sources(made, datasets) == []


def test_an_outdated_source_is_recalculated_first():
    source = _source()
    smooth = Dataset(name="平滑化", **derived("savgol", _PARAMS["savgol"], [source]))
    fitted, untouched = _fit_of(smooth), _fit_of(source)
    datasets = [fitted, untouched, smooth, source]
    assert datasets_to_recalculate(fitted, datasets) == [fitted]
    _change(source)
    assert [ds.name for ds in datasets_to_recalculate(fitted, datasets)] == ["平滑化", fitted.name]
    made = _recalculated(fitted, datasets)
    assert set(made) == {smooth.dataset_id, fitted.dataset_id}
    np.testing.assert_allclose(made[fitted.dataset_id].fit_result["params"], np.multiply(fitted.fit_result["params"], 1.5))


def test_the_corrected_data_and_its_baseline_change_together():
    source = _source(_peaks(np.linspace(0, 10, 41)))
    params = _PARAMS["baseline_polynomial"]
    corrected = Dataset(name="補正", **derived("baseline_polynomial", params, [source]))
    baseline = Dataset(name="ベースライン", **derived("baseline_polynomial", {**params, "output": "baseline"}, [source]))
    _change(source)
    made = _recalculated(corrected, [source, corrected, baseline])
    total = made[corrected.dataset_id].df["y"] + made[baseline.dataset_id].df["y"]
    np.testing.assert_allclose(total, source.df["y"])


def test_exclusions_stay_only_on_the_same_points():
    source = _source()
    smooth = Dataset(name="平滑化", **derived("savgol", _PARAMS["savgol"], [source]))
    smooth.masked_row_indices = [3]
    _change(source)
    assert _recalculated(smooth, [source, smooth])[smooth.dataset_id].masked_row_indices == [3]
    source.masked_row_indices = [0]
    results = recalculate([smooth], [source, smooth])
    changes, dropped = changes_to_apply(results, [source, smooth])
    assert changes[0][1]["masked_row_indices"] == [] and dropped == ["平滑化"]


def test_a_split_group_follows_the_exclusions_of_its_source():
    source = _source(group=np.arange(41) % 2)
    label, made = split_groups(source, "group")[0][0]
    group = Dataset(name="組", provenance=derived("split_by_column", {"split_column": "group", "group_value": label},
                                                 [source])["provenance"], **made)
    source.masked_row_indices = [2]
    assert _recalculated(group, [source, group])[group.dataset_id].masked_row_indices == [1]
    source.df["group"] = 1
    source.invalidate_visible_df_cache()
    with pytest.raises(ValueError, match="の行が無くなりました"):
        recalculate([group], [source, group])


def test_the_columns_the_user_chose_are_kept():
    source = _source()
    fitted = _fit_of(source, band_type="confidence")
    fitted.y_col_name = "y_upper"
    _change(source)
    assert _recalculated(fitted, [source, fitted])[fitted.dataset_id].y_col_name == "y_upper"


@pytest.mark.parametrize("missing", ["source", "operation", "settings"])
def test_what_cannot_be_repeated_says_why(missing):
    source = _source()
    fitted = _fit_of(source)
    if missing == "settings":
        smooth = Dataset(name="平滑化", **derived("savgol", _PARAMS["savgol"], [source]))
        del smooth.provenance["params"]["polyorder"]
        with pytest.raises(ValueError, match="計算の設定が残っていない"):
            recalculate([smooth], [source, smooth])
    elif missing == "operation":
        fitted.provenance = {**fitted.provenance, "operation": "plugin_x"}
        assert not can_recalculate(fitted)
        with pytest.raises(ValueError, match="計算し直せない処理"):
            recalculate([fitted], [source, fitted])
    else:
        with pytest.raises(ValueError, match="「元」がこのタブに無い"):
            recalculate([fitted], [fitted])


# --- 画面 ---

@pytest.fixture
def window(tmp_path, monkeypatch):
    class AtOnce(recalculation.TaskRunner):
        """別スレッドにせず、その場で計算する。"""
        def start(self):
            self.run()

    monkeypatch.setattr(recalculation, "TaskRunner", AtOnce)
    return _make_isolated_plotter_app(tmp_path, monkeypatch)


def _open_fit(window):
    source = _source()
    fitted = _fit_of(source)
    fitted.name, fitted.color, fitted.linewidth = "私のフィット", "#123456", 4.0
    for dataset in (source, fitted):
        window.dataset_order.append(dataset, None)
    window._get_dataset_tree_item(fitted).setSelected(True)
    window.ui.dataset_list_widget.setCurrentItem(window._get_dataset_tree_item(fitted))
    window.redraw()
    window.canvas.draw()
    return source, fitted


def test_only_the_button_recalculates_and_one_undo_brings_it_back(window):
    source, fitted = _open_fit(window)
    button = window.inspector_target.recalculate_button
    before, old_df = fitted.fit_result, fitted.df
    assert button.isHidden()
    _change(source)
    window.redraw()
    window.canvas.draw()
    assert not button.isHidden() and fitted.fit_result is before

    steps = window.undo_stack.count()
    button.click()
    window.canvas.draw()
    assert fitted.fit_result["params"] == pytest.approx(np.multiply(before["params"], 1.5))
    assert (fitted.name, fitted.color, fitted.linewidth) == ("私のフィット", "#123456", 4.0)
    assert button.isHidden() and button.isEnabled()
    assert window.undo_stack.count() == steps + 1
    line = fitted.artist[0] if isinstance(fitted.artist, (list, tuple)) else fitted.artist
    np.testing.assert_allclose(line.get_ydata(), fitted.df["y_fit"])

    window.undo_stack.undo()
    window.canvas.draw()
    assert fitted.fit_result == before and fitted.df is old_df and not button.isHidden()
    window.undo_stack.redo()
    window.canvas.draw()
    assert fitted.fit_result != before and button.isHidden()


@pytest.mark.parametrize("answer", [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
def test_added_columns_are_not_thrown_away_silently(window, monkeypatch, answer):
    source, fitted = _open_fit(window)
    fitted.df["メモ"] = 1.0
    _change(source)
    asked = []
    monkeypatch.setattr(recalculation.notify, "question", lambda parent, title, text, *a: asked.append(text) or answer)
    window.fitting.recalculate(fitted)
    assert len(asked) == 1 and "メモ" in asked[0]
    assert ("メモ" in fitted.df.columns) == (answer == QMessageBox.StandardButton.No)


def test_a_failure_changes_nothing(window, monkeypatch):
    source, fitted = _open_fit(window)
    warned = []
    monkeypatch.setattr(recalculation.notify, "warning", lambda parent, title, text: warned.append(text))
    before, steps = fitted.fit_result, window.undo_stack.count()
    source.df["y"] = np.nan
    source.invalidate_visible_df_cache()
    window.fitting.recalculate(fitted)
    assert len(warned) == 1 and fitted.fit_result is before and window.undo_stack.count() == steps


def test_a_result_deleted_during_the_calculation_is_left_alone(window, monkeypatch):
    source, fitted = _open_fit(window)
    _change(source)
    real = recalculation.recalculate

    def deleting(*args, **kwargs):
        results = real(*args, **kwargs)
        window.project.datasets.remove(fitted)
        return results

    monkeypatch.setattr(recalculation, "recalculate", deleting)
    before, steps = fitted.fit_result, window.undo_stack.count()
    window.fitting.recalculate(fitted)
    assert fitted.fit_result is before and window.undo_stack.count() == steps


def test_an_edit_during_the_calculation_keeps_the_mark(window, monkeypatch):
    source, fitted = _open_fit(window)
    _change(source)
    real = recalculation.recalculate

    def editing(*args, **kwargs):
        _change(source)
        return real(*args, **kwargs)

    monkeypatch.setattr(recalculation, "recalculate", editing)
    before = fitted.fit_result["params"]
    window.fitting.recalculate(fitted)
    assert fitted.fit_result["params"] == pytest.approx(np.multiply(before, 1.5))
    assert changed_sources(fitted, window.project.datasets) == ["元"]


def test_the_menu_offers_it_for_results_of_older_files(window):
    from PySide6.QtWidgets import QMenu

    from graphica.gui.datasets.actions_menu import populate_dataset_actions_menu
    source, fitted = _open_fit(window)
    del fitted.provenance["source_fingerprints"]

    def action():
        menu = QMenu()
        populate_dataset_actions_menu(window, menu)
        return next(a for sub in menu._graphica_submenus for a in sub.actions() if a.text() == "同じ設定で計算し直す"), menu

    found, _menu = action()
    assert found.isEnabled()
    _change(source)
    found.trigger()
    assert changed_sources(fitted, [source]) == [] and "source_fingerprints" in fitted.provenance
    window.ui.dataset_list_widget.clearSelection()
    window._get_dataset_tree_item(source).setSelected(True)
    window.ui.dataset_list_widget.setCurrentItem(window._get_dataset_tree_item(source))
    found, _menu = action()
    assert not found.isEnabled()
