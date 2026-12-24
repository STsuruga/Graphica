import itertools
from typing import Any, Callable, Iterable, Iterator
import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve
from scipy.integrate import simpson, cumulative_trapezoid, cumulative_simpson
from scipy.interpolate import CubicSpline
from scipy.ndimage import uniform_filter1d, median_filter, gaussian_filter1d
from scipy.optimize import curve_fit
from scipy.signal import find_peaks, savgol_filter, correlate, correlation_lags
from scipy.special import ndtri, stdtrit, wofz
from scipy.stats import gaussian_kde

from graphica.core.fit_curve import curve_points
from graphica.core.fit_models import (RESERVED_FIT_TYPE_NAMES, build_custom_fit_func, fit_model_id, resolve_fit_model,
                                      resolve_fit_param_names)
from graphica.core.fit_quality import (AT_LIMIT, CANCELLING, MIXED_SWEEPS, SAME_AS_MEAN, STUCK_AT_START, UNDECIDED, cancelling_params,
                                       compare_with_mean, is_already_good, is_stuck_at_start, loss_values, mixes_sweeps,
                                       params_at_limit, undecided_params)
from graphica.core.fit_starts import formula_starts, linear_params
from graphica.core.i18n import tr
from graphica.core.linear_least_squares import solve_linear_least_squares
from graphica.core.local_polynomial import fit_in_windows, is_evenly_spaced
from graphica.core.peak_areas import measure_peak_areas
from graphica.core.robust_scale import CUTOFF_IN_SPREADS, noise_of, robust_covariance, spread_of
from graphica.core.sweeps import for_each_sweep, rising_sweeps

CURVE_FIT_MAX_ITERATIONS = 5000
# 最初の値は厳しく(scipy の既定の 1.5e-8 では、細長い谷で解の手前で止まる)、止まらなければ既定に緩める
CURVE_FIT_TOLERANCES = (1e-12, 1.5e-8)
# 試す出発点の数と、2つめからの反復の上限。時間ではなく数で切り、どの PC でも同じ結果にする
CURVE_FIT_MAX_STARTS = 6
CURVE_FIT_EXTRA_ITERATIONS = 1000

# プラグインのフィット関数。{name: {"func": f(x, *params), "params": [...], "p0": list | callable | None}}
_PLUGIN_FIT_FUNCTIONS: dict[str, dict[str, Any]] = {}


def register_fit_function(name: str, func: Callable[..., Any], param_names: list[str],
                          p0: list[float] | Callable[..., Any] | None = None) -> None:
    """p0 は初期値のリストか (x_data, y_data) -> list を返す関数。省略時は全て 1.0。"""
    if not name or not name.strip():
        raise ValueError("フィット関数名が空です。")
    if name in RESERVED_FIT_TYPE_NAMES:
        raise ValueError(f"'{name}' は組み込みのフィットタイプ名と衝突します。")
    if name in _PLUGIN_FIT_FUNCTIONS:
        raise ValueError(f"フィット関数 '{name}' は既に登録されています。")
    if not param_names:
        raise ValueError("param_names が空です。")
    _PLUGIN_FIT_FUNCTIONS[name] = {"func": func, "params": list(param_names), "p0": p0}


def get_plugin_fit_type_names() -> list[str]:
    return list(_PLUGIN_FIT_FUNCTIONS.keys())


def get_fit_param_names(fit_type: str, custom_formula: str | None = None, model_id: str | None = None) -> list[str]:
    """フィットせずにパラメータ名を返す(フィットの前に入力欄を組み立てるため)。model_id が分かればそれを優先する。"""
    return resolve_fit_param_names(fit_type, custom_formula, _PLUGIN_FIT_FUNCTIONS, model_id)


def get_fit_model_id(fit_type: str) -> str | None:
    """保存用の安定した ID(組み込みは 'gaussian' など、カスタム数式、'plugin:<名前>')。分からなければ None。"""
    return fit_model_id(fit_type, _PLUGIN_FIT_FUNCTIONS)


def _nearest_power_of_two(value: Any) -> float:
    """大きさをそろえる倍率。2のべき乗なら、掛けても割っても丸めの誤差が出ない。"""
    size = abs(float(value))
    if not np.isfinite(size) or size == 0:
        return 1.0
    return float(2.0 ** round(float(np.log2(size))))


def _param_scales(units: Any, x_data: Any, y_data: Any) -> tuple[np.ndarray, float, float]:
    """各係数の大きさと、X・Y の大きさ。"""
    x_size = _nearest_power_of_two(np.max(np.abs(x_data)))
    y_size = _nearest_power_of_two(np.max(np.abs(y_data)))
    return np.array([x_size ** float(m) * y_size ** float(n) for m, n in units]), x_size, y_size


_ROBUST_LOSS_FUNCTIONS = ('linear', 'soft_l1', 'huber')


def _run_curve_fit_with_overrides(fit_func: Callable[..., Any], params_info: list[str], starts: Iterable[Any],
                                   x_data: Any, y_data: Any,
                                   sigma: Any, p0_overrides: dict[str, float] | None, fixed_params: dict[str, float] | None,
                                   bounds: dict[str, tuple[float, float]] | None, fit_type_label: str,
                                   loss: str = 'linear', basis: Callable[[Any], list[Any]] | None = None,
                                   scales: Any = None, stop_when_good: bool = False,
                                   accept: Callable[[Any], bool] | None = None,
                                   gives_way: Callable[[Any], bool] | None = None, absolute_sigma: bool = True,
                                   ) -> tuple[np.ndarray, np.ndarray, bool, float | None]:
    """初期値の上書き・固定・範囲拘束を適用し、starts のそれぞれから計算して、いちばん合う答えを返す。basis があり loss が既定なら、反復せずに直接解く。

    scales は各係数のおおよその大きさ。無ければ最初の初期値の大きさを使う。stop_when_good なら、最初の答えの残差が
    ノイズだけに見えればほかは試さない。accept は、2つめからの出発点の答え(全部の係数)を使ってよいか。
    gives_way は、最初の答えを、合い具合が劣っても accept を通る答えに譲るか。
    popt と pcov は固定パラメータも含めたフルサイズで返す(固定分の pcov は 0)。残りは、出発点から動けずに止まったかと、
    loss が既定でないときの、外れ値とみなす残差の大きさ(sigma があれば、その何倍か)。
    """
    if loss not in _ROBUST_LOSS_FUNCTIONS:
        raise ValueError(f"未知の損失関数です(loss): '{loss}' (使用可能: {_ROBUST_LOSS_FUNCTIONS})")
    if len(x_data) < len(params_info):
        raise ValueError(
            f"データ点数 ({len(x_data)}) がフィットに必要なパラメータ数 "
            f"({len(params_info)}) より少ないため、フィッティングできません。"
        )

    p0_overrides = p0_overrides or {}
    fixed_params = fixed_params or {}
    bounds = bounds or {}

    for name_dict, label in (
        (p0_overrides, "p0_overrides"), (fixed_params, "fixed_params"), (bounds, "bounds"),
    ):
        for pname in name_dict:
            if pname not in params_info:
                raise ValueError(
                    f"未知のパラメータ名です({label}): '{pname}' "
                    f"(このフィットタイプのパラメータ: {params_info})"
                )

    if fixed_params and len(fixed_params) >= len(params_info):
        raise ValueError(
            "すべてのパラメータを固定することはできません"
            "(最適化する自由パラメータが1つも残りません)。"
        )

    starts = iter(starts)
    p0 = [float(value) for value in next(starts)]
    for i, name in enumerate(params_info):
        if name in p0_overrides:
            p0[i] = float(p0_overrides[name])

    free_indices = [i for i, name in enumerate(params_info) if name not in fixed_params]
    fixed_values = {i: float(fixed_params[name]) for i, name in enumerate(params_info) if name in fixed_params}
    limits = [bounds.get(params_info[i], (-np.inf, np.inf)) for i in free_indices]
    lower, upper = np.array([low for low, _ in limits], dtype=float), np.array([high for _, high in limits], dtype=float)

    if basis is not None:
        x_values, y_values = np.asarray_chkfinite(x_data, dtype=float), np.asarray_chkfinite(y_data, dtype=float)
        columns = basis(x_values)
        remaining = y_values - sum(value * columns[i] for i, value in fixed_values.items())
        popt_free, pcov_free = solve_linear_least_squares(
            [columns[i] for i in free_indices], remaining, sigma,
            lower if bounds else None, upper if bounds else None, absolute_sigma)
        if loss == 'linear':
            return (*_with_fixed_params(popt_free, pcov_free, free_indices, fixed_values), False, None)
        for i, value in zip(free_indices, popt_free):
            if params_info[i] not in p0_overrides:
                p0[i] = float(value)

    # 計算は、係数も Y も大きさをそろえて行う。反復の刻みと「収束した」の判定が、単位に左右されるため
    if scales is None:
        scales = np.array([_nearest_power_of_two(value) for value in p0])
    free_scales = np.asarray(scales, dtype=float)[free_indices]
    y_size = _nearest_power_of_two(np.max(np.abs(y_data)))

    def scaled_func(x: Any, *scaled_params: float) -> Any:
        full_params = np.empty(len(params_info))
        full_params[free_indices] = np.asarray(scaled_params) * free_scales
        for i, value in fixed_values.items():
            full_params[i] = value
        return fit_func(x, *full_params)

    low, high = lower / free_scales, upper / free_scales
    curve_fit_kwargs: dict[str, Any] = {"absolute_sigma": sigma is not None and absolute_sigma}
    iteration_limit = "maxfev"
    if bounds:
        curve_fit_kwargs["bounds"] = (low, high)
    if bounds or loss != 'linear':
        # trf 法は maxfev ではなく max_nfev を受け付ける
        iteration_limit = "max_nfev"
        curve_fit_kwargs.update(method="trf", x_scale="jac")
    if loss != 'linear':
        curve_fit_kwargs.update(loss=loss)

    # 残差を測る単位。外れ値に強い方法では、外れ値とみなす大きさを 1 とする
    unit = sigma
    cutoff = None
    errors = np.ones(len(y_data)) if sigma is None else sigma
    if loss != 'linear':
        # ばらつきの無いデータで 0 にしない
        smallest = 1e-9 * float(np.max(np.abs(y_data / errors))) or 1.0
        cutoff = max(CUTOFF_IN_SPREADS * noise_of(x_data, y_data / errors), smallest)
        unit = errors * cutoff

    def scaled_start(params: Any) -> np.ndarray:
        start = np.array([p0_overrides.get(params_info[i], params[i]) for i in free_indices], dtype=float) / free_scales
        # bounds は p0 が境界の厳密に内側にあることを要求する(等しいだけで例外)。
        # 「初期値=下限」のような自然な入力で落ちないよう、わずかに内側へずらす。
        for idx, value in enumerate(start):
            if value <= low[idx] or value >= high[idx]:
                span = high[idx] - low[idx]
                nudge = span * 1e-6 if np.isfinite(span) and span > 0 else max(abs(value), 1.0) * 1e-6
                start[idx] = min(max(value, low[idx] + nudge), high[idx] - nudge)
        return start

    def solve(start: Any, tolerance: float, iterations: int, unit: Any = unit) -> Any:
        return curve_fit(lambda x, *params: scaled_func(x, *params) / y_size, x_data, y_data / y_size, p0=start,
                         sigma=None if unit is None else unit / y_size,
                         ftol=tolerance, xtol=tolerance, **{iteration_limit: iterations}, **curve_fit_kwargs)

    def misfit(solution: Any) -> float:
        """計算が小さくしようとしている量。"""
        with np.errstate(all='ignore'):
            residuals = (y_data - scaled_func(x_data, *solution)) / (1.0 if unit is None else unit)
            total = float(np.sum(loss_values(residuals ** 2, loss)[0]))
        return total if np.isfinite(total) else np.inf

    # これより小さい差は丸めの誤差
    rounding = float(np.sum(np.square(1e-13 * y_data / (1.0 if unit is None else unit))))
    best: Any = None
    first_error: Exception | None = None
    tried: list[np.ndarray] = []
    same_answers = 0
    giving_way = False
    for params in itertools.islice(itertools.chain([p0], starts), CURVE_FIT_MAX_STARTS):
        start = scaled_start(params)
        if any(np.array_equal(start, other) for other in tried):
            continue
        tried.append(start)
        try:
            if len(tried) > 1:
                # 外れた出発点の桁あふれは、利用者に関係がない
                with np.errstate(all='ignore'):
                    solution, covariance = solve(start, CURVE_FIT_TOLERANCES[0], CURVE_FIT_EXTRA_ITERATIONS)
            else:
                try:
                    solution, covariance = solve(start, CURVE_FIT_TOLERANCES[0], CURVE_FIT_MAX_ITERATIONS)
                except RuntimeError:
                    # 答えが無限に遠いデータ(飽和していないヒルの式など)でも、誤差の大きい結果として返す
                    solution, covariance = solve(start, CURVE_FIT_TOLERANCES[1], CURVE_FIT_MAX_ITERATIONS)
        except (RuntimeError, ValueError) as error:
            first_error = first_error or error
            continue
        cost = misfit(solution)
        if best is None:
            best = (cost, start, solution, covariance)
            giving_way = gives_way is not None and gives_way(
                _with_fixed_params(solution * free_scales, covariance, free_indices, fixed_values)[0])
            if stop_when_good and is_already_good(x_data, y_data, y_data - scaled_func(x_data, *solution)):
                break
        elif giving_way or cost < best[0] * (1 - 1e-6) - rounding:
            full = _with_fixed_params(solution * free_scales, covariance, free_indices, fixed_values)[0]
            if accept is None or accept(full):
                best, same_answers, giving_way = (cost, start, solution, covariance), 0, False
        elif cost <= best[0] * (1 + 1e-6) + rounding:
            same_answers += 1
            if same_answers >= 2:
                break

    if best is None:
        if isinstance(first_error, RuntimeError):
            raise RuntimeError(
                f"フィッティングが収束しませんでした（{fit_type_label}）。データの分布が"
                f"このモデルに適していない可能性があります。詳細: {first_error}"
            ) from first_error
        assert first_error is not None
        raise first_error
    _cost, start, solution, covariance = best

    if cutoff is not None:
        solution, cutoff = _settle_cutoff(solve, scaled_func, x_data, y_data, errors, solution, cutoff, smallest)
        unit = errors * cutoff
        covariance = robust_covariance(
            _jacobian(scaled_func, x_data, solution) / unit[:, None], (y_data - scaled_func(x_data, *solution)) / unit,
            loss, cutoff / CUTOFF_IN_SPREADS if sigma is not None and absolute_sigma else None)
    at_limit = None
    if bounds:
        width = 2e-6 * np.where(np.isfinite(high - low), high - low, np.abs(solution))
        at_limit = (solution - low <= width) | (high - solution <= width)
    stuck = is_stuck_at_start(scaled_func, x_data, y_data - scaled_func(x_data, *solution),
                              start, solution, unit, loss, at_limit)
    popt_free = np.clip(solution * free_scales, lower, upper)
    pcov_free = covariance * np.outer(free_scales, free_scales)
    return (*_with_fixed_params(popt_free, pcov_free, free_indices, fixed_values), stuck, cutoff)


