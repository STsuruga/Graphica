"""文字の大きさと書体を、プロジェクトの設定と別に決めて描く(ほかのソフトから頼まれたとき)。設定そのものは変えない。"""
from typing import NamedTuple

import matplotlib as mpl
from matplotlib.axes._secondary_axes import SecondaryAxis
from matplotlib.font_manager import FontProperties

from graphica.core.axis_settings import axis_setting
from graphica.gui.mathtext_preview import JP_CAPABLE_FONT_FAMILIES, families_for_text

_FONT_SETTINGS = ('tick_font', 'axis_label_font', 'legend_font')


class TextOverride(NamedTuple):
    """size(pt)と family は、どちらかが None なら、その分は設定のまま。stretch は family と一緒にだけ使う。"""
    size: float | None = None
    family: str | None = None
    stretch: str | None = None

    def _families(self):
        """指定した書体に無い文字は、今までと同じ日本語の書体、最後に DejaVu Sans で描く(□ にしない)。"""
        others = [name for name in JP_CAPABLE_FONT_FAMILIES if name not in (self.family, 'DejaVu Sans')]
        return [self.family, *others, *(['DejaVu Sans'] if self.family != 'DejaVu Sans' else [])]

    def settings(self, settings):
        """軸の設定の写し。タイトル・軸の名前・目盛り・凡例・カラーバーの書体と大きさが、これで決まる。"""
        changed = {}
        if self.size is not None:
            changed['size'] = self.size
        if self.family is not None:
            changed.update(family=self._families(), stretch=self.stretch or 'normal')
        return {**settings, **{key: {**(axis_setting(settings, key) or {}), **changed} for key in _FONT_SETTINGS}}

    def apply_to_the_rest(self, canvas, original_settings):
        """設定の3つの書体が効かない文字: 目盛りの桁(×10⁵)、補助目盛りの数字、注釈、点のラベル、(a)(b)、拡大図。

        目盛りの文字は font_pt にそろえ、それ以外は、元の軸の名前との大きさの比を保つ。
        """
        for index, ax in enumerate(canvas.all_axes):
            ratio = self._ratio(original_settings[index] if index < len(original_settings) else {})
            for drawn in filter(None, (ax, canvas.all_secondary_axes[index])):
                for axis in (drawn.xaxis, drawn.yaxis):
                    self._set_loose_tick_text(axis)
                for text in drawn.texts:
                    self._scale(text, ratio)
                for child in drawn.child_axes:
                    if isinstance(child, SecondaryAxis):
                        self._set_loose_tick_text(child.xaxis)
                    else:
                        self._scale_axes(child, ratio)
        for ax in canvas.fig.axes:
            if hasattr(ax, '_colorbar'):
                for axis in (ax.xaxis, ax.yaxis):
                    self._set_loose_tick_text(axis)

    def _ratio(self, settings):
        if self.size is None:
            return 1.0
        font = axis_setting(settings, 'axis_label_font') or {}
        size = FontProperties(size=font.get('size') or mpl.rcParams['axes.labelsize']).get_size_in_points()
        return self.size / size

    def _set_loose_tick_text(self, axis):
        """桁の表示と、補助目盛りの数字。主目盛りの数字は設定の書体で済んでいる。"""
        if self.size is not None:
            axis.offsetText.set_fontsize(self.size)
            axis.set_tick_params(which='minor', labelsize=self.size)
        if self.family is not None:
            axis.offsetText.set_fontfamily(self._families())
            axis.set_tick_params(which='minor', labelfontfamily=self._families())

    def _scale(self, text, ratio):
        text.set_fontsize(text.get_fontsize() * ratio)
        if self.family is not None:
            text.set_fontfamily(families_for_text(text.get_text(), self._families()))
            text.set_fontstretch(self.stretch or 'normal')

    def _scale_axes(self, ax, ratio):
        """拡大図のように、中に描いた小さな図。"""
        for text in (ax.title, *ax.texts):
            self._scale(text, ratio)
        for axis in (ax.xaxis, ax.yaxis):
            self._scale(axis.label, ratio)
            self._scale(axis.offsetText, ratio)
            size = axis._get_tick_label_size(axis.axis_name)
            axis.set_tick_params(which='both', labelsize=size * ratio)
            if self.family is not None:
                axis.set_tick_params(which='both', labelfontfamily=self._families())
        for child in ax.child_axes:
            self._scale_axes(child, ratio)
