"""曲線フィットのモデルの表。種類の判定・パラメータ名・関数・初期値の推定をここ 1 か所に持つ。

種類は表示名(例「ガウシアン (y = …)」)で渡され、保存ファイルと方法の文章にもそのまま入る。判定の順は、
プラグインの関数(名前の完全一致)→ カスタム数式 → 組み込み(語の部分一致、表の順:「2成分指数」を「指数関数」より、
「擬似フォークト関数」(旧定義)を「擬似フォークト」より、「擬似フォークト」を「フォークト」より、「ボルツマン」を「シグモイド」より先に)。プラグインを先に見ないと、
「二重ガウシアン」のような名前が黙って組み込みのガウシアンになる。
出発点の決め方は fit_starts.py。
"""
import ast
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping

import numpy as np
from scipy.special import wofz

from graphica.core.fit_starts import (Starts, boltzmann_starts, exponential_starts, hill_starts, peak_starts, power_starts,
                                      sigmoid_starts, two_exponential_starts)
from graphica.core.safe_eval import DEFAULT_FUNCTIONS, safe_eval_formula

CUSTOM_FORMULA_KEYWORD = "カスタム数式"
CUSTOM_FORMULA_LABEL = "カスタム数式..."
CUSTOM_FORMULA_MODEL_ID = "custom_formula"
PLUGIN_MODEL_ID_PREFIX = "plugin:"


def is_custom_formula_type(fit_type: str) -> bool:
    return CUSTOM_FORMULA_KEYWORD in fit_type


def _linear(x: Any, a: float, b: float) -> Any:
    return a * x + b


def _poly2(x: Any, a: float, b: float, c: float) -> Any:
    return a * x**2 + b * x + c


def _poly3(x: Any, a: float, b: float, c: float, d: float) -> Any:
    return a * x**3 + b * x**2 + c * x + d


def _logarithm_basis(x: Any) -> list[Any]:
    return [np.log(x), np.ones_like(x)]


def _polynomial_basis(degree: int) -> Callable[[Any], list[Any]]:
    def basis(x: Any) -> list[Any]:
        return [x ** power for power in range(degree, -1, -1)]
    return basis


def _exponential(x: Any, a: float, b: float) -> Any:
    return a * np.exp(b * x)


def _logarithmic(x: Any, a: float, b: float) -> Any:
    return a * np.log(x) + b


def _power(x: Any, a: float, b: float) -> Any:
    return a * np.power(x, b)


def _gaussian(x: Any, a: float, b: float, c: float, d: float) -> Any:
    return a * np.exp(-((x - b) ** 2) / (2 * c ** 2)) + d


def _sigmoid(x: Any, a: float, b: float, c: float) -> Any:
    return a / (1 + np.exp(-b * (x - c)))


def _two_exponentials(x: Any, a1: float, b1: float, a2: float, b2: float, c: float) -> Any:
    return a1 * np.exp(b1 * x) + a2 * np.exp(b2 * x) + c


def _lorentzian(x: Any, a: float, b: float, c: float, d: float) -> Any:
    return a / (1 + ((x - b) / c) ** 2) + d


def _pseudo_voigt(x: Any, a: float, b: float, w: float, eta: float, d: float) -> Any:
    """w は、ローレンツ・ガウシアンの両方の半値全幅。"""
    square = ((x - b) / w) ** 2
    return a * (eta / (1 + 4 * square) + (1 - eta) * np.exp(-4 * np.log(2) * square)) + d


def _old_pseudo_voigt(x: Any, a: float, b: float, c: float, eta: float, d: float) -> Any:
    # 共通の中心 b と FWHM c を持つローレンツ型とガウス型を eta で混ぜる
    lorentzian_shape = 1 / (1 + ((x - b) / c) ** 2)
    gaussian_shape = np.exp(-4 * np.log(2) * ((x - b) / c) ** 2)
    return a * (eta * lorentzian_shape + (1 - eta) * gaussian_shape) + d


def _voigt(x: Any, a: float, b: float, sigma: float, gamma: float, d: float) -> Any:
    # Faddeeva 関数による Voigt。この正規化で gamma→0 のとき a がピーク高さになる
    z = ((x - b) + 1j * gamma) / (sigma * np.sqrt(2))
    return a * np.real(wofz(z)) / (sigma * np.sqrt(2 * np.pi)) + d


