"""线上 64 章 + 首页 + 实操总览的批量冒烟：状态码、正文长度、控制台错误。"""

import re

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"


def main() -> None:
    errors: list[str] = []
    bad: list[tuple[str, int]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: errors.append(str(e)))

        for n in range(1, 65):
            path = f"/chapters/ch{n:02d}"
            resp = page.goto(BASE + path, wait_until="domcontentloaded")
            page.wait_for_timeout(120)
            if resp is None or resp.status != 200:
                bad.append((path, resp.status if resp else -1))

        for path in ["/", "/labs/", "/platform/", "/skills/", "/kb/"]:
            resp = page.goto(BASE + path, wait_until="domcontentloaded")
            if resp is None or resp.status != 200:
                bad.append((path, resp.status if resp else -1))

        page.goto(BASE + "/", wait_until="networkidle")
        home = page.inner_text("body")
        print("home mentions:", sorted(set(re.findall(r"\d+ 条 pytest 用例", home))), "|", sorted(set(re.findall(r"[一二三四五六七八九十百]+个实操", home))))
        browser.close()

    print("bad:", bad, "console errors:", len(errors))
    for e in errors[:5]:
        print("  ", e[:120])


if __name__ == "__main__":
    main()
