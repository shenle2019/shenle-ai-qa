"""探索式测试 · 第六遍：把搜索这一步做实（等弹窗可见、截图、dump 结果区）。"""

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
        page.wait_for_timeout(500)

        page.locator(".DocSearch-Button").first.click()
        page.wait_for_timeout(800)
        modal = page.locator(".DocSearch-Modal")
        r["modal_visible"] = modal.is_visible() if modal.count() else False
        page.screenshot(path=str(SHOTS / "search-open.png"))

        box = page.locator(".DocSearch-Input")
        r["input_count"] = box.count()
        if box.count():
            box.first.click()
            box.first.type("验收看板", delay=40)
            page.wait_for_timeout(1500)
            page.screenshot(path=str(SHOTS / "search-yan-shou.png"))
            r["hit_count"] = page.locator(".DocSearch-Hit").count()
            r["no_results_visible"] = page.locator(".DocSearch-NoResults").count() > 0
            r["body_text_sample"] = page.locator(".DocSearch-Modal").inner_text()[:300]

        b.close()

    (OUT / "pass6.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
