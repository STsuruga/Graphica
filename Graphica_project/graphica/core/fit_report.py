"""保存したフィット結果(fit_result)から、係数と条件の一覧を作る。「方法」の文・CSV・下のパネルの表が使う。"""
import math
from typing import Any, Mapping

from graphica.core.fit_quality import fit_problems, reduced_chi_squared
from graphica.core.i18n import tr
from graphica.core.peak_components import component_quantities

# 見せる値は誤差の有効数字に合わせて丸める(CSV とコピーは丸めない)
ERROR_SIGNIFICANT_DIGITS = 2
PLAIN_SIGNIFICANT_DIGITS = 6

CSV_COLUMNS = ('パラメータ', '値', '誤差', '備考')
_BULKY_KEYS = ('residuals', 'residual_x', 'components')
_LOSS_NAMES = {'soft_l1': 'Soft L1', 'huber': 'Huber'}


def is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value)


def format_value_and_error(value: Any, error: Any) -> tuple[str, str]:
    """(値, 誤差) の表示の文字。誤差があれば誤差の有効数字2桁の位まで値を丸める。"""
    if not is_finite_number(value):
        return str(value), ""
    if not is_finite_number(error) or error <= 0:
        return f"{value:.{PLAIN_SIGNIFICANT_DIGITS}g}", ""
    decimals = ERROR_SIGNIFICANT_DIGITS - 1 - math.floor(math.log10(error))
    if decimals > 0 and abs(value) < 1e6:
        return f"{value:.{decimals}f}", f"± {error:.{decimals}f}"
    return f"{value:.{PLAIN_SIGNIFICANT_DIGITS}g}", f"± {error:.{ERROR_SIGNIFICANT_DIGITS}g}"


def param_rows(fit_result: Mapping[str, Any]) -> list[tuple[str, Any, Any, bool]]:
    """[(名前, 値, 誤差, 固定か)]。名前と値の数が合わなければ空。"""
    names = list(fit_result.get('param_names') or [])
    values = list(fit_result.get('params') or [])
    errors = list(fit_result.get('param_errors') or [])
    if len(names) != len(values):
        return []
    fixed = fit_result.get('fixed_params') or {}
    errors += [None] * (len(values) - len(errors))
    return [(name, value, error, name in fixed) for name, value, error in zip(names, values, errors)]


def component_rows(fit_result: Mapping[str, Any] | None) -> list[tuple[str, Any, Any, bool]]:
    """多峰分離の成分ごとの [(名前, 値, 誤差, False)]。中心と高さは係数にあるので、フォークトの高さだけ足す。"""
    if not fit_result or fit_result.get('fit_type') != 'multi_peak':
        return []
    shown = [('fwhm', tr("半値全幅")), ('area', tr("面積")), ('area_percent', tr("面積比 (%)"))]
    if fit_result.get('component_type') == 'voigt':
        shown.insert(0, ('height', tr("高さ")))
    return [(f"{tr('ピーク {n}').format(n=i)} {label}", *component[key], False)
            for i, component in enumerate(component_quantities(fit_result), start=1)
            for key, label in shown if component[key][0] is not None]


def without_bulky_parts(fit_result: Mapping[str, Any]) -> dict[str, Any]:
    """成分の曲線などの履歴に持たせる分。点ごとの値の代わりに、点の数を入れる。"""
    kept = {key: value for key, value in fit_result.items() if key not in _BULKY_KEYS}
    return {**kept, 'n_points': _points_used(fit_result)}


def _points_used(fit_result: Mapping[str, Any]) -> int:
    return int(fit_result.get('n_points') or len(fit_result.get('residuals') or []))


def _weight_text(fit_result: Mapping[str, Any]) -> str:
    if not fit_result.get('weighted'):
        return tr("なし")
    if fit_result.get('sigma_kind') == 'relative':
        return tr("Y誤差(点どうしの比だけ)")
    return tr("Y誤差(大きさをそのまま)")