def _boltzmann_sigmoid(x: Any, a1: float, a2: float, x0: float, dx: float) -> Any:
    return a2 + (a1 - a2) / (1 + np.exp((x - x0) / dx))


def _hill(x: Any, vmax: float, k: float, n: float) -> Any:
    return (vmax * np.power(x, n)) / (np.power(k, n) + np.power(x, n))


def _p0_linear(x: Any, y: Any) -> Starts:
    return [[1.0, 0.0]]


def _p0_poly2(x: Any, y: Any) -> Starts:
    return [[1.0, 1.0, 0.0]]


def _p0_poly3(x: Any, y: Any) -> Starts:
    return [[1.0, 1.0, 1.0, 0.0]]


def _p0_logarithmic(x: Any, y: Any) -> Starts:
    return [[1.0, 0.0]]


def _p0_gaussian(x: Any, y: Any) -> Starts:
    return peak_starts(x, y, lambda x, center, fwhm: _gaussian(x, 1.0, center, fwhm / 2.355, 0.0),
                       lambda a, center, fwhm, d: (a, center, fwhm / 2.355, d))


def _p0_lorentzian(x: Any, y: Any) -> Starts:
    # c は HWHM なので FWHM の半分
    return peak_starts(x, y, lambda x, center, fwhm: _lorentzian(x, 1.0, center, fwhm / 2, 0.0),
                       lambda a, center, fwhm, d: (a, center, fwhm / 2, d))


def _p0_pseudo_voigt(x: Any, y: Any) -> Starts:
    return peak_starts(x, y, lambda x, center, fwhm: _pseudo_voigt(x, 1.0, center, fwhm, 0.5, 0.0),
                       lambda a, center, fwhm, d: (a, center, fwhm, 0.5, d))


def _p0_old_pseudo_voigt(x: Any, y: Any) -> Starts:
    return peak_starts(x, y, lambda x, center, fwhm: _old_pseudo_voigt(x, 1.0, center, fwhm, 0.5, 0.0),
                       lambda a, center, fwhm, d: (a, center, fwhm, 0.5, d))


def _p0_voigt(x: Any, y: Any) -> Starts:
    # FWHM をガウス成分とローレンツ成分に大まかに割り振る経験的な初期値
    return peak_starts(x, y, lambda x, center, fwhm: _voigt(x, 1.0, center, fwhm / 2.355, fwhm / 4, 0.0),
                       lambda a, center, fwhm, d: (a, center, fwhm / 2.355, fwhm / 4, d))


def _require_positive_x(message: str) -> Callable[[Any], None]:
    def check(x: Any) -> None:
        if np.any(x <= 0):
            raise ValueError(message)
    return check


def _require_non_negative_x(x: Any) -> None:
    if np.any(x < 0):
        raise ValueError("ヒル式は X >= 0 のデータにのみ使用できます。")


@dataclass(frozen=True)
class FitModel:
    model_id: str              # 保存用の ID(fit_result['fit_model_id'])。一度決めたら変えない
    keyword: str               # 種類の名前にこの語が含まれればこのモデル
    menu_label: str            # ダイアログの選択肢(= 保存される fit_type)
    param_names: tuple[str, ...]
    func: Callable[..., Any]
    starts: Callable[[Any, Any], Starts]   # データから決めた出発点(よく合う順。決められなければ空)
    check_data: Callable[[Any], None] | None = None   # 使えないデータなら ValueError
    # 係数について1次の式のとき、各係数に掛かる値(param_names の順)。あれば反復せずに解く
    basis: Callable[[Any], list[Any]] | None = None
    # 各係数の単位が X と Y の何乗か(param_names の順)。大きさをそろえて解くために使う
    units: tuple[tuple[int, int], ...] | None = None


_X, _Y, _PER_X, _PLAIN = (1, 0), (0, 1), (-1, 0), (0, 0)