def _settle_cutoff(solve: Callable[..., Any], func: Callable[..., Any], x: Any, y: Any, errors: Any, solution: Any,
                   cutoff: float, smallest: float) -> tuple[Any, float]:
    """外れ値とみなす大きさを、残差のばらつきと釣り合うまで直しながら解き直す。"""
    for _round in range(20):
        residuals = (y - func(x, *solution)) / errors
        better = max(CUTOFF_IN_SPREADS * spread_of(residuals, len(solution)), smallest)
        if not np.isfinite(better) or abs(better - cutoff) <= 1e-6 * cutoff:
            break
        try:
            with np.errstate(all='ignore'):
                solution = solve(solution, CURVE_FIT_TOLERANCES[0], CURVE_FIT_EXTRA_ITERATIONS, errors * better)[0]
        except (RuntimeError, ValueError):
            break
        cutoff = better
    return solution, cutoff


def _jacobian(func: Callable[..., Any], x: Any, params: Any) -> np.ndarray:
    """大きさをそろえた係数についての傾き。"""
    columns = []
    with np.errstate(all='ignore'):
        for i, value in enumerate(params):
            step = 1e-6 * max(abs(value), 1e-3)
            above, below = params.copy(), params.copy()
            above[i] += step
            below[i] -= step
            columns.append((func(x, *above) - func(x, *below)) / (above[i] - below[i]) * np.ones(len(x)))
    return np.column_stack(columns)


def _fit_problem_codes(func: Callable[..., Any], x_data: Any, y_data: Any, residuals: Any, names: list[str],
                       popt: Any, perr: Any, stuck: bool, linear: list[str], sigma: Any = None, loss: str = 'linear',
                       bounds: Any = None, fixed_params: Any = None) -> list[str]:
    """fit_quality の判定をまとめる。linear は1次で効く係数。全部がそうなら、解は必ず1つに決まる。"""
    codes = [STUCK_AT_START] if stuck else []
    if mixes_sweeps(x_data, y_data, residuals):
        codes.append(MIXED_SWEEPS)
    only_linear = set(linear) >= set(names)
    verdict = compare_with_mean(x_data, y_data, residuals, len(names) - len(fixed_params or {}), sigma, loss, only_linear)
    if at_limit := params_at_limit(names, popt, perr, bounds, fixed_params):
        codes.append(f"{AT_LIMIT}:{','.join(at_limit)}")
    if verdict == SAME_AS_MEAN and not np.isfinite(perr).all():
        # 誤差が無限大という、もっと詳しい理由が出る
        verdict = None
    if verdict is not None:
        # 合っていないフィットの係数を、細かく調べても意味がない
        return [verdict, *codes]
    if only_linear:
        return codes
    if undecided := undecided_params(func, x_data, y_data, names, popt, perr):
        codes.append(f"{UNDECIDED}:{','.join(undecided)}")
    if cancelling := cancelling_params(func, x_data, y_data, names, popt, linear):
        codes.append(f"{CANCELLING}:{','.join(cancelling)}")
    return codes


def _linear_param_names(model: Any) -> list[str]:
    if model.basis is not None:
        return list(model.param_names)
    if model.formula is not None:
        return linear_params(model.formula, model.param_names)
    # 組み込みのモデルは、Y の単位を持つ係数について1次
    return [name for name, (_x, y) in zip(model.param_names, model.units or ()) if y == 1]


def _with_fixed_params(popt_free: Any, pcov_free: Any, free_indices: list[int],
                       fixed_values: dict[int, float]) -> tuple[np.ndarray, np.ndarray]:
    if not fixed_values:
        return popt_free, pcov_free
    n_params = len(free_indices) + len(fixed_values)
    popt = np.empty(n_params)
    popt[free_indices] = popt_free
    for i, value in fixed_values.items():
        popt[i] = value
    pcov = np.zeros((n_params, n_params))
    pcov[np.ix_(free_indices, free_indices)] = pcov_free
    return popt, pcov


def evaluate_saved_fit(fit_result: dict[str, Any], x: Any) -> Any:
    """保存したフィット結果(Dataset.fit_result)の曲線の値を x で計算する。式が分からない・計算できないときは None。

    Args:
        fit_result: calculate_curve_fit の結果から作った、データセットに保存する形の辞書。
        x: 値を求める X(数値の並び)。

    Returns:
        x と同じ長さの float の ndarray、または None。
    """
    try:
        model = resolve_fit_model(fit_result.get('fit_type', ''), fit_result.get('custom_formula'),
                                  _PLUGIN_FIT_FUNCTIONS, fit_result.get('fit_model_id'))
        if model.formula is not None and fit_result.get('param_names'):
            # 前の版は 1e3 の e3 も係数として保存した。値は、保存したときの名前に合わせる
            model.func = build_custom_fit_func(model.formula, list(fit_result['param_names']))
        x_values = np.asarray(x, dtype=float)
        values = np.asarray(model.func(x_values, *fit_result.get('params', [])), dtype=float)
        return np.broadcast_to(values, x_values.shape).copy()
    except (ValueError, TypeError, ArithmeticError, KeyError, IndexError):
        return None


