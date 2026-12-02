"""探索式测试 · 第二遍：按用户路径去点、去改、去撞边界（仍然是只读）。

产出 docs/explore/2026-12-02-user-walk/pass2.json
"""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
OUT = Path("docs/explore/2026-12-02-user-walk")
OUT.mkdir(parents=True, exist_ok=True)


def status_of(page, href: str):
    resp = page.request.get(href.split("#")[0])
    return resp.status


def main() -> None:
    report = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})

        # 1. 看板 8 张卡的「本站验收」链接
        page.goto(BASE + "/platform/", wait_until="networkidle")
        cards = page.locator(".pf-card")
        card_links = []
        for i in range(cards.count()):
            card = cards.nth(i)
            href = card.locator(".pf-links a").first.get_attribute("href")
            card_links.append({"card": i + 1, "href": href, "status": status_of(page, BASE + href)})
        report["board_chapter_links"] = card_links

        # 2. 平台功能地图 14 行
        map_links = []
        rows = page.locator("table a")
        for i in range(min(rows.count(), 20)):
            href = rows.nth(i).get_attribute("href") or ""
            if href.startswith("/chapters/"):
                map_links.append({"href": href, "status": status_of(page, BASE + href)})
        report["function_map_links"] = map_links
        report["function_map_unique"] = len({m["href"] for m in map_links})

        # 3. 中文锚点
        page.goto(BASE + "/platform/#平台功能地图", wait_until="networkidle")
        page.wait_for_timeout(500)
        anchor_y = page.evaluate(
            "() => { const h = [...document.querySelectorAll('h2')].find(x => x.textContent.includes('平台功能地图'));"
            " return h ? Math.round(h.getBoundingClientRect().top) : -1 }"
        )
        report["anchor_platform_map_top_px"] = anchor_y

        # 4. 搜索
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_timeout(400)
        page.locator(".DocSearch-Button, .VPNavBarSearch button").first.click()
        page.wait_for_timeout(500)
        box = page.locator(".DocSearch-Input, input[type=search]").first
        for term in ["平台验收", "portfolio", "ch40"]:
            box.fill("")
            box.type(term, delay=20)
            page.wait_for_timeout(1200)
            hits = page.locator(".DocSearch-Hit, .results .result").count()
            report.setdefault("search", {})[term] = hits
        page.keyboard.press("Escape")

        # 5. 不存在的页面
        resp = page.goto(BASE + "/platform/zzz", wait_until="networkidle")
        report["not_found"] = {
            "status": resp.status if resp else None,
            "title": page.title(),
            "h1": page.locator("h1").first.inner_text().strip()[:40],
            "buttons": page.locator("a.button, .nf-actions a").count(),
        }

        # 6. ch40 的上一页/下一页
        page.goto(BASE + "/chapters/ch40", wait_until="networkidle")
        pager = page.locator(".pager-link")
        pager_info = []
        for i in range(pager.count()):
            pager_info.append(
                {
                    "href": pager.nth(i).get_attribute("href"),
                    "text": pager.nth(i).inner_text().replace("\n", " ")[:40],
                }
            )
        report["ch40_pager"] = pager_info
        report["ch40_page_title"] = page.title()

        # 7. 数字一致性
        page.goto(BASE + "/", wait_until="networkidle")
        home = page.content()
        page.goto(BASE + "/labs/", wait_until="networkidle")
        labs = page.content()
        report["numbers"] = {
            "home_has_783": "783" in home,
            "home_has_768": "768" in home,
            "labs_has_783": "783" in labs,
            "labs_has_768": "768" in labs,
        }

        # 8. 窄屏
        page.set_viewport_size({"width": 390, "height": 844})
        narrow = {}
        for path in ["/platform/", "/chapters/ch40", "/labs/playground"]:
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(300)
            narrow[path] = {
                "page_overflow_px": page.evaluate(
                    "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
                ),
                "table_overflow_px": page.evaluate(
                    "() => { const t = document.querySelector('table'); return t ? t.scrollWidth - t.clientWidth : -1 }"
                ),
            }
        report["narrow"] = narrow

        # 9. 在线运行：只跑第一段（冷启动）
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.goto(BASE + "/labs/playground", wait_until="networkidle")
        page.evaluate("() => { const d = document.querySelector('details.pg-wrap'); if (d) d.open = true }")
        page.wait_for_timeout(300)
        btn = page.locator("button", has_text="运行").first
        btn.click()
        state = page.evaluate(
            "() => { const d = document.querySelector('.pg-dot'); return d ? d.getAttribute('data-state') : 'none' }"
        )
        waited = 0
        while state == "running" and waited < 90:
            page.wait_for_timeout(1000)
            waited += 1
            state = page.evaluate(
                "() => { const d = document.querySelector('.pg-dot'); return d ? d.getAttribute('data-state') : 'none' }"
            )
        out_text = page.locator(".pg-out").first.inner_text() if page.locator(".pg-out").count() else ""
        report["playground_run"] = {
            "final_state": state,
            "waited_s": waited,
            "first_lines": out_text.splitlines()[:4],
        }

        browser.close()

    (OUT / "pass2.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2)[:4000])


if __name__ == "__main__":
    main()
