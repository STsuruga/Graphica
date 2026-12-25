"""matplotlib の不具合を、アプリの側で避ける。"""
import functools
import logging

from matplotlib import ft2font
from matplotlib.backends import backend_agg

logger = logging.getLogger(__name__)


def ignore_embedded_bitmaps():
    """画像を描くとき、書体が持つ小さい文字用の画像を使わせず、いつも輪郭から描かせる。効いたら True。

    matplotlib 3.11 は、その画像の 0 と 1 を 0〜255 の濃さとして重ねるので、MS ゴシック・MS 明朝・Calibri などの
    文字が、書体ごとに決まった大きさでほぼ透明になる。幅を測る所・描く所・数式は、どれもこの関数から読み方を取る。
    そういう画像を持たない書体の結果は変わらない。差し替え先が無い版では、起動を止めずに何もしない。
    """
    original = getattr(backend_agg, "get_hinting_flag", None)
    no_bitmap = getattr(getattr(ft2font, "LoadFlags", None), "NO_BITMAP", None)
    if original is None or no_bitmap is None:
        logger.warning("この版の matplotlib では、小さい文字用の画像を避ける設定ができませんでした。")
        return False
    if getattr(original, "ignores_embedded_bitmaps", False):
        return True

    @functools.wraps(original)
    def get_hinting_flag():
        return original() | no_bitmap

    get_hinting_flag.ignores_embedded_bitmaps = True
    backend_agg.get_hinting_flag = get_hinting_flag
    return True
