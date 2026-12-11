"""对账：源码里 `{{` 出现次数 vs 渲染后正文里出现的次数。"""

import http.server
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "site" / ".vitepress" / "dist"
PAIRS = [
    ("notes/ch43-executor.md", "/chapters/ch43.html"),
    ("notes/ch46-toolchain.md", "/chapters/ch46.html"),
    ("notes/ch60-prompt-engineering.md", "/chapters/ch60.html"),
    ("site/kb/skills/test-runner.md", "/kb/skills/test-runner.html"),
]


def serve() -> socketserver.TCPServer:
    def handler(*args, **kwargs):
        return http.server.SimpleHTTPRequestHandler(*args, directory=str(DIST), **kwargs)

    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main() -> None:
    httpd = serve()
    port = httpd.server_address[1]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        for src, url in PAIRS:
            note = (ROOT / src).read_text(encoding="utf-8")
            page.goto(f"http://127.0.0.1:{port}{url}", wait_until="domcontentloaded")
            page.wait_for_timeout(350)
            body = page.inner_text("body")
            print(f"{src}: 源码 {{ pairs={note.count('{{')}  页面 {{ pairs={body.count('{{')}")
        browser.close()
    httpd.shutdown()


if __name__ == "__main__":
    main()
