"""线上复核五条修复：搜索召回、章号行、标题、窄屏表格、尾斜杠行为。"""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
OUT = Path(__file__).resolve().parent.parent / "docs" / "explore" / "2026-12-02-user-walk"
JS_TITLES = "els => els.slice(0, 4).map(e => (e.innerText || '').trim().slice(0, 30))"


def main() -> None:
    r = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})

        page.goto(BASE + "/", wait_until="networkidle")
        page.keyboard.press("Control+k")
        page.wait_for_timeout(700)
        box = page.locator("input.search-input").first
        r["search"] = {}
        for term in ["验收看板", "ch40", "平台验收"]:
            box.fill("")
            box.type(term, delay=30)
            page.wait_for_timeout(1400)
            r["search"][term] = page.eval_on_selector_all(".result .title", JS_TITLES)
        page.keyboard.press("Escape")

        page.goto(BASE + "/chapters/ch41", wait_until="networkidle")
        r["ch41"] = {
            "title": page.title(),
            "chapter_code": page.locator("#chapter-code-41").count() > 0,
            "code_text": page.locator("#chapter-code-41").inner_text().strip() if page.locator("#chapter-code-41").count() else "",
        }

        resp = page.goto(BASE + "/chapters/ch40/", wait_until="domcontentloaded")
        page.wait_for_timeout(900)
        r["trailing_slash"] = {"first_status": resp.status, "landed": page.url.replace(BASE, "")}

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(BASE + "/chapters/ch40", wait_until="networkidle")
        page.wait_for_timeout(400)
        r["narrow"] = {
            "page_overflow": page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth"),
            "table_font": page.evaluate("() => getComputedStyle(document.querySelector('table')).fontSize"),
        }
        page.screenshot(path=str(OUT / "shots" / "live-ch40-narrow.png"))
        browser.close()

    print(json.dumps(r, ensure_ascii=False, indent=2))
    (OUT / "pass11-live.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
