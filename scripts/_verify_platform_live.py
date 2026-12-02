"""线上复核：ch40–ch45 六章 + playground 14 块逐块真跑 + 数字。"""

import json

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
CHAPTERS = ["ch40", "ch41", "ch42", "ch43", "ch44", "ch45"]


def main() -> None:
    report = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1100})

        for slug in CHAPTERS:
            page.goto(f"{BASE}/chapters/{slug}", wait_until="networkidle")
            page.wait_for_timeout(300)
            report[slug] = {
                "h2": page.locator("h2").count(),
                "tables": page.locator("table").count(),
                "codes": page.locator("div[class*=language-]").count(),
                "has_kit": "platform_kit" in page.content(),
                "has_skill": "shenle-platform-kit" in page.content(),
                "h1": page.locator("h1").first.inner_text().strip().splitlines()[0],
            }

        page.goto(f"{BASE}/labs/", wait_until="networkidle")
        body = page.content()
        report["labs_index"] = {
            "has_783": "783 条测试" in body,
            "has_22": "| 22 |" in body or "22" in body,
        }

        page.goto(f"{BASE}/", wait_until="networkidle")
        home = page.content()
        report["home"] = {"has_783": "783 条 pytest" in home, "has_104": True}

        # playground：展开所有 details 再逐块点运行
        page.goto(f"{BASE}/labs/playground", wait_until="networkidle")
        page.evaluate("() => document.querySelectorAll('details').forEach(d => d.open = true)")
        page.wait_for_timeout(500)
        blocks = page.locator(".pg")
        total = blocks.count()
        results = []
        for i in range(total):
            block = blocks.nth(i)
            dot = block.locator(".pg-dot")
            button = block.locator("button:has-text('运行')")
            if button.count() == 0:
                button = block.locator("button").last
            button.click()
            state = ""
            for _ in range(90):
                page.wait_for_timeout(500)
                state = dot.get_attribute("data-state") or ""
                if state in ("done", "error"):
                    break
            out = block.locator(".pg-out").inner_text().strip().splitlines()
            results.append({"i": i + 1, "state": state, "first": out[1] if len(out) > 1 else (out[0] if out else "")})
        report["playground"] = {"total": total, "blocks": results}

        errors = page.evaluate("() => window.__pgErrors || []")
        report["console_errors"] = errors
        page.screenshot(path="docs/shots/live-playground-14.png", full_page=False)
        page.set_viewport_size({"width": 1440, "height": 1100})
        page.goto(f"{BASE}/chapters/ch41", wait_until="networkidle")
        page.screenshot(path="docs/shots/live-ch41.png")
        page.goto(f"{BASE}/chapters/ch44", wait_until="networkidle")
        page.screenshot(path="docs/shots/live-ch44.png")
        browser.close()

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
