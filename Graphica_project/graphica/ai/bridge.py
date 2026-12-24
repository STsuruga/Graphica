"""AI のアプリが起動する、標準入出力の MCP サーバー。動いている Graphica に依頼を渡し、返事を返すだけ。

Graphica.exe --ai-bridge か python -m graphica.ai.bridge で動く。標準出力には MCP の返事以外を書かないこと。
"""
import json
import os
import sys
from typing import Any, BinaryIO

from PySide6.QtNetwork import QLocalSocket

from graphica.ai.link_file import read_link_info
from graphica.ai.protocol import McpServer
from graphica.ai.tools import INSTRUCTIONS, TOOLS
from graphica.core.version import __version__

BRIDGE_FLAG = "--ai-bridge"
CONNECT_TIMEOUT_MS = 2000
# 利用者が許可を選ぶ間も待つ。操作の時間切れが 60 秒の AI のアプリがある(Codex)ので、それより先に答える
ANSWER_TIMEOUT_MS = 50_000

NOT_RUNNING = ("Graphica is not reachable. Ask the user to start Graphica and to turn on AI integration in "
               "Preferences > AI integration (環境設定 ▸ AI 連携).")
NO_ANSWER = ("Graphica has not answered yet. It may be waiting for the user's permission in its window. "
             "Ask the user to answer there, then call this tool again.")


def _failure(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": True}


def ask_graphica(tool: str, arguments: dict[str, Any], client: str) -> dict[str, Any]:
    info = read_link_info()
    if info is None:
        return _failure(NOT_RUNNING)
    socket = QLocalSocket()
    socket.connectToServer(info.name)
    if not socket.waitForConnected(CONNECT_TIMEOUT_MS):
        return _failure(NOT_RUNNING)
    request = {"token": info.token, "tool": tool, "arguments": arguments, "client": client}
    socket.write(json.dumps(request).encode("utf-8") + b"\n")
    chunks: list[bytes] = []
    while not (chunks and chunks[-1].endswith(b"\n")):
        if not socket.bytesAvailable() and not socket.waitForReadyRead(ANSWER_TIMEOUT_MS):
            closed = socket.state() != QLocalSocket.LocalSocketState.ConnectedState
            socket.abort()
            return _failure(NOT_RUNNING if closed else NO_ANSWER)
        chunks.append(bytes(socket.readAll().data()))
    socket.disconnectFromServer()
    answer = json.loads(b"".join(chunks).decode("utf-8"))
    if "error" in answer:
        return _failure(str(answer["error"]))
    content: list[dict[str, Any]] = [{"type": "text", "text": json.dumps(answer["result"], ensure_ascii=False)}]
    if answer.get("image"):
        content.append({"type": "image", "data": answer["image"], "mimeType": "image/png"})
    return {"content": content, "isError": False}


def serve(stdin: BinaryIO, stdout: BinaryIO) -> int:
    server = McpServer(TOOLS, ask_graphica, __version__, INSTRUCTIONS)
    for line in iter(stdin.readline, b""):
        if not line.strip():
            continue
        reply = server.handle_line(line)
        if reply is not None:
            stdout.write(reply)
            stdout.flush()
    return 0


def main() -> int:
    if sys.stdin is None or sys.stdout is None:  # 窓用の exe を、AI のアプリからではなく直接起動した
        return 1
    # 文字の変換(Windows では cp932)と改行の変換を通さない
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    try:
        return serve(stdin, stdout)
    except (OSError, KeyboardInterrupt):
        # AI のアプリが先に終わった。終了処理の flush でも失敗するので、標準出力を捨て先に向けておく
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), stdout.fileno())
        except (OSError, ValueError):
            pass
        return 0


if __name__ == "__main__":
    sys.exit(main())
