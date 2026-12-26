"""起動時のお知らせの判定と読み取り(core/startup_notice.py)。通信はすべて差し替える。"""
import json
import logging
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import pytest

import graphica.core.startup_notice as notice_module
from graphica.core.startup_notice import (
    MAX_JSON_BYTES, MAX_TEXT_LENGTH, MAX_TITLE_LENGTH, NOTICES_URL, check_for_notice, is_allowed_url, is_due,
    localized, parse_notices, pick_notice,
)

URL = "https://stsuruga.github.io/Graphica/"
TODAY = date(2027, 1, 15)
SITE_NOTICES = Path(__file__).resolve().parent.parent / "docs" / "site" / "notices.json"


def entry(**changes):
    result = {"id": "sample-1", "title": "見本のお知らせ", "text": "1行目\n2行目", "url": URL, **changes}
    return {key: value for key, value in result.items() if value is not ...}


def parse(*entries, version=1):
    return parse_notices({"format_version": version, "notices": list(entries)})


def one(**changes):
    notices, problems = parse(entry(**changes))
    assert problems == [], problems
    return notices[0]


# --- 書き方 ---

def test_the_published_file_is_valid():
    notices, problems = parse_notices(json.loads(SITE_NOTICES.read_text(encoding="utf-8")))
    assert problems == []
    assert len(SITE_NOTICES.read_bytes()) <= MAX_JSON_BYTES


def test_a_plain_text_and_a_text_per_language_are_both_read():
    assert localized(one().title, "en") == "見本のお知らせ"
    notice = one(title={"ja": "見本", "en": "Sample"})
    assert (localized(notice.title, "ja"), localized(notice.title, "en")) == ("見本", "Sample")


def test_unknown_keys_are_ignored():
    notices, problems = parse_notices(
        {"format_version": 1, "future": {}, "notices": [entry(color="red", priority=3)]})
    assert [n.id for n in notices] == ["sample-1"] and problems == []


@pytest.mark.parametrize("data", [
    None, [], "x", 1, {}, {"notices": []}, {"format_version": 2, "notices": [entry()]},
    {"format_version": "1", "notices": [entry()]}, {"format_version": True, "notices": [entry()]},
    {"format_version": 1}, {"format_version": 1, "notices": {}},
])
def test_a_file_of_another_shape_gives_nothing(data):
    notices, problems = parse_notices(data)
    assert notices == [] and problems


@pytest.mark.parametrize("changes", [
    {"id": ...}, {"id": ""}, {"id": 3}, {"id": "日本語"}, {"id": "a" * 65},
    {"title": ...}, {"title": " "}, {"title": {}}, {"title": {"ja": 1}}, {"title": "あ" * (MAX_TITLE_LENGTH + 1)},
    {"title": "2行の\n題"}, {"text": ...}, {"text": "あ" * (MAX_TEXT_LENGTH + 1)}, {"text": "\n".join("abcdefg")},
    {"text": "a\x00b"}, {"text": "\ud800"},
    {"url": ...}, {"url": "https://example.com/"},
    {"start": "2027/01/01"}, {"start": "2027-02-30"}, {"start": 20270101}, {"end": ""},
    {"start": "2027-02-01", "end": "2027-01-01"},
    {"min_version": "2.12"}, {"max_version": "v2.12.0"}, {"min_version": 2},
    {"min_version": "2.12.0", "max_version": "2.11.0"},
])
def test_a_mistake_drops_only_that_notice(changes):
    notices, problems = parse(entry(**changes), "お知らせではない", entry(id="good"))
    assert [n.id for n in notices] == ["good"]
    assert len(problems) == 2


def test_the_same_id_is_used_once():
    notices, problems = parse(entry(title="先"), entry(title="後"))
    assert [localized(n.title, "ja") for n in notices] == ["先"] and len(problems) == 1


def test_an_image_from_elsewhere_is_dropped_but_the_notice_stays():
    notices, problems = parse(entry(image="https://example.com/a.png"))
    assert notices[0].image == "" and len(problems) == 1


# --- 行き先 ---

@pytest.mark.parametrize("url", [
    "https://github.com/STsuruga/Graphica", "https://github.com/STsuruga/another/releases/latest?x=1#top",
    "https://stsuruga.github.io/", "https://stsuruga.github.io/another/image%20a.png",
])
def test_allowed_urls(url):
    assert is_allowed_url(url)


@pytest.mark.parametrize("url", [
    None, 1, "", "http://github.com/STsuruga/Graphica", "file:///C:/Windows", "javascript:alert(1)",
    "https://github.com/", "https://github.com/STsuruga", "https://github.com/STsuruga2/x", "https://github.com/other/x",
    "https://github.com.example.com/STsuruga/x", "https://stsuruga.github.io.example.com/",
    "https://github.com@example.com/STsuruga/", "https://user@github.com/STsuruga/x",
    "https://github.com:444/STsuruga/x", "https://github.com/STsuruga/../other/x",
    "https://github.com/STsuruga/%2e%2e/other", "https://github.com/STsuruga/%252e%252e/other",
    "https://github.com/STsuruga/..%2fother", "https://github.com/STsuruga/..\\other",
    "https://github.com/STsuruga/%5c..", "https://github.com/STsuruga/a b", "https://github.com/STsuruga/\n",
    "https://gıthub.com/STsuruga/x", "https://[::1/STsuruga/", "//github.com/STsuruga/x",
])
def test_refused_urls(url):
    assert not is_allowed_url(url)


# --- 期間・版・選ぶ順 ---

@pytest.mark.parametrize("today, due", [
    (date(2027, 1, 9), False), (date(2027, 1, 10), True), (date(2027, 1, 20), True), (date(2027, 1, 21), False)])
