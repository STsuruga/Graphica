"""対数の軸の目盛。見える範囲に、数字の付いた目盛が必ず2つ以上出るようにする。"""
import math

import numpy as np
from matplotlib import ticker

# 10 の累乗が2つ見えないときに順に試す仮数。どれでも足りないほど狭ければ、線形の軸と同じ切りのよい間隔にする
_MANTISSA_STEPS = ((1, 2, 5), tuple(range(1, 10)))
# 10 の累乗でない目盛があるとき、この範囲に収まるなら 20、0.05 のように普通の数で書く
_PLAIN_NUMBER_RANGE = (1e-3, 1e5)


def _visible(values, low, high):
    margin = 1e-10
    values = np.asarray(values, dtype=float)
    return values[(values >= low * (1 - margin)) & (values <= high * (1 + margin))]


def _is_decade(value):
    exponent = math.log10(value)
    return abs(exponent - round(exponent)) < 1e-10


class LogAxisLocator(ticker.LogLocator):
    """主目盛。10 の累乗が2つ以上見えればそれだけ、見えなければ間を埋める。

    間隔を指定した目盛(interval_locator)があれば優先し、それで2つに届かないときだけ自動にする。
    範囲はマウスで変わるので、目盛を作るたびに決める。
    """

    def __init__(self, interval_locator=None):
        super().__init__(base=10.0)
        self._interval_locator = interval_locator

    def tick_values(self, vmin, vmax):
        decades = super().tick_values(vmin, vmax)
        low, high = sorted((vmin, vmax))
        if not (low > 0 and math.isfinite(high) and high > low):
            return decades
        for values, enough in self._candidates(low, high, decades):
            if len(_visible(values, low, high)) >= enough:
                return np.asarray(values)
        return ticker.AutoLocator().tick_values(low, high)

    def _candidates(self, low, high, decades):
        """試す順に (目盛, これだけ見えれば使う数)。"""
        if self._interval_locator is not None:
            yield self._interval_locator.tick_values(low, high), 2
        yield decades, 2
        first, last = math.floor(math.log10(low)), math.ceil(math.log10(high))
        if last - first > 3:
            # 軸が小さく、間引いた累乗が1つしか見えないとき
            yield [10.0 ** (first + 1), 10.0 ** (last - 1)], 2
        for mantissas in _MANTISSA_STEPS:
            yield [mantissa * 10.0 ** exponent for exponent in range(first, last + 1) for mantissa in mantissas], 3


class LogAxisFormatter(ticker.LogFormatterSciNotation):
    """主目盛の数字。10 の累乗だけなら 10^n、間の目盛もあれば全部を同じ書き方(20 や 2×10^6)にそろえる。"""

    def __init__(self):
        super().__init__(base=10.0, labelOnlyBase=False)
        self._style = 'decades'

    def set_locs(self, locs=None):
        super().set_locs(locs)
        self._style = 'decades'
        if locs is None or self.axis is None:
            return
        shown = _visible(locs, *sorted(self.axis.get_view_interval()))
        shown = shown[shown > 0]
        if not len(shown) or all(_is_decade(value) for value in shown):
            return
        low, high = _PLAIN_NUMBER_RANGE
        self._style = 'plain' if shown.min() >= low and shown.max() <= high else 'mantissa'

    def __call__(self, x, pos=None):
        if not 0 < x < math.inf:
            return ''
        if self._style == 'plain':
            return f'{x:.10g}'
        exponent = math.floor(math.log10(x) + 1e-10)
        if self._style == 'decades' and _is_decade(x):
            return rf'$\mathdefault{{10^{{{exponent}}}}}$'
        return rf'$\mathdefault{{{x / 10.0 ** exponent:.10g}\times10^{{{exponent}}}}}$'


def set_log_ticks(axis, interval_locator=None):
    """対数の軸の主目盛と数字。補助目盛は変えない。"""
    axis.set_major_locator(LogAxisLocator(interval_locator))
    axis.set_major_formatter(LogAxisFormatter())