# 判定の順。ダイアログの並びは MENU_ORDER。
BUILTIN_FIT_MODELS: tuple[FitModel, ...] = (
    FitModel("linear", "線形", "線形 (y = ax + b)", ("a", "b"), _linear, _p0_linear,
             basis=_polynomial_basis(1), units=((-1, 1), _Y)),
    FitModel("poly2", "2次多項式", "2次多項式 (y = ax^2 + bx + c)", ("a", "b", "c"), _poly2, _p0_poly2,
             basis=_polynomial_basis(2), units=((-2, 1), (-1, 1), _Y)),
    FitModel("poly3", "3次多項式", "3次多項式 (y = ax^3 + bx^2 + cx + d)", ("a", "b", "c", "d"), _poly3, _p0_poly3,
             basis=_polynomial_basis(3), units=((-3, 1), (-2, 1), (-1, 1), _Y)),
    FitModel("two_exponentials", "2成分指数", "2成分指数関数 (y = a1*exp(b1*x) + a2*exp(b2*x) + c)", ("a1", "b1", "a2", "b2", "c"),
             _two_exponentials, two_exponential_starts, units=(_Y, _PER_X, _Y, _PER_X, _Y)),
    FitModel("exponential", "指数関数", "指数関数 (y = a * exp(bx))", ("a", "b"), _exponential, exponential_starts,
             units=(_Y, _PER_X)),
    FitModel("logarithmic", "対数", "対数 (y = a * ln(x) + b)", ("a", "b"), _logarithmic, _p0_logarithmic,
             _require_positive_x("対数フィットは X > 0 のデータにのみ使用できます。"),
             basis=_logarithm_basis, units=(_Y, _Y)),
    FitModel("power", "べき乗", "べき乗 (y = a * x^b)", ("a", "b"), _power, power_starts,
             _require_positive_x("べき乗フィットは X > 0 のデータにのみ使用できます。"),
             units=((-1, 1), _PLAIN)),  # a の単位は b で変わる。出発点の b = 1 のときのもの
    FitModel("gaussian", "ガウシアン", "ガウシアン (y = a * exp(-(x-b)^2 / (2c^2)) + d)", ("a", "b", "c", "d"),
             _gaussian, _p0_gaussian, units=(_Y, _X, _X, _Y)),
    FitModel("lorentzian", "ローレンツ", "ローレンツ関数 (y = a / (1 + ((x-b)/c)^2) + d)", ("a", "b", "c", "d"),
             _lorentzian, _p0_lorentzian, units=(_Y, _X, _X, _Y)),
    # 旧定義: c がガウシアンでは半値全幅、ローレンツでは半値半幅。表示名しか無い古いファイルもここに当てる
    FitModel("pseudo_voigt", "擬似フォークト関数", "擬似フォークト関数・旧定義 (y = a*(η/(1+((x-b)/c)^2) + (1-η)*exp(-4ln2*((x-b)/c)^2)) + d)",
             ("a", "b", "c", "eta", "d"), _old_pseudo_voigt, _p0_old_pseudo_voigt,
             units=(_Y, _X, _X, _PLAIN, _Y)),
    FitModel("pseudo_voigt_fwhm", "擬似フォークト", "擬似フォークト (y = a*(η/(1+4((x-b)/w)^2) + (1-η)*exp(-4ln2*((x-b)/w)^2)) + d)",
             ("a", "b", "w", "eta", "d"), _pseudo_voigt, _p0_pseudo_voigt,
             units=(_Y, _X, _X, _PLAIN, _Y)),
    FitModel("voigt", "フォークト", "フォークト関数 (y = a*Re[wofz((x-b+iγ)/(σ√2))] / (σ√(2π)) + d)",
             ("a", "b", "sigma", "gamma", "d"), _voigt, _p0_voigt, units=((1, 1), _X, _X, _X, _Y)),
    FitModel("boltzmann_sigmoid", "ボルツマン", "ボルツマンシグモイド (y = a2 + (a1-a2) / (1 + exp((x-x0)/dx)))",
             ("a1", "a2", "x0", "dx"), _boltzmann_sigmoid, boltzmann_starts, units=(_Y, _Y, _X, _X)),
    FitModel("sigmoid", "シグモイド", "シグモイド (y = a / (1 + exp(-b(x-c))))", ("a", "b", "c"), _sigmoid, sigmoid_starts,
             units=(_Y, _PER_X, _X)),
    FitModel("hill", "ヒル", "ヒルの式 (y = vmax*x^n / (k^n + x^n))", ("vmax", "k", "n"), _hill, hill_starts,
             _require_non_negative_x, units=(_Y, _X, _PLAIN)),
)

