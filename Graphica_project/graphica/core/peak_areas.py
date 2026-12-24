"""ピークの面積・重心・重なりと、検出の設定の既定。隣のピークとの間は谷で区切り、基線は裾の高さに引く。

ノイズがあると、いちばん低い点は本当の裾より低く、そこまで足すと面積が大きくなる(測った範囲が長いほど
ひどい)。裾の高さをノイズの分だけ上げ、信号がその高さまで下がった所で止める。
"""
from typing import Any, NamedTuple

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import find_peaks, peak_widths

from graphica.core.sweeps import rising_sweeps

# 隣と平均の半値全幅のこの倍数より離れていれば、間の谷を裾とみなし、別の基線にする(なだらかな背景に乗ったピークのため)
_SEPARATE_WIDTHS = 8.0
# 谷が低い方のピークのこの割合より高ければ、重なっているとみなす
_OVERLAP_VALLEY = 0.05
# 裾とみなす高さと、基線の高さ(いちばん低い点から、ノイズの標準偏差の何倍か)
_FOOT_IN_NOISE = 4.0
_BASE_IN_NOISE = 2.4
# ノイズがピークの高さのこの割合より大きいときだけ、半値全幅のこの割合の幅でならしてから裾を探す
_NOISY = 0.005
_SMOOTHING_IN_WIDTHS = 0.25
# 検出の既定の突出度は、ノイズの何倍か(10万点のノイズから出る偽のピークが数十本に収まる値)
_PROMINENCE_IN_NOISE = 7.0
# いちばん大きいピークの半値全幅がこの点数より狭いと、ピークの形とノイズを区別できない。本物を落とさないよう、
# 突出度を Y の幅のこの割合までにする
_COARSE_POINTS = 6.0
_COARSE_PROMINENCE = 0.05


class PeakAreas(NamedTuple):
    fwhm: np.ndarray
    area: np.ndarray
    centroid: np.ndarray
    overlapped: np.ndarray


def measure_peak_areas(x: Any, signal: Any, peaks: Any) -> PeakAreas:
    """x は昇順、signal は上に凸の向き、peaks は頂点の番号(昇順)。"""
    count = len(peaks)
    index = np.arange(len(x))
    widths, _, left_half, right_half = peak_widths(signal, peaks, rel_height=0.5)
    fwhm = np.interp(right_half, index, x) - np.interp(left_half, index, x)
    area, centroid, overlapped = np.zeros(count), x[peaks].astype(float), np.zeros(count, dtype=bool)
    valleys = np.array([p + int(np.argmin(signal[p:q + 1])) for p, q in zip(peaks[:-1], peaks[1:])], dtype=int)
    noise = _noise_level(signal)
    heights = signal[peaks]
    smoothed: dict[int, np.ndarray] = {}

    def measure(i: int, start: float, end: float, base: float) -> None:
        inside = np.arange(int(np.ceil(start)), int(np.floor(end)) + 1)
        positions = np.unique(np.concatenate([[start], inside, [end]]))
        xs = np.interp(positions, index, x)
        above = np.interp(positions, index, signal) - base
        area[i] = np.trapezoid(above, xs)
        weights = np.clip(above, 0, None)
        if weights.sum() > 0:
            centroid[i] = np.sum(xs * weights) / weights.sum()

    # (最初のピーク, 最後のピークの次, 左端の点, 右端の点)
    separate = np.flatnonzero(np.diff(peaks) > _SEPARATE_WIDTHS * (widths[:-1] + widths[1:]) / 2)
    firsts, lasts = [0, *(separate + 1)], [*(separate + 1), count]
    regions = [(first, last, int(valleys[first - 1]) if first else 0,
                int(valleys[last - 1]) if last < count else len(x) - 1) for first, last in zip(firsts, lasts)]
    while regions:
        first, last, low, high = regions.pop()
        top = first + int(np.argmax(heights[first:last]))
        apex = int(peaks[top]) - low
        part = signal[low:high + 1]
        lowest = max(part[:apex + 1].min(), part[apex:].min())
        spread = noise
        if noise > _NOISY * (part[apex] - lowest):
            window = int(_SMOOTHING_IN_WIDTHS * widths[first:last].min()) | 1
            # 区間だけをならすと、端に選んだ低い点が何度も数えられる
            if window not in smoothed:
                smoothed[window] = uniform_filter1d(signal, window, mode='nearest')
            part = smoothed[window][low:high + 1]
            lowest = max(part[:apex + 1].min(), part[apex:].min())
            spread = noise / np.sqrt(window)
        base = lowest + _BASE_IN_NOISE * spread
        start = low + apex - _steps_down_to(part[apex::-1], lowest + _FOOT_IN_NOISE * spread)
        end = low + apex + _steps_down_to(part[apex:], lowest + _FOOT_IN_NOISE * spread)

        begin, stop = top, top + 1
        while begin > first and peaks[begin - 1] >= start:
            begin -= 1
        while stop < last and peaks[stop] <= end:
            stop += 1
        for i in range(begin, stop):
            measure(i, start if i == begin else valleys[i - 1], end if i == stop - 1 else valleys[i], base)
        for i in range(begin, stop - 1):
            if signal[valleys[i]] - base > _OVERLAP_VALLEY * (min(heights[i], heights[i + 1]) - base):
                overlapped[i:i + 2] = True
        if begin > first:
            regions.append((first, begin, low, int(valleys[begin - 1])))
        if stop < last:
            regions.append((stop, last, int(valleys[stop - 1]), high))
    return PeakAreas(fwhm, area, centroid, overlapped)


