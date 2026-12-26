"""描く役(--render-worker)を本当に起動して、約束の見本のとおりに答えるかを確かめる。"""
import json
import os
import subprocess
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import check_render_worker as checker  # noqa: E402

from graphica.core.render_protocol import TOKEN_ENV, WORKER_FLAG  # noqa: E402
from graphica.gui import render_worker  # noqa: E402

COMMAND = [sys.executable, "-m", "graphica"]


@pytest.fixture
def user_folder(tmp_path):
    folder = tmp_path / "user"
    folder.mkdir()
    return folder


@pytest.fixture
def caller(user_folder, monkeypatch):
    monkeypatch.chdir(checker.ROOT)
    # 開発機に入っているプラグインと、本物のログに触れない
    env = {**os.environ, "LOCALAPPDATA": str(user_folder), "HOME": str(user_folder)}
    caller = checker.Caller(COMMAND, env=env)
    yield caller
    caller.kill()


def test_the_worker_answers_every_example_and_ends_when_the_caller_is_gone(caller, tmp_path):
    hello = caller.hello()
    assert (hello["type"], hello["protocol"], hello["token"]) == ("hello", [1, 0], caller.token)
    assert {"render.png", "render.pdf", "render.svg", "render.font", "frames"} <= set(hello["features"])
    assert hello["graphica"] and hello["project_format_max"] >= 1

    for line in (b"not json\n", b"\n"):
        caller.write(line)
        reply = caller.read()
        assert (reply["type"], reply["id"], reply["code"]) == ("error", None, "bad_request")

    for number, example in enumerate(checker.load_examples(), start=1):
        request = checker.request_for(example, number, tmp_path)
        assert checker.problems_with(example, request, checker.ask(caller, example, request)) == [], example["name"]

    assert caller.hang_up() == 0


def test_the_worker_ends_when_the_caller_leaves_in_the_middle(caller, tmp_path):
    caller.hello()
    examples = {example["name"]: example for example in checker.load_examples()}
    caller.send(checker.request_for(examples["all_formats"], 1, tmp_path))
    assert caller.hang_up() == 0


def test_a_request_sent_while_the_worker_is_writing_is_answered(caller, tmp_path):
    """返事を書いている間に届いた頼みは、届いた知らせがもう済んでいるので、次の知らせを待つと止まったままになる。"""
    caller.hello()
    line = next(example for example in checker.load_examples() if example["name"] == "line")
    for turn in range(5):
        first = 10 * turn
        # 返事に種類の名前がそのまま入る。受け取る量を絞ると、描く役は大きな返事を書いている途中で止まる
        caller.socket.setReadBufferSize(1024)
        caller.send({"type": "x" * 500_000, "id": first})
        time.sleep(0.3)
        # 書けるまで待つ関数は、返事も受け取って描く役の書き込みを終わらせてしまうので、渡すだけにする
        for request in ({"type": "y", "id": first + 1}, checker.request_for(line, first + 2, tmp_path)):
            caller.socket.write(json.dumps(request).encode("utf-8") + b"\n")
        caller.socket.flush()
        time.sleep(0.3)
        caller.socket.setReadBufferSize(0)
        assert [caller.read(timeout=60)["id"] for _ in range(3)] == [first, first + 1, first + 2]
    assert caller.hang_up() == 0


def test_the_worker_does_not_open_a_window_without_a_name():
    env = {**os.environ, TOKEN_ENV: "x"}
    done = subprocess.run([*COMMAND, WORKER_FLAG], cwd=checker.ROOT, env=env, timeout=60)
    assert done.returncode == render_worker.EXIT_NO_NAME


def test_the_worker_ends_when_nobody_listens(user_folder):
    env = {**os.environ, "LOCALAPPDATA": str(user_folder), "HOME": str(user_folder)}
    done = subprocess.run([*COMMAND, WORKER_FLAG, "graphica-no-such-name"], cwd=checker.ROOT, env=env, timeout=60)
    assert done.returncode == render_worker.EXIT_NOT_CONNECTED


def test_a_line_without_an_end_is_refused(monkeypatch):
    class Socket:
        def __init__(self):
            self.sent = b""

        def bytesAvailable(self):
            return 1

        def readAll(self):
            return b"x" * 4096

        def write(self, data):
            self.sent += data

        def bytesToWrite(self):
            return 0

        def state(self):
            return render_worker.QLocalSocket.LocalSocketState.ConnectedState

    monkeypatch.setattr(render_worker, "MAX_LINE_BYTES", 10000)
    socket = Socket()
    render_worker.Worker(socket).serve("t")
    hello, error = (json.loads(line) for line in socket.sent.splitlines())
    assert (hello["type"], error["code"], error["id"]) == ("hello", "bad_request", None)


def test_the_samples_are_what_the_script_makes(tmp_path, monkeypatch):
    """見本のファイルを手で直さない。形を変えるときは scripts/make_render_samples.py を直して作り直す。"""
    import make_render_samples
    monkeypatch.setattr(make_render_samples, "SAMPLES_DIR", tmp_path)
    make_render_samples.main()
    samples = checker.PROTOCOL_DIR / "samples"
    assert sorted(path.name for path in samples.iterdir()) == sorted(path.name for path in tmp_path.iterdir())
    for path in tmp_path.iterdir():
        # git が改行を CRLF に変えていることがある
        made, kept = (file.read_bytes().replace(b"\r\n", b"\n") for file in (path, samples / path.name))
        assert made == kept, path.name


def test_plugins_disabled_on_this_pc_stay_disabled(monkeypatch):
    from graphica.core import plugin_api
    from graphica.gui import app_settings
    given = {}
    monkeypatch.setattr(plugin_api, "load_plugins_once", lambda paths, disabled_names=(): given.update(names=set(disabled_names)))
    monkeypatch.setattr(app_settings, "disabled_plugin_names", lambda settings: {"mass_spec"})
    monkeypatch.setattr(render_worker.gc, "freeze", lambda: None)
    render_worker._prepare()
    assert given == {"names": {"mass_spec"}}
