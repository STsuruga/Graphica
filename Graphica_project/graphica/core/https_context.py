"""外と通信するときの証明書の確かめ方。通信する所は、必ず https_context() を渡す。

Windows の証明書の置き場所に期限切れの中間証明書が残っていると、OpenSSL はサーバーが送ってくる有効なものより、手元の
期限切れのほうを先に使い、正しいサイトまで断ってしまう。期限切れのものだけを除く(検証とホスト名の確認は弱めない)。
"""
import logging
import ssl
import sys
import time

logger = logging.getLogger(__name__)


def https_context() -> ssl.SSLContext | None:
    """urlopen / HTTPSHandler の context に渡すもの。None なら Python の既定のまま(Windows 以外か、期限切れが無いとき)。"""
    if sys.platform != "win32":
        return None
    try:
        return _without_expired(ssl.create_default_context(), time.time())
    except (OSError, ValueError) as e:
        logger.warning("期限切れの証明書を除けませんでした(既定のまま通信します): %s", e)
        return None


def _without_expired(context: ssl.SSLContext, now: float) -> ssl.SSLContext | None:
    """context の証明書のうち、期限切れでないものだけで作り直す。期限切れが無ければ None。"""
    infos, certs = context.get_ca_certs(), context.get_ca_certs(binary_form=True)
    valid = [cert for info, cert in zip(infos, certs, strict=True)
             if ssl.cert_time_to_seconds(str(info['notAfter'])) >= now]
    if not valid or len(valid) == len(certs):
        return None
    result = ssl.create_default_context(cadata=b''.join(valid))
    # 既定(http.client)と同じ名乗り
    result.set_alpn_protocols(['http/1.1'])
    return result
