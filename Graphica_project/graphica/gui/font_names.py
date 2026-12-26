"""利用者やほかのソフトが使う書体の名前を、matplotlib が知っている名前に直す。"""
import functools
import logging
import os
import unicodedata

from matplotlib import font_manager
from matplotlib.ft2font import FT2Font

logger = logging.getLogger(__name__)

# Windows の「Arial Narrow」は matplotlib には family="Arial", stretch="condensed" として登録されていて、
# 名前のままでは見つからず黙って既定のフォントになる。末尾の語を stretch に読み替えて探し直す。
_FONT_STRETCH_KEYWORDS = {
    'narrow': 'condensed',
    'condensed': 'condensed',
    'semicondensed': 'semi-condensed',
    'extracondensed': 'extra-condensed',
    'ultracondensed': 'ultra-condensed',
    'wide': 'expanded',
    'expanded': 'expanded',
    'semiexpanded': 'semi-expanded',
    'extraexpanded': 'extra-expanded',
    'ultraexpanded': 'ultra-expanded',
}

# フォントの name テーブルの番号
_WINDOWS_PLATFORM = 3
_ENGLISH_US = 0x0409
_FAMILY, _TYPOGRAPHIC_FAMILY = 1, 16


@functools.lru_cache(maxsize=256)
def resolve_font_family(family_name: str):
    """(matplotlib に渡す family, stretch または None, 解決できたか) を返す。

    軸の設定を変えるたびに呼ばれるので、findfont の結果をキャッシュする。
    """
    try:
        font_manager.findfont(font_manager.FontProperties(family=family_name), fallback_to_default=False)
        return family_name, None, True
    except ValueError:
        pass

    words = family_name.rsplit(None, 1)
    if len(words) == 2:
        base, suffix = words
        stretch = _FONT_STRETCH_KEYWORDS.get(suffix.lower())
        if stretch is not None:
            try:
                font_manager.findfont(
                    font_manager.FontProperties(family=base, stretch=stretch), fallback_to_default=False)
                return base, stretch, True
            except ValueError:
                pass

    return family_name, None, False


def _open_face(entry):
    index = getattr(entry, 'index', 0)  # matplotlib 3.10 は、1つのファイルの最初の書体しか知らない
    return FT2Font(entry.fname, face_index=index) if index else FT2Font(entry.fname)


def _name_key(name):
    """「ＭＳ ゴシック」の全角と半角、大文字と小文字を区別しない。"""
    return unicodedata.normalize('NFKC', name).casefold()


@functools.lru_cache(maxsize=1)
def _names_in_other_languages():
    """「游ゴシック」のような英語でない名前 -> matplotlib が知っている名前。全部のフォントを読むので 1 秒ほどかかる。"""
    entries = font_manager.fontManager.ttflist
    known = {entry.name for entry in entries}
    found = {}
    for entry in entries:
        try:
            table = _open_face(entry).get_sfnt()
        except (OSError, RuntimeError, ValueError) as error:
            logger.info("フォントの名前を読めませんでした: %s (%s)", entry.fname, error)
            continue
        names = {(language, name_id): raw.decode('utf-16-be', 'replace')
                 for (platform, _encoding, language, name_id), raw in table.items() if platform == _WINDOWS_PLATFORM}
        for name_id in (_TYPOGRAPHIC_FAMILY, _FAMILY):
            english = names.get((_ENGLISH_US, name_id))
            target = english if english in known else entry.name
            for (language, other_id), name in names.items():
                if other_id == name_id and language != _ENGLISH_US:
                    found.setdefault(_name_key(name), target)
    return found


def _find_new_fonts():
    """matplotlib の一覧に無いフォントを足す。一覧は初回に作ったものを使い回すので、後から入れた書体が載っていない。"""
    manager = font_manager.fontManager
    known = {os.path.normcase(entry.fname) for entry in manager.ttflist}
    for path in font_manager.findSystemFonts():
        if os.path.normcase(path) not in known:
            try:
                manager.addfont(path)
            except Exception as error:  # 読めないフォントの例外は、種類が決まっていない
                logger.info("フォントを読めませんでした: %s (%s)", path, error)
    resolve_font_family.cache_clear()
    _names_in_other_languages.cache_clear()


def installed_font(name):
    """この PC にある書体の (family, stretch または None)。無ければ None。Qt が返す日本語の名前でもよい。"""
    for look_for_new in (False, True):
        if look_for_new:
            _find_new_fonts()
        family, stretch, found = resolve_font_family(name)
        if found:
            return family, stretch
        english = _names_in_other_languages().get(_name_key(name))
        if english is not None:
            return english, None
    return None
