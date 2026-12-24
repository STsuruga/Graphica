"""フィットの結果を、NIST の統計用の基準データ(StRD、https://www.itl.nist.gov/div898/strd/)の認定値と比べる。

使い方 (cwd = Graphica_project/):
  python scripts/check_nist_strd.py <.dat を置いたフォルダ>

データはリポジトリに入れない。StRD は標準参照データベース 140 で、米国商務省が著作権を持ち(15 U.S.C. § 290e)、
再配布の許可が示されていない。使う人が NIST から取り寄せる(下の LINEAR などの名前の <名前>.dat。線形は
{サイト}/lls/data/LINKS/DATA/、非線形は {サイト}/nls/data/LINKS/DATA/ にある)。足りないファイルは飛ばして知らせる。
CI では流さない。計算を変えたら手で流し、結果を PR に書く。
"""
import argparse
import re
import sys
import warnings
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from graphica.core.analysis import calculate_curve_fit
from graphica.core.fit_models import BUILTIN_FIT_MODELS
from graphica.core.fit_quality import fit_problems

REQUIRED_DIGITS = 4
# 係数がこれより合わなければ、桁の不足ではなく別の答えに着いている
WRONG_BELOW_DIGITS = 2
CUSTOM = "カスタム数式"
LABELS = {m.model_id: m.menu_label for m in BUILTIN_FIT_MODELS}

# 名前: (モデル, 認定値の並び(B0, B1, …)に対応する係数の名前, 固定する係数)
LINEAR = {
    "Norris": ("linear", ("b", "a"), {}),
    "NoInt1": ("linear", ("a",), {"b": 0.0}),
    "NoInt2": ("linear", ("a",), {"b": 0.0}),
    "Pontius": ("poly2", ("c", "b", "a"), {}),
}
_QUINTIC = "b0+b1*x+b2*x**2+b3*x**3+b4*x**4+b5*x**5"
LINEAR_AS_FORMULA = {f"Wampler{i}": _QUINTIC for i in range(1, 6)}
_THREE_EXPONENTIALS = "b1*exp(-b2*x)+b3*exp(-b4*x)+b5*exp(-b6*x)"
_TWO_GAUSSIANS = "b1*exp(-b2*x)+b3*exp(-(x-b4)**2/b5**2)+b6*exp(-(x-b7)**2/b8**2)"
_CUBIC_RATIO = "(b1+b2*x+b3*x**2+b4*x**3)/(1+b5*x+b6*x**2+b7*x**3)"
# Nelson は変数が 2 つ、Roszman1 は arctan が要るので、Graphica では表せない
NONLINEAR = {
    "Misra1a": "b1*(1-exp(-b2*x))",
    "Chwirut2": "exp(-b1*x)/(b2+b3*x)",
    "Chwirut1": "exp(-b1*x)/(b2+b3*x)",
    "Lanczos3": _THREE_EXPONENTIALS,
    "Gauss1": _TWO_GAUSSIANS,
    "Gauss2": _TWO_GAUSSIANS,
    "DanWood": "b1*x**b2",
    "Misra1b": "b1*(1-(1+b2*x/2)**(-2))",
    "Kirby2": "(b1+b2*x+b3*x**2)/(1+b4*x+b5*x**2)",
    "Hahn1": _CUBIC_RATIO,
    "MGH17": "b1+b2*exp(-x*b4)+b3*exp(-x*b5)",
    "Lanczos1": _THREE_EXPONENTIALS,
    "Lanczos2": _THREE_EXPONENTIALS,
    "Gauss3": _TWO_GAUSSIANS,
    "Misra1c": "b1*(1-(1+2*b2*x)**(-0.5))",
    "Misra1d": "b1*b2*x*((1+b2*x)**(-1))",
    "ENSO": "b1+b2*cos(2*pi*x/12)+b3*sin(2*pi*x/12)+b5*cos(2*pi*x/b4)+b6*sin(2*pi*x/b4)"
            "+b8*cos(2*pi*x/b7)+b9*sin(2*pi*x/b7)",
    "MGH09": "b1*(x**2+x*b2)/(x**2+x*b3+b4)",
    "Thurber": _CUBIC_RATIO,
    "BoxBOD": "b1*(1-exp(-b2*x))",
    "Rat42": "b1/(1+exp(b2-b3*x))",
    "MGH10": "b1*exp(b2/(x+b3))",
    "Eckerle4": "(b1/b2)*exp(-0.5*((x-b3)/b2)**2)",
    "Rat43": "b1/((1+exp(b2-b3*x))**(1/b4))",
    "Bennett5": "b1*(b2+x)**(-1/b3)",
}


def read_lines(folder, name):
    lines = (folder / f"{name}.dat").read_text(encoding="latin-1").splitlines()
    if not lines or not lines[0].startswith("NIST/ITL StRD"):
        raise SystemExit(f"{name}.dat は NIST の基準データではありません")
    return lines