def _points_to_fit(x: Any, y: Any, sigma: Any, x_range: tuple[float, float] | None) -> tuple[Any, Any, Any]:
    """範囲の中で、X と Y のある点だけにする。重みに使えない誤差があれば、黙って除かずに止める。"""
    # NaN が残ると curve_fit は収束失敗ではない ValueError を出し、p0 の推定も落ちる
    kept = ~(np.isnan(x) | np.isnan(y))
    if x_range is not None:
        kept &= (x >= x_range[0]) & (x <= x_range[1])
    x, y = x[kept], y[kept]
    if len(x) == 0:
        raise ValueError("有効なデータ点がありません(すべて欠損値です)。フィッティングできません。")
    if sigma is None:
        return x, y, None
    try:
        sigma = np.asarray(sigma, dtype=float)[kept]
    except (TypeError, ValueError):
        raise ValueError(tr("Y誤差の列に、数値でない値があります。")) from None
    bad = ~(np.isfinite(sigma) & (sigma > 0))
    if bad.any():
        places = ', '.join(f"{value:.6g}" for value in x[bad][:3]) + (', …' if bad.sum() > 3 else '')
        raise ValueError(tr("Y誤差が 0・負・空の点が {count} 個あります(X = {places})。重みに使えないので、誤差を直すか、"
                            "その点を除くか、Y誤差を重みとして使わないでください。").format(count=int(bad.sum()), places=places))
    return x, y, sigma


def _weighting_summary(residuals: Any, sigma: Any, absolute_sigma: bool, n_free: int) -> dict[str, Any]:
    """重み付きフィットの χ² と自由度。重みを使っていなければ空。"""
    if sigma is None:
        return {}
    return {
        'sigma_kind': 'absolute' if absolute_sigma else 'relative',
        'chi_squared': float(np.sum((residuals / sigma) ** 2)),
        'degrees_of_freedom': len(residuals) - n_free,
        # 予測帯の計算用。保存はしない
        'sigma_used': sigma,
    }


def _formula_starts(model: Any, x_data: Any, y_data: Any, known: dict[str, float]) -> Iterator[Any]:
    """自由な式の2つめからの出発点。時間がかかるので、最初の答えで足りないときにだけ求める。"""
    if any(name not in known for name in model.param_names):
        yield from formula_starts(model.func, model.formula, model.param_names, x_data, y_data, known)


def calculate_curve_fit(x_data: Any, y_data: Any, fit_type: str, custom_formula: str | None = None, sigma: Any = None,
                        x_range: tuple[float, float] | None = None, p0_overrides: dict[str, float] | None = None,
                        fixed_params: dict[str, float] | None = None,
                        bounds: dict[str, tuple[float, float]] | None = None, loss: str = 'linear',
                        model_id: str | None = None, absolute_sigma: bool = True) -> dict[str, Any]:
    """曲線フィット。popt / pcov / perr / x_fit・y_fit / r_squared / residuals などの dict を返す。

    x_range は両端を含み、範囲外の点は p0 の推定にも使わない。sigma は Y の誤差で、absolute_sigma なら
    その大きさから、そうでなければ点どうしの比だけを使って残差から、係数の誤差を決める(係数の値は同じ)。
    """
    x_data = np.asarray(x_data)
    y_data = np.asarray(y_data)
    x_data, y_data, sigma = _points_to_fit(x_data, y_data, sigma, x_range)
    if np.issubdtype(x_data.dtype, np.integer):
        # 整数のままだと、大きい X の3乗が桁あふれする
        x_data = x_data.astype(float)

    model = resolve_fit_model(fit_type, custom_formula, _PLUGIN_FIT_FUNCTIONS, model_id)
    if model.check_data is not None:
        model.check_data(x_data)
    fit_func, params_info = model.func, model.param_names
    scales = None
    starts: Iterable[Any]
    if model.units is not None:
        # 出発点の決め方が単位に左右されないよう、大きさをそろえたデータで求める
        scales, x_size, y_size = _param_scales(model.units, x_data, y_data)
        starts = [np.array(start) * scales for start in model.starts(x_data / x_size, y_data / y_size)] or [scales]
    else:
        starts = model.starts(x_data, y_data)
    if model.formula is not None:
        starts = itertools.chain(starts, _formula_starts(
            model, x_data, y_data, {**(p0_overrides or {}), **(fixed_params or {})}))

    popt, pcov, stuck, cutoff = _run_curve_fit_with_overrides(
        fit_func, params_info, starts, x_data, y_data, sigma,
        p0_overrides, fixed_params, bounds, fit_type, loss=loss, basis=model.basis, scales=scales,
        stop_when_good=model.formula is not None, absolute_sigma=absolute_sigma,
    )

    # 退化したフィットでは pcov の対角が負や inf になる。例外にせず nan / inf のまま返す
    perr = np.sqrt(np.diag(pcov))

    x_fit, y_fit = curve_points(lambda x: fit_func(x, *popt), x_data)

    residuals = y_data - fit_func(x_data, *popt)
    ss_res = np.sum(residuals ** 2)
    ss_tot = np.sum((y_data - np.mean(y_data)) ** 2)
    r_squared = 1.0 if ss_tot == 0 else 1.0 - (ss_res / ss_tot)

    return {
        'popt': popt,
        'pcov': pcov,
        'perr': perr,
        'param_names': params_info,
        # 信頼帯の計算用。保存はしない(Dataset.fit_result には入れない)
        'fit_func': fit_func,
        'x_fit': x_fit,
        'y_fit': y_fit,
        'r_squared': r_squared,
        'residuals': residuals,
        'problems': _fit_problem_codes(
            fit_func, x_data, y_data, residuals, params_info, popt, perr, stuck, _linear_param_names(model),
            sigma if cutoff is None else cutoff * (np.ones(len(y_data)) if sigma is None else sigma),
            loss, bounds, fixed_params),
        **({} if cutoff is None else {'outlier_cutoff': cutoff}),
        **_weighting_summary(residuals, sigma, absolute_sigma, len(params_info) - len(fixed_params or {})),
        'x_data_used': x_data,
        'y_data_used': y_data,
        'loss': loss,
    }


# 多峰分離の成分関数。ベースラインを全成分で共有するので、単峰版と違いオフセットを持たない。

def _gaussian_component(x: Any, a: float, b: float, c: float) -> Any:
    return a * np.exp(-((x - b) ** 2) / (2 * c ** 2))


def _lorentzian_component(x: Any, a: float, b: float, c: float) -> Any:
    return a / (1 + ((x - b) / c) ** 2)


def _pseudo_voigt_component(x: Any, a: float, b: float, w: float, eta: float) -> Any:
    square = ((x - b) / w) ** 2
    return a * (eta / (1 + 4 * square) + (1 - eta) * np.exp(-4 * np.log(2) * square))


def _old_pseudo_voigt_component(x: Any, a: float, b: float, c: float, eta: float) -> Any:
    lorentzian_shape = 1 / (1 + ((x - b) / c) ** 2)
    gaussian_shape = np.exp(-4 * np.log(2) * ((x - b) / c) ** 2)
    return a * (eta * lorentzian_shape + (1 - eta) * gaussian_shape)


def _voigt_component(x: Any, a: float, b: float, sigma: float, gamma: float) -> Any:
    z = ((x - b) + 1j * gamma) / (sigma * np.sqrt(2))
    return a * np.real(wofz(z)) / (sigma * np.sqrt(2 * np.pi))


def _constant_baseline(x: Any, c: float) -> Any:
    return np.full_like(np.asarray(x, dtype=float), c)


def _linear_baseline(x: Any, m: float, b: float) -> Any:
    return m * np.asarray(x, dtype=float) + b


_MULTI_PEAK_COMPONENT_TYPES: dict[str, dict[str, Any]] = {
    'gaussian': {'label': 'ガウシアン', 'func': _gaussian_component, 'param_names': ['a', 'b', 'c'],
                 'units': [(0, 1), (1, 0), (1, 0)]},
    'lorentzian': {'label': 'ローレンツ', 'func': _lorentzian_component, 'param_names': ['a', 'b', 'c'],
                   'units': [(0, 1), (1, 0), (1, 0)]},
    'pseudo_voigt_fwhm': {'label': '擬似フォークト', 'func': _pseudo_voigt_component, 'param_names': ['a', 'b', 'w', 'eta'],
                          'units': [(0, 1), (1, 0), (1, 0), (0, 0)]},
    'pseudo_voigt': {'label': '擬似フォークト(旧定義)', 'func': _old_pseudo_voigt_component,
                     'param_names': ['a', 'b', 'c', 'eta'], 'units': [(0, 1), (1, 0), (1, 0), (0, 0)]},
    'voigt': {'label': 'フォークト', 'func': _voigt_component, 'param_names': ['a', 'b', 'sigma', 'gamma'],
              'units': [(1, 1), (1, 0), (1, 0), (1, 0)]},
}


def multi_peak_start(component_type: str, initial_guesses: list[dict[str, float]], baseline_type: str,
                     y_data: Any = None) -> tuple[list[str], list[float]]:
    """ピークの位置・高さ・半値全幅から決めた (係数の名前, 初期値)。"""
    names: list[str] = []
    values: list[float] = []
    for i, guess in enumerate(initial_guesses, start=1):
        height, center = float(guess['height']), float(guess['center'])
        width = abs(float(guess.get('width') or 1.0)) or 1.0
        names.extend(f"{name}{i}" for name in _MULTI_PEAK_COMPONENT_TYPES[component_type]['param_names'])
        sigma = width / (2 * np.sqrt(2 * np.log(2)))
        if component_type == 'gaussian':
            values.extend([height, center, sigma])
        elif component_type == 'lorentzian':
            values.extend([height, center, width / 2])
        elif component_type in ('pseudo_voigt_fwhm', 'pseudo_voigt'):
            values.extend([height, center, width, 0.5])
        else:
            # 単峰のフォークトと同じ初期値の割り振り
            values.extend([height * sigma * np.sqrt(2 * np.pi), center, sigma, width / 4])
    lowest = float(np.nanmin(y_data)) if y_data is not None and len(y_data) else 0.0
    if baseline_type == 'constant':
        names.append('baseline_c')
        values.append(lowest)
    elif baseline_type == 'linear':
        names.extend(['baseline_m', 'baseline_b'])
        values.extend([0.0, lowest])
    return names, values


