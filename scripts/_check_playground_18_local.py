"""本地预览（vitepress preview，带 base），逐块点「运行」，验证 18 段全部可执行。"""

import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:4173/shenle-ai-qa/labs/playground.html"


def main() -> None:
    server = subprocess.Popen(
        ["npx", "vitepress", "preview", "--port", "4173"],
        cwd=ROOT / "site", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, shell=True,
    )
    time.sleep(6)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(URL, wait_until="networkidle")
            total = page.locator("div.pg").count()
            print("blocks", total)
            rows = []
            for i in range(total):
                block = page.locator("div.pg").nth(i)
                block.evaluate("el => { const d = el.closest('details'); if (d) d.open = true; }")
                page.wait_for_timeout(120)
                block.locator("button.pg-btn").last.click()
                state = ""
                for _ in range(160):
                    state = block.locator(".pg-out").get_attribute("data-state") or ""
                    if state in ("done", "error"):
                        break
                    page.wait_for_timeout(500)
                head = [x for x in block.locator(".pg-out").inner_text().strip().splitlines()[:2]]
                rows.append((i + 1, state, head))
            for row in rows:
                print(row)
            bad = [r for r in rows if r[1] != "done"]
            print("failed blocks:", bad)
            print("pageerrors:", errors)
            browser.close()
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
