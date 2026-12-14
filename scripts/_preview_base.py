"""本地预览：把 /shenle-ai-qa/ 前缀剥掉，再按目录找 index.html，便于按线上路径核对。"""

import http.server
import os
import socketserver
import threading
import time
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "site" / ".vitepress" / "dist"
PREFIX = "/shenle-ai-qa"


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def translate_path(self, path: str) -> str:
        if path.startswith(PREFIX):
            path = path[len(PREFIX) :] or "/"
        target = super().translate_path(path)
        if os.path.isdir(target) and not path.endswith("/"):
            return target
        return target

    def do_GET(self) -> None:  # noqa: N802
        raw = self.path.split("?")[0]
        if raw.startswith(PREFIX):
            raw = raw[len(PREFIX) :] or "/"
        candidate = DIST / raw.lstrip("/")
        if not candidate.suffix and (DIST / (raw.lstrip("/") + ".html")).exists():
            self.path = (PREFIX if self.path.startswith(PREFIX) else "") + raw.rstrip("/") + ".html"
        super().do_GET()

    def log_message(self, fmt, *args):  # noqa: ANN001
        return


def main() -> None:
    with socketserver.TCPServer(("127.0.0.1", 4789), Handler) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        time.sleep(0.5)
        print("serving on http://127.0.0.1:4789" + PREFIX + "/")


if __name__ == "__main__":
    main()
