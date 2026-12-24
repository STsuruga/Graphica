"""組み込みの非線形のフィットの出発点を、データから決める。

形を決める係数(中心・幅・率など)の候補をデータから作り、高さや底のように1次で入る係数は直接解いて、
よく合う順に並べる。乱数は使わないので、同じデータなら毎回同じになる。
"""
import ast
import itertools
from typing import Any, Callable, Iterable, Sequence

import numpy as np
from scipy.optimize import least_squares

# 候補の多い2成分指数で、候補を比べる点の数の上限。ピークで間引くと、細いピークが消える
_MAX_POINTS = 400
# 率の候補の細かさ(X の範囲の中で 0.1〜300 回ぶん減る)
_RATE_STEPS = np.geomspace(0.1, 300, 14)

Starts = list[list[float]]


def _sorted_by_x(x: Any, y: Any) -> tuple[np.ndarray, np.ndarray]:
    order = np.argsort(x, kind='stable')
    return np.asarray(x, dtype=float)[order], np.asarray(y, dtype=float)[order]


def _ranked(x: Any, y: Any, shapes: Iterable[Any], columns: Callable[..., Sequence[Any]],
            assemble: Callable[..., Sequence[float]]) -> Starts:
    """shapes の候補ごとに columns(x, shape) に掛かる係数を直接解き、assemble(shape, 係数) をよく合う順に返す。"""
    found = []
    for index, shape in enumerate(shapes):
        with np.errstate(all='ignore'):
            matrix = np.column_stack([np.broadcast_to(column, x.shape) for column in columns(x, shape)])
            if not np.isfinite(matrix).all():
                continue
            coefficients = np.linalg.lstsq(matrix, y, rcond=None)[0]
            misfit = float(np.sum((y - matrix @ coefficients) ** 2))
            params = [float(value) for value in assemble(shape, coefficients)]
        if np.isfinite(misfit) and np.isfinite(params).all():
            found.append((misfit, index, params))
    return [params for _misfit, _index, params in sorted(found)]


def _span(x: Any) -> float:
    return float(x[-1] - x[0]) or 1.0


def _crossing(x: Any, y: Any, start: float, end: float, fraction: float) -> float:
    """start から end へ移る途中で、fraction の高さを最初に過ぎる X。"""
    level = start + (end - start) * fraction
    passed = np.flatnonzero(y > level if end > start else y < level)
    return float(x[passed[0]]) if len(passed) else float(np.mean(x))


# --- ピーク ---

def _peak_shapes(x: Any, y: Any) -> list[tuple[float, float]]:
    """(中心, 半値全幅)。上向きと下向きの両方を候補にする。"""
    shapes = []
    for signed in (y, -y):
        top, bottom = signed.max(), signed.min()
        height = float(top - bottom)
        center = float(x[np.argmax(signed)])
        above = x[signed >= bottom + height / 2]
        widths = [float(above[-1] - above[0]), _span(x) / 4 * 2.355]
        if height > 0:
            # 1点だけ飛び出たノイズに左右されない幅(面積÷高さ)
            area = float(np.sum((signed[1:] + signed[:-1]) / 2 * np.diff(x)) - (np.median(signed)) * (x[-1] - x[0]))
            widths.append(abs(area) / height)
        shapes += [(center, width or _span(x) / 4) for width in widths]
    return shapes


def peak_starts(x: Any, y: Any, unit_peak: Callable[..., Any], assemble: Callable[..., Sequence[float]]) -> Starts:
    """unit_peak(x, 中心, 半値全幅) は高さの係数が 1 で底が 0 の形、assemble(高さの係数, 中心, 半値全幅, 底) は係数の並び。"""
    x, y = _sorted_by_x(x, y)
    return _ranked(x, y, _peak_shapes(x, y), lambda x, s: (unit_peak(x, *s), 1.0),
                   lambda s, k: assemble(k[0], *s, k[1]))


# --- 指数とべき乗 ---

