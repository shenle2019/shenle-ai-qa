# -*- coding: utf-8 -*-
"""线上收尾检查：新章节渲染、实操索引、窄屏 playground、控制台错误。"""

from __future__ import annotations

import json

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
OUT = "docs/shots"


def main() -> None:
    report: dict[str, object] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # 1) 桌面：八章 + 实操索引，顺带抓 console error
        page = browser.new_page(viewport={"width": 1440, "height": 1100})
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        chapters = {}
        for n in range(55, 63):
            path = f"/chapters/ch{n}"
            page.goto(BASE + path, wait_until="networkidle")
            chapters[path] = {
                "title": page.title(),
                "h2": page.locator("h2").count(),
                "tables": page.locator("table").count(),
                "code_blocks": page.locator("div[class*='language-']").count(),
            }
        report["chapters"] = chapters
        report["console_errors_chapters"] = list(errors)

        page.goto(BASE + "/chapters/ch55", wait_until="networkidle")
        page.screenshot(path=f"{OUT}/live-ch55.png")
        page.goto(BASE + "/chapters/ch62", wait_until="networkidle")
        page.screenshot(path=f"{OUT}/live-ch62.png")
        page.goto(BASE + "/labs/", wait_until="networkidle")
        page.evaluate("() => { const h = [...document.querySelectorAll('h2')].find(x => x.textContent.includes('第八阶段')); h && h.scrollIntoView(); }")
        page.wait_for_timeout(400)
        page.screenshot(path=f"{OUT}/live-labs-stage8.png")

        # 2) 窄屏：playground 是否横向溢出
        narrow = browser.new_page(viewport={"width": 390, "height": 844})
        narrow.goto(BASE + "/labs/playground", wait_until="networkidle")
        narrow.evaluate("() => document.querySelectorAll('details').forEach(d => (d.open = true))")
        narrow.wait_for_timeout(400)
        report["narrow_playground"] = {
            "overflow_px": narrow.evaluate(
                "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
            ),
            "pre_overflow": narrow.evaluate(
                "() => [...document.querySelectorAll('pre')].reduce((m, el) => Math.max(m, el.scrollWidth - el.clientWidth), 0)"
            ),
        }
        narrow.screenshot(path=f"{OUT}/narrow-playground-stage8.png")

        browser.close()

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
