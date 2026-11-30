# -*- coding: utf-8 -*-
"""ch46 演示用的极简被测服务：两个接口，够 runner 跑通一条链路。

    python scripts/ch46_demo_server.py          # 监听 8765
    python scripts/ch46_demo_server.py --port 9000
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "demo-token-123"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:  # 静音，免得刷屏
        return

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._json(400, {"message": "body 不是 JSON"})
            return

        if self.path == "/user/login":
            if payload.get("username") == "15000000000" and payload.get("password") == "123456":
                self._json(200, {"code": 0, "data": {"token": TOKEN}})
            else:
                self._json(401, {"code": 401, "message": "账号或密码不对"})
            return

        if self.path == "/user/nickname":
            if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                self._json(401, {"message": "token 无效"})
                return
            self._json(200, {"code": 0, "data": {"nickname": payload.get("nickname")}})
            return

        self._json(404, {"message": "没有这个接口"})


def main() -> None:
    parser = argparse.ArgumentParser(description="ch46 runner 演示服务")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"demo server on http://127.0.0.1:{args.port}（Ctrl+C 结束）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
