"""多峰分離: 成分ごとの量と誤差、範囲・重み・固定、並びが逆のデータ。"""
import numpy as np
import pandas as pd
import pytest

import graphica.gui.datasets.operations.fitting as fitting
from graphica.core.analysis import _MULTI_PEAK_COMPONENT_TYPES, calculate_multi_peak_fit
from graphica.core.dataset import Dataset
from graphica.core.peak_components import component_curves, component_quantities
from graphica.gui.dialogs import MultiPeakFitDialog, PeakSettingsDialog

PARAMS = {"gaussian": (3, 2, .5), "lorentzian": (3, 2, .5), "pseudo_voigt_fwhm": (3, 2, .8, .4),
          "pseudo_voigt": (3, 2, .8, .4), "voigt": (3, 2, .3, .2)}
X = np.linspace(-5, 15, 401)
GUESSES = [{"center": 2.1, "height": 4, "width": 1.5}, {"center": 8.1, "height": 2, "width": 2}]


def _two_peaks(x=X):
    return 5 * np.exp(-(x - 2) ** 2 / (2 * .6 ** 2)) + 3 * np.exp(-(x - 8) ** 2 / (2 * .9 ** 2)) + .5


def _result(fit):
    source = Dataset(name="s", df=pd.DataFrame({"x": X, "y": X}), x_col_name="x", y_col_name="y")
    return fitting.build_multi_peak_fit_result_dict(fit, source)


@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize("kind", list(PARAMS))
def test_width_and_area_agree_with_the_curve(kind, sign):
    params = (sign * PARAMS[kind][0], *PARAMS[kind][1:])
    q = component_quantities({"component_type": kind, "n_components": 1, "params": params})[0]
    # 裾の長い形の面積は、t = tan で無限遠まで積分する
    t = np.linspace(-np.pi / 2, np.pi / 2, 400_003)[1:-1]
    x = 2 + np.tan(t)
    y = _MULTI_PEAK_COMPONENT_TYPES[kind]["func"](x, *params)
    assert q["area"][0] == pytest.approx(np.trapezoid(y / np.cos(t) ** 2, t), rel=1e-4)
    fine = np.linspace(0, 4, 400_001)
    curve = sign * _MULTI_PEAK_COMPONENT_TYPES[kind]["func"](fine, *params)
    above = fine[curve >= curve.max() / 2]
    assert q["fwhm"][0] == pytest.approx(above[-1] - above[0], abs=3e-5)
    assert q["height"][0] == pytest.approx(sign * curve.max(), rel=1e-6)
    assert q["area_percent"][0] == pytest.approx(100)


@pytest.mark.parametrize("kind", ["gaussian", "pseudo_voigt_fwhm", "voigt"])
def test_the_errors_cover_the_true_values(kind):
    func = _MULTI_PEAK_COMPONENT_TYPES[kind]["func"]
    first, second = PARAMS[kind], (2, 5, *PARAMS[kind][2:])
    truth = component_quantities({"component_type": kind, "n_components": 2, "params": first + second})
    inside = []
    for seed in range(60):
        y = func(X, *first) + func(X, *second) + np.random.default_rng(seed).normal(0, .03, len(X))
        fit = calculate_multi_peak_fit(X, y, kind, [{"center": 2, "height": truth[0]["height"][0], "width": .9},
                                                    {"center": 5, "height": truth[1]["height"][0], "width": .9}])
        for found, true in zip(component_quantities(_result(fit)), truth):
            inside.append([abs(found[k][0] - true[k][0]) < 1.96 * found[k][1] for k in ("fwhm", "area", "area_percent")])
    assert np.all((np.mean(inside, axis=0) > .88) & (np.mean(inside, axis=0) <= 1)), np.mean(inside, axis=0)


def test_what_cannot_be_known_is_left_out():
    mixed = component_quantities({"component_type": "gaussian", "n_components": 2, "params": [1, 0, 1, -1, 5, 1]})
    assert mixed[0]["area"][0] > 0 > mixed[1]["area"][0] and mixed[0]["area_percent"] == (None, None)
    infinite = component_quantities({"component_type": "gaussian", "n_components": 1, "params": [1, 0, 1],
                                     "covariance": np.full((3, 3), np.inf).tolist()})
    assert infinite[0]["area"][0] is not None and infinite[0]["area"][1] is None
    assert component_quantities({"component_type": "voigt", "n_components": 1, "params": [1, 0, 1, -1]})[0]["fwhm"][0] is None
    assert component_quantities({"fit_type": "linear", "params": [1, 2]}) == []


def test_the_components_and_the_baseline_add_up_to_the_fit():
    fit = calculate_multi_peak_fit(X, _two_peaks() + .1 * X, "gaussian", GUESSES, baseline_type="linear")
    curves, baseline = component_curves(_result(fit), X)
    np.testing.assert_allclose(sum(curves) + baseline, fit["fit_func"](X, *fit["popt"]), atol=1e-12)
    np.testing.assert_allclose(baseline, .1 * X + .5, atol=1e-6)


