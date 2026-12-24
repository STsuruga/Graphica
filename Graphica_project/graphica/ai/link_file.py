"""動いている Graphica の受け口の名前と合言葉。利用者だけが読めるフォルダに置き、橋渡しがここから読む。

名前を毎回変えるのは、決まった名前だと、同じ PC の別の利用者が先に同じ名前の受け口を作って待ち伏せできるため。
"""
import json
import os
import secrets
from dataclasses import dataclass

from graphica.core.app_paths import get_app_data_dir

LINK_FILE_NAME = "ai_link.json"


@dataclass(frozen=True)
class LinkInfo:
    name: str
    token: str


def link_file_path() -> str:
    return os.path.join(get_app_data_dir(), LINK_FILE_NAME)


def new_link_info() -> LinkInfo:
    # macOS のソケットのパスは 104 バイトまでなので短くする
    return LinkInfo("Graphica-ai-" + secrets.token_hex(8), secrets.token_hex(32))


def write_link_info(info: LinkInfo) -> None:
    path = link_file_path()
    temporary = f"{path}.{os.getpid()}.tmp"
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as f:
        json.dump({"name": info.name, "token": info.token}, f)
    os.replace(temporary, path)


def read_link_info() -> LinkInfo | None:
    try:
        with open(link_file_path(), encoding="utf-8") as f:
            data = json.load(f)
        return LinkInfo(str(data["name"]), str(data["token"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def remove_link_info(info: LinkInfo) -> None:
    """自分が書いたものだけを消す(後から起動した別の Graphica が書き直していれば残す)。"""
    if read_link_info() == info:
        try:
            os.remove(link_file_path())
        except OSError:
            pass
