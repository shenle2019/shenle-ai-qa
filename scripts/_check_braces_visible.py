"""检查章节页里含 {{ }} 的字面量是否真的显示出来（也覆盖代码块）。"""

import http.server
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "site" / ".vitepress" / "dist"

CASES = [
    ("/chapters/ch43.html", ["{{var}}", "{{page_size}}", "{{data.id}}"]),
    ("/chapters/ch60.html", ["{{需求段}}", "{{术语表}}"]),
    ("/chapters/ch46.html", ["{{var}}", "{{n}}", "{{order_id}}"]),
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
        for path, needles in CASES:
            page.goto(f"http://127.0.0.1:{port}{path}", wait_until="domcontentloaded")
            page.wait_for_timeout(400)
            body = page.inner_text("body")
            for needle in needles:
                print(f"{path} {needle!r} visible={'Y' if needle in body else 'N'}")
        browser.close()
    httpd.shutdown()


if __name__ == "__main__":
    main()
