"""書体の名前から、この PC の書体を探す(gui/font_names.py)。"""
import sys

import pytest

from graphica.gui import font_names


def test_a_bundled_font_is_found_and_an_unknown_one_is_not():
    assert font_names.installed_font("DejaVu Sans") == ("DejaVu Sans", None)
    assert font_names.installed_font("No Such Typeface") is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows に付いてくる書体")
def test_a_japanese_name_finds_the_same_font_as_its_english_name():
    english = font_names.installed_font("MS Gothic")
    if english is None:
        pytest.skip("MS ゴシックが無い")
    assert font_names.installed_font("MS ゴシック") == english == font_names.installed_font("ms ゴシック")


def test_a_font_installed_after_the_list_was_made_is_found(monkeypatch):
    """matplotlib は書体の一覧を使い回すので、後から入れた書体は一覧に無い。"""
    manager = font_names.font_manager.fontManager
    entry = next(entry for entry in manager.ttflist if entry.name == "DejaVu Serif Display")
    monkeypatch.setattr(manager, "ttflist", [other for other in manager.ttflist if other.name != entry.name])
    monkeypatch.setattr(font_names.font_manager, "findSystemFonts", lambda: [entry.fname])
    font_names.resolve_font_family.cache_clear()
    font_names._names_in_other_languages.cache_clear()
    try:
        assert font_names.installed_font(entry.name) == (entry.name, None)
    finally:
        font_names.resolve_font_family.cache_clear()
        font_names._names_in_other_languages.cache_clear()