MENU_ORDER: tuple[str, ...] = (
    "線形", "2次多項式", "3次多項式", "指数関数", "対数", "べき乗", "ガウシアン", "ローレンツ",
    "擬似フォークト", "フォークト", "2成分指数", "ボルツマン", "シグモイド", "ヒル",
    "擬似フォークト関数",
)

# プラグインの関数名がこれらと同じだと、保存済みの組み込みの種類を取り違えるので、登録を断る
RESERVED_FIT_TYPE_NAMES: tuple[str, ...] = (CUSTOM_FORMULA_KEYWORD,) + tuple(m.keyword for m in BUILTIN_FIT_MODELS)


def builtin_menu_labels() -> list[str]:
    by_keyword = {m.keyword: m for m in BUILTIN_FIT_MODELS}
    return [by_keyword[keyword].menu_label for keyword in MENU_ORDER]


_RESERVED_FORMULA_NAMES = set(DEFAULT_FUNCTIONS.keys()) | {'x'}


@dataclass(frozen=True)
class FormulaReading:
    """カスタム数式をどう読み取ったか。名前はどれも出現順。"""
    params: list[str]
    constants: list[str]           # e と pi のうち、使っているもの
    unknown_functions: list[str]   # かっこが続くのに、関数ではない名前
    has_x: bool
    has_caret: bool                # ^ はべき乗ではない
    is_complete: bool              # 式として読めたか(入力の途中なら False)


