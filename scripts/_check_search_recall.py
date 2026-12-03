"""检查搜索对章号 / 4 字短语的召回。"""

import shutil
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "site" / ".vitepress" / "dist"
PORT = "5214"
BASE = f"http://127.0.0.1:{PORT}/shenle-ai-qa"

JS_TITLES = "els => els.slice(0, 8).map(e => (e.innerText || '').trim().slice(0, 34))"


def main() -> None:
    target = ROOT / "_site_preview" / "shenle-ai-qa"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    shutil.copytree(DIST, target, dirs_exist_ok=True)

    server = subprocess.Popen(
        ["node", "scripts/serve-preview.mjs", "./_site_preview", PORT],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(1.5)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.goto(BASE + "/", wait_until="networkidle")
            page.keyboard.press("Control+k")
            page.wait_for_timeout(600)
            box = page.locator("input.search-input").first
            for term in ["ch40", "第 40 章", "验收看板"]:
                box.fill("")
                box.type(term, delay=25)
                page.wait_for_timeout(1300)
                print(term, "->", page.eval_on_selector_all(".result .title", JS_TITLES))
            browser.close()
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