def calculate_multi_peak_fit(x_data: Any, y_data: Any, component_type: str, initial_guesses: list[dict[str, float]],
                             baseline_type: str = 'constant', x_range: tuple[float, float] | None = None,
                             sigma: Any = None, p0_overrides: dict[str, float] | None = None,
                             fixed_params: dict[str, float] | None = None,
                             bounds: dict[str, tuple[float, float]] | None = None,
                             absolute_sigma: bool = True) -> dict[str, Any]:
    """同じ種類の N 成分とベースラインを同時にフィットする。

    initial_guesses は [{'center', 'height', 'width'(FWHM)}, ...]。戻り値は calculate_curve_fit() の
    dict に component_type / n_components / baseline_type / components を足したもの。
    """
    if component_type not in _MULTI_PEAK_COMPONENT_TYPES:
        raise ValueError(f"不明な成分タイプ: {component_type}")
    if not initial_guesses:
        raise ValueError("少なくとも1つのピークの初期値が必要です。")
    if baseline_type not in ('none', 'constant', 'linear'):
        raise ValueError(f"不明なベースラインタイプ: {baseline_type}")

    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)
    x_data, y_data, sigma = _points_to_fit(x_data, y_data, sigma, x_range)

    component_info = _MULTI_PEAK_COMPONENT_TYPES[component_type]
    component_func = component_info['func']
    component_param_names = component_info['param_names']
    n_component_params = len(component_param_names)
    n_components = len(initial_guesses)

    params_info, p0 = multi_peak_start(component_type, initial_guesses, baseline_type, y_data)
    baseline_func = {'constant': _constant_baseline, 'linear': _linear_baseline, 'none': None}[baseline_type]

    def fit_func(x: Any, *params: float) -> Any:
        total = np.zeros_like(np.asarray(x, dtype=float))
        for i in range(n_components):
            comp_params = params[i * n_component_params:(i + 1) * n_component_params]
            total = total + component_func(x, *comp_params)
        if baseline_func is not None:
            baseline_params = params[n_components * n_component_params:]
            total = total + baseline_func(x, *baseline_params)
        return total

    n_baseline = len(params_info) - n_components * n_component_params
    linear_indices = [i * n_component_params for i in range(n_components)]
    linear_indices += range(len(params_info) - n_baseline, len(params_info))

    def other_starts() -> Iterator[Any]:
        """置いた位置はそのままで、幅を変え、それに合う高さとベースラインを直接解いたもの。"""
        for factor in (1.0, 0.5, 2.0, 0.25, 4.0):
            start = np.array(p0)
            for i in range(n_components):
                for offset in range(2, n_component_params):
                    if component_param_names[offset] != 'eta':
                        start[i * n_component_params + offset] *= factor
            start[linear_indices] = 0.0
            columns = []
            for i in linear_indices:
                unit = start.copy()
                unit[i] = 1.0
                columns.append(fit_func(x_data, *unit))
            start[linear_indices] = np.linalg.lstsq(np.column_stack(columns), y_data, rcond=None)[0]
            yield start

    placed = np.array([float(guess['center']) for guess in initial_guesses])
    placed_heights = np.array([float(guess['height']) for guess in initial_guesses])

    def keeps_the_places(params: Any) -> bool:
        """成分が、置いた位置から入れ替わったり、向き(上・下)が変わったり、データの外へ出たりしていないか。"""
        centers = params[1:n_components * n_component_params:n_component_params]
        nearest = np.argmin(np.abs(centers[:, None] - placed[None, :]), axis=1)
        turned = params[linear_indices[:n_components]] * placed_heights < 0
        return bool(np.array_equal(nearest, np.arange(n_components)) and not turned.any()
                    and np.all((centers >= x_data.min()) & (centers <= x_data.max())))

    def cancels_out(params: Any) -> bool:
        """データの幅よりずっと大きな成分どうしが、打ち消し合っているか。"""
        parts = params[:n_components * n_component_params].reshape(n_components, -1)
        with np.errstate(all='ignore'):
            largest = max(np.max(np.abs(component_func(x_data, *part))) for part in parts)
        return bool(largest > 10 * np.ptp(y_data))

    fit_type_label = f"多峰分離({component_info['label']} x{n_components})"
    baseline_units = {'constant': [(0, 1)], 'linear': [(-1, 1), (0, 1)], 'none': []}[baseline_type]
    scales = _param_scales(component_info['units'] * n_components + baseline_units, x_data, y_data)[0]
    popt, pcov, stuck, _cutoff = _run_curve_fit_with_overrides(
        fit_func, params_info, itertools.chain([p0], other_starts()), x_data, y_data, sigma,
        p0_overrides, fixed_params, bounds, fit_type_label, scales=scales, accept=keeps_the_places,
        gives_way=cancels_out, absolute_sigma=absolute_sigma,
    )

    perr = np.sqrt(np.diag(pcov))
    x_fit, y_fit = curve_points(lambda x: fit_func(x, *popt), x_data)
    residuals = y_data - fit_func(x_data, *popt)
    ss_res = np.sum(residuals ** 2)
    ss_tot = np.sum((y_data - np.mean(y_data)) ** 2)
    r_squared = 1.0 if ss_tot == 0 else 1.0 - (ss_res / ss_tot)

    components = []
    for i in range(n_components):
        start = i * n_component_params
        end = start + n_component_params
        components.append({
            'type': component_type,
            'param_names': list(params_info[start:end]),
            'params': [float(v) for v in popt[start:end]],
        })

    return {
        'popt': popt,
        'pcov': pcov,
        'perr': perr,
        'param_names': params_info,
        'fit_func': fit_func,
        'x_fit': x_fit,
        'y_fit': y_fit,
        'r_squared': r_squared,
        'residuals': residuals,
        'problems': _fit_problem_codes(
            fit_func, x_data, y_data, residuals, params_info, popt, perr, stuck,
            [params_info[i] for i in linear_indices], sigma, 'linear', bounds, fixed_params),
        **_weighting_summary(residuals, sigma, absolute_sigma, len(params_info) - len(fixed_params or {})),
        'x_data_used': x_data,
        'y_data_used': y_data,
        'component_type': component_type,
        'n_components': n_components,
        'baseline_type': baseline_type,
        'components': components,
    }


def fit_curve_task(x_data: Any, y_data: Any, fit_type: str, custom_formula: str | None = None, sigma: Any = None,
                   x_range: tuple[float, float] | None = None, p0_overrides: dict[str, float] | None = None,
                   fixed_params: dict[str, float] | None = None,
                   bounds: dict[str, tuple[float, float]] | None = None, loss: str = 'linear',
                   absolute_sigma: bool = True,
                   report_progress: Callable[..., Any] | None = None,
                   is_cancelled: Callable[[], bool] | None = None) -> dict[str, Any]:
    """TaskRunner 用。curve_fit は進捗も中断もできないので、report_progress と is_cancelled は受け取るだけ。"""
    return calculate_curve_fit(
        x_data, y_data, fit_type, custom_formula=custom_formula, sigma=sigma, x_range=x_range,
        p0_overrides=p0_overrides, fixed_params=fixed_params, bounds=bounds, loss=loss,
        absolute_sigma=absolute_sigma,
    )


def multi_peak_fit_task(x_data: Any, y_data: Any, component_type: str, initial_guesses: list[dict[str, float]],
                        baseline_type: str = 'constant', x_range: tuple[float, float] | None = None,
                        sigma: Any = None, p0_overrides: dict[str, float] | None = None,
                        fixed_params: dict[str, float] | None = None,
                        bounds: dict[str, tuple[float, float]] | None = None, absolute_sigma: bool = True,
                        report_progress: Callable[..., Any] | None = None,
                        is_cancelled: Callable[[], bool] | None = None) -> dict[str, Any]:
    """TaskRunner 用。fit_curve_task() と同じく進捗と中断は受け取るだけ。"""
    return calculate_multi_peak_fit(
        x_data, y_data, component_type, initial_guesses, baseline_type=baseline_type,
        x_range=x_range, sigma=sigma, p0_overrides=p0_overrides, fixed_params=fixed_params, bounds=bounds,
        absolute_sigma=absolute_sigma,
    )


_INTEGRAL_METHODS = ("trapezoid", "simpson")


def _trapezoid_integrate(y: Any, x: Any) -> float:
    """NumPy 2.0 で trapz が trapezoid になった。古い版でも動くようにする。"""
    trapezoid_func = getattr(np, "trapezoid", None)
    if trapezoid_func is None:
        trapezoid_func = np.trapz
    return float(trapezoid_func(y, x))


def calculate_interval_integral(x_data: Any, y_data: Any, x_range: tuple[float, float], method: str = "trapezoid",
                                subtract_baseline: bool = False) -> dict[str, Any]:
    """x_range(両端を含む)で y を x について積分する。

    範囲の端がデータ点の間にあるときは、端の Y を両隣の点から補間し、端までの分を台形で足す。
    subtract_baseline は範囲の両端を結ぶ直線を引いてから積分する。両端の Y は、その X 位置で補間した値。
    """
    if method not in _INTEGRAL_METHODS:
        raise ValueError(f"未知の積分方法です: {method}")
    if x_range is None or len(x_range) != 2:
        raise ValueError("積分範囲(x_range)を指定してください。")

    x_min, x_max = float(x_range[0]), float(x_range[1])
    if x_min >= x_max:
        raise ValueError("積分範囲の最小値は最大値より小さい値である必要があります。")

    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)

    # NaN があると積分値が nan になる
    nan_mask = np.isnan(x_data) | np.isnan(y_data)
    if nan_mask.any():
        x_data, y_data = x_data[~nan_mask], y_data[~nan_mask]

    if len(x_data) == 0:
        raise ValueError("有効なデータ点がありません(すべて欠損値です)。積分できません。")

    # trapezoid / simpson は X が単調増加であることを前提にする
    order = np.argsort(x_data)
    x_sorted, y_sorted = x_data[order], y_data[order]

    x_min_data, x_max_data = float(x_sorted[0]), float(x_sorted[-1])
    if x_min < x_min_data or x_max > x_max_data:
        raise ValueError(
            f"積分範囲はデータのX範囲({x_min_data:.6g} 〜 {x_max_data:.6g})内で指定してください。"
        )

    range_mask = (x_sorted >= x_min) & (x_sorted <= x_max)
    x_in, y_in = x_sorted[range_mask], y_sorted[range_mask]

    n_points = len(x_in)
    y_at_min = float(np.interp(x_min, x_sorted, y_sorted))
    y_at_max = float(np.interp(x_max, x_sorted, y_sorted))
    # 範囲の端に点が無い側だけ、補間した点を足す
    added_low = int(n_points == 0 or x_in[0] > x_min)
    added_high = int(n_points == 0 or x_in[-1] < x_max)
    x_in = np.concatenate([[x_min][:added_low], x_in, [x_max][:added_high]])
    y_in = np.concatenate([[y_at_min][:added_low], y_in, [y_at_max][:added_high]])

    baseline_used = None
    y_for_integration = y_in
    if subtract_baseline:
        baseline_used = y_at_min + (y_at_max - y_at_min) * (x_in - x_min) / (x_max - x_min)
        y_for_integration = y_in - baseline_used

    if method == "trapezoid" or n_points < 2:
        integral = _trapezoid_integrate(y_for_integration, x_in)
    else:
        # 端の区間は狭いことがあり、間隔の比が大きいと Simpson 則はノイズに弱い。端だけ台形にする
        inner = slice(added_low, added_low + n_points)
        integral = float(simpson(y_for_integration[inner], x=x_in[inner]))
        if added_low:
            integral += _trapezoid_integrate(y_for_integration[:2], x_in[:2])
        if added_high:
            integral += _trapezoid_integrate(y_for_integration[-2:], x_in[-2:])

    return {
        'integral': integral,
        'method': method,
        'x_range': (x_min, x_max),
        'subtract_baseline': subtract_baseline,
        'x_used': x_in,
        'y_used': y_for_integration,
        'y_raw_used': y_in,
        'baseline_used': baseline_used,
        'n_points': n_points,
        'interpolated_ends': added_low + added_high,
    }


