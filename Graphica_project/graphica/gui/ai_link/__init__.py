"""AI 連携(MCP)のうち、動いている Graphica の側。AI のアプリが起動する橋渡しは graphica/ai/bridge.py。"""

# 保留中は False。環境設定にタブを出さず、前にオンにした設定が残っていても受け口を開かない
AVAILABLE = False
