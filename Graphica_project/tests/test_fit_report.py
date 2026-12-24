"""「方法」の文と CSV に、フィットの条件・誤差・確認が必要な理由が残ること。"""
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import graphica.gui.datasets.operations.fitting as fitting
from graphica.core.analysis import calculate_curve_fit, calculate_multi_peak_fit
from graphica.core.dataset import Dataset
from graphica.core.fit_report import CSV_COLUMNS, describe_fit_conditions, fit_csv_rows, without_bulky_parts
from graphica.core.methods_text import describe_operation, generate_methods_text
from graphica.core.provenance import build_provenance

X = np.linspace(0, 10, 101)
Y = 3 * np.exp(-(X - 4) ** 2 / 2) + 1 + np.random.default_rng(0).normal(0, .05, len(X))


def _source(masked=()):
    return Dataset(name="s", df=pd.DataFrame({"x": X, "y": Y, "e": .05}), x_col_name="x", y_col_name="y",
                   y_err_col_name="e", masked_row_indices=list(masked))


def _fit(source, fit_type="ガウシアン", sigma=None, weighting="absolute", **settings):
    fit = calculate_curve_fit(source.x_data, source.y_data, fit_type, sigma=sigma,
                              absolute_sigma=weighting != "relative", **settings)
    settings.setdefault("custom_formula", None)
    settings.setdefault("x_range", None)
    return fitting.build_fit_result_dict(fit_type=fit_type, fit=fit, weighted=sigma is not None, source_dataset=source,
                                         excluded_points=fitting.count_excluded_points(source), **settings)


def _csv(result):
    return {name: (value, error, note) for name, value, error, note in fit_csv_rows(result)}


def _methods(result, source, operation="curve_fit"):
    dataset = Dataset(name="Fit (s)", df=source.df, x_col_name="x", y_col_name="y",
                      provenance=build_provenance(operation, result, [source]))
    return generate_methods_text(dataset, SimpleNamespace(datasets=[source, dataset]))


def test_the_csv_has_errors_and_conditions():
    source = _source(masked=[0, 1, 2])
    names = calculate_curve_fit(X, Y, "ガウシアン")["param_names"]
    result = _fit(source, sigma=source.y_err_data, x_range=(1.0, 9.0), fixed_params={names[1]: 4.0},
                  bounds={names[2]: (0.1, 5.0)}, p0_overrides={names[0]: 2.5}, loss="huber")
    rows = _csv(result)
    assert rows[names[0]] == (result["params"][0], result["param_errors"][0], "初期値 2.5")
    assert rows[names[1]] == (4.0, None, "固定")
    assert rows[names[2]][2] == "範囲 0.1 〜 5.0"
    assert rows["除外した点の数"][0] == 3 and rows["使った点の数"][0] == len(result["residuals"])
    assert (rows["フィット範囲の最小"][0], rows["フィット範囲の最大"][0]) == (1.0, 9.0)
    assert rows["重み"][0] == "Y誤差(大きさをそのまま)" and rows["外れ値に強い方法"][0] == "Huber"
    assert rows["外れ値とみなす大きさ"][0] == result["outlier_cutoff"]
    assert rows["χ²"][0] == result["chi_squared"]


def test_the_csv_keeps_every_digit(tmp_path):
    result = _fit(_source())
    table = fitting._csv_table(result)
    table.to_csv(tmp_path / "fit.csv", index=False)
    back = pd.read_csv(tmp_path / "fit.csv", float_precision="round_trip")
    assert tuple(back.columns) == CSV_COLUMNS
    assert [float(v) for v in back["値"][:4]] == result["params"]
    np.testing.assert_array_equal(back["誤差"][:4], result["param_errors"])


def test_the_methods_text_tells_how_the_fit_was_made():
    source = _source(masked=[0, 1, 2])
    result = _fit(source, sigma=source.y_err_data, weighting="relative", x_range=(1.0, 9.0), loss="soft_l1")
    text = _methods(result, source)
    for part in ("カーブフィット(ガウシアン", f"使った点は {len(result['residuals'])} 点(ほかに 3 点を除外)",
                 "X の範囲は 1 〜 9", "重みはY誤差(点どうしの比だけ)", "外れ値に強い方法(Soft L1、残差が Y誤差の ",
                 "結果(± は標準誤差): ", "χ²/自由度 = "):
        assert part in text, part
    assert "確認が必要" not in text


def test_a_doubtful_result_is_marked_in_both():
    source = Dataset(name="s", df=pd.DataFrame({"x": X, "y": np.random.default_rng(1).normal(0, 1, len(X))}),
                     x_col_name="x", y_col_name="y")
    result = _fit(source)
    assert result["problems"]
    assert "この結果は確認が必要: " in _methods(result, source)
    assert _csv(result)["確認が必要"][0]


def test_a_custom_formula_is_written_out():
    result = _fit(_source(), "カスタム数式...", custom_formula="a*exp(-(x-b)**2/2)+c", p0_overrides={"b": 4.0})
    assert "式は a*exp(-(x-b)**2/2)+c" in _methods(result, _source())
    assert _csv(result)["式"][0] == "a*exp(-(x-b)**2/2)+c"


def test_an_old_result_without_the_new_keys_still_works():
    old = {"fit_type": "線形", "param_names": ["a", "b"], "params": [2.0, 1.0], "r_squared": 0.99}
    assert _csv(old) == {"a": (2.0, None, None), "b": (1.0, None, None), "R^2": (0.99, None, None)}
    assert describe_fit_conditions(old) == "結果(± は標準誤差): a = 2、b = 1。"
    assert describe_fit_conditions({"fit_type": "線形"}) == ""
    # 履歴パネルの1行は長くしない
    assert describe_operation({"operation": "curve_fit", "params": old}) == "カーブフィット(線形, R²=0.9900)"


@pytest.mark.parametrize("through_json", [False, True])
def test_a_component_carries_the_conditions_of_its_fit(through_json):
    y = 5 * np.exp(-(X - 3) ** 2 / .5) + 3 * np.exp(-(X - 7) ** 2 / .8) + np.random.default_rng(0).normal(0, .05, len(X))
    source = Dataset(name="s", df=pd.DataFrame({"x": X, "y": y}), x_col_name="x", y_col_name="y")
    fit = calculate_multi_peak_fit(X, y, "gaussian", [{"center": 3, "height": 5, "width": 1},
                                                      {"center": 7, "height": 3, "width": 1.5}], x_range=(1, 9))
    result = fitting.build_multi_peak_fit_result_dict(fit, source, x_range=(1, 9))
    component = fitting._component_datasets(source, result, fit["x_fit"])[0]
    params = component.provenance["params"]
    if through_json:
        params = json.loads(json.dumps(params))
    assert "residuals" not in params and params["n_points"] == len(result["residuals"])
    assert describe_fit_conditions(params) == describe_fit_conditions(result)
    text = _methods(params, source, "multi_peak_component")
    assert "のピーク1の計算を実施した" in text and "ピーク 1 面積 = " in text and "X の範囲は 1 〜 9" in text
    assert without_bulky_parts(params)["n_points"] == params["n_points"]
    assert _csv(result)["ピーク 2 面積"][1] > 0
