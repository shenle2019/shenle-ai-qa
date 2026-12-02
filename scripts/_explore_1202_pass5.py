"""探索式测试 · 第五遍：搜索能不能搜到新页面 / 尾斜杠的 404 状态。"""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
OUT = Path("docs/explore/2026-12-02-user-walk")


def main() -> None:
    r = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1440, "height": 1000})
        page.goto(BASE + "/", wait_until="networkidle")
        page.locator(".DocSearch-Button, .VPNavBarSearch button").first.click()
        page.wait_for_timeout(400)
        box = page.locator(".DocSearch-Input, input[type=search]").first

        for term in ["验收看板", "看板", "平台验收", "ACCEPTANCE"]:
            box.fill("")
            box.type(term, delay=15)
            page.wait_for_timeout(1200)
            titles = page.eval_on_selector_all(
                ".DocSearch-Hit a, .results .result a",
                "els => els.slice(0,6).map(e => (e.innerText||'').split('\\n')[0])",
            )
            r.setdefault("search", {})[term] = {"count": len(titles), "titles": titles}
        page.keyboard.press("Escape")

        # 尾斜杠：多个章节 + 首页
        slash = {}
        for path in ["/chapters/ch01/", "/chapters/ch55/", "/labs/", "/skills/", "/platform/"]:
            resp = page.goto(BASE + path, wait_until="domcontentloaded")
            slash[path] = {"status": resp.status if resp else None}
        r["trailing_slash_status"] = slash

        b.close()

    (OUT / "pass5.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
