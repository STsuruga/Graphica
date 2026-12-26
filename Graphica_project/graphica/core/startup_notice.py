"""起動時に出すお知らせ: 配布元のサイトの JSON を読み、出すものを1件選ぶ。

匿名の GET だけで、利用者を特定できるもの(版・言語・出したお知らせなど)は送らない。選ぶのはこの PC の中でする。
JSON の書き方は docs/dev/STARTUP_NOTICES.md。
"""
import http.client
import json
import logging
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

from graphica.core.https_context import https_context
from graphica.core.update_check import _parse_version

logger = logging.getLogger(__name__)

NOTICES_URL = "https://stsuruga.github.io/Graphica/notices.json"
# 前の版が読めなくなる変え方をするときだけ上げる(項目を足すだけなら上げない)。上げた JSON を、前の版は丸ごと無視する
FORMAT_VERSION = 1
KNOWN_KEYS = frozenset({'id', 'title', 'text', 'url', 'image', 'start', 'end', 'min_version', 'max_version'})

MAX_JSON_BYTES = 64 * 1024
MAX_IMAGE_BYTES = 1024 * 1024
MAX_ID_LENGTH = 64
MAX_TITLE_LENGTH = 60
MAX_TEXT_LENGTH = 300
MAX_TEXT_LINES = 6

_TIMEOUT_SEC = 5
# 少しずつしか返さない相手を待ち続けると、タブを閉じるときに止まる
_TOTAL_TIMEOUT_SEC = 10
_CHUNK_BYTES = 32 * 1024

_ALLOWED_PREFIXES = {'github.com': '/STsuruga/', 'stsuruga.github.io': '/'}
_ID = re.compile(r'[A-Za-z0-9._-]+')
_VERSION = re.compile(r'\d+\.\d+\.\d+')
_DATE = re.compile(r'\d{4}-\d{2}-\d{2}')


@dataclass(frozen=True)
class Notice:
    id: str
    title: dict[str, str]  # {言語: 文}
    text: dict[str, str]
    url: str
    image: str = ''
    start: date | None = None  # この PC の日付で比べる。両端を含む
    end: date | None = None
    min_version: str = ''  # 両端を含む
    max_version: str = ''


class NoticeError(ValueError):
    """お知らせの書き方の誤り。"""


