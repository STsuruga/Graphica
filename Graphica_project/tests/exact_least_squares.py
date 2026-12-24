"""多項式の最小二乗を分数で厳密に解く。アプリの計算(浮動小数と反復)と経路が重ならない、外の正解。"""
from fractions import Fraction


def _solve(matrix, columns):
    """matrix @ X = columns をガウスの消去法で解く(要素は Fraction なので丸めが無い)。"""
    n = len(matrix)
    rows = [list(matrix[i]) + list(columns[i]) for i in range(n)]
    for i in range(n):
        pivot = next(r for r in range(i, n) if rows[r][i] != 0)
        rows[i], rows[pivot] = rows[pivot], rows[i]
        rows[i] = [value / rows[i][i] for value in rows[i]]
        for r in range(n):
            if r != i and rows[r][i] != 0:
                factor = rows[r][i]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[i])]
    return [row[n:] for row in rows]


def polynomial_fit(x, y, powers, sigma=None, fixed=None):
    """y = Σ 係数 * x**power の係数と標準誤差を、powers の順の float で返す。

    fixed は {power: 値}(powers には入れない)。sigma を渡すと、その値を誤差の絶対値として使う。
    """
    xs = [Fraction(float(v)) for v in x]
    ys = [Fraction(float(v)) for v in y]
    for power, value in (fixed or {}).items():
        ys = [b - Fraction(float(value)) * a ** power for a, b in zip(xs, ys)]
    weights = [1 / Fraction(float(s)) ** 2 for s in sigma] if sigma is not None else [Fraction(1)] * len(xs)

    normal = [[sum(w * a ** (p + q) for w, a in zip(weights, xs)) for q in powers] for p in powers]
    right = [[sum(w * a ** p * b for w, a, b in zip(weights, xs, ys))] for p in powers]
    identity = [[Fraction(int(i == j)) for j in range(len(powers))] for i in range(len(powers))]
    solved = _solve(normal, [r + e for r, e in zip(right, identity)])

    params = [row[0] for row in solved]
    variances = [solved[i][1 + i] for i in range(len(powers))]
    if sigma is None:
        residual = sum((b - sum(c * a ** p for c, p in zip(params, powers))) ** 2 for a, b in zip(xs, ys))
        variances = [v * residual / (len(xs) - len(powers)) for v in variances]
    return [float(v) for v in params], [float(v) ** 0.5 for v in variances]
