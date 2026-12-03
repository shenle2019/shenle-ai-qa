"""本地复核 5 条修复：搜索切词、尾斜杠 200、章号可搜、标题统一、窄屏表格。"""

import json
import shutil
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "site" / ".vitepress" / "dist"
PREVIEW = ROOT / "_site_preview"
PORT = "5212"
BASE = f"http://127.0.0.1:{PORT}/shenle-ai-qa"


def prepare() -> None:
    target = PREVIEW / "shenle-ai-qa"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    shutil.copytree(DIST, target, dirs_exist_ok=True)


def main() -> None:
    prepare()
    server = subprocess.Popen(
        ["node", "scripts/serve-preview.mjs", "./_site_preview", PORT],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    r = {}
    try:
        time.sleep(1.5)
        with sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1440, "height": 1000})

            # 1) 尾斜杠
            r["trailing_slash"] = {}
            for path in ["/chapters/ch40/", "/chapters/ch01/", "/skills/playwright-cli/"]:
                resp = page.goto(BASE + path, wait_until="domcontentloaded")
                page.wait_for_timeout(500)
                r["trailing_slash"][path] = {"status": resp.status, "final": page.url.replace(BASE, "")}

            # 2) 搜索
            page.goto(BASE + "/", wait_until="networkidle")
            page.keyboard.press("Control+k")
            page.wait_for_timeout(600)
            box = page.locator("input.search-input").first
            r["search"] = {}
            for term in ["验收看板", "ch40", "TTFT", "平台验收"]:
                box.fill("")
                box.type(term, delay=30)
                page.wait_for_timeout(1200)
                titles = page.eval_on_selector_all(
                    ".result .title", "els => els.slice(0,3).map(e => (e.innerText||'').trim().slice(0,32))"
                )
                r["search"][term] = {"count": page.locator(".result").count(), "top": titles}
            page.keyboard.press("Escape")

            # 3) 章号行 + 4) 标题
            page.goto(BASE + "/chapters/ch41", wait_until="networkidle")
            r["chapter_code_visible"] = page.locator("#chapter-code-41").count() > 0
            r["ch41_title"] = page.title()

            # 5) 窄屏表格
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(BASE + "/chapters/ch40", wait_until="networkidle")
            page.wait_for_timeout(300)
            r["narrow_ch40"] = {
                "page_overflow": page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth"),
                "table_overflow": page.evaluate("() => { const t = document.querySelector('table'); return t ? t.scrollWidth - t.clientWidth : -1 }"),
                "font_size": page.evaluate("() => { const t = document.querySelector('table'); return t ? getComputedStyle(t).fontSize : '' }"),
            }
            b.close()
    finally:
        server.terminate()

    print(json.dumps(r, ensure_ascii=False, indent=2))
    (ROOT / "docs" / "explore" / "2026-12-02-user-walk" / "pass10-local.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
