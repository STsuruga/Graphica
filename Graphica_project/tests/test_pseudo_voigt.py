"""擬似フォークト: 標準の定義(両方の成分が同じ半値全幅)と、残した旧定義。"""
import numpy as np
import pytest

from graphica.core import fit_models
from graphica.core.analysis import (_MULTI_PEAK_COMPONENT_TYPES, calculate_curve_fit, calculate_multi_peak_fit,
                                    get_fit_model_id, get_fit_param_names)

NEW, OLD = (next(m for m in fit_models.BUILTIN_FIT_MODELS if m.model_id == i) for i in ("pseudo_voigt_fwhm", "pseudo_voigt"))
# 前の版が保存ファイルに書いた表示名
SAVED_LABEL = "擬似フォークト関数 (y = a*(η/(1+((x-b)/c)^2) + (1-η)*exp(-4ln2*((x-b)/c)^2)) + d)"
X = np.linspace(-10, 14, 400)


def _width_at_half(func, params):
    x = np.linspace(-50, 50, 400_001)
    above = x[func(x, *params) >= params[0] / 2]
    return above[-1] - above[0]


@pytest.mark.parametrize("eta", [0, .3, .7, 1])
def test_w_is_the_full_width_at_half_maximum_for_every_mixture(eta):
    assert _width_at_half(NEW.func, (3, 1, 2.5, eta, 0)) == pytest.approx(2.5, abs=1e-3)
    component = _MULTI_PEAK_COMPONENT_TYPES["pseudo_voigt_fwhm"]["func"]
    np.testing.assert_array_equal(component(X, 3, 1, 2.5, eta), NEW.func(X, 3, 1, 2.5, eta, 0))


def test_a_label_saved_by_an_older_version_still_means_the_old_formula():
    assert get_fit_model_id(SAVED_LABEL) == "pseudo_voigt"
    assert get_fit_param_names(SAVED_LABEL) == ["a", "b", "c", "eta", "d"]
    assert OLD.func(0., 1, 1, 2, 1, 0) == 1 / (1 + .25)
    assert "旧定義" in fit_models.fit_type_label({"fit_type": SAVED_LABEL, "fit_model_id": "pseudo_voigt"})


def test_the_standard_formula_comes_first_in_the_menus():
    from graphica.gui.dialogs import MultiPeakFitDialog

    labels = fit_models.builtin_menu_labels()
    assert labels.index(NEW.menu_label) < labels.index(OLD.menu_label) == len(labels) - 1
    assert get_fit_model_id(NEW.menu_label) == get_fit_model_id("擬似フォークト") == "pseudo_voigt_fwhm"
    ids = [component_id for component_id, _label in MultiPeakFitDialog.COMPONENT_TYPES]
    assert ids.index("pseudo_voigt_fwhm") < ids.index("pseudo_voigt")
    assert set(ids) == set(_MULTI_PEAK_COMPONENT_TYPES)


def test_the_fit_recovers_the_width():
    y = NEW.func(X, 3, 2, 1.8, .4, .5)
    fit = calculate_curve_fit(X, y, NEW.menu_label)
    np.testing.assert_allclose(fit["popt"], [3, 2, 1.8, .4, .5], rtol=1e-6)


def test_multi_peak_components_use_the_standard_formula():
    y = NEW.func(X, 3, 0, 1.5, .4, 0) + NEW.func(X, 2, 5, 2, .6, 0)
    fit = calculate_multi_peak_fit(X, y, "pseudo_voigt_fwhm", [{"center": .1, "height": 3, "width": 1.5},
                                                              {"center": 5.1, "height": 2, "width": 1.5}],
                                   baseline_type="none")
    assert fit["param_names"] == ["a1", "b1", "w1", "eta1", "a2", "b2", "w2", "eta2"]
    np.testing.assert_allclose(fit["popt"], [3, 0, 1.5, .4, 2, 5, 2, .6], rtol=1e-5, atol=1e-6)