def _log_slope(t: Any, y: Any) -> list[float]:
    """log|y| の傾き。ノイズで符号の変わる小さい値は使わない。"""
    side = y if abs(y.max()) >= abs(y.min()) else -y
    used = side > 0.05 * side.max()
    if side.max() <= 0 or used.sum() < 2 or np.ptp(t[used]) == 0:
        return []
    # log を取ると小さい値のノイズが広がるので、その分だけ軽くする
    return [float(np.polyfit(t[used], np.log(side[used]), 1, w=side[used])[0])]


def _rates(x: Any) -> list[float]:
    steps = [float(step) / _span(x) for step in _RATE_STEPS]
    return [-step for step in steps] + steps


def _decay(x: Any, rate: float) -> tuple[Any, float]:
    """範囲の中の最大が 1 の exp(rate * x) と、式の係数に戻すときの倍率。"""
    reference = float(x[-1] if rate > 0 else x[0])
    return np.exp(rate * (x - reference)), float(np.exp(-rate * reference))


def exponential_starts(x: Any, y: Any) -> Starts:
    x, y = _sorted_by_x(x, y)
    return _ranked(x, y, _log_slope(x, y) + _rates(x), lambda x, rate: (_decay(x, rate)[0],),
                   lambda rate, k: (k[0] * _decay(x, rate)[1], rate))


def _solve_two_rates(x: Any, y: Any, rates: Sequence[float]) -> tuple[float, list[float]] | None:
    """高さと底を毎回直接解き、率だけを動かして最小を探す。5つを同時に動かすと、率が 0 をまたぐ細長い谷で止まらない。"""
    def solve(pair: Any) -> tuple[np.ndarray, np.ndarray]:
        matrix = np.column_stack([_decay(x, pair[0])[0], _decay(x, pair[1])[0], np.ones_like(x)])
        heights = np.linalg.lstsq(matrix, y, rcond=None)[0]
        return heights, matrix @ heights - y

    with np.errstate(all='ignore'):
        try:
            found = least_squares(lambda pair: solve(pair)[1], rates, x_scale='jac',
                                  ftol=1e-12, xtol=1e-12, gtol=1e-12, max_nfev=60)
        except (ValueError, np.linalg.LinAlgError):
            return None
        first, second = sorted((float(rate) for rate in found.x), reverse=True)
        heights = solve((first, second))[0]
        params = [heights[0] * _decay(x, first)[1], first, heights[1] * _decay(x, second)[1], second, heights[2]]
    return (float(found.cost), [float(value) for value in params]) if np.isfinite(params).all() else None


def two_exponential_starts(x: Any, y: Any) -> Starts:
    x, y = _sorted_by_x(x, y)
    all_x, all_y = x, y
    if len(x) > _MAX_POINTS:
        kept = np.linspace(0, len(x) - 1, _MAX_POINTS).round().astype(int)
        x, y = x[kept], y[kept]
    rates = _rates(x)
    pairs = [(first, second) for first in rates for second in rates if first > second]
    ranked = _ranked(x, y, pairs, lambda x, s: (_decay(x, s[0])[0], _decay(x, s[1])[0], 1.0),
                     lambda s, k: (k[0] * _decay(x, s[0])[1], s[0], k[1] * _decay(x, s[1])[1], s[1], k[2]))
    # 順位の近い候補は率もほとんど同じなので、離れたものだけを残す
    different: Starts = []
    for start in ranked:
        if all(max(_steps_apart(start[1], other[1]), _steps_apart(start[3], other[3])) > 1.5 for other in different):
            different.append(start)
    solved = [answer for start in different[:4] if (answer := _solve_two_rates(all_x, all_y, (start[1], start[3])))]
    return [params for _cost, params in sorted(solved)] + different


def _steps_apart(rate: float, other: float) -> float:
    if rate * other <= 0:
        return np.inf
    return abs(float(np.log(rate / other))) / float(np.log(_RATE_STEPS[1] / _RATE_STEPS[0]))


