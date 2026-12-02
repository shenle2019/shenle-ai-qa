"""探索式测试 · 第八遍：首页 CTA、404 出口、外链、pager 终点。"""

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

        # 首页 CTA
        page.goto(BASE + "/", wait_until="networkidle")
        cta = page.locator(".VPButton, .actions a")
        ctas = []
        for i in range(min(cta.count(), 6)):
            ctas.append({"text": cta.nth(i).inner_text()[:16], "href": cta.nth(i).get_attribute("href")})
        r["home_ctas"] = ctas

        # 404 出口
        page.goto(BASE + "/zzz-nope", wait_until="networkidle")
        exits = page.eval_on_selector_all(".nf-actions a", "els => els.map(e => [e.innerText.trim(), e.getAttribute('href')])")
        r["notfound_exits"] = exits
        if exits:
            page.goto(BASE + exits[0][1], wait_until="domcontentloaded")
            r["notfound_exit1_landing"] = page.url.replace(BASE, "")

        # 看板外链（平台里的页面）
        page.goto(BASE + "/platform/", wait_until="networkidle")
        ext = page.eval_on_selector_all(
            ".pf-card a[target=_blank]", "els => els.slice(0,4).map(e => e.getAttribute('href'))"
        )
        r["card_external_links"] = ext

        # pager 终点：ch62 有没有下一页（应为无）
        page.goto(BASE + "/chapters/ch62", wait_until="networkidle")
        r["ch62_pager_count"] = page.locator(".pager-link").count()
        r["ch62_pager"] = page.eval_on_selector_all(
            ".pager-link", "els => els.map(e => [e.getAttribute('href'), e.innerText.replace(/\\n/g,' ').slice(0,30)])"
        )

        b.close()

    (OUT / "pass8.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
