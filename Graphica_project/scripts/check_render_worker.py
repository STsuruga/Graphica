"""
描く役(--render-worker)を本当に起動し、約束の見本(docs/render_protocol/)のとおりに答えるかを確かめる。

    python scripts/check_render_worker.py [Graphica.exe の場所]

場所を省くと、今の Python で `-m graphica` を起動する。絵は、同じ PC の書き出しと同じ経路で描いたものと画素で比べる。
問題があれば終了コード 1。
"""
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROTOCOL_DIR = ROOT / "docs" / "render_protocol"
MM_PER_INCH = 25.4
HELLO_TIMEOUT_S = 180
REPLY_TIMEOUT_S = 120


class Caller:
    """頼む側。受け口を開いて描く役を起動し、1行ずつやりとりする。"""

    def __init__(self, command, env=None):
        from PySide6.QtNetwork import QLocalServer
        from graphica.core.render_protocol import TOKEN_ENV, WORKER_FLAG
        self.token = secrets.token_hex(16)
        name = f"graphica-render-{secrets.token_hex(8)}"
        self._server = QLocalServer()
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not self._server.listen(name):
            raise RuntimeError(self._server.errorString())
        self.process = subprocess.Popen(
            [*command, WORKER_FLAG, name], env={**(env or os.environ), TOKEN_ENV: self.token})
        self.socket = None
        self._buffer = b''

    def hello(self):
        deadline = time.monotonic() + HELLO_TIMEOUT_S
        while not self._server.waitForNewConnection(500)[0]:
            if self.process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(f"描く役がつなぎに来ません(終了コード {self.process.poll()})")
        self.socket = self._server.nextPendingConnection()
        return self.read(HELLO_TIMEOUT_S)

    def read(self, timeout=REPLY_TIMEOUT_S):
        deadline = time.monotonic() + timeout
        while b'\n' not in self._buffer:
            if not self.socket.bytesAvailable() and not self.socket.waitForReadyRead(500):
                if self.process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"返事がありません(終了コード {self.process.poll()})")
            self._buffer += bytes(self.socket.readAll())
        line, self._buffer = self._buffer.split(b'\n', 1)
        return json.loads(line)

    def write(self, data):
        self.socket.write(data)
        while self.socket.bytesToWrite() and self.socket.waitForBytesWritten(5000):
            pass

    def send(self, message):
        self.write(json.dumps(message, ensure_ascii=False).encode('utf-8') + b'\n')

    def hang_up(self, timeout=30):
        """つながりを切り、描く役の終了コードを返す。"""
        if self.socket is not None:
            self.socket.abort()
        self._server.close()
        return self.process.wait(timeout)

    def kill(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(30)


def load_examples():
    return json.loads((PROTOCOL_DIR / "examples.json").read_text(encoding='utf-8'))


def request_for(example, request_id, folder):
    """見本の頼みに、番号とファイルの場所を入れたもの。"""
    return {
        'type': 'render', 'id': request_id, 'project': str(PROTOCOL_DIR / example['project']),
        'outputs': {fmt: str(Path(folder) / f"{example['name']}.{fmt}") for fmt in example['outputs']},
        **example['request'],
    }


def problems_with(example, request, replies):
    """見本に書いた答えと違うところ。"""
    expected = example['expected']
    if 'error' in expected:
        reply = replies[0]
        found = []
        if (reply['type'], reply.get('code'), reply['id']) != ('error', expected['error'], request['id']):
            found.append(f"{expected['error']} のはずが {reply}")
        if any(os.path.exists(target) for target in request['outputs'].values()):
            found.append("失敗したのにファイルがあります")
        return found
    found = []
    if [reply.get('output') for reply in replies] != example['outputs']:
        return [f"{example['outputs']} の順に返るはずが {replies}"]
    for reply in replies:
        grew = reply['size_mm'] != request['size_mm']
        codes = [warning['code'] for warning in reply['warnings']]
        if grew != expected.get('grows', False) or grew != ('size_changed' in codes):
            found.append(f"大きさが違います: {reply}")
        if 'warnings' in expected and codes != expected['warnings']:
            found.append(f"知らせが違います: {reply['warnings']}")
        if len(reply['frames_mm']) != expected['frames'] or not all(
                x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= reply['size_mm'][0] and y + h <= reply['size_mm'][1]
                for x, y, w, h in reply['frames_mm']):
            found.append(f"枠が違います: {reply['frames_mm']}")
        if not reply['fonts'] or reply['fonts'] != expected.get('fonts', reply['fonts']):
            found.append(f"書体が違います: {reply['fonts']}")
        if not os.path.getsize(request['outputs'][reply['output']]):
            found.append("ファイルが空です")
    return found


def ask(caller, example, request):
    """頼みを送って、返事を全部受け取る。失敗の返事が来たら、そこで終わり。"""
    caller.send(request)
    replies = []
    for _output in example['outputs']:
        replies.append(caller.read())
        if replies[-1]['type'] == 'error':
            break
    return replies


def draw_by_export(request, target):
    """画面からの一括書き出しと同じ経路で描いた PNG。"""
    from graphica.gui.canvas import _HeadlessRenderCanvas
    from graphica.gui.export_settings import save_figure
    from graphica.models.project import ProjectModel
    project = ProjectModel()
    project.load_project(request['project'])
    width, height = (side / MM_PER_INCH for side in request['size_mm'])
    canvas = _HeadlessRenderCanvas(width=width, height=height, dpi=request['dpi'])
    canvas.redraw_project(project, full_resolution=True)
    save_figure(canvas.fig, str(target), 'png', dpi=request['dpi'], transparent=False)


def same_picture(first, second):
    import numpy as np
    from PIL import Image
    with Image.open(first) as a, Image.open(second) as b:
        return a.size == b.size and np.array_equal(np.asarray(a), np.asarray(b))


def main():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.path.insert(0, str(ROOT))
    import logging
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841

    command = sys.argv[1:2] or [sys.executable, '-m', 'graphica']
    caller = Caller(command)
    problems = []
    try:
        hello = caller.hello()
        print("hello:", {**hello, 'token': '…'})
        if hello['type'] != 'hello' or hello['token'] != caller.token:
            problems.append("最初の hello か合言葉が違います")
        with tempfile.TemporaryDirectory() as folder:
            for number, example in enumerate(load_examples(), start=1):
                request = request_for(example, number, folder)
                started = time.monotonic()
                replies = ask(caller, example, request)
                found = problems_with(example, request, replies)
                if not found and 'error' not in example['expected'] and set(example['request']) == {'size_mm', 'dpi'}:
                    exported = Path(folder) / "exported.png"
                    draw_by_export(request, exported)
                    if not same_picture(exported, request['outputs']['png']):
                        found.append("書き出しの絵と違います")
                print("NG:" if found else "OK:", example['name'], f"{time.monotonic() - started:.1f}s", *found)
                problems += found
        code = caller.hang_up()
        print("つながりを切った後の終了コード:", code)
        if code != 0:
            problems.append("つながりを切っても、ふつうに終わりません")
    finally:
        caller.kill()
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
