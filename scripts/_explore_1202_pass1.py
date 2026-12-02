"""探索式测试 · 第一遍：像第一次来的用户那样走一遍（只读）。

记录每个页面的状态、标题、h1、控制台报错、横向溢出、可点元素数量。
产物：docs/explore/2026-12-02-user-walk/session.json + shots/
"""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
OUT = Path("docs/explore/2026-12-02-user-walk")
SHOTS = OUT / "shots"

PAGES = [
    ("/", "首页"),
    ("/platform/", "平台验收看板"),
    ("/chapters/ch40", "第 40 章（刚改名）"),
    ("/chapters/ch41", "第 41 章"),
    ("/labs/", "实操总览"),
    ("/labs/playground", "在线运行"),
    ("/skills/", "Skills 库"),
    ("/kb/", "知识库索引"),
    ("/kb/skills/test-runner", "kb 手册页"),
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        for path, label in PAGES:
            errors.clear()
            resp = page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(300)
            info = {
                "path": path,
                "label": label,
                "status": resp.status if resp else None,
                "title": page.title(),
                "h1": (page.locator("h1").first.inner_text().strip()[:60] if page.locator("h1").count() else ""),
                "h2": page.locator("h2").count(),
                "tables": page.locator("table").count(),
                "links": page.locator("a").count(),
                "overflow_px": page.evaluate(
                    "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
                ),
                "console_errors": list(errors),
            }
            name = path.strip("/").replace("/", "-") or "home"
            page.screenshot(path=str(SHOTS / f"{name}.png"))
            rows.append(info)
            print(json.dumps(info, ensure_ascii=False))

        browser.close()

    (OUT / "session.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