def read_formula(formula: str) -> FormulaReading:
    tree: ast.Expression | None = None
    try:
        tree = ast.parse(formula.strip(), mode='eval')
    except (SyntaxError, ValueError):
        # 入力の途中。1e3 の e3 は名前ではない
        found = re.findall(r'(?<![\w.])[^\W\d]\w*', formula)
        called: set[str] = set()
    else:
        nodes = list(ast.walk(tree))
        names = sorted((n for n in nodes if isinstance(n, ast.Name)), key=lambda n: (n.lineno, n.col_offset))
        found = [n.id for n in names]
        called = {n.func.id for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    found = list(dict.fromkeys(found))
    return FormulaReading(
        params=[n for n in found if n not in _RESERVED_FORMULA_NAMES and n not in called],
        constants=[n for n in found if n in DEFAULT_FUNCTIONS and not callable(DEFAULT_FUNCTIONS[n])],
        unknown_functions=[n for n in found if n in called and not callable(DEFAULT_FUNCTIONS.get(n))],
        has_x='x' in found, has_caret='^' in formula, is_complete=tree is not None)


def extract_formula_params(formula: str) -> list[str]:
    """x でも既知の関数名でもない識別子を、出現順にパラメータとして取り出す。"""
    params = read_formula(formula).params
    if not params:
        raise ValueError("数式にフィットパラメータ(x以外の文字)が見つかりません。")
    return params


def build_custom_fit_func(formula: str, param_names: list[str]) -> Callable[..., Any]:
    def custom_func(x: Any, *params: float) -> Any:
        variables = {'x': x}
        variables.update(zip(param_names, params))
        try:
            return safe_eval_formula(formula, variables)
        except Exception as e:
            raise ValueError(f"数式の評価に失敗しました: {e}") from e
    return custom_func


@dataclass
class ResolvedFitModel:
    """種類の名前から決まったモデル。param_names はプラグインのときは登録されたリストそのもの。"""
    param_names: list[str]
    func: Callable[..., Any]
    starts: Callable[[Any, Any], Starts]
    check_data: Callable[[Any], None] | None = None
    basis: Callable[[Any], list[Any]] | None = None
    units: tuple[tuple[int, int], ...] | None = None
    formula: str | None = None   # カスタム数式のとき


def _custom_formula_or_raise(custom_formula: str | None) -> str:
    if not custom_formula or not custom_formula.strip():
        raise ValueError("カスタム数式が入力されていません。")
    return custom_formula


_BUILTIN_BY_ID = {m.model_id: m for m in BUILTIN_FIT_MODELS}


def _identify(fit_type: str, model_id: str | None,
              plugin_functions: Mapping[str, dict[str, Any]]) -> tuple[str, Any] | None:
    """("custom", None) / ("builtin", FitModel) / ("plugin", 名前)。ID が分かればそれを先に使う(表示名が変わっても同じモデル)。"""
    if model_id:
        if model_id == CUSTOM_FORMULA_MODEL_ID:
            return ("custom", None)
        if model_id in _BUILTIN_BY_ID:
            return ("builtin", _BUILTIN_BY_ID[model_id])
        plugin_name = model_id[len(PLUGIN_MODEL_ID_PREFIX):]
        if model_id.startswith(PLUGIN_MODEL_ID_PREFIX) and plugin_name in plugin_functions:
            return ("plugin", plugin_name)
    if fit_type in plugin_functions:
        return ("plugin", fit_type)
    if is_custom_formula_type(fit_type):
        return ("custom", None)
    for model in BUILTIN_FIT_MODELS:
        if model.keyword in fit_type:
            return ("builtin", model)
    return None


def fit_model_id(fit_type: str, plugin_functions: Mapping[str, dict[str, Any]]) -> str | None:
    found = _identify(fit_type, None, plugin_functions)
    if found is None:
        return None
    kind, target = found
    if kind == "custom":
        return CUSTOM_FORMULA_MODEL_ID
    if kind == "builtin":
        return str(target.model_id)
    return PLUGIN_MODEL_ID_PREFIX + target


def fit_type_label(fit_result: Mapping[str, Any], default: Any = None) -> Any:
    """保存したフィット結果の種類の表示名。組み込みは ID から今の表示名を引く(表示名を変えても古いファイルとそろう)。"""
    model = _BUILTIN_BY_ID.get(fit_result.get('fit_model_id') or "")
    return model.menu_label if model is not None else fit_result.get('fit_type', default)


def resolve_fit_param_names(fit_type: str, custom_formula: str | None,
                            plugin_functions: Mapping[str, dict[str, Any]], model_id: str | None = None) -> list[str]:
    """パラメータ名だけを決める(カスタム数式の関数は作らない)。"""
    found = _identify(fit_type, model_id, plugin_functions)
    if found is None:
        raise ValueError(f"不明なフィットタイプ: {fit_type}")
    kind, target = found
    if kind == "custom":
        return extract_formula_params(_custom_formula_or_raise(custom_formula))
    if kind == "builtin":
        return list(target.param_names)
    return list(plugin_functions[target]["params"])


def resolve_fit_model(fit_type: str, custom_formula: str | None,
                      plugin_functions: Mapping[str, dict[str, Any]], model_id: str | None = None) -> ResolvedFitModel:
    found = _identify(fit_type, model_id, plugin_functions)
    if found is None:
        raise ValueError(f"不明なフィットタイプ: {fit_type}")
    kind, target = found
    if kind == "custom":
        params = extract_formula_params(_custom_formula_or_raise(custom_formula))
        # *params 形式ではパラメータ数を推定できないので p0 で数を伝える
        return ResolvedFitModel(params, build_custom_fit_func(custom_formula or "", params),
                                lambda x, y: [[1.0] * len(params)], formula=custom_formula)
    if kind == "builtin":
        return ResolvedFitModel(list(target.param_names), target.func, target.starts, target.check_data,
                                target.basis, target.units)
    entry = plugin_functions[target]
    initial_guess = _plugin_initial_guess(entry)
    return ResolvedFitModel(entry["params"], entry["func"], lambda x, y: [initial_guess(x, y)])


def _plugin_initial_guess(entry: dict[str, Any]) -> Callable[[Any, Any], list[Any]]:
    def initial_guess(x: Any, y: Any) -> list[Any]:
        plugin_p0 = entry["p0"]
        if callable(plugin_p0):
            return list(plugin_p0(x, y))
        if plugin_p0 is not None:
            return list(plugin_p0)
        return [1.0] * len(entry["params"])
    return initial_guess