def is_allowed_url(url: Any) -> bool:
    """配布元のページだけを通す(JSON を書き換えられても、よそへ案内しない)。"""
    if not isinstance(url, str) or not url.isascii() or re.search(r'[\s\\\x00-\x1f\x7f]', url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    prefix = _ALLOWED_PREFIXES.get(parts.netloc)
    if parts.scheme != 'https' or prefix is None or not parts.path.startswith(prefix):
        return False
    # ブラウザーは /STsuruga/../ をたどるので、前方一致だけでは外へ出られる
    path = urllib.parse.unquote(parts.path)
    return '\\' not in path and '%' not in path and not any(s in ('.', '..') for s in path.split('/'))


def localized(texts: dict[str, str], language: str) -> str:
    """その言語の文。無ければ、書いてある最初の言語の文。"""
    return texts.get(language) or next(iter(texts.values()))


def _texts(entry: dict[str, Any], key: str, max_length: int, max_lines: int) -> dict[str, str]:
    value = entry.get(key)
    values = {'ja': value} if isinstance(value, str) else value
    if not isinstance(values, dict) or not values:
        raise NoticeError(f"{key} がありません")
    result = {}
    for language, text in values.items():
        if not isinstance(text, str) or not text.strip():
            raise NoticeError(f"{key} の {language} が空か、文字ではありません")
        text = '\n'.join(line.strip() for line in text.strip().splitlines())
        if len(text) > max_length:
            raise NoticeError(f"{key} の {language} が長すぎます({len(text)} 文字、上限 {max_length})")
        if text.count('\n') >= max_lines:
            raise NoticeError(f"{key} の {language} の行が多すぎます(上限 {max_lines} 行)")
        if any(c != '\n' and unicodedata.category(c) in ('Cc', 'Cs') for c in text):
            raise NoticeError(f"{key} の {language} に使えない文字があります")
        result[language] = text
    return result


def _date(entry: dict[str, Any], key: str) -> date | None:
    value = entry.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        raise NoticeError(f"{key} は 2027-01-31 の形で書いてください")
    try:
        return date.fromisoformat(value)
    except ValueError as e:
        raise NoticeError(f"{key} の日付がありません: {value}") from e


def _version(entry: dict[str, Any], key: str) -> str:
    value = entry.get(key)
    if value is None:
        return ''
    if not isinstance(value, str) or not _VERSION.fullmatch(value):
        raise NoticeError(f"{key} は 2.12.0 の形(3つの数字)で書いてください")
    return value


def _parse_notice(entry: Any, problems: list[str]) -> Notice:
    if not isinstance(entry, dict):
        raise NoticeError("お知らせの形ではありません")
    notice_id = entry.get('id')
    if not isinstance(notice_id, str) or not _ID.fullmatch(notice_id) or len(notice_id) > MAX_ID_LENGTH:
        raise NoticeError(f"id は半角の英数字と . _ - で、{MAX_ID_LENGTH} 文字まで")
    if not is_allowed_url(entry.get('url')):
        raise NoticeError("url は https://github.com/STsuruga/ か https://stsuruga.github.io/ の下だけ")
    image = entry.get('image') or ''
    if image and not is_allowed_url(image):
        problems.append(f"{notice_id}: image の置き場所が違うので、画像なしで出します")
        image = ''
    start, end = _date(entry, 'start'), _date(entry, 'end')
    min_version, max_version = _version(entry, 'min_version'), _version(entry, 'max_version')
    if start is not None and end is not None and end < start:
        raise NoticeError("end が start より前です")
    if min_version and max_version and _parse_version(max_version) < _parse_version(min_version):
        raise NoticeError("max_version が min_version より前です")
    return Notice(notice_id, _texts(entry, 'title', MAX_TITLE_LENGTH, 1),
                  _texts(entry, 'text', MAX_TEXT_LENGTH, MAX_TEXT_LINES),
                  entry['url'], image, start, end, min_version, max_version)


def parse_notices(data: Any) -> tuple[list[Notice], list[str]]:
    """(正しく書けているお知らせ, 誤りの説明)。誤りのある1件だけを飛ばす。

    期間や版の書き方の誤りも飛ばす(無視して出すと、出してはいけない相手や時期に出る)。
    """
    version = data.get('format_version') if isinstance(data, dict) else None
    if type(version) is not int or not 1 <= version <= FORMAT_VERSION:
        return [], [f"読めない形です(format_version: {version!r})"]
    entries = data.get('notices')
    if not isinstance(entries, list):
        return [], ["notices の一覧がありません"]
    notices: list[Notice] = []
    problems: list[str] = []
    for number, entry in enumerate(entries, start=1):
        try:
            notice = _parse_notice(entry, problems)
            if any(notice.id == other.id for other in notices):
                raise NoticeError(f"id が重なっています: {notice.id}")
        except NoticeError as e:
            problems.append(f"{number} 件目: {e}")
            continue
        notices.append(notice)
    return notices, problems


def is_due(notice: Notice, app_version: str, today: date) -> bool:
    version = (_parse_version(app_version) + (0, 0, 0))[:3]
    return ((notice.start is None or notice.start <= today)
            and (notice.end is None or today <= notice.end)
            and (not notice.min_version or _parse_version(notice.min_version) <= version)
            and (not notice.max_version or version <= _parse_version(notice.max_version)))


def pick_notice(notices: list[Notice], app_version: str, today: date, dismissed_ids: Collection[str],
                shown_ids: Sequence[str]) -> Notice | None:
    """「次回から表示しない」にしていないもののうち、まだ出していない1件(JSON で先に書いてある順)。

    全部出したことがあれば、出したのがいちばん前のもの(印を付けない人にも、かわるがわる出る)。
    shown_ids は出した順で、最後が直近。
    """
    due = [n for n in notices if n.id not in dismissed_ids and is_due(n, app_version, today)]
    return min(due, key=lambda n: shown_ids.index(n.id) if n.id in shown_ids else -1, default=None)


class _RedirectsStayOnSite(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if not is_allowed_url(newurl):
            raise urllib.error.URLError(f"決めた場所の外へ転送されました: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _never_cancelled() -> bool:
    return False


def _download(url: str, max_bytes: int, is_cancelled: Callable[[], bool]) -> bytes:
    if not is_allowed_url(url):
        raise ValueError(f"決めた場所の外です: {url}")
    request = urllib.request.Request(url, headers={'User-Agent': 'Graphica-startup-notice'})
    deadline = time.monotonic() + _TOTAL_TIMEOUT_SEC
    data = b''
    opener = urllib.request.build_opener(_RedirectsStayOnSite, urllib.request.HTTPSHandler(context=https_context()))
    with opener.open(request, timeout=_TIMEOUT_SEC) as response:
        while chunk := response.read(_CHUNK_BYTES):
            data += chunk
            if len(data) > max_bytes:
                raise ValueError(f"大きすぎます(上限 {max_bytes} バイト): {url}")
            if is_cancelled() or time.monotonic() > deadline:
                raise TimeoutError(f"読み終わる前にやめました: {url}")
    return data


def check_for_notice(app_version: str, dismissed_ids: Collection[str], shown_ids: Sequence[str], today: date,
                     is_cancelled: Callable[[], bool] = _never_cancelled,
                     **_ignored: Any) -> tuple[Notice, bytes | None] | None:
    """TaskRunner 用。(出すお知らせ, 画像の中身か None)。無いとき・読めないときは None(ログだけ残す)。"""
    try:
        data = json.loads(_download(NOTICES_URL, MAX_JSON_BYTES, is_cancelled).decode('utf-8-sig'))
    except (OSError, ValueError, RecursionError, http.client.HTTPException) as e:
        logger.info("お知らせを読めませんでした(オフライン等の可能性): %s", e)
        return None
    notices, problems = parse_notices(data)
    for problem in problems:
        logger.warning("お知らせの書き方の誤り: %s", problem)
    notice = pick_notice(notices, app_version, today, dismissed_ids, shown_ids)
    if notice is None:
        return None
    image = None
    if notice.image and not is_cancelled():
        try:
            image = _download(notice.image, MAX_IMAGE_BYTES, is_cancelled)
        except (OSError, ValueError, http.client.HTTPException) as e:
            logger.info("お知らせの画像を読めませんでした(画像なしで出します): %s", e)
    return notice, image
