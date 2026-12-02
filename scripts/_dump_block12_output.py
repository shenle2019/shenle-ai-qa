"""抓线上第 12 块 playground 的完整输出（含 error 文本）。"""

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa/labs/playground"


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1100})
        page.goto(BASE, wait_until="networkidle")
        page.evaluate("() => document.querySelectorAll('details').forEach(d => d.open = true)")
        page.wait_for_timeout(400)
        block = page.locator(".pg").nth(11)
        block.locator("button").last.click()
        for _ in range(120):
            page.wait_for_timeout(500)
            if (block.locator(".pg-dot").get_attribute("data-state") or "") in ("done", "error"):
                break
        print("state:", block.locator(".pg-dot").get_attribute("data-state"))
        print("---- output ----")
        print(block.locator(".pg-out").inner_text())
        browser.close()


if __name__ == "__main__":
    main()
