"""ほかのソフトに頼まれてグラフを描く役。`Graphica --render-worker <受け口の名前>` で起動し、窓を出さずに待つ。

相手が開いた受け口につなぎに行き、1行に1つの JSON でやりとりする(約束は docs/render_protocol/)。つながりが切れたら終わる。
設定・自動保存・最近使ったファイルなど、利用者のものは読むだけで書き換えない。
"""
import gc
import logging
import os
import sys

from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QApplication

from graphica.core import render_protocol
from graphica.core.app_paths import get_app_data_dir
from graphica.core.render_protocol import BadRequest, RenderError
from graphica.core.version import LOG_FILE_NAME, __version__

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_MS = 5000
# 切れたことは待っている間に分かる。これは念のために見に行く間隔
_WAIT_MS = 5000
MAX_LINE_BYTES = 1024 * 1024

EXIT_LOST = 0
EXIT_NO_NAME = 2
EXIT_NOT_CONNECTED = 3


def server_name_from(argv):
    """--render-worker の次の引数。無ければ None。"""
    position = argv.index(render_protocol.WORKER_FLAG)
    return argv[position + 1] if position + 1 < len(argv) and argv[position + 1] else None


def _setup_logging():
    """窓の版と同じログに、うまくいかなかったことだけを書く。"""
    handler = logging.FileHandler(os.path.join(get_app_data_dir(), LOG_FILE_NAME), encoding='utf-8', delay=True)
    logging.basicConfig(level=logging.WARNING, handlers=[handler],
                        format="%(asctime)s [%(levelname)s] (render-worker) %(name)s: %(message)s")
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)


def run(argv):
    """つながりが切れるまで頼みを受ける。返すのは終了コード。"""
    name = server_name_from(argv)
    if name is None:
        return EXIT_NO_NAME
    _setup_logging()
    # 画面の無い環境でも動き、窓も Dock のアイコンも出ない。プラグインが窓の部品に触れても落ちないよう QApplication にする
    app = QApplication([argv[0], '-platform', 'offscreen'])
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(CONNECT_TIMEOUT_MS):
        logger.warning("頼んだ側につなげませんでした: %s", socket.errorString())
        return EXIT_NOT_CONNECTED
    token = os.environ.pop(render_protocol.TOKEN_ENV, '')
    try:
        _prepare()
        Worker(socket).serve(token)
    except Exception:  # 画面が無いので、理由はログに残すしかない
        logger.exception("描く役が途中で止まりました")
        return 1
    finally:
        socket.abort()
        del app
    return EXIT_LOST


def _prepare():
    """最初の頼みを待たせないよう、時間のかかる読み込みを先に済ませる。"""
    from graphica.core.plugin_api import load_plugins_once
    from graphica.gui import app_settings, project_rendering  # noqa: F401
    from graphica.gui.plugin_paths import plugin_search_paths
    load_plugins_once(plugin_search_paths(), disabled_names=app_settings.disabled_plugin_names(app_settings.open_settings()))
    gc.collect()
    gc.freeze()


def hello(token):
    from graphica.models.project import CURRENT_FORMAT_VERSION
    return {
        'type': 'hello', 'protocol': list(render_protocol.PROTOCOL_VERSION), 'token': token, 'graphica': __version__,
        'project_format_max': CURRENT_FORMAT_VERSION, 'features': list(render_protocol.FEATURES),
    }


class ConnectionLost(Exception):
    pass


class Worker:
    def __init__(self, socket):
        self._socket = socket
        self._buffer = b''

    def serve(self, token):
        try:
            self._send(hello(token))
            while True:
                self.answer(self._next_line())
        except ConnectionLost:
            pass

    def answer(self, line):
        """1つの頼みに答える。描けなくても、次の頼みを受けられる状態で戻る。"""
        from graphica.gui.project_rendering import render_request
        request_id = None
        try:
            request = render_protocol.parse_request(line)
            request_id = request.id
            for output in render_request(request):
                self._send({
                    'type': 'rendered', 'id': request.id, 'output': output.format, 'size_mm': output.size_mm,
                    'frames_mm': output.frames_mm, 'fonts': output.fonts, 'warnings': output.warnings,
                })
        except BadRequest as error:
            self._send_error(error.request_id, error)
        except RenderError as error:
            self._send_error(request_id, error)
        except ConnectionLost:
            raise
        except Exception as error:  # 1つの頼みの失敗で、描く役を止めない
            logger.exception("描いている途中で、思わぬ失敗をしました")
            self._send_error(request_id, RenderError(render_protocol.RENDER_FAILED, f"{type(error).__name__}: {error}"))
        # 図は互いに参照し合っていて、放っておくと次々に溜まる
        gc.collect()

    def _send_error(self, request_id, error):
        message = {'type': 'error', 'id': request_id, 'code': error.code, 'message': error.message}
        if error.output is not None:
            message['output'] = error.output
        self._send(message)

    def _connected(self):
        return self._socket.state() == QLocalSocket.LocalSocketState.ConnectedState

    def _next_line(self):
        while b'\n' not in self._buffer:
            if len(self._buffer) > MAX_LINE_BYTES:
                self._send_error(None, BadRequest("1行が長すぎます"))
                raise ConnectionLost
            if not self._socket.bytesAvailable() and not self._socket.waitForReadyRead(_WAIT_MS) and not self._connected():
                raise ConnectionLost
            self._buffer += bytes(self._socket.readAll())
        line, self._buffer = self._buffer.split(b'\n', 1)
        return line

    def _send(self, message):
        self._socket.write(render_protocol.encode(message))
        while self._socket.bytesToWrite():
            if not self._socket.waitForBytesWritten(_WAIT_MS) and not self._connected():
                raise ConnectionLost
        if not self._connected():
            raise ConnectionLost


def main():
    code = run(sys.argv)
    # 描く途中のものは無い。終了処理で落ちて、頼んだ側に異常終了と見られないようにする
    logging.shutdown()
    os._exit(code)