def test_both_ends_of_the_period_are_included(today, due):
    assert is_due(one(start="2027-01-10", end="2027-01-20"), "2.12.0", today) is due


@pytest.mark.parametrize("version, due", [
    ("2.11.9", False), ("2.12.0", True), ("2.12", True), ("2.12.3", True), ("2.12.3rc1", True), ("2.12.4", False),
    ("2.13", False), ("10.0.0", False)])
def test_both_ends_of_the_versions_are_included(version, due):
    assert is_due(one(min_version="2.12.0", max_version="2.12.3"), version, TODAY) is due


def test_a_notice_without_limits_is_always_due():
    assert is_due(one(), "0.1", date(2000, 1, 1))


@pytest.mark.parametrize("dismissed, shown, picked", [
    ([], [], "a"),
    (["a"], [], "b"),
    ([], ["a"], "b"),  # まだ出していないものが先
    ([], ["c", "a"], "b"),
    ([], ["a", "b", "c"], "a"),  # 全部出したら、いちばん前に出したもの
    ([], ["b", "c", "a"], "b"),
    (["b"], ["b", "c", "a"], "c"),
    (["a", "b"], ["a", "b", "c"], "c"),
    (["a", "b", "c"], [], None),
    ([], ["gone"], "a"),
])
def test_which_notice_is_picked(dismissed, shown, picked):
    notices, _ = parse(entry(id="old", end="2026-12-31"), entry(id="a"), entry(id="b"), entry(id="c"))
    notice = pick_notice(notices, "2.12.0", TODAY, dismissed, shown)
    assert (notice and notice.id) == picked


def test_nothing_is_picked_from_an_empty_file():
    assert pick_notice([], "2.12.0", TODAY, [], []) is None


# --- 読み取り ---

class FakeSite:
    """通信の代わり。{URL: 中身か例外}。"""

    def __init__(self, monkeypatch, pages):
        self.pages, self.requests = pages, []
        monkeypatch.setattr(urllib.request.OpenerDirector, "open", self.open)

    def open(self, request, timeout=None):
        self.requests.append(request)
        page = self.pages[request.full_url]
        if isinstance(page, Exception):
            raise page
        return FakeResponse(page)


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size):
        chunk, self.body = self.body[:size], self.body[size:]
        return chunk


def as_json(*entries):
    return json.dumps({"format_version": 1, "notices": list(entries)}).encode("utf-8")


def check(dismissed=(), shown=()):
    return check_for_notice("2.12.0", list(dismissed), list(shown), TODAY, report_progress=None)


def test_the_request_carries_nothing_about_the_user(monkeypatch):
    site = FakeSite(monkeypatch, {NOTICES_URL: b"\xef\xbb\xbf" + as_json(entry())})
    notice, image = check(dismissed=["other"], shown=["another"])
    assert notice.id == "sample-1" and image is None
    request, = site.requests
    assert request.full_url == NOTICES_URL and request.get_method() == "GET" and request.data is None
    assert request.header_items() == [("User-agent", "Graphica-startup-notice")]


def test_the_image_is_read_only_for_the_picked_notice(monkeypatch):
    picture = URL + "images/a.png"
    site = FakeSite(monkeypatch, {
        NOTICES_URL: as_json(entry(id="a", image=URL + "no.png"), entry(id="b", image=picture)), picture: b"PNG"})
    notice, image = check(dismissed=["a"])
    assert (notice.id, image) == ("b", b"PNG")
    assert [r.full_url for r in site.requests] == [NOTICES_URL, picture]


@pytest.mark.parametrize("page", [
    urllib.error.URLError("offline"), b"x" * (notice_module.MAX_IMAGE_BYTES + 1)],
    ids=["offline", "too large"])
def test_an_unreadable_image_leaves_the_notice(monkeypatch, page):
    picture = URL + "images/a.png"
    FakeSite(monkeypatch, {NOTICES_URL: as_json(entry(image=picture)), picture: page})
    notice, image = check()
    assert notice.id == "sample-1" and image is None


@pytest.mark.parametrize("page", [
    urllib.error.URLError("offline"), TimeoutError(), b"", b"<html>404</html>", b"\xff\xfe", b"[" * 60000,
    b" " * (MAX_JSON_BYTES + 1)],
    ids=["offline", "timeout", "empty", "html", "not utf-8", "deeply nested", "too large"])
def test_failures_only_leave_a_log(monkeypatch, caplog, page):
    FakeSite(monkeypatch, {NOTICES_URL: page})
    with caplog.at_level(logging.INFO):
        assert check() is None
    assert "お知らせを読めませんでした" in caplog.text


def test_mistakes_in_the_file_are_logged(monkeypatch, caplog):
    FakeSite(monkeypatch, {NOTICES_URL: as_json(entry(url="https://example.com/"))})
    assert check() is None
    assert "書き方の誤り" in caplog.text


def test_reading_stops_when_the_tab_is_closing(monkeypatch):
    FakeSite(monkeypatch, {NOTICES_URL: as_json(entry())})
    assert check_for_notice("2.12.0", [], [], TODAY, is_cancelled=lambda: True) is None


def test_a_redirect_to_another_site_is_refused():
    handler = notice_module._RedirectsStayOnSite()
    request = urllib.request.Request(NOTICES_URL)
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(request, None, 302, "Found", {}, "https://example.com/x")
    assert handler.redirect_request(request, None, 302, "Found", {}, URL + "b.json").full_url == URL + "b.json"


def test_the_suite_blocks_openers_made_with_build_opener():
    with pytest.raises(urllib.error.URLError, match="テスト中"):
        urllib.request.build_opener().open(NOTICES_URL)
