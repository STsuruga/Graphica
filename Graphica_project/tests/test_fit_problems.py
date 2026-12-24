"""答えになっていないフィットを「完了」と出さず、理由を知らせる。正しいフィットでは何も出さない。"""
import json

import numpy as np
import pandas as pd
import pytest

import graphica.gui.datasets.operations.fitting as fitting
from graphica.core.analysis import calculate_curve_fit, calculate_multi_peak_fit
from graphica.core.dataset import Dataset
from graphica.core.fit_models import BUILTIN_FIT_MODELS
from graphica.core.fit_quality import fit_problems
from graphica.gui.main_window import PlotterApp
from tests.test_fit_scales import KNOWN_SCALE_FAILURES, SCALE_CASES, TRUE_PARAMS, scale_case_is_correct

_LABELS = {m.model_id: m.menu_label for m in BUILTIN_FIT_MODELS}
_FUNCTIONS = {m.model_id: m.func for m in BUILTIN_FIT_MODELS}
WORSE, STUCK, SAME_COUNT, UNDECIDED = "平均値の横線", "ほとんど動かずに", "係数の数と同じ", "1つに決められません"
X = np.linspace(0.02, 4, 200)


def _problems(x, y, model_id, **options):
    """(理由のリスト, fit_result)。保存する形を通すので、画面に出るものと同じ。"""
    source = Dataset(name="s", df=pd.DataFrame({"x": x, "y": y}), x_col_name="x", y_col_name="y")
    fit = calculate_curve_fit(x, y, _LABELS[model_id], **options)
    result = fitting.build_fit_result_dict(
        _LABELS[model_id], None, fit, options.get("sigma") is not None, None, source,
        p0_overrides=options.get("p0_overrides"), fixed_params=options.get("fixed_params"),
        bounds=options.get("bounds"), loss=options.get("loss", "linear"))
    return fit_problems(result), result


def _noisy(model_id, noise=0.01):
    clean = _FUNCTIONS[model_id](X, *TRUE_PARAMS[model_id])
    return clean + np.random.default_rng(1).normal(0, noise * np.ptp(clean), len(X))


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("model_id", list(TRUE_PARAMS))
def test_every_wrong_fit_of_the_unit_table_is_reported_and_no_right_one_is(model_id):
    clean = _FUNCTIONS[model_id](X, *TRUE_PARAMS[model_id])
    noise = np.random.default_rng(1).normal(0, 0.01 * np.ptp(clean), len(X))
    for model, x_scale, y_scale in SCALE_CASES:
        if model != model_id:
            continue
        reasons, _ = _problems(X * x_scale, (clean + noise) * y_scale, model_id)
        assert bool(reasons) == ((model, x_scale, y_scale) in KNOWN_SCALE_FAILURES), (x_scale, y_scale, reasons)
        assert bool(reasons) != scale_case_is_correct(model, x_scale, y_scale)


def test_worse_than_the_mean():
    reasons, result = _problems(X, 5 + 0.1 * X, "linear", fixed_params={"b": -20.0})
    assert result["r_squared"] < 0
    assert len(reasons) == 1 and WORSE in reasons[0]


def test_stuck_at_the_start():
    # 単位のために傾きの変化が小さすぎ、出発点で止まる(外れ値に強い方法は反復計算のまま)
    x = X * 1e-6
    reasons, result = _problems(x, 2e6 * X + 1, "power")
    assert any(STUCK in reason for reason in reasons), result["params"]


def test_starting_from_the_answer_is_not_stuck():
    for model_id in ("gaussian", "power", "hill"):
        y = _noisy(model_id)
        _, first = _problems(X, y, model_id)
        answer = dict(zip(first["param_names"], first["params"]))
        assert _problems(X, y, model_id, p0_overrides=answer)[0] == []
        clean = _FUNCTIONS[model_id](X, *TRUE_PARAMS[model_id])
        exact = dict(zip(first["param_names"], TRUE_PARAMS[model_id]))
        assert _problems(X, clean, model_id, p0_overrides=exact)[0] == []


def test_a_coefficient_held_at_the_end_of_its_range_is_not_stuck():
    y = _noisy("gaussian")
    reasons, _ = _problems(X, y, "gaussian", bounds={"a": (0.0, 2.0)}, p0_overrides={"a": 2.0})
    assert reasons == []


def test_errors_that_cannot_be_estimated():
    reasons, _ = _problems(np.array([1.0, 2.0]), np.array([3.0, 5.0]), "linear")
    assert len(reasons) == 1 and SAME_COUNT in reasons[0]
    reasons, _ = _problems(np.ones(8), np.arange(8.0), "linear")
    assert len(reasons) == 1 and UNDECIDED in reasons[0]


@pytest.mark.parametrize("model_id, options", [
    ("linear", {}), ("gaussian", {}), ("linear", {"loss": "huber"}), ("linear", {"loss": "soft_l1"}),
    ("gaussian", {"loss": "huber"}), ("linear", {"sigma": 0.1 + X}), ("linear", {"fixed_params": {"b": 1.0}}),
    ("gaussian", {"bounds": {"c": (0.1, 1.0)}}),
])
def test_good_fits_have_no_problems(model_id, options):
    reasons, result = _problems(X, _noisy(model_id), model_id, **options)
    assert reasons == []
    assert "problems" not in result


