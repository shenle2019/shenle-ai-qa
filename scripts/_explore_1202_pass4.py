"""探索式测试 · 第四遍（线上复核 + 继续找）：卡片点击、Skills 数量与 zip、搜索、锚点、深链。"""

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

        # 1) 卡片点击：8 张，逐个点开再回来
        page.goto(BASE + "/platform/", wait_until="networkidle")
        clicks = []
        for i in range(page.locator(".pf-card").count()):
            page.goto(BASE + "/platform/", wait_until="networkidle")
            a = page.locator(".pf-card").nth(i).locator(".pf-links a").first
            href = a.get_attribute("href")
            a.click()
            page.wait_for_load_state("networkidle")
            clicks.append(
                {
                    "card": i + 1,
                    "href": href,
                    "final_url": page.url.replace(BASE, ""),
                    "h1": page.locator("h1").first.inner_text().strip()[:34],
                }
            )
        r["card_clicks"] = clicks

        # 2) Skills 库：行数、zip 可达
        page.goto(BASE + "/skills/", wait_until="networkidle")
        rows = page.locator("table tbody tr").count()
        zips = page.eval_on_selector_all("table a[href$='.zip']", "els => els.map(e => e.getAttribute('href'))")
        r["skills"] = {"rows": rows, "zip_links": len(zips), "first_zip": zips[0] if zips else None}
        if zips:
            from urllib.parse import urljoin

            zip_url = urljoin(page.url, zips[0])
            r["skills"]["zip_url"] = zip_url
            r["skills"]["zip_status"] = page.request.get(zip_url).status

        # 3) 搜索几个新词
        page.goto(BASE + "/", wait_until="networkidle")
        page.locator(".DocSearch-Button, .VPNavBarSearch button").first.click()
        page.wait_for_timeout(400)
        box = page.locator(".DocSearch-Input, input[type=search]").first
        hits = {}
        for term in ["shenle-platform-kit", "验收看板", "Task Spec", "TTFT"]:
            box.fill("")
            box.type(term, delay=15)
            page.wait_for_timeout(1100)
            hits[term] = page.locator(".DocSearch-Hit, .results .result").count()
        page.keyboard.press("Escape")
        r["search"] = hits

        # 4) 深链接：带锚点、带尾斜杠、大小写
        deep = {}
        for path in ["/chapters/ch40/", "/CHAPTESRS", "/platform", "/chapters/ch40#0-平台全景-8-个模块-一套验收标准"]:
            resp = page.goto(BASE + path, wait_until="domcontentloaded")
            page.wait_for_timeout(600)
            h1 = ""
            if page.locator("h1").count():
                try:
                    h1 = page.locator("h1").first.inner_text(timeout=3000).strip()[:24]
                except Exception:
                    h1 = "(h1 存在但读不出文本)"
            deep[path] = {
                "status": resp.status if resp else None,
                "url": page.url.replace(BASE, ""),
                "h1": h1,
                "title": page.title()[:40],
            }
        r["deep_links"] = deep

        # 5) ch40 里 8 模块表：点第 7 行（AI 测试平台）会到哪里
        page.goto(BASE + "/chapters/ch40", wait_until="networkidle")
        link = page.locator("table a", has_text="AI 测试平台与工具开发").first
        href = link.get_attribute("href")
        link.click()
        page.wait_for_load_state("networkidle")
        r["ch40_module7_click"] = {"href": href, "final_url": page.url.replace(BASE, "")}

        b.close()

    (OUT / "pass4.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(r, ensure_ascii=False, indent=2)[:4000])


if __name__ == "__main__":
    main()
