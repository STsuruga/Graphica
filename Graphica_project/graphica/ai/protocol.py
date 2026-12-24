"""MCP(標準入出力、操作だけ)のメッセージの受け答え。通信も Graphica も知らない。

2026-07-28 版は最初の握手(initialize)が無く、要求ごとに版を書いてくる。今の AI のアプリの多くは握手のある古い版で
つないでくるので、両方に答える。仕様: https://modelcontextprotocol.io/specification/
"""
import json
from typing import Any, Callable

MODERN_VERSIONS = ("2026-07-28",)
HANDSHAKE_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

_META_VERSION = "io.modelcontextprotocol/protocolVersion"
_META_CLIENT = "io.modelcontextprotocol/clientInfo"
_META_SERVER = "io.modelcontextprotocol/serverInfo"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
UNSUPPORTED_VERSION = -32022


class ProtocolError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


class McpServer:
    """call_tool(名前, 引数, 相手のアプリ名) は {"content": [...], "isError": bool} を返す。"""

    def __init__(self, tools: tuple[dict[str, Any], ...], call_tool: Callable[[str, dict[str, Any], str], dict[str, Any]],
                 version: str, instructions: str = "") -> None:
        self._tools = tools
        self._call_tool = call_tool
        self._info = {"name": "graphica", "title": "Graphica", "version": version}
        self._instructions = instructions
        self._client_name = ""

    def handle_line(self, line: bytes) -> bytes | None:
        """1行の要求に1行で答える。通知には答えない(None)。"""
        try:
            message = json.loads(line.decode("utf-8"))
        except ValueError:
            return self._error(None, ProtocolError(PARSE_ERROR, "Parse error"))
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            if isinstance(message, dict) and ("result" in message or "error" in message):
                return None
            return self._error(None, ProtocolError(INVALID_REQUEST, "Invalid request"))
        if "id" not in message:
            return None
        try:
            params = message.get("params")
            params = {} if params is None else params
            if not isinstance(params, dict):
                raise ProtocolError(INVALID_PARAMS, "params must be an object")
            result = self._handle(message["method"], params)
        except ProtocolError as e:
            return self._error(message["id"], e)
        return self._encode({"jsonrpc": "2.0", "id": message["id"], "result": result})

    def _handle(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            return self._initialize(params)
        meta = params.get("_meta")
        meta = meta if isinstance(meta, dict) else {}
        version = meta.get(_META_VERSION)
        modern = version is not None
        if modern:
            if version not in MODERN_VERSIONS:
                raise ProtocolError(UNSUPPORTED_VERSION, "Unsupported protocol version",
                                    {"supported": [*MODERN_VERSIONS, *HANDSHAKE_VERSIONS], "requested": version})
            self._remember_client(meta.get(_META_CLIENT))
        # 操作の一覧は版ごとに固定だが、Graphica を更新したら変わるので長くは覚えさせない
        cache = {"ttlMs": 60_000, "cacheScope": "private"}
        if method == "server/discover":
            return {"resultType": "complete", "supportedVersions": [*MODERN_VERSIONS, *HANDSHAKE_VERSIONS],
                    "capabilities": {"tools": {}}, "instructions": self._instructions, **cache,
                    "_meta": {_META_SERVER: self._info}}
        if method == "ping":
            return {}
        if method == "tools/list":
            result: dict[str, Any] = {"tools": list(self._tools)}
            return {"resultType": "complete", **result, **cache} if modern else result
        if method == "tools/call":
            result = self._call(params)
            return {"resultType": "complete", **result} if modern else result
        raise ProtocolError(METHOD_NOT_FOUND, f"Method not found: {method}")

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        self._remember_client(params.get("clientInfo"))
        asked = params.get("protocolVersion")
        return {"protocolVersion": asked if asked in HANDSHAKE_VERSIONS else HANDSHAKE_VERSIONS[0],
                "capabilities": {"tools": {}}, "serverInfo": self._info, "instructions": self._instructions}

    def _remember_client(self, info: Any) -> None:
        if isinstance(info, dict):
            for key in ("title", "name"):
                name = info.get(key)
                if isinstance(name, str) and name:
                    self._client_name = name
                    return

    def _call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments")
        arguments = {} if arguments is None else arguments
        if name not in {tool["name"] for tool in self._tools}:
            raise ProtocolError(INVALID_PARAMS, f"Unknown tool: {name}")
        if not isinstance(arguments, dict):
            raise ProtocolError(INVALID_PARAMS, "arguments must be an object")
        try:
            return self._call_tool(str(name), arguments, self._client_name)
        except Exception as e:  # 1回の失敗で橋渡しごと落とさない
            raise ProtocolError(INTERNAL_ERROR, f"Internal error: {type(e).__name__}") from e

    def _error(self, request_id: Any, error: ProtocolError) -> bytes:
        body: dict[str, Any] = {"code": error.code, "message": str(error)}
        if error.data is not None:
            body["data"] = error.data
        return self._encode({"jsonrpc": "2.0", "id": request_id, "error": body})

    @staticmethod
    def _encode(message: dict[str, Any]) -> bytes:
        return json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"
