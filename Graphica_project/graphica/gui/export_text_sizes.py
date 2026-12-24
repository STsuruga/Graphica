"""図の中の文字の大きさ(pt)を種類ごとに集める。設定からではなく描いた図から読むので、書き出したものと食い違わない。"""
from matplotlib.text import Text

# 見せる順。名前は tr() を通して見せる
TEXT_KINDS = (
    ('title', "タイトル"), ('axis_label', "軸ラベル"), ('tick', "目盛り"), ('legend', "凡例"), ('other', "注釈など"),
)


def _texts_by_kind(ax):
    yield 'title', [ax.title, ax._left_title, ax._right_title]
    axes = [axis for axis in (ax.xaxis, ax.yaxis) if axis.get_visible()] if ax.axison else []
    yield 'axis_label', [axis.label for axis in axes]
    yield 'tick', [text for axis in axes for text in (*axis.get_ticklabels(), axis.get_offset_text())]
    legend = ax.get_legend()
    if legend is not None and legend.get_visible():
        yield 'legend', [*legend.get_texts(), legend.get_title()]
    yield 'other', ax.texts


def _shown_size(text):
    if isinstance(text, Text) and text.get_visible() and text.get_text().strip():
        return round(float(text.get_fontsize()), 2)
    return None


def figure_text_sizes(figure):
    """{種類: 大きさの小さい順のリスト}。図に出ている種類だけを TEXT_KINDS の順で返す。描いた後の図を渡すこと。"""
    found = {}
    stack = [ax for ax in figure.axes if ax.get_visible()]
    while stack:
        ax = stack.pop()
        stack.extend(child for child in ax.child_axes if child.get_visible())
        for kind, texts in _texts_by_kind(ax):
            found.setdefault(kind, set()).update(size for size in map(_shown_size, texts) if size is not None)
    found.setdefault('other', set()).update(
        size for size in map(_shown_size, figure.texts) if size is not None)
    return {kind: sorted(found[kind]) for kind, _name in TEXT_KINDS if found.get(kind)}