@pytest.mark.parametrize("order", ["reversed", "shuffled"])
def test_the_order_of_the_data_does_not_matter(order, monkeypatch):
    places = np.arange(len(X))[::-1] if order == "reversed" else np.random.default_rng(0).permutation(len(X))
    x, y = X[places], _two_peaks()[places]
    monkeypatch.setattr(PeakSettingsDialog, "get_peak_settings", staticmethod(lambda *args, **kwargs: {
        "peak_type": "上に凸 (Peaks)", "height": None, "distance_x": 1.0, "prominence": .5}))
    dialog = MultiPeakFitDialog(x_data=np.append(x, np.nan), y_data=np.append(y, 1.0))
    dialog._on_auto_detect()
    guesses = dialog.get_initial_guesses()
    assert [round(g["center"]) for g in guesses] == [2, 8] and all(g["width"] > 0 for g in guesses)
    dialog.range_checkbox.setChecked(True)
    assert dialog.get_x_range() == (X.min(), X.max())
    base = calculate_multi_peak_fit(X, _two_peaks(), "gaussian", GUESSES)
    fit = calculate_multi_peak_fit(x, y, "gaussian", guesses)
    np.testing.assert_allclose(fit["popt"], base["popt"], rtol=1e-6)


def test_the_dialog_gives_fixed_values_and_ranges_by_name():
    dialog = MultiPeakFitDialog(x_data=X, y_data=_two_peaks(), initial_guesses=GUESSES)
    table = dialog.param_table
    names = [table.item(row, 0).text() for row in range(table.rowCount())]
    assert names == ["a1", "b1", "c1", "a2", "b2", "c2", "baseline_c"]
    # 幅の欄は半値全幅、ガウシアンの c は標準偏差
    assert table.cellWidget(2, 1).value() == pytest.approx(1.5 / 2.3548, rel=1e-4)
    table.cellWidget(1, 1).setValue(2.0)
    table.cellWidget(1, 2).setChecked(True)
    table.cellWidget(5, 3).setChecked(True)
    table.cellWidget(5, 4).setValue(0.0)
    table.cellWidget(5, 5).setValue(.8)
    assert dialog.get_options()["fixed_params"] == {}   # 欄を開いていなければ使わない
    dialog.param_checkbox.setChecked(True)
    options = dialog.get_options()
    assert (options["fixed_params"], options["bounds"], options["p0_overrides"]) == ({"b1": 2.0}, {"c2": (0.0, .8)}, {})
    # 初期値を直しても、指定は残る。行を消すと番号がずれるので、消える
    dialog.guess_table.cellWidget(1, 1).setValue(2.5)
    assert dialog.get_options()["fixed_params"] == {"b1": 2.0}
    dialog.guess_table.selectRow(0)
    dialog._remove_selected_rows()
    assert dialog.get_options()["fixed_params"] == {} and table.rowCount() == 4
    dialog.component_combo.setCurrentIndex(dialog.component_combo.findData("voigt"))
    assert table.item(3, 0).text() == "gamma1"


def test_weights_range_and_fixed_values_reach_the_result():
    sigma = np.where(X > 5, .05, .1)
    y = _two_peaks() + np.random.default_rng(0).normal(0, sigma)
    fit = calculate_multi_peak_fit(X, y, "gaussian", GUESSES, x_range=(0, 12), sigma=sigma, fixed_params={"b1": 2.0})
    source = Dataset(name="s", df=pd.DataFrame({"x": X, "y": y}), x_col_name="x", y_col_name="y")
    result = fitting.build_multi_peak_fit_result_dict(fit, source, weighted=True, x_range=(0, 12), fixed_params={"b1": 2.0})
    text = fitting.format_fit_result_text(result)
    for part in ("b1 =  2.0000e+00\n", "Y誤差列を重みとして使用", "χ²", "フィット範囲:  0 〜  12", "固定: {'b1': 2.0}",
                 "ピーク 1: 中心 2,", "半値全幅 1.4", "面積比"):
        assert part in text, part
    assert .7 < result["chi_squared"] / result["degrees_of_freedom"] < 1.3


def test_the_bottom_panel_lists_the_components():
    from graphica.gui.shell.fit_result_view import component_rows, table_tsv
    result = _result(calculate_multi_peak_fit(X, _two_peaks(), "gaussian", GUESSES))
    rows = component_rows(result)
    assert [name for name, *_rest in rows[:3]] == ["ピーク 1 半値全幅", "ピーク 1 面積", "ピーク 1 面積比 (%)"]
    assert rows[1][1] == pytest.approx(5 * .6 * np.sqrt(2 * np.pi), rel=1e-6)
    assert "ピーク 2 面積" in table_tsv(result)


def test_a_component_is_explained_in_the_history():
    from graphica.core.methods_text import describe_operation
    params = {"component_type": "gaussian", "n_components": 2, "component": 1}
    provenance = {"operation": "multi_peak_component", "params": params}
    assert describe_operation(provenance) == "多峰分離フィット(gaussian x2)のピーク1の計算"


def test_a_downward_peak_placed_with_a_positive_height_is_still_found():
    # ピーク検出は、下向きのピークの高さに Y の値そのものを入れる
    y = 10 - 4 * np.exp(-(X - 2) ** 2 / (2 * .6 ** 2)) - 2 * np.exp(-(X - 8) ** 2 / (2 * .9 ** 2))
    fit = calculate_multi_peak_fit(X, y, "gaussian", [{"center": 2, "height": 6, "width": 1.4},
                                                      {"center": 8, "height": 8, "width": 2.1}])
    np.testing.assert_allclose(fit["popt"][[0, 3, 6]], [-4, -2, 10], rtol=1e-6)
