"""AI 連携のうち画面を使わない部分: MCP の受け答え、見た目の設定の表、受け口の情報、登録の文。"""
import io
import json
import subprocess
import sys

import pytest

from graphica.ai import bridge, link_file, registration
from graphica.ai.look_settings import DATASET_FIELDS, GRAPH_FIELDS, LookField, parse_settings, shown_settings
from graphica.ai.protocol import HANDSHAKE_VERSIONS, MODERN_VERSIONS, McpServer
from graphica.ai.tools import INSTRUCTIONS, TOOLS

MODERN_META = {"io.modelcontextprotocol/protocolVersion": MODERN_VERSIONS[0],
               "io.modelcontextprotocol/clientCapabilities": {},
               "io.modelcontextprotocol/clientInfo": {"name": "new-client", "version": "1"}}


@pytest.fixture
def calls():
    return []


@pytest.fixture
def server(calls):
    def call(tool, arguments, client):
        calls.append((tool, arguments, client))
        return {"content": [{"type": "text", "text": "ok"}], "isError": False}
    return McpServer(TOOLS, call, "1.0", INSTRUCTIONS)


def ask(server, method, params=None, request_id=1):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return json.loads(server.handle_line(json.dumps(message).encode()))


def test_handshake_client(server, calls):
    result = ask(server, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "old-client", "version": "1"}})["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "graphica" and result["instructions"]
    assert server.handle_line(b'{"jsonrpc":"2.0","method":"notifications/initialized"}') is None
    assert ask(server, "ping")["result"] == {}
    listed = ask(server, "tools/list")["result"]
    assert "resultType" not in listed and len(listed["tools"]) == 5
    ask(server, "tools/call", {"name": "get_overview"})
    assert calls == [("get_overview", {}, "old-client")]


def test_unknown_handshake_version_gets_one_we_support(server):
    result = ask(server, "initialize", {"protocolVersion": "1999-01-01"})["result"]
    assert result["protocolVersion"] == HANDSHAKE_VERSIONS[0]


def test_client_without_handshake(server, calls):
    found = ask(server, "server/discover", {"_meta": MODERN_META})["result"]
    assert found["supportedVersions"][0] == MODERN_VERSIONS[0]
    assert found["resultType"] == "complete" and "ttlMs" in found and "cacheScope" in found
    assert ask(server, "tools/list", {"_meta": MODERN_META})["result"]["resultType"] == "complete"
    called = ask(server, "tools/call", {"name": "get_look", "arguments": {"tab_id": "t"}, "_meta": MODERN_META})
    assert called["result"]["resultType"] == "complete"
    assert calls == [("get_look", {"tab_id": "t"}, "new-client")]


def test_unsupported_version_lists_the_supported_ones(server):
    meta = {**MODERN_META, "io.modelcontextprotocol/protocolVersion": "2099-01-01"}
    error = ask(server, "tools/list", {"_meta": meta})["error"]
    assert error["code"] == -32022 and MODERN_VERSIONS[0] in error["data"]["supported"]


@pytest.mark.parametrize("line, code", [
    (b"not json", -32700), (b"\xff\xfe", -32700), (b"[]", -32600), (b'{"id":1}', -32600),
    (b'{"id":1,"method":"nope"}', -32601), (b'{"id":1,"method":"tools/list","params":[]}', -32602),
    (b'{"id":1,"method":"tools/call","params":{"name":"delete_everything"}}', -32602),
    (b'{"id":1,"method":"tools/call","params":{"name":"get_look","arguments":[]}}', -32602),
])
def test_bad_messages_get_an_error_and_do_not_stop_the_server(server, calls, line, code):
    assert json.loads(server.handle_line(line))["error"]["code"] == code
    assert calls == []


def test_a_failing_tool_does_not_stop_the_server():
    def call(*_args):
        raise RuntimeError("secret detail")
    reply = ask(McpServer(TOOLS, call, "1.0"), "tools/call", {"name": "get_overview"})
    assert reply["error"]["code"] == -32603 and "secret" not in reply["error"]["message"]


def test_bridge_answers_one_line_per_request_in_utf8(monkeypatch):
    monkeypatch.setattr(bridge, "ask_graphica", lambda *_a: {"content": [{"type": "text", "text": "時間"}], "isError": False})
    out = io.BytesIO()
    source = b'{"id":1,"method":"tools/call","params":{"name":"get_overview"}}\n\n{"id":2,"method":"ping"}\n'
    assert bridge.serve(io.BytesIO(source), out) == 0
    lines = out.getvalue().splitlines()
    assert [json.loads(line)["id"] for line in lines] == [1, 2]
    assert "時間".encode() in lines[0]


def test_bridge_tells_how_to_turn_it_on_when_graphica_is_not_running(qapp):
    link_file.write_link_info(link_file.new_link_info())  # 異常終了で残った情報
    try:
        answer = bridge.ask_graphica("get_overview", {}, "")
    finally:
        link_file.remove_link_info(link_file.read_link_info())
    assert answer["isError"] and "環境設定" in answer["content"][0]["text"]
    assert bridge.ask_graphica("get_overview", {}, "")["isError"]


def test_bridge_does_not_load_heavy_libraries():
    code = ("import sys, graphica.ai.bridge; print(','.join(m for m in ('pandas', 'scipy', 'matplotlib', 'numpy', "
            "'PySide6.QtWidgets', 'graphica.gui') if m in sys.modules))")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""


def test_link_info_is_removed_only_by_its_owner():
    mine, other = link_file.new_link_info(), link_file.new_link_info()
    assert mine != other
    link_file.write_link_info(other)
    link_file.remove_link_info(mine)
    assert link_file.read_link_info() == other
    link_file.remove_link_info(other)
    assert link_file.read_link_info() is None


# --- 見た目の設定の表 ---

def _field(key):
    return next(f for f in GRAPH_FIELDS + DATASET_FIELDS if f.key == key)


@pytest.mark.parametrize("key, value", [
    ("grid_visible", 1), ("x_min", float("nan")), ("x_min", float("inf")), ("x_min", True), ("x_min", 10 ** 400),
    ("x_min", "1"), ("tick_width", 0), ("tick_width", 11), ("legend_columns", 1.5), ("title", 3), ("title", "a" * 501),
    ("color", "red"), ("color", "#12345"), ("color", "#1234567"), ("legend_loc", "outside"), ("marker", None),
    ("tick_font", {}), ("tick_font", {"size": 0}), ("tick_font", {"weight": "bold"}), ("tick_font", {"bold": "yes"}),
    ("tick_font", {"family": " "}),
])
def test_unusable_values_are_refused(key, value):
    with pytest.raises(ValueError):
        _field(key).parse(value)


def test_font_changes_keep_the_rest():
    current = {"family": ["Yu Gothic", "Meiryo"], "size": 9, "weight": "normal", "style": "normal", "stretch": "condensed"}
    assert _field("tick_font").parse({"bold": True, "size": 12}, current) == {**current, "size": 12, "weight": "bold"}
    changed = _field("tick_font").parse({"family": "Arial"}, current)
    assert changed["family"] == ["Arial"] and "stretch" not in changed and changed["size"] == 9
    assert current["family"] == ["Yu Gothic", "Meiryo"]


def test_all_problems_are_reported_at_once():
    with pytest.raises(ValueError) as error:
        parse_settings(GRAPH_FIELDS, {"title": 1, "annotations": [], "grid_visible": True}, lambda _key: None)
    assert "title" in str(error.value) and "annotations: unknown" in str(error.value)


def test_choices_are_shown_by_name():
    assert _field("linestyle").show("--") == "dashed" and _field("linestyle").show("dashed") == "dashed"
    assert _field("marker").show(None) == "none" and _field("marker").show("o") == "circle"
    assert _field("plot_type").show("プラグインの種類") == "プラグインの種類"
    assert _field("x_major_tick_mode").show(1) == "interval"
    assert LookField("v", "number").show(float("nan")) is None


def test_shown_settings_are_plain_json():
    from graphica.core.axis_settings import axis_setting
    json.dumps(shown_settings(GRAPH_FIELDS, lambda key: axis_setting({}, key)))


# --- 登録の文 ---

def test_registration_of_the_exe(monkeypatch):
    exe = r"C:\Program Files\Graphica\Graphica.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", exe)
    monkeypatch.setattr(sys, "platform", "win32")
    texts = {client.key: client.text() for client in registration.AI_CLIENTS}
    assert texts["claude_code"] == f'claude mcp add --scope user graphica -- "{exe}" --ai-bridge'
    for key in ("claude_desktop", "gemini_cli"):
        assert json.loads(texts[key]) == {"mcpServers": {"graphica": {"command": exe, "args": ["--ai-bridge"]}}}
    if sys.version_info >= (3, 11):
        import tomllib
        assert tomllib.loads(texts["codex"]) == {
            "mcp_servers": {"graphica": {"command": exe, "args": ["--ai-bridge"]}}}


def test_registration_from_python(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert registration.bridge_command()[1:] == ["-m", "graphica.ai.bridge"]