def test_a_robust_fit_that_ignores_an_outlier_is_good_even_if_r_squared_is_negative():
    y = 2 * X + 1
    y[-1] = 1e5
    reasons, result = _problems(X, y, "linear", loss="soft_l1")
    assert result["r_squared"] < 0
    np.testing.assert_allclose(result["params"], [2, 1], rtol=0.05)
    assert reasons == []


def test_a_weighted_fit_is_judged_with_its_weights():
    y, sigma = 2 * X + 1, np.full(len(X), 0.01)
    y[-1], sigma[-1] = 1e5, 1e9
    reasons, result = _problems(X, y, "linear", sigma=sigma)
    assert result["r_squared"] < 0
    assert reasons == []


def test_flat_data_has_no_problems():
    assert _problems(X, np.full(len(X), 1e7), "linear")[0] == []


def test_multi_peak_fits_are_judged_too():
    y = _FUNCTIONS["gaussian"](X, 3, 2, .3, .5)
    good = calculate_multi_peak_fit(X, y, "gaussian", [{"center": 2.1, "height": 2.5, "width": 0.6}])
    assert good["problems"] == []
    # 初期値がデータから遠く、その成分は曲線に影響しない
    lost = calculate_multi_peak_fit(X, y, "gaussian", [{"center": 500.0, "height": 1.0, "width": 0.1}])
    source = Dataset(name="s", df=pd.DataFrame({"x": X, "y": y}), x_col_name="x", y_col_name="y")
    assert fit_problems(fitting.build_multi_peak_fit_result_dict(lost, source)) != []


def test_results_saved_by_older_versions_are_judged_from_the_saved_numbers():
    old = {"param_names": ["a", "b"], "params": [1.0, 0.0], "param_errors": [0.1, 0.1], "r_squared": -0.9,
           "residuals": [1.0] * 5}
    assert WORSE in fit_problems(old)[0]
    assert fit_problems({**old, "weighted": True}) == []
    assert fit_problems({**old, "r_squared": 0.5}) == []
    assert fit_problems({"fit_type": "x"}) == []


def test_problems_survive_saving():
    _, result = _problems(X, 5 + 0.1 * X, "linear", fixed_params={"b": -20.0})
    assert fit_problems(json.loads(json.dumps(result))) == fit_problems(result) != []


# --- 画面 ---

@pytest.fixture
def tab(qapp):
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    yield window
    window.close()


def _fit_in(tab, monkeypatch, y, **options):
    titles = []
    monkeypatch.setattr(fitting, "ResultDialog", lambda title, text, *a, **k: titles.append((title, text)) or _Window())
    source = Dataset(name="元", df=pd.DataFrame({"x": X, "y": y}), x_col_name="x", y_col_name="y")
    tab._add_dataset(source)
    fit = calculate_curve_fit(X, y, _LABELS["linear"], **options)
    op = fitting_context(tab)
    fitting._on_fit_succeeded(op, source, _LABELS["linear"], None, None, None, None,
                              options.get("fixed_params"), None, None, "linear", fit)
    return titles[0]


class _Window:
    def show(self): pass
    def raise_(self): pass
    def activateWindow(self): pass
    def setAttribute(self, *a): pass


def fitting_context(tab):
    from graphica.gui.datasets.operations.runner import OperationContext
    return OperationContext(tab.dataset_host, tab.fitting._state, "カーブフィット")


def test_the_result_window_does_not_say_finished(tab, monkeypatch):
    title, text = _fit_in(tab, monkeypatch, 5 + 0.1 * X, fixed_params={"b": -20.0})
    assert "完了" not in title and title == "フィット結果の確認が必要です"
    assert text.startswith("⚠ 結果を確認してください。\n  ・平均値の横線")
    assert "R^2 =" in text


def test_a_good_result_still_says_finished(tab, monkeypatch):
    title, text = _fit_in(tab, monkeypatch, 2 * X + 1 + 0.01 * np.sin(X * 50))
    assert title == "フィッティング完了"
    assert text.startswith("[線形")


def test_the_bottom_panel_shows_the_reason_instead_of_a_green_badge(tab, monkeypatch):
    _fit_in(tab, monkeypatch, 5 + 0.1 * X, fixed_params={"b": -20.0})
    fitted = tab.project.datasets[-1]
    tab.ui.dataset_list_widget.setCurrentItem(tab._get_dataset_tree_item(fitted))
    badge = tab.bottom_panel._badges["fit"]
    assert (badge.text(), badge.property("ok")) == ("要確認", False)
    assert WORSE in tab.fit_result_view.problem_label.text()
    assert not tab.fit_result_view.problem_label.isHidden()


def test_a_batch_counts_them_separately(tab, monkeypatch):
    sources = [Dataset(name=name, df=pd.DataFrame({"x": X, "y": y}), x_col_name="x", y_col_name="y")
               for name, y in (("良い", 2 * X - 20.0), ("悪い", 5 + 0.1 * X))]
    results = fitting.batch_fit_worker(sources, _LABELS["linear"], None, False, None, None, {"b": -20.0}, None, None)
    messages = []
    monkeypatch.setattr(fitting.notify, "information", lambda parent, title, text: messages.append(text))

    class Progress:
        def close(self): pass

    fitting._on_batch_succeeded(fitting_context(tab), results, None, Progress())
    assert messages[0].startswith("1件のフィットに成功しました。\n\n結果の確認が必要:\n悪い: 平均値の横線")
