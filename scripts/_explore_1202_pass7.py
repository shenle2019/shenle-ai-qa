"""探索式测试 · 第七遍：用 VitePress 本地搜索的真实选择器（Ctrl+K）测三个词。"""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
OUT = Path("docs/explore/2026-12-02-user-walk")
SHOTS = OUT / "shots"


def main() -> None:
    r = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1440, "height": 1000})
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_timeout(400)

        page.keyboard.press("Control+k")
        page.wait_for_timeout(600)
        box = page.locator("input.search-input, .VPLocalSearchBox input")
        r["input_found"] = box.count()
        if not box.count():
            page.locator(".VPNavBarSearch button, .DocSearch-Button").first.click()
            page.wait_for_timeout(600)
            box = page.locator("input.search-input, .VPLocalSearchBox input")
            r["input_found_after_click"] = box.count()

        if box.count():
            for term in ["验收看板", "平台验收", "看板", "ch40"]:
                box.first.fill("")
                box.first.type(term, delay=30)
                page.wait_for_timeout(1200)
                titles = page.eval_on_selector_all(
                    ".result .title, .results .result", "els => els.slice(0,5).map(e => (e.innerText||'').trim().slice(0,40))"
                )
                r.setdefault("search", {})[term] = {"count": len(titles), "titles": titles}
            page.screenshot(path=str(SHOTS / "search-local.png"))

        b.close()

    (OUT / "pass7.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
