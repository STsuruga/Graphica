"""期限切れの証明書を除いて通信すること(core/https_context.py)。通信はせず、メモリーの中で TLS のやり取りをする。"""
import io
import re
import ssl
import urllib.request
from pathlib import Path

import pytest

import graphica
import graphica.core.https_context as https_module
from graphica.core import plugin_updates, startup_notice, update_check
from graphica.core.https_context import https_context
from graphica.gui import updater

TLS = Path(__file__).parent / "fixtures" / "tls"
PACKAGE = Path(graphica.__file__).parent


def der(name):
    return ssl.PEM_cert_to_DER_cert((TLS / f"{name}.pem").read_text(encoding="ascii"))


@pytest.fixture
def store(monkeypatch):
    """Windows の証明書の置き場所の代わり。store(名前, ...) で中身を決める。"""
    def fill(*names):
        monkeypatch.setattr(https_module.sys, "platform", "win32")
        monkeypatch.setattr(ssl.SSLContext, "load_default_certs", lambda self, *args: self.load_verify_locations(
            cadata=b"".join(der(name) for name in names)))
    return fill


def handshake(context, host="good.test"):
    """server.pem のサーバーにつなぐ。断るときは ssl.SSLCertVerificationError。"""
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(TLS / "server.pem")
    to_server, to_client = ssl.MemoryBIO(), ssl.MemoryBIO()
    client = context.wrap_bio(to_client, to_server, server_hostname=host)
    server = server_context.wrap_bio(to_server, to_client, server_side=True)
    waiting = [client, server]
    for _ in range(10):
        for side in list(waiting):
            try:
                side.do_handshake()
                waiting.remove(side)
            except ssl.SSLWantReadError:
                pass
        if not waiting:
            return
    pytest.fail("やり取りが終わらない")


def test_an_expired_certificate_in_the_store_no_longer_blocks_a_good_site(store):
    store("root", "sub_expired")
    with pytest.raises(ssl.SSLCertVerificationError, match="expired"):
        handshake(ssl.create_default_context())  # 今までの動き
    handshake(https_context())


def test_only_the_expired_ones_are_removed(store):
    store("root", "sub_expired", "sub")
    assert sorted(https_context().get_ca_certs(binary_form=True)) == sorted([der("root"), der("sub")])


def test_the_checks_are_as_strict_as_the_default(store):
    store("root", "sub_expired")
    context, default = https_context(), ssl.create_default_context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    for name in ("verify_mode", "check_hostname", "verify_flags", "minimum_version", "options"):
        assert getattr(context, name) == getattr(default, name), name
    with pytest.raises(ssl.SSLCertVerificationError, match="[Hh]ostname mismatch"):
        handshake(context, "other.test")


def test_an_unknown_issuer_is_still_refused(store):
    store("sub_expired", "sub")  # 大元の証明書を知らない
    context = https_context()
    context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN  # 3.13 からの既定では、置き場所にある中間証明書も大元として扱う
    with pytest.raises(ssl.SSLCertVerificationError, match="unable to get"):
        handshake(context)


def test_nothing_changes_without_an_expired_one(store):
    store("root", "sub")
    assert https_context() is None


def test_nothing_is_removed_when_all_are_expired(store):
    store("sub_expired")
    assert https_context() is None


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_nothing_changes_on_other_systems(store, monkeypatch, platform):
    store("root", "sub_expired")
    monkeypatch.setattr(https_module.sys, "platform", platform)
    assert https_context() is None


def test_a_store_that_cannot_be_read_falls_back_to_the_default(store, monkeypatch, caplog):
    store("root", "sub_expired")

    def broken(cert_time):
        raise ValueError("読めない日付")

    monkeypatch.setattr(ssl, "cert_time_to_seconds", broken)
    assert https_context() is None
    assert "読めない日付" in caplog.text


# --- 通信する所が使っていること ---

class Response(io.BytesIO):
    headers = {}


@pytest.fixture
def used(monkeypatch):
    """通信に使われた context の一覧と、https_context() の代わりに渡すもの。"""
    contexts, given = [], ssl.create_default_context()
    for module in (update_check, plugin_updates, startup_notice, updater):
        monkeypatch.setattr(module, "https_context", lambda: given)

    def urlopen(request, timeout=None, context=None):
        contexts.append(context)
        return Response(b"{}")

    def open_with_opener(opener, request, timeout=None):
        contexts.extend(h._context for h in opener.handlers if isinstance(h, urllib.request.HTTPSHandler))
        return Response(b"{}")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", open_with_opener)
    return contexts, given


@pytest.mark.parametrize("connect", [
    lambda folder: update_check.fetch_latest_release_info(),
    lambda folder: plugin_updates.fetch_plugin_index(),
    lambda folder: plugin_updates.fetch_latest_plugin_release("STsuruga/sample"),
    lambda folder: startup_notice._download(startup_notice.NOTICES_URL, 100, lambda: False),
    lambda folder: updater.download_file("https://github.com/STsuruga/a.zip", str(folder / "a.zip")),
], ids=["update_check", "plugin index", "plugin release", "startup_notice", "updater"])
def test_every_connection_uses_it(used, tmp_path, connect):
    contexts, given = used
    connect(tmp_path)
    assert contexts == [given]


def test_no_connection_is_made_without_it():
    """新しく通信する所を足して、渡し忘れたときに気づくため。"""
    calls = re.compile(r"\b(urlopen|build_opener|HTTPSConnection|urlretrieve)\(")
    found = {}
    for path in PACKAGE.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if count := len(calls.findall(text)):
            found[path.name] = (count, text.count("context=https_context()"))
    assert found == {name: (1, 1) for name in ("update_check.py", "plugin_updates.py", "startup_notice.py", "updater.py")}
