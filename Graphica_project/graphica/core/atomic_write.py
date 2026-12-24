"""ファイルを書き終えてから置き換える。途中で失敗しても、元のファイルは変わらない。"""
import os
import secrets
import shutil
import time
from typing import Any

# 同期アプリやウイルス対策ソフトが一瞬だけ開いていることがある
_REPLACE_RETRY_SECONDS = (0.05, 0.1, 0.2, 0.4)


def write_text_atomically(path: str, text: str) -> None:
    """text を UTF-8 で path に書く(改行は OS のもの)。失敗したら例外にし、path は書く前のまま残す。"""
    write_bytes_atomically(path, text.replace('\n', os.linesep).encode('utf-8'))


def write_csv_atomically(path: str, table: Any) -> None:
    """DataFrame を CSV で path に書く。失敗したときは write_text_atomically と同じ。"""
    # utf-8-sig でないと、Excel で開いたとき日本語が化ける
    write_bytes_atomically(path, table.to_csv(index=False).encode('utf-8-sig'))


def write_bytes_atomically(path: str, data: bytes) -> None:
    """data を path に書く。失敗したら例外にし、path は書く前のまま残す。"""
    # リンクに置き換えると、リンクが普通のファイルになって元のファイルが更新されない
    target = os.path.realpath(path) if os.path.islink(path) else path
    exists = os.path.exists(target)
    # macOS では、読み取り専用のファイルも置き換えだけならできてしまう。フォルダには置き換えられない
    if exists and (os.path.isdir(target) or not os.access(target, os.W_OK)):
        raise PermissionError(13, "Permission denied", path)

    # 置き換えが一瞬で済むのは同じドライブの中だけ。~ で始まり .tmp で終わる名前は、Dropbox が同期しない
    temporary = os.path.join(os.path.dirname(target), f"~graphica-{secrets.token_hex(4)}.tmp")
    try:
        with open(temporary, 'xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if exists:
            shutil.copymode(target, temporary)
        _replace(temporary, target)
    except OSError as error:
        if error.filename == temporary:
            # 利用者が知らない一時ファイルの名前を、エラーの文に出さない
            raise OSError(error.errno, error.strerror, path) from error
        raise
    finally:
        # 置き換えた後は、もう無い
        if os.path.exists(temporary):
            try:
                os.remove(temporary)
            except OSError:
                pass


def _replace(source: str, target: str) -> None:
    for seconds in _REPLACE_RETRY_SECONDS:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(seconds)
    os.replace(source, target)