def _steps_down_to(outward: np.ndarray, level: float) -> float:
    """頂点から外へ、level まで下がる所までの距離(点の数)。下がらなければ端まで。"""
    below = np.flatnonzero(outward <= level)
    if len(below) == 0:
        return float(len(outward) - 1)
    i = int(below[0])
    if i == 0:
        return 0.0
    return i - float((level - outward[i]) / (outward[i - 1] - outward[i]))


def _noise_level(signal: np.ndarray) -> float:
    """点ごとのノイズの標準偏差。なめらかな変化を消すため、4階の差で量る。"""
    if len(signal) < 9:
        return 0.0
    differences = np.convolve(signal, [1, -4, 6, -4, 1], 'valid') / np.sqrt(70)
    return 1.4826 * float(np.median(np.abs(differences)))


def suggest_peak_settings(x: Any, y: Any) -> tuple[float, float]:
    """(最小の X の間隔, 最小の突出度) の既定。間隔は、ノイズより大きいピークの半値全幅の中央値の半分。

    決められないとき(日付や文字の X、ピークが無い)は 0(絞らない)。
    """
    try:
        if np.asarray(x).dtype.kind in 'mM':
            return 0.0, 0.0
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    except (TypeError, ValueError):
        return 0.0, 0.0
    kept = np.isfinite(x) & np.isfinite(y)
    x, y = x[kept], y[kept]
    sweeps = [rows for rows in rising_sweeps(x) if len(rows) >= 3]
    if not sweeps or np.ptp(y) == 0:
        return 0.0, 0.0
    noise = max(_noise_level(y[rows]) for rows in sweeps)
    prominence = _PROMINENCE_IN_NOISE * noise
    if min(_largest_peak_points(y[rows]) for rows in sweeps) < _COARSE_POINTS:
        prominence = min(prominence, _COARSE_PROMINENCE * float(np.ptp(y)))

    typical = []
    for signal in (y, -y):
        widths = [_widths_in_x(x[rows], signal[rows], prominence) for rows in sweeps]
        if sum(map(len, widths)):
            typical.append(float(np.median(np.concatenate(widths))))
    return _rounded(min(typical) / 2 if typical else 0.0), _rounded(prominence)


def _largest_peak_points(signal: np.ndarray) -> float:
    """いちばん突き出たピーク(か谷)の半値全幅の、点の数。無ければ無限大。"""
    largest, points = 0.0, np.inf
    for upward in (signal, -signal):
        peaks, properties = find_peaks(upward, prominence=0)
        if len(peaks) and properties['prominences'].max() > largest:
            top = int(np.argmax(properties['prominences']))
            largest, points = properties['prominences'][top], peak_widths(upward, peaks[top:top + 1], rel_height=0.5)[0][0]
    return float(points)


def _widths_in_x(x: np.ndarray, signal: np.ndarray, prominence: float) -> np.ndarray:
    peaks = find_peaks(signal, prominence=max(prominence, 1e-3 * float(np.ptp(signal))))[0]
    _, _, left, right = peak_widths(signal, peaks, rel_height=0.5)
    index = np.arange(len(x))
    return np.interp(right, index, x) - np.interp(left, index, x)


def _rounded(value: float) -> float:
    """設定の欄に出す数なので、有効数字2桁にする。"""
    return float(f"{value:.2g}")
