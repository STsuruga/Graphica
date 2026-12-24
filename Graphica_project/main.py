"""ソースから `python main.py` で起動するための入口。本体は graphica/__main__.py(python -m graphica でも起動できる)。"""
import sys

if __name__ == "__main__":
    if "--ai-bridge" in sys.argv[1:]:
        # AI のアプリが起動する橋渡し(窓は出さない)。画面のライブラリを読む前に分ける
        from graphica.ai.bridge import main as run_bridge
        sys.exit(run_bridge())
    from graphica.__main__ import main
    main()
