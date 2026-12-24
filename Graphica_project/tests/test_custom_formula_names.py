"""カスタム数式の読み取り: 1e3 は数、e と pi は定数、ほかの名前が係数。"""
import numpy as np
import pytest

from graphica.core.analysis import calculate_curve_fit, evaluate_saved_fit
from graphica.core.fit_models import CUSTOM_FORMULA_LABEL, extract_formula_params, read_formula

X = np.linspace(0, 5, 40)


@pytest.mark.parametrize("formula, params", [
    ("a*x*1e3+b", ["a", "b"]), ("a*x*1.5E-3+b", ["a", "b"]), ("a*exp(-x/1.e2)", ["a"]), ("a*x*1e3+", ["a"]),
    ("b*x+a", ["b", "a"]), ("a1*exp(-k_1*x)+a1", ["a1", "k_1"]), ("e3*x+1e3", ["e3"]), ("A*x**n", ["A", "n"]),
    ("τ*x+c", ["τ", "c"]), ("a*exp(-b*", ["a", "b"]),
])
def test_which_names_are_coefficients(formula, params):
    assert extract_formula_params(formula) == params


def test_numbers_with_an_exponent_do_not_add_a_coefficient():
    fit = calculate_curve_fit(X, 2e3 * X + 4, CUSTOM_FORMULA_LABEL, custom_formula="a*1e3*x + b")
    assert fit["param_names"] == ["a", "b"]
    np.testing.assert_allclose(fit["popt"], [2, 4], rtol=1e-6)
    assert fit["problems"] == []


def test_what_else_the_formula_contains():
    reading = read_formula("a*e**(-x/pi) + foo(x)")
    assert (reading.params, reading.constants, reading.unknown_functions) == (["a"], ["e", "pi"], ["foo"])
    assert reading.has_x and reading.is_complete
    assert read_formula("a^2").has_caret and not read_formula("a*b").has_x
    assert not read_formula("a*(x").is_complete


def test_a_result_saved_with_the_extra_coefficient_draws_the_same_curve():
    # 前の版は「a*1e3*x + b」の係数を a, e3, b として保存した
    saved = {"fit_type": CUSTOM_FORMULA_LABEL, "fit_model_id": "custom_formula", "custom_formula": "a*1e3*x + b",
             "param_names": ["a", "e3", "b"], "params": [2.0, 1.0, 4.0]}
    np.testing.assert_allclose(evaluate_saved_fit(saved, X), 2e3 * X + 4)


@pytest.mark.parametrize("formula, texts", [
    ("a*1e3*x+b", ["計算で決める係数: a, b"]), ("a*exp(-x/e)", ["係数: a", "e = 2.7183"]),
    ("a*x^2", ["** と書きます"]), ("a*(x", ["まだ式として"]), ("a(x+1)", ["係数: なし", "使えない関数: a"]),
    ("a*b", ["x がありません"]),
])
def test_the_dialog_shows_how_it_read_the_formula(formula, texts):
    from graphica.gui.dialogs import FitDialog

    dialog = FitDialog()
    dialog.fit_type_combo.setCurrentText(CUSTOM_FORMULA_LABEL)
    dialog.custom_formula_edit.setText(formula)
    shown = dialog.formula_reading_label.text()
    assert all(text in shown for text in texts), shown
    assert not dialog.formula_reading_label.isHidden()
    dialog.fit_type_combo.setCurrentIndex(0)
    assert dialog.formula_reading_label.isHidden()