def power_starts(x: Any, y: Any) -> Starts:
    x, y = _sorted_by_x(x, y)
    exponents = _log_slope(np.log(x), y) + [-3.0, -2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0, 3.0]
    return _ranked(x, y, exponents, lambda x, b: (np.power(x, b),), lambda b, k: (k[0], b))


# --- S 字と飽和 ---

def _transitions(x: Any, y: Any, start: float, end: float) -> list[tuple[float, float]]:
    """(中点, 傾きの幅)。幅は、1 / (1 + exp(-(x - 中点) / 幅)) の 25% から 75% までの 2.2 倍ぶん。"""
    middle = _crossing(x, y, start, end, 0.5)
    measured = abs(_crossing(x, y, start, end, 0.75) - _crossing(x, y, start, end, 0.25)) / 2.197
    widths = [measured] if measured > 0 else []
    return [(center, width) for center in (middle, float(np.mean(x)))
            for width in widths + [_span(x) * ratio for ratio in (0.01, 0.03, 0.1, 0.3)]]


def _step(x: Any, center: float, width: float) -> Any:
    return 1 / (1 + np.exp(-np.clip((x - center) / width, -500, 500)))


def sigmoid_starts(x: Any, y: Any) -> Starts:
    x, y = _sorted_by_x(x, y)
    height = float(y.max() if abs(y.max()) >= abs(y.min()) else y.min())
    rising = abs(y[-1]) >= abs(y[0])
    # 下がる形では、0 から高さまで過ぎる場所を後ろから探す
    seen_x, seen_y = (x, y) if rising else (x[::-1], y[::-1])
    shapes = [(center, width if rising else -width) for center, width in _transitions(seen_x, seen_y, 0.0, height)]
    return _ranked(x, y, shapes, lambda x, s: (_step(x, *s),), lambda s, k: (k[0], 1 / s[1], s[0]))


