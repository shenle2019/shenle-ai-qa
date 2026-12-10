"""线上最终核对：首页数字、ch57 标题、截图。"""

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 1100})

    page.goto(BASE + "/", wait_until="networkidle")
    html = page.content()
    print("home 837:", "837" in html, "| 65 个实操:", "65 个实操" in html)

    page.goto(BASE + "/chapters/ch57", wait_until="networkidle")
    page.wait_for_timeout(300)
    print("ch57 h1:", page.locator("h1").first.inner_text().replace("\n", " ")[:48])
    page.screenshot(path="docs/shots/live-ch57-cli.png")

    page.goto(BASE + "/chapters/ch64", wait_until="networkidle")
    page.wait_for_timeout(300)
    print("ch64 h2:", page.locator("h2").count())
    page.screenshot(path="docs/shots/live-ch64-context.png")

    browser.close()