def fit_csv_rows(fit_result: Mapping[str, Any]) -> list[tuple[Any, Any, Any, Any]]:
    """CSV_COLUMNS の並びの行: 係数、成分の量、合い具合、条件、確認が必要な理由。"""
    bounds, initial = fit_result.get('bounds') or {}, fit_result.get('p0_overrides') or {}
    rows: list[tuple[Any, Any, Any, Any]] = []
    for name, value, error, fixed in param_rows(fit_result):
        notes = [tr("固定")] if fixed else []
        if name in bounds:
            notes.append(tr("範囲 {low} 〜 {high}").format(low=bounds[name][0], high=bounds[name][1]))
        if name in initial:
            notes.append(tr("初期値 {value}").format(value=initial[name]))
        rows.append((name, value, None if fixed else error, ", ".join(notes) or None))
    rows += [(name, value, error, None) for name, value, error, _fixed in component_rows(fit_result)]

    rows.append(('R^2', fit_result.get('r_squared'), None, None))
    if 'chi_squared' in fit_result:
        rows += [('χ²', fit_result['chi_squared'], None, None),
                 (tr("自由度"), fit_result['degrees_of_freedom'], None, None)]
    conditions: list[tuple[str, Any]] = [(tr("使った点の数"), _points_used(fit_result) or None)]
    if fit_result.get('excluded_points'):
        conditions.append((tr("除外した点の数"), fit_result['excluded_points']))
    if fit_result.get('x_range') is not None:
        conditions += [(tr("フィット範囲の最小"), fit_result['x_range'][0]),
                       (tr("フィット範囲の最大"), fit_result['x_range'][1])]
    if 'weighted' in fit_result:
        conditions.append((tr("重み"), _weight_text(fit_result)))
    loss = fit_result.get('loss', 'linear')
    if loss != 'linear':
        conditions.append((tr("外れ値に強い方法"), _LOSS_NAMES.get(loss, loss)))
        if fit_result.get('outlier_cutoff') is not None:
            conditions.append((tr("外れ値とみなす大きさ"), fit_result['outlier_cutoff']))
    if fit_result.get('custom_formula'):
        conditions.append((tr("式"), fit_result['custom_formula']))
    conditions += [(tr("確認が必要"), problem) for problem in fit_problems(fit_result)]
    return rows + [(name, value, None, None) for name, value in conditions if value is not None]


def describe_fit_conditions(fit_result: Mapping[str, Any]) -> str:
    """「方法」の文に続ける、フィットの条件と係数の文。係数の無い(古い)記録なら空。"""
    params = param_rows(fit_result)
    if not params:
        return ""
    parts = []
    if fit_result.get('custom_formula'):
        parts.append(f"式は {fit_result['custom_formula']}")
    if points := _points_used(fit_result):
        excluded = fit_result.get('excluded_points')
        parts.append(f"使った点は {points} 点" + (f"(ほかに {excluded} 点を除外)" if excluded else ""))
    if fit_result.get('x_range') is not None:
        low, high = fit_result['x_range']
        parts.append(f"X の範囲は {low:.6g} 〜 {high:.6g}")
    if 'weighted' in fit_result:
        parts.append(f"重みは{_weight_text(fit_result)}")
    loss = fit_result.get('loss', 'linear')
    if loss != 'linear':
        cutoff = fit_result.get('outlier_cutoff')
        unit = "Y誤差の " if fit_result.get('weighted') else ""
        times = " 倍" if fit_result.get('weighted') else ""
        parts.append(f"外れ値に強い方法({_LOSS_NAMES.get(loss, loss)}"
                     + (f"、残差が {unit}{cutoff:.3g}{times}を超える点の影響を抑える" if cutoff is not None else "") + ")")
    if fixed := fit_result.get('fixed_params'):
        parts.append("固定した係数は " + "、".join(f"{name} = {value:.6g}" for name, value in fixed.items()))
    if bounds := fit_result.get('bounds'):
        parts.append("範囲を決めた係数は " + "、".join(
            f"{name}({low:.6g} 〜 {high:.6g})" for name, (low, high) in bounds.items()))
    if initial := fit_result.get('p0_overrides'):
        parts.append("指定した初期値は " + "、".join(f"{name} = {value:.6g}" for name, value in initial.items()))
    text = "フィットの条件: " + "、".join(parts) + "。" if parts else ""

    values = []
    for name, value, error, is_fixed in params + component_rows(fit_result):
        shown, spread = format_value_and_error(value, None if is_fixed else error)
        values.append(f"{name} = {shown}" + ("(固定)" if is_fixed else f" {spread}" if spread else ""))
    text += "結果(± は標準誤差): " + "、".join(values) + "。"
    reduced = reduced_chi_squared(fit_result)
    if reduced is not None:
        text += f"χ²/自由度 = {reduced:.3g}(自由度 {fit_result['degrees_of_freedom']})。"
    if problems := fit_problems(fit_result):
        text += "この結果は確認が必要: " + " ".join(problems)
    return text
