"""AI のアプリに Graphica を登録するための文(利用者が写して貼る)。ほかのアプリの設定ファイルは書き換えない。"""
import json
import os
import shlex
import sys
from dataclasses import dataclass
from typing import Callable

from graphica.ai.bridge import BRIDGE_FLAG

SERVER_NAME = "graphica"


def bridge_command() -> list[str]:
    """AI のアプリが橋渡しを起動するコマンド。"""
    if getattr(sys, "frozen", False):
        return [sys.executable, BRIDGE_FLAG]
    folder, name = os.path.split(sys.executable)
    console = os.path.join(folder, name.lower().replace("pythonw", "python"))
    return [console if os.path.exists(console) else sys.executable, "-m", "graphica.ai.bridge"]


def _shell(command: list[str]) -> str:
    if sys.platform == "win32":
        return " ".join(f'"{part}"' if " " in part or part == command[0] else part for part in command)
    return shlex.join(command)


def _json_config(command: list[str]) -> str:
    entry = {"command": command[0], "args": command[1:]}
    return json.dumps({"mcpServers": {SERVER_NAME: entry}}, ensure_ascii=False, indent=2)


def _codex_config(command: list[str]) -> str:
    # TOML の文字列と配列は、JSON の書き方がそのまま使える
    return (f"[mcp_servers.{SERVER_NAME}]\ncommand = {json.dumps(command[0], ensure_ascii=False)}\n"
            f"args = {json.dumps(command[1:], ensure_ascii=False)}")


@dataclass(frozen=True)
class AiClient:
    key: str
    name: str
    hint: str  # 日本語の原文。画面に出すときに tr() する
    build: Callable[[list[str]], str]

    def text(self) -> str:
        return self.build(bridge_command())


AI_CLIENTS: tuple[AiClient, ...] = (
    AiClient("claude_desktop", "Claude(デスクトップアプリ)",
             "Claude の「設定 ▸ 開発者 ▸ 構成を編集」で開くファイル(claude_desktop_config.json)に貼り、Claude を起動し直します。"
             "すでに mcpServers があるときは、その中に graphica の部分だけを足してください。", _json_config),
    AiClient("claude_code", "Claude Code",
             "ターミナル(PowerShell など)に貼って実行します。",
             lambda c: f"claude mcp add --scope user {SERVER_NAME} -- {_shell(c)}"),
    AiClient("gemini_cli", "Gemini CLI",
             "ホームフォルダの .gemini/settings.json に貼ります。すでに mcpServers があるときは、その中に graphica の部分だけを"
             "足してください。", _json_config),
    AiClient("codex", "Codex・ChatGPT(デスクトップアプリ)",
             "ホームフォルダの .codex/config.toml の末尾に貼り、アプリを起動し直します。", _codex_config),
)
