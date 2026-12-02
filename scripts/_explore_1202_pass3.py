"""探索式测试 · 第三遍：验证两个怀疑点 —— 卡片链接是否缺 base 前缀、在线运行的真实状态名。"""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
OUT = Path("docs/explore/2026-12-02-user-walk")


def main() -> None:
    report = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})

        # A. 卡片链接的真实 href + 点进去会落到哪里
        page.goto(BASE + "/platform/", wait_until="networkidle")
        hrefs = []
        cards = page.locator(".pf-card")
        for i in range(cards.count()):
            a = cards.nth(i).locator(".pf-links a").first
            hrefs.append({"card": i + 1, "href": a.get_attribute("href"), "text": a.inner_text()[:20]})
        report["card_hrefs"] = hrefs

        first = cards.nth(0).locator(".pf-links a").first
        first.click()
        page.wait_for_load_state("networkidle")
        report["after_click_card1"] = {"url": page.url, "title": page.title()[:50], "h1": page.locator("h1").first.inner_text().strip()[:40]}

        # 对照：markdown 表格里的链接长什么样
        page.goto(BASE + "/platform/", wait_until="networkidle")
        table_hrefs = page.eval_on_selector_all("table a", "els => els.slice(0,3).map(e => e.getAttribute('href'))")
        report["table_hrefs"] = table_hrefs

        # B. 在线运行：等真正的终态
        page.goto(BASE + "/labs/playground", wait_until="networkidle")
        page.evaluate("() => { const d = document.querySelector('details.pg-wrap'); if (d) d.open = true }")
        page.wait_for_timeout(300)
        state_log = []
        page.locator("button", has_text="运行").first.click()
        for _ in range(90):
            page.wait_for_timeout(1000)
            st = page.evaluate("() => { const d = document.querySelector('.pg-dot'); return d ? d.getAttribute('data-state') : 'none' }")
            state_log.append(st)
            if st in ("done", "error", "failed"):
                break
        out = page.locator(".pg-out").first.inner_text() if page.locator(".pg-out").count() else ""
        report["playground"] = {
            "states": [s for i, s in enumerate(state_log) if i == 0 or s != state_log[i - 1]],
            "final": state_log[-1],
            "lines": out.splitlines()[:5],
        }

        browser.close()

    (OUT / "pass3.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2)[:3000])


if __name__ == "__main__":
    main()