def calculate_interval_integral_of_each_sweep(x_data: Any, y_data: Any, x_range: tuple[float, float],
                                              method: str = "trapezoid",
                                              subtract_baseline: bool = False) -> list[dict[str, Any]]:
    """X が往復するデータの区間積分を、折り返しごとに行の順で返す。往復しなければ1件。

    どの向きも X の小さい方から大きい方への積分。'x_from' / 'x_to' はその部分の最初と最後の X(行の順)。
    積分範囲の全部を通っていない部分には、この2つしか入れない。
    """
    x, y = np.asarray(x_data, dtype=float), np.asarray(y_data, dtype=float)
    valid = ~(np.isnan(x) | np.isnan(y))
    sweeps = rising_sweeps(x[valid])
    whole = calculate_interval_integral(x, y, x_range, method, subtract_baseline)
    if len(sweeps) < 2:
        return [whole]
    x, y = x[valid], y[valid]
    parts = []
    for rows in sweeps:
        low, high = float(x[rows[0]]), float(x[rows[-1]])
        part: dict[str, Any] = {'x_from': low, 'x_to': high} if rows[0] <= rows[-1] else {'x_from': high, 'x_to': low}
        if low <= x_range[0] and x_range[1] <= high:
            part.update(calculate_interval_integral(x[rows], y[rows], x_range, method, subtract_baseline))
        parts.append(part)
    if not any('integral' in part for part in parts):
        raise ValueError(tr("X が折り返すデータで、積分範囲の全部を通っている部分がありません。範囲を狭めてください。"))
    return parts