def _section(lines, title):
    """見出しにある「(lines a to b)」の行を取り出す。"""
    header = next(line for line in lines[:12] if line.strip().startswith(title))
    first, last = map(int, re.search(r"lines\s+(\d+)\s+to\s+(\d+)", header).groups())
    return lines[first - 1:last]


def _numbers(text):
    return [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[EeDd][-+]?\d+)?", text)]


def read_dataset(lines):
    """(x, y, 認定値の行のリスト)。行は、係数の名前の後ろの数(非線形なら出発点2つ、値、標準誤差)。"""
    data = np.array([row for row in map(_numbers, _section(lines, "Data ")) if len(row) == 2])
    certified = []
    for line in _section(lines, "Certified Values"):
        match = re.match(r"\s*[Bb]\d+\s*=?\s+(.*)", line)
        if match:
            certified.append(_numbers(match.group(1)))
    return data[:, 1], data[:, 0], certified


def digits(value, certified):
    """認定値と一致する有効数字の桁数。"""
    if not np.isfinite(value):
        return 0.0
    if value == certified:
        return 15.0
    error = abs(value - certified) / (abs(certified) or 1.0)
    return float(np.clip(-np.log10(error), 0, 15))


def compare(fit, names, values, errors):
    result = fit()
    index = {name: i for i, name in enumerate(result["param_names"])}
    value_digits = min(digits(result["popt"][index[n]], v) for n, v in zip(names, values))
    error_digits = min(digits(result["perr"][index[n]], e) for n, e in zip(names, errors))
    return value_digits, error_digits, result


def cases(folder, missing):
    for name, (model, names, fixed) in LINEAR.items():
        if name in missing:
            continue
        x, y, rows = read_dataset(read_lines(folder, name))
        yield (f"{name} ({model})", lambda x=x, y=y, m=model, f=fixed: calculate_curve_fit(x, y, LABELS[m], fixed_params=f),
               names, [r[0] for r in rows], [r[1] for r in rows])
    for name, formula in LINEAR_AS_FORMULA.items():
        if name in missing:
            continue
        x, y, rows = read_dataset(read_lines(folder, name))
        yield (f"{name} (数式)", lambda x=x, y=y, f=formula: calculate_curve_fit(x, y, CUSTOM, custom_formula=f),
               [f"b{i}" for i in range(len(rows))], [r[0] for r in rows], [r[1] for r in rows])
    for name, formula in NONLINEAR.items():
        if name in missing:
            continue
        x, y, rows = read_dataset(read_lines(folder, name))
        names = [f"b{i + 1}" for i in range(len(rows))]
        values, errors = [r[2] for r in rows], [r[3] for r in rows]
        for start in (0, 1):
            p0 = {n: r[start] for n, r in zip(names, rows)}
            yield (f"{name} (数式、出発点 {start + 1})",
                   lambda x=x, y=y, f=formula, p0=p0: calculate_curve_fit(x, y, CUSTOM, custom_formula=f, p0_overrides=p0),
                   names, values, errors)
        if name == "DanWood":
            yield (f"{name} (power、出発点は自動)", lambda x=x, y=y: calculate_curve_fit(x, y, LABELS["power"]),
                   ("a", "b"), values, errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="NIST から取り寄せた .dat を置いたフォルダ")
    folder = parser.parse_args().folder
    missing = {n for n in (*LINEAR, *LINEAR_AS_FORMULA, *NONLINEAR) if not (folder / f"{n}.dat").exists()}
    warnings.simplefilter("ignore")

    counts = {"合う": 0, "桁が足りない": 0, "知らせた": 0, "黙った誤り": 0}
    for title, fit, names, values, errors in cases(folder, missing):
        try:
            value_digits, error_digits, result = compare(fit, names, values, errors)
        except (RuntimeError, ValueError) as error:
            outcome, detail = "知らせた", str(error).splitlines()[0][:60]
        else:
            detail = f"係数 {value_digits:4.1f} 桁、標準誤差 {error_digits:4.1f} 桁、R² {result['r_squared']:.6f}"
            if min(value_digits, error_digits) >= REQUIRED_DIGITS:
                outcome = "合う"
            elif problems := fit_problems({**result, "param_errors": list(result["perr"]),
                                           "residuals": list(result["residuals"])}):
                outcome, detail = "知らせた", problems[0]
            else:
                outcome = "黙った誤り" if value_digits < WRONG_BELOW_DIGITS else "桁が足りない"
        counts[outcome] += 1
        print(f"{outcome:6s} {title:32s} {detail}")
    print(f"\n合計 {sum(counts.values())}: " + "、".join(f"{k} {v}" for k, v in counts.items()))
    if missing:
        print("ファイルが無いので飛ばした: " + "、".join(sorted(missing)))


if __name__ == "__main__":
    main()
