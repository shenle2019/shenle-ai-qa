"""本地预览 /platform/ 与 ch40 的截图（先构建、再拷到 _site_preview、起预览服务）。"""

import shutil
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "site" / ".vitepress" / "dist"
PREVIEW = ROOT / "_site_preview"
PORT = "5211"
BASE = f"http://127.0.0.1:{PORT}/shenle-ai-qa"
SHOTS = ROOT / "docs" / "shots"


def prepare() -> None:
    target = PREVIEW / "shenle-ai-qa"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    shutil.copytree(DIST, target, dirs_exist_ok=True)


def main() -> None:
    prepare()
    server = subprocess.Popen(
        [str(ROOT / ".venv" / "Scripts" / "node.exe"), "scripts/serve-preview.mjs", "./_site_preview", PORT],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) if (ROOT / ".venv" / "Scripts" / "node.exe").exists() else subprocess.Popen(
        ["node", "scripts/serve-preview.mjs", "./_site_preview", PORT],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(1.5)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1100})
            for path, name in [("/platform/", "local-platform-board"), ("/chapters/ch40", "local-ch40-platform")]:
                page.goto(BASE + path, wait_until="networkidle")
                page.wait_for_timeout(500)
                report = {
                    "cards": page.locator(".pf-card").count(),
                    "h2": page.locator("h2").count(),
                    "links": page.locator(".pf-links a").count(),
                }
                print(path, report)
                page.screenshot(path=str(SHOTS / f"{name}.png"))

            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(BASE + "/platform/", wait_until="networkidle")
            page.wait_for_timeout(400)
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
            print("/platform/ narrow overflow_px", overflow)
            page.screenshot(path=str(SHOTS / "narrow-platform-board.png"))
            browser.close()
    finally:
        server.terminate()


if __name__ == "__main__":
    sys.exit(main())