def calculate_cumulative_integral(x_data: Any, y_data: Any, method: str = "trapezoid") -> dict[str, Any]:
    """各点までの累積積分 ∫[x_min, x_i] y dx を返す(先頭は 0)。

    X が往復するデータは、折り返しごとに、その部分の X の小さい端から積分し、行の順で返す。
    """
    if method not in _INTEGRAL_METHODS:
        raise ValueError(f"未知の積分方法です: {method}")

    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)

    nan_mask = np.isnan(x_data) | np.isnan(y_data)
    if nan_mask.any():
        x_data, y_data = x_data[~nan_mask], y_data[~nan_mask]

    if len(x_data) < 2:
        raise ValueError("有効なデータ点が不足しています(最低2点必要です)。")

    def integrate(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        order = np.argsort(x)
        x, y = x[order], y[order]
        if method == "trapezoid":
            return x, cumulative_trapezoid(y, x, initial=0.0)
        return x, cumulative_simpson(y, x=x, initial=0.0)

    x_used, y_cumulative = for_each_sweep(x_data, y_data, integrate)
    return {
        'x_used': x_used,
        'y_cumulative': y_cumulative,
        'method': method,
        'n_points': len(x_used),
    }


def _peak_detection_signal_and_kwargs(x_data: Any, y_data: Any, peak_type: str,
                                      settings: dict[str, Any]) -> tuple[np.ndarray, dict[str, Any]]:
    """calculate_peaks と calculate_peak_quantification の共通の前処理。

    谷は -y_data で探すので height も符号を反転する(利用者は谷でも「Y < -10」を -10 と入力する)。
    height=None は高さで絞らない。
    """
    y_data_to_find = y_data
    height = settings["height"]

    if "下に凸" in peak_type:
        y_data_to_find = -y_data
        if height is not None:
            height = -height

    kwargs = {"height": height}

    if settings["prominence"] is not None:
        kwargs["prominence"] = settings["prominence"]

    if len(x_data) > 1 and settings["distance_x"] > 0:
        sorted_x = np.sort(x_data)
        avg_x_diff = np.mean(np.diff(sorted_x))
        if avg_x_diff > 0:
            kwargs["distance"] = max(1, int(np.ceil(settings["distance_x"] / avg_x_diff)))
        else:
            kwargs["distance"] = 1
    else:
        kwargs["distance"] = 1

    return y_data_to_find, kwargs


def calculate_peaks(x_data: Any, y_data: Any, peak_type: str, settings: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """ピーク/谷の (X, Y)。行の順。往復するデータは、行きと帰りを別々に探す。"""
    found = []
    for rows in rising_sweeps(x_data):
        y_data_to_find, kwargs = _peak_detection_signal_and_kwargs(x_data[rows], y_data[rows], peak_type, settings)
        found.append(rows[find_peaks(y_data_to_find, **kwargs)[0]])
    if not any(len(rows) for rows in found):
        return np.array([]), np.array([])
    peak_rows = np.sort(np.concatenate(found))

    return x_data[peak_rows], y_data[peak_rows]


_PEAK_VALUES = ('peak_x', 'peak_y', 'fwhm', 'area', 'centroid')


def calculate_peak_quantification(x_data: Any, y_data: Any, peak_type: str, settings: dict[str, Any]) -> dict[str, Any]:
    """ピーク/谷の位置に加え、FWHM・面積・重心を、行の順に返す。

    行の並び(昇順・降順・ばらばら)によらず同じ値になる。往復するデータは、行きと帰りを別々に測る。
    'overlapped' は隣と重なっているピーク(面積は隣との谷で区切った値で、本当の面積とは少し違う)。
    """
    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)
    parts = []
    for rows in rising_sweeps(x_data):
        part = _quantify_rising_peaks(x_data[rows], y_data[rows], peak_type, settings)
        parts.append({**part, 'row': rows[part['row']]})
    if not parts:
        return {**{key: np.array([]) for key in _PEAK_VALUES}, 'overlapped': np.array([], dtype=bool)}
    result = {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}
    order = np.argsort(result.pop('row'))
    return {key: values[order] for key, values in result.items()}


def _quantify_rising_peaks(x_data: Any, y_data: Any, peak_type: str, settings: dict[str, Any]) -> dict[str, Any]:
    """X の小さい順に並んだデータのピークを測る。'row' は頂点の行番号。

    谷は反転した信号の上で計算するので、面積は谷でも正の値(検出方向への突出量)になる。
    """
    y_signal, kwargs = _peak_detection_signal_and_kwargs(x_data, y_data, peak_type, settings)
    peak_indices, _ = find_peaks(y_signal, **kwargs)

    empty = np.array([])
    if len(peak_indices) == 0:
        return {'row': peak_indices, **{key: empty for key in _PEAK_VALUES}, 'overlapped': empty.astype(bool)}

    measured = measure_peak_areas(x_data, y_signal, peak_indices)
    return {'row': peak_indices, 'peak_x': x_data[peak_indices], 'peak_y': y_data[peak_indices], **measured._asdict()}


def calculate_savgol(x_data: Any, y_data: Any, window_length: int, polyorder: int,
                     deriv: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Savitzky-Golay による平滑化(deriv=0)または微分(deriv=1, 2)。

    微分は dy/dx の大きさになる。X の間隔が不ぞろいなら、窓ごとに実際の X で当てはめる。
    """
    if window_length % 2 == 0:
        raise ValueError("窓幅(window_length)は奇数である必要があります。")
    if polyorder >= window_length:
        raise ValueError("多項式の次数は窓幅より小さくする必要があります。")
    if window_length > len(y_data):
        raise ValueError(f"窓幅({window_length})がデータ点数({len(y_data)})を超えています。")

    order = np.argsort(x_data)
    x_sorted, y_sorted = x_data[order], y_data[order]
    if not is_evenly_spaced(x_sorted):
        return x_sorted, fit_in_windows(x_sorted, y_sorted, window_length, polyorder, deriv)

    diffs = np.diff(x_sorted)
    dx = float(np.median(diffs)) if len(diffs) > 0 and np.median(diffs) > 0 else 1.0
    y_result = savgol_filter(y_sorted, window_length, polyorder, deriv=deriv, delta=dx)
    return x_sorted, y_result


# 線の平滑化(Dataset.smoothing_method)。描画用で元データは変えない。
# どれも X でソートして実データ点のまま返す(CubicSpline と違い点を補間で増やさない)。

def calculate_moving_average_smooth(x_data: Any, y_data: Any, window: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """window は点数。データ点数を超えたら切り詰める。端は端の値を延長する。"""
    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)
    order = np.argsort(x_data)
    x_sorted, y_sorted = x_data[order], y_data[order]

    n = len(y_sorted)
    w = max(1, min(int(window), n)) if n > 0 else 1
    if w <= 1:
        return x_sorted, y_sorted.copy()
    return x_sorted, uniform_filter1d(y_sorted, size=w, mode='nearest')


def calculate_median_smooth(x_data: Any, y_data: Any, window: int = 5) -> tuple[np.ndarray, np.ndarray]:
    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)
    order = np.argsort(x_data)
    x_sorted, y_sorted = x_data[order], y_data[order]

    n = len(y_sorted)
    w = max(1, min(int(window), n)) if n > 0 else 1
    if w <= 1:
        return x_sorted, y_sorted.copy()
    return x_sorted, median_filter(y_sorted, size=w, mode='nearest')


def calculate_gaussian_smooth(x_data: Any, y_data: Any, sigma: float = 2.0) -> tuple[np.ndarray, np.ndarray]:
    """sigma はデータ点のインデックス単位(X の間隔ではない)。"""
    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)
    order = np.argsort(x_data)
    x_sorted, y_sorted = x_data[order], y_data[order]

    if len(y_sorted) < 2 or sigma <= 0:
        return x_sorted, y_sorted.copy()
    return x_sorted, gaussian_filter1d(y_sorted, sigma=float(sigma), mode='nearest')


# ALS の lam がこれより大きいと、重みと足し合わせたときの丸め誤差がベースラインに見えてくる
_LARGE_LAM = 1e9


# ベースライン補正。どの手法も (ソート済みの x, ベースライン, 差し引いた y) を返す。

def _sort_xy_for_baseline(x_data: Any, y_data: Any) -> tuple[np.ndarray, np.ndarray]:
    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)
    order = np.argsort(x_data)
    return x_data[order], y_data[order]


def calculate_baseline_als(x_data: Any, y_data: Any, lam: float = 1e5, p: float = 0.01,
                           niter: int = 10) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Asymmetric Least Squares (Eilers & Boelens 2005)。

    lam が大きいほど滑らか、p が小さいほどピークを避けて下側を通る(目安 0.001〜0.1)。
    """
    if lam <= 0:
        raise ValueError("lam(平滑化パラメータ)は正の値である必要があります。")
    if not (0 < p < 1):
        raise ValueError("p(非対称重み)は0より大きく1より小さい値である必要があります。")
    if niter < 1:
        raise ValueError("反復回数(niter)は1以上である必要があります。")

    x_sorted, y_sorted = _sort_xy_for_baseline(x_data, y_data)
    n_points = len(y_sorted)
    if n_points < 3:
        raise ValueError(f"ALSベースライン補正には少なくとも3点のデータが必要です(現在{n_points}点)。")

    # 2階差分の二乗和へのペナルティ
    diff_matrix = sparse.diags([1, -2, 1], [0, -1, -2], shape=(n_points, n_points - 2))
    penalty = lam * (diff_matrix @ diff_matrix.transpose())

    weights = np.ones(n_points)
    baseline = y_sorted.copy()
    for _ in range(niter):
        weight_matrix = sparse.diags(weights, 0, shape=(n_points, n_points))
        if lam > _LARGE_LAM:
            baseline = _solve_very_smooth(weight_matrix, diff_matrix, weights * y_sorted, lam)
        else:
            baseline = spsolve((weight_matrix + penalty).tocsc(), weights * y_sorted)
        weights = p * (y_sorted > baseline) + (1 - p) * (y_sorted <= baseline)

    return x_sorted, baseline, y_sorted - baseline


def _solve_very_smooth(weights: Any, differences: Any, target: np.ndarray, lam: float) -> np.ndarray:
    """(W + lam·D·Dᵀ) z = target を、v = lam·Dᵀz も未知数にして解く。lam を行列に掛けないので桁落ちしない。"""
    n = len(target)
    system = sparse.bmat([[weights, differences], [differences.T, -sparse.identity(n - 2) / lam]]).tocsc()
    # z と v を交互に並べると帯行列になり、並べ替えなしで速く解ける
    order = np.argsort(np.concatenate([np.arange(n), np.arange(n - 2) + 1.5]))
    solution = np.empty(2 * n - 2)
    solution[order] = spsolve(system[order][:, order], np.concatenate([target, np.zeros(n - 2)])[order],
                              permc_spec='NATURAL')
    return solution[:n]


def suggest_als_smoothness(n_points: int) -> float:
    """lam の既定値。差分は点ごとに取るので、同じ形を細かく測るほど、点数の4乗で大きくしないとピークまで削る。"""
    return float(f"{1e5 * max(1.0, n_points / 200) ** 4:.2g}")


def calculate_baseline_polynomial(x_data: Any, y_data: Any, degree: int = 3,
                                  iterations: int = 10) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """反復多項式フィット(Lieber & Mahadevan-Jansen 2003 の ModPoly)。

    フィット曲線を上回る点をフィット値で置き換えて再フィットし、ピークを少しずつ削る。
    """
    if degree < 0:
        raise ValueError("多項式の次数は0以上である必要があります。")
    if iterations < 1:
        raise ValueError("反復回数(iterations)は1以上である必要があります。")

    x_sorted, y_sorted = _sort_xy_for_baseline(x_data, y_data)
    if degree >= len(y_sorted):
        raise ValueError(f"多項式の次数({degree})がデータ点数({len(y_sorted)})以上です。")

    work_y = y_sorted.copy()
    baseline = work_y
    for _ in range(iterations):
        coeffs = np.polyfit(x_sorted, work_y, degree)
        baseline = np.polyval(coeffs, x_sorted)
        work_y = np.minimum(work_y, baseline)

    return x_sorted, baseline, y_sorted - baseline


def calculate_baseline_rubberband(x_data: Any, y_data: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ラバーバンド法。下側凸包の頂点を区分線形でつないだものをベースラインにする。"""
    x_sorted, y_sorted = _sort_xy_for_baseline(x_data, y_data)
    n_points = len(x_sorted)
    if n_points < 3:
        raise ValueError(f"ラバーバンド法には少なくとも3点のデータが必要です(現在{n_points}点)。")

    # Andrew の monotone chain の下側だけ
    hull_indices: list[int] = []
    for i in range(n_points):
        while len(hull_indices) >= 2:
            o, a = hull_indices[-2], hull_indices[-1]
            cross = ((x_sorted[a] - x_sorted[o]) * (y_sorted[i] - y_sorted[o])
                     - (y_sorted[a] - y_sorted[o]) * (x_sorted[i] - x_sorted[o]))
            if cross <= 0:
                hull_indices.pop()
            else:
                break
        hull_indices.append(i)

    x_hull = x_sorted[hull_indices]
    y_hull = y_sorted[hull_indices]
    baseline = np.interp(x_sorted, x_hull, y_hull)

    return x_sorted, baseline, y_sorted - baseline


def calculate_baseline_manual(x_data: Any, y_data: Any, anchor_x: Any,
                              method: str = "linear") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """指定した X 位置でデータを補間した点を、線形("linear")か 3 次スプライン("spline")で結ぶ。"""
    if method not in ("linear", "spline"):
        raise ValueError(f"未知の補間方法です: {method}")

    x_sorted, y_sorted = _sort_xy_for_baseline(x_data, y_data)

    anchor_x = np.unique(np.asarray(anchor_x, dtype=float))
    if len(anchor_x) < 2:
        raise ValueError("アンカー点は重複しない値で2点以上指定してください。")
    if method == "spline" and len(anchor_x) < 3:
        raise ValueError("スプライン補間には3点以上のアンカー点が必要です。")

    x_min, x_max = x_sorted[0], x_sorted[-1]
    if anchor_x[0] < x_min or anchor_x[-1] > x_max:
        raise ValueError(
            f"アンカー点はデータのX範囲({x_min:.6g} 〜 {x_max:.6g})内で指定してください。"
        )

    anchor_y = np.interp(anchor_x, x_sorted, y_sorted)

    if method == "linear":
        baseline = np.interp(x_sorted, anchor_x, anchor_y)
    else:
        baseline = CubicSpline(anchor_x, anchor_y)(x_sorted)

    return x_sorted, baseline, y_sorted - baseline


def calculate_confidence_band(x_eval: Any, fit_func: Callable[..., Any], popt: Any, pcov: Any, residuals: Any,
                              confidence: float = 0.95, band_type: str = "confidence", x_data: Any = None,
                              sigma: Any = None, absolute_sigma: bool = True,
                              outlier_cutoff: float | None = None) -> dict[str, Any]:
    """非線形回帰の信頼帯・予測帯をデルタ法(線形化)で近似する。

    各点で J(x) @ pcov @ J(x).T を分散とする。予測帯はさらに1点のばらつきを足す。重み付きのフィットでは
    x_data と sigma(フィットに使った点)を渡すと、ばらつきを近くの点の誤差から決める。
    outlier_cutoff(外れ値とみなした大きさ)があれば、外れ値を除いたばらつきを使う。
    固定パラメータは pcov の行と列が 0 なので不確かさに寄与しない。
    """
    if band_type not in ("confidence", "prediction"):
        raise ValueError(f"未知のband_typeです: {band_type}")
    if not (0.0 < confidence < 1.0):
        raise ValueError("confidence(信頼水準)は0より大きく1より小さい値である必要があります。")

    x_eval = np.asarray(x_eval, dtype=float)
    popt = np.asarray(popt, dtype=float)
    pcov = np.asarray(pcov, dtype=float)
    residuals = np.asarray(residuals, dtype=float)

    free = np.diag(pcov) != 0
    n_params = int(free.sum())
    n_data = len(residuals)
    dof = n_data - n_params
    quantile = 1.0 - (1.0 - confidence) / 2.0
    if sigma is not None and absolute_sigma:
        # ばらつきの大きさを残差から見積もっていないので、t 分布にはならない
        t_value = ndtri(quantile)
    elif dof < 1:
        raise ValueError(
            f"自由度(データ点数{n_data} - パラメータ数{n_params})が1未満のため、"
            "信頼帯・予測帯を計算できません。"
        )
    else:
        t_value = stdtrit(dof, quantile)

    y_center = fit_func(x_eval, *popt)
    errors = np.sqrt(np.abs(np.diag(pcov)))
    jacobian = np.zeros((len(x_eval), len(popt)))
    for i in np.flatnonzero(free):
        # 刻みは係数の大きさと誤差に比例させ、単位に左右されないようにする
        step = max(1e-6 * abs(popt[i]), 1e-4 * errors[i] if np.isfinite(errors[i]) else 0.0) or 1e-6
        popt_plus, popt_minus = popt.copy(), popt.copy()
        popt_plus[i] += step
        popt_minus[i] -= step
        jacobian[:, i] = (fit_func(x_eval, *popt_plus) - fit_func(x_eval, *popt_minus)) / (popt_plus[i] - popt_minus[i])

    # diag(J @ pcov @ J.T) だけを求める
    var_yhat = np.einsum('ij,jk,ik->i', jacobian, pcov, jacobian)
    # 数値誤差でわずかに負になることがある
    variance = np.clip(var_yhat, 0.0, None)

    if band_type == "prediction":
        if sigma is not None and absolute_sigma:
            scatter = 1.0
        elif outlier_cutoff is not None:
            scatter = (outlier_cutoff / CUTOFF_IN_SPREADS) ** 2
        else:
            scatter = np.sum((residuals / (1.0 if sigma is None else sigma)) ** 2) / dof
        if sigma is not None:
            places, index = np.unique(np.asarray(x_data, dtype=float), return_inverse=True)
            scatter = scatter * np.interp(x_eval, places, np.bincount(index, np.square(sigma)) / np.bincount(index))
        variance = variance + scatter

    margin = t_value * np.sqrt(variance)

    return {
        'y_center': y_center,
        'y_lower': y_center - margin,
        'y_upper': y_center + margin,
        'confidence': confidence,
        'band_type': band_type,
    }


def calculate_resample_to_grid(x_data: Any, y_data: Any, target_x: Any, method: str = "linear",
                               extrapolate: bool = False) -> np.ndarray:
    """(x_data, y_data) を target_x の格子に補間する。

    extrapolate=False(既定)は元の X の範囲外を NaN にする。True のとき "linear" は両端の傾きで
    外挿する(np.interp は端の値で止めるだけで外挿しない)。
    """
    if method not in ("linear", "cubic"):
        raise ValueError(f"未知の補間方法です: {method}")

    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)
    target_x = np.asarray(target_x, dtype=float)

    nan_mask = np.isnan(x_data) | np.isnan(y_data)
    if nan_mask.any():
        x_data, y_data = x_data[~nan_mask], y_data[~nan_mask]

    if len(x_data) == 0:
        raise ValueError("有効なデータ点がありません(すべて欠損値です)。リサンプリングできません。")

    order = np.argsort(x_data)
    x_sorted, y_sorted = x_data[order], y_data[order]
    # 補間は X が厳密に単調増加であることを要求するので、同じ X は最後の値を残してまとめる。
    # np.unique は最初の出現を返すので、反転してから除く。
    x_rev, y_rev = x_sorted[::-1], y_sorted[::-1]
    x_sorted, rev_unique_indices = np.unique(x_rev, return_index=True)
    y_sorted = y_rev[rev_unique_indices]

    n_points = len(x_sorted)
    if method == "linear" and n_points < 2:
        raise ValueError(f"線形補間には少なくとも2点のデータが必要です(現在{n_points}点)。")
    if method == "cubic" and n_points < 4:
        raise ValueError(f"3次スプライン補間には少なくとも4点のデータが必要です(現在{n_points}点)。")

    x_min, x_max = x_sorted[0], x_sorted[-1]

    if method == "linear":
        if extrapolate:
            # np.interp は範囲外を端の値で止めるだけなので、両端の傾きで外挿する
            result = np.interp(target_x, x_sorted, y_sorted)
            below = target_x < x_min
            if below.any():
                slope = (y_sorted[1] - y_sorted[0]) / (x_sorted[1] - x_sorted[0])
                result[below] = y_sorted[0] + slope * (target_x[below] - x_min)
            above = target_x > x_max
            if above.any():
                slope = (y_sorted[-1] - y_sorted[-2]) / (x_sorted[-1] - x_sorted[-2])
                result[above] = y_sorted[-1] + slope * (target_x[above] - x_max)
        else:
            result = np.interp(target_x, x_sorted, y_sorted)
            out_of_range = (target_x < x_min) | (target_x > x_max)
            result = result.astype(float)
            result[out_of_range] = np.nan
    else:
        spline = CubicSpline(x_sorted, y_sorted, extrapolate=extrapolate)
        result = spline(target_x)
        if not extrapolate:
            out_of_range = (target_x < x_min) | (target_x > x_max)
            result = np.asarray(result, dtype=float)
            result[out_of_range] = np.nan

    return result


def calculate_average_duplicate_x(x_data: Any, y_data: Any) -> dict[str, Any]:
    """同じ X の行の Y を平均する。重複の「除去」は index ラベルが要るので呼び出し側で行う。"""
    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)

    nan_mask = np.isnan(x_data) | np.isnan(y_data)
    if nan_mask.any():
        x_data, y_data = x_data[~nan_mask], y_data[~nan_mask]

    if len(x_data) == 0:
        raise ValueError("有効なデータ点がありません(すべて欠損値です)。")

    order = np.argsort(x_data, kind='stable')
    x_sorted, y_sorted = x_data[order], y_data[order]

    unique_x, inverse, counts = np.unique(x_sorted, return_inverse=True, return_counts=True)
    # NumPy の版によって inverse の形が (N,) か (N, 1) になる
    inverse = np.asarray(inverse).reshape(-1)
    sums = np.zeros(len(unique_x))
    np.add.at(sums, inverse, y_sorted)
    y_averaged = sums / counts

    return {
        'x_used': unique_x,
        'y_averaged': y_averaged,
        'group_sizes': counts,
        'n_duplicate_groups': int(np.sum(counts > 1)),
        'n_points_in': len(x_sorted),
        'n_points_out': len(unique_x),
    }


# 外れ値の検出。マスクへの適用は利用者が選ぶので、ここでは検出だけ。
# is_outlier は入力と同じ長さと並び(NaN は False)。visible_df.index[is_outlier] でそのまま引けるように。

def sample_standard_deviation(values: Any) -> float:
    """標本標準偏差(n−1 で割る)。有効な値が 2 未満なら NaN。

    アプリ内の「標準偏差」はすべてこれで計算する。場所によって n と n−1 が混ざると同じデータで値が違って見える。
    """
    arr = np.asarray(values, dtype=float)
    arr = arr[~np.isnan(arr)]
    if arr.size < 2:
        return float('nan')
    return float(np.std(arr, ddof=1))


def calculate_zscore_outliers(y_data: Any, threshold: float = 3.0) -> dict[str, Any]:
    if threshold <= 0:
        raise ValueError("しきい値は正の値である必要があります。")

    y = np.asarray(y_data, dtype=float)
    is_outlier = np.zeros(len(y), dtype=bool)
    z_scores = np.full(len(y), np.nan)
    valid = ~np.isnan(y)

    if valid.sum() >= 2:
        mean = np.mean(y[valid])
        std = sample_standard_deviation(y[valid])
        if std > 0:
            z_scores[valid] = (y[valid] - mean) / std
            is_outlier[valid] = np.abs(z_scores[valid]) > threshold

    return {
        'is_outlier': is_outlier,
        'z_scores': z_scores,
        'threshold': threshold,
        'n_outliers': int(np.sum(is_outlier)),
    }


def calculate_iqr_outliers(y_data: Any, multiplier: float = 1.5) -> dict[str, Any]:
    """[Q1 - multiplier*IQR, Q3 + multiplier*IQR] の外を外れ値とする。"""
    if multiplier <= 0:
        raise ValueError("係数は正の値である必要があります。")

    y = np.asarray(y_data, dtype=float)
    is_outlier = np.zeros(len(y), dtype=bool)
    valid = ~np.isnan(y)
    lower_bound = upper_bound = None

    if valid.sum() >= 4:
        q1, q3 = np.percentile(y[valid], [25, 75])
        iqr = q3 - q1
        lower_bound = float(q1 - multiplier * iqr)
        upper_bound = float(q3 + multiplier * iqr)
        is_outlier[valid] = (y[valid] < lower_bound) | (y[valid] > upper_bound)

    return {
        'is_outlier': is_outlier,
        'lower_bound': lower_bound,
        'upper_bound': upper_bound,
        'multiplier': multiplier,
        'n_outliers': int(np.sum(is_outlier)),
    }


def calculate_lttb_downsample(x_data: Any, y_data: Any, n_out: int) -> np.ndarray:
    """Largest-Triangle-Three-Buckets(Steinarsson 2013)による表示用の間引き。

    x_data はソート済みであること。選んだ点のインデックス(先頭と末尾を含む昇順)を返すので、
    同じインデックスを誤差などほかの配列にも使える。n_out 以下なら間引かない。
    """
    n = len(x_data)
    if n_out < 3 or n <= n_out:
        return np.arange(n)

    x_data = np.asarray(x_data, dtype=float)
    y_data = np.asarray(y_data, dtype=float)

    selected = np.empty(n_out, dtype=np.int64)
    selected[0] = 0
    selected[-1] = n - 1

    bucket_edges = np.linspace(1, n - 1, n_out - 1).astype(np.int64)
    a = 0
    for i in range(n_out - 2):
        bucket_start, bucket_end = bucket_edges[i], bucket_edges[i + 1]
        if bucket_end <= bucket_start:
            bucket_end = bucket_start + 1
        next_start = bucket_end
        next_end = bucket_edges[i + 2] if i + 2 < len(bucket_edges) else n
        if next_end <= next_start:
            next_end = min(next_start + 1, n)
        avg_x = np.mean(x_data[next_start:next_end])
        avg_y = np.mean(y_data[next_start:next_end])

        cand_x = x_data[bucket_start:bucket_end]
        cand_y = y_data[bucket_start:bucket_end]
        ax_, ay_ = x_data[a], y_data[a]
        areas = np.abs(
            (ax_ - avg_x) * (cand_y - ay_) - (ax_ - cand_x) * (avg_y - ay_)
        )
        best_local = np.argmax(areas)
        chosen = bucket_start + best_local
        selected[i + 1] = chosen
        a = chosen

    return selected


def calculate_histogram(data: Any, bins: Any = 'auto', density: bool = False) -> dict[str, Any]:
    """ビン中心と度数(density=True なら確率密度)を返す。"""
    data = np.asarray(data, dtype=float)
    data = data[~np.isnan(data)]
    if len(data) == 0:
        raise ValueError("有効なデータ点がありません(すべて欠損値です)。")
    counts, bin_edges = np.histogram(data, bins=bins, density=density)
    bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2
    return {
        'bin_centers': bin_centers,
        'bin_edges': bin_edges,
        'counts': counts,
        'n_points_used': len(data),
    }


def calculate_kde(data: Any, n_points: int = 200, bw_method: Any = None) -> dict[str, Any]:
    data = np.asarray(data, dtype=float)
    data = data[~np.isnan(data)]
    if len(data) < 2:
        raise ValueError("カーネル密度推定には少なくとも2点の有効なデータが必要です。")
    try:
        kde = gaussian_kde(data, bw_method=bw_method)
        x_grid = np.linspace(data.min(), data.max(), n_points)
        density = kde(x_grid)
    except np.linalg.LinAlgError:
        raise ValueError("データにばらつきが無いため、カーネル密度推定を計算できません。") from None
    return {'x_grid': x_grid, 'density': density, 'n_points_used': len(data)}


def calculate_error_propagation(operation: str, value_a: Any, error_a: Any, value_b: Any, error_b: Any) -> np.ndarray:
    """独立な誤差を仮定した誤差伝播。

    除算は、分子がゼロのときに NaN にならないよう、比ではなく分母で割る形の式にしている。
    """
    a = np.asarray(value_a, dtype=float)
    ea = np.asarray(error_a, dtype=float)
    b = np.asarray(value_b, dtype=float)
    eb = np.asarray(error_b, dtype=float)

    if operation in ("A - B", "B - A", "A + B"):
        return np.sqrt(ea ** 2 + eb ** 2)
    if operation == "A × B":
        return np.sqrt((ea * b) ** 2 + (eb * a) ** 2)
    with np.errstate(divide='ignore', invalid='ignore'):
        if operation == "A ÷ B":
            return np.sqrt((ea / b) ** 2 + (a * eb / b ** 2) ** 2)
        else:
            return np.sqrt((eb / a) ** 2 + (b * ea / a ** 2) ** 2)


# 共通グリッドの点数の上限(大きいデータでフリーズしないため)
_XCORR_MAX_GRID_POINTS = 20000
# 重なった部分の二乗和(全体を 1 とする)がこれ以下なら、平らで比べられない
_FLAT_OVERLAP = 1e-9


def calculate_cross_correlation_alignment(x_a: Any, y_a: Any, x_b: Any, y_b: Any) -> dict[str, float]:
    """B を A に重ねるための X のシフト量(x_b + shift)を相互相関のピークから求める。

    両者の範囲全体を覆う等間隔グリッドに補間し、重なった部分どうしを比べる。X が往復するデータは、
    行きは行きと、帰りは帰りと比べ、全部にいちばん合うずれを1つ求める。
    """
    x_a = np.asarray(x_a, dtype=float)
    y_a = np.asarray(y_a, dtype=float)
    x_b = np.asarray(x_b, dtype=float)
    y_b = np.asarray(y_b, dtype=float)

    valid_a = ~(np.isnan(x_a) | np.isnan(y_a))
    valid_b = ~(np.isnan(x_b) | np.isnan(y_b))
    x_a, y_a = x_a[valid_a], y_a[valid_a]
    x_b, y_b = x_b[valid_b], y_b[valid_b]
    if len(x_a) < 2 or len(x_b) < 2:
        raise ValueError("有効なデータ点が不足しています(それぞれ最低2点必要です)。")

    pairs = _matching_sweeps(x_a, x_b)
    candidates = [s for a, b in pairs for s in (np.median(np.diff(x_a[a])), np.median(np.diff(x_b[b]))) if s and s > 0]
    if not candidates:
        raise ValueError("X間隔を推定できません(Xの値が一定、または重複しています)。")
    step = min(candidates)

    lo = min(x_a.min(), x_b.min())
    hi = max(x_a.max(), x_b.max())
    n_points = int(np.ceil((hi - lo) / step)) + 1
    if n_points > _XCORR_MAX_GRID_POINTS:
        step = (hi - lo) / _XCORR_MAX_GRID_POINTS
        n_points = _XCORR_MAX_GRID_POINTS + 1
    grid = np.linspace(lo, hi, n_points)
    step = float(grid[1] - grid[0])

    match, covered = _match_of_all_sweeps([(_centered_on_grid(grid, x_a[a], y_a[a]), _centered_on_grid(grid, x_b[b], y_b[b]))
                                           for a, b in pairs])
    # 場所は、信号の大部分が重なる所から選ぶ。covered は端の重なり方でも変わるので、頂点の位置は一致の度合いだけで決める
    best = int(np.argmax(match * covered))
    while 0 < best < len(match) - 1 and match[best] < max(match[best - 1], match[best + 1]):
        best += 1 if match[best + 1] > match[best - 1] else -1
    lags = correlation_lags(n_points, n_points, mode='full')
    shift = float((lags[best] + _top_between_samples(match, best)) * step)

    return {'shift': shift, 'grid_step': step, 'correlation_peak': float(match[best])}


def _matching_sweeps(x_a: np.ndarray, x_b: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    """比べる区間の組(行番号)。往復するデータは、X の進む向きが同じものどうしを、順に組にする。"""
    sweeps_a, sweeps_b = rising_sweeps(x_a), rising_sweeps(x_b)
    if len(sweeps_a) < 2 and len(sweeps_b) < 2:
        return [(np.argsort(x_a), np.argsort(x_b))]
    pairs = [pair for ascending in (True, False)
             for pair in zip(*([rows for rows in sweeps if (rows[0] <= rows[-1]) == ascending]
                               for sweeps in (sweeps_a, sweeps_b)))]
    return pairs or [(sweeps_a[0], sweeps_b[0])]


def _match_of_all_sweeps(pairs: list[Any]) -> tuple[np.ndarray, np.ndarray]:
    """区間の組ごとの一致の度合いと割合を、信号の大きさで重み付けして平均する。"""
    weights = [size_a * size_b for (_a, _in_a, size_a), (_b, _in_b, size_b) in pairs]
    if sum(weights) == 0:
        raise ValueError("Y の値が一定なので、位置を合わせられません。")
    total: Any = 0.0
    for ((a, in_a, _size_a), (b, in_b, _size_b)), weight in zip(pairs, weights):
        if weight > 0:
            total = total + weight / sum(weights) * np.array(_match_at_each_lag(a, in_a, b, in_b))
    return total[0], total[1]


def _centered_on_grid(grid: np.ndarray, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """(範囲内の平均を引き、範囲外を 0 にした信号, 範囲内なら 1 の印, 信号の元の大きさ)。二乗和は 1 にそろえる。"""
    inside = ((grid >= x[0]) & (grid <= x[-1])).astype(float)
    signal = np.interp(grid, x, y)
    signal = (signal - signal[inside > 0].mean()) * inside
    size = float(np.sqrt(np.sum(signal ** 2)))
    return signal / (size or 1.0), inside, size


def _match_at_each_lag(a: np.ndarray, in_a: np.ndarray, b: np.ndarray,
                       in_b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """ずらした量ごとの (重なった部分だけの相関係数, そこへ入る信号の割合)。

    重なった部分ごとに平均を引くので、かさ上げや測定範囲の違いに左右されない。割合も見ないと、端の少しだけ
    重なった所の似た形を選んでしまう。
    """
    def slide(p: np.ndarray, q: np.ndarray) -> np.ndarray:
        return correlate(p, q, mode='full', method='fft')

    count = np.maximum(np.round(slide(in_a, in_b)), 1)
    sum_a, sum_b = slide(a, in_b), slide(in_a, b)
    shared = slide(a, b) - sum_a * sum_b / count
    spread_a = np.maximum(slide(a * a, in_b) - sum_a ** 2 / count, 0)
    spread_b = np.maximum(slide(in_a, b * b) - sum_b ** 2 / count, 0)
    # どちらかがほぼ平らな所では、FFT の丸め誤差どうしの比になる
    usable = np.minimum(spread_a, spread_b) > _FLAT_OVERLAP
    both = np.where(usable, spread_a * spread_b, 1.0)
    return np.where(usable, shared / np.sqrt(both), 0.0), np.sqrt(np.maximum(spread_a, spread_b))


def _top_between_samples(values: np.ndarray, top: int) -> float:
    """最大の点と両隣を通る放物線の頂点が、最大の点から何点ずれているか。"""
    if not 0 < top < len(values) - 1:
        return 0.0
    left, middle, right = values[top - 1:top + 2]
    bend = left - 2 * middle + right
    return float(0.5 * (left - right) / bend) if bend < 0 else 0.0


def assign_peak_label_levels(peak_x_values: Any, x_axis_span: float, proximity_ratio: float = 0.05,
                             max_levels: int = 4) -> list[int]:
    """X が近いピークのラベルに互い違いの段番号を割り当てる(ずらす量は呼び出し側で決める)。"""
    peak_x_values = list(peak_x_values)
    if x_axis_span <= 0 or not peak_x_values:
        return [0] * len(peak_x_values)

    threshold = x_axis_span * proximity_ratio
    levels = []
    prev_x = None
    current_level = 0
    for x in peak_x_values:
        if prev_x is not None and abs(x - prev_x) < threshold:
            current_level = (current_level + 1) % max_levels
        else:
            current_level = 0
        levels.append(current_level)
        prev_x = x
    return levels


def split_dataframe_by_column(df: Any, split_col: str) -> dict[str, Any]:
    """区分列の値ごとに DataFrame を分ける(long 形式のデータ)。

    グループはファイル中の初出順(測定順などの並びに意味があることが多い)。
    区分列が NaN の行は除き、その数を n_dropped で返す。各グループの index は 0 から振り直す。
    """
    if split_col not in df.columns:
        raise ValueError(f"列 '{split_col}' がデータに存在しません。")

    values = df[split_col]
    keep = values.notna()
    n_dropped = int((~keep).sum())
    filtered = df[keep]

    groups = []
    for label, sub_df in filtered.groupby(split_col, sort=False, observed=True):
        groups.append((_format_group_label(label), sub_df.reset_index(drop=True)))

    return {'groups': groups, 'n_dropped': n_dropped, 'n_groups': len(groups)}


def _format_group_label(value: Any) -> str:
    """numpy のスカラは str() すると 'np.float64(1.5)' になるので、Python の型にしてから文字列にする。"""
    if hasattr(value, 'item'):
        try:
            value = value.item()
        except (ValueError, TypeError):
            pass
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)