def boltzmann_starts(x: Any, y: Any) -> Starts:
    x, y = _sorted_by_x(x, y)
    ends = max(1, len(y) // 20)
    shapes = _transitions(x, y, float(np.mean(y[:ends])), float(np.mean(y[-ends:])))
    return _ranked(x, y, shapes, lambda x, s: (1 - _step(x, *s), _step(x, *s)), lambda s, k: (k[0], k[1], *s))


def hill_starts(x: Any, y: Any) -> Starts:
    x, y = _sorted_by_x(x, y)
    positive = x[x > 0]
    if not len(positive):
        return []
    halves = [float(np.median(positive)), _crossing(x, y, 0.0, float(y.max()), 0.5), float(positive[-1])]
    shapes = [(half, power) for half in halves if half > 0 for power in (0.5, 1.0, 2.0, 4.0)]
    return _ranked(x, y, shapes, lambda x, s: (x ** s[1] / (s[0] ** s[1] + x ** s[1]),),
                   lambda s, k: (k[0], *s))


# --- 自由な式 ---

# 候補の数と、候補を比べる点の数の上限(時間ではなく数で切り、どの PC でも同じ結果にする)
_MAX_SHAPES = 1500
_MAX_FORMULA_POINTS = 300


def _degree(node: ast.AST, names: set[str]) -> float:
    """names について何次か。1次より上と、関数の中に入っているものは inf。"""
    if isinstance(node, ast.Name):
        return 1 if node.id in names else 0
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _degree(node.operand, names)
    if isinstance(node, ast.BinOp):
        left, right = _degree(node.left, names), _degree(node.right, names)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            return max(left, right)
        if isinstance(node.op, ast.Mult) and left + right <= 1:
            return left + right
        if isinstance(node.op, ast.Div) and right == 0:
            return left
        return 0 if left == right == 0 else np.inf
    inside = [_degree(child, names) for child in ast.iter_child_nodes(node)]
    return 0 if not any(inside) else np.inf


def linear_params(formula: str, names: Sequence[str]) -> list[str]:
    """式に1次でだけ入る係数。ほかの係数が決まれば、いっぺんに直接解けるものを選ぶ。"""
    tree = ast.parse(formula.strip(), mode='eval').body
    found: list[str] = []
    for name in names:
        if _degree(tree, {*found, name}) <= 1:
            found.append(name)
    return found


def _shape_values(x: Any, y: Any, waves: bool) -> list[float]:
    """役割の分からない係数に入れてみる値: 1 に近い数、率、長さ、位置。"""
    span = _span(x)
    rates = [float(step) / span for step in np.geomspace(0.1, 300, 8)]
    values = [1.0, 0.5, 2.0, 3.0, -1.0, *rates, *(-rate for rate in rates)]
    values += [span * float(ratio) for ratio in np.geomspace(0.003, 1, 6)]
    values += [float(x[np.argmax(y)]), float(x[np.argmin(y)])]
    values += [float(x[0]) + span * ratio for ratio in (0.1, 0.25, 0.5, 0.75, 0.9)]
    if waves:
        # 振動数は、少しずれるだけで山と谷が合わなくなるので細かく刻む(1周期に2点より細かい波は、点からは決まらない)
        values += [step * 2.0 / span for step in range(1, min(len(x), 100))]
    return values


def formula_starts(func: Callable[..., Any], formula: str, names: Sequence[str], x: Any, y: Any,
                   known: dict[str, float]) -> Starts:
    """自由な式の出発点。known は利用者が決めた値(初期値と固定値)で、変えない。"""
    x, y = _sorted_by_x(x, y)
    if len(x) > _MAX_FORMULA_POINTS:
        kept = np.linspace(0, len(x) - 1, _MAX_FORMULA_POINTS).round().astype(int)
        # 細いピークが間引きで消えないように、いちばん高い所と低い所のまわりを残す
        for center in (int(np.argmax(y)), int(np.argmin(y))):
            kept = np.append(kept, np.arange(max(center - 15, 0), min(center + 16, len(x))))
        kept = np.unique(kept)
        x, y = x[kept], y[kept]

    linear = [name for name in linear_params(formula, names) if name not in known]
    shaping = [name for name in names if name not in known and name not in linear]
    pool = _shape_values(x, y, waves='sin' in formula or 'cos' in formula)
    count = len(pool) ** len(shaping)
    # 組み合わせが多すぎるときは、等間隔に選ぶ
    chosen = range(count) if count <= _MAX_SHAPES else (int(i * count / _MAX_SHAPES) for i in range(_MAX_SHAPES))
    shapes = ([pool[index // len(pool) ** place % len(pool)] for place in range(len(shaping))] for index in chosen)

    def curve(shape: Sequence[float], active: str | None) -> Any:
        values = {**known, **dict.fromkeys(linear, 0.0), **dict(zip(shaping, shape))}
        if active is not None:
            values[active] = 1.0
        return np.broadcast_to(np.asarray(func(x, *(values[name] for name in names)), dtype=float), x.shape)

    found = []
    for order, shape in enumerate(shapes):
        with np.errstate(all='ignore'):
            try:
                rest = curve(shape, None)
                columns = [curve(shape, name) - rest for name in linear]
            except (ValueError, ArithmeticError):
                continue
            if not np.isfinite(rest).all() or not np.isfinite(columns).all():
                continue
            solved = np.linalg.lstsq(np.column_stack(columns), y - rest, rcond=None)[0] if linear else np.empty(0)
            misfit = float(np.sum((y - rest - sum(k * column for k, column in zip(solved, columns))) ** 2))
        if np.isfinite(misfit):
            values = {**known, **dict(zip(linear, solved)), **dict(zip(shaping, shape))}
            found.append((misfit, order, [float(values[name]) for name in names]))
    return [params for _misfit, _order, params in itertools.islice(sorted(found), 10)]
