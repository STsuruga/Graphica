`tests/test_https_context.py` だけが使う、にせの証明書(2100年まで)。`root` ← `sub` ← `server`(`good.test`)。

- `sub_expired.pem` は、`sub.pem` と同じ鍵と名前で、2021-01-01 に切れたもの。
- `server.pem` の秘密鍵はこのテストのために作ったもので、ほかでは使っていない。`root` と `sub` の秘密鍵は残していない。
