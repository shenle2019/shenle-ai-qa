"""线上复核 ch46 数字与站点总览（部署完成后跑）。"""

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1100})

        page.goto(BASE + "/chapters/ch46", wait_until="networkidle")
        page.wait_for_timeout(400)
        body = page.content()
        print("ch46 22 个技能:", "22 个技能" in body, "| 残留 10 个技能:", "10 个技能" in body)
        print("ch46 提到 platform-kit:", "shenle-platform-kit" in body)

        page.goto(BASE + "/", wait_until="networkidle")
        home = page.content()
        print("首页 783:", "783 条 pytest" in home)

        page.goto(BASE + "/skills/", wait_until="networkidle")
        skills = page.content()
        print("Skills 库含 platform-kit:", "shenle-platform-kit" in skills)
        page.screenshot(path="docs/shots/live-ch46-final.png")
        browser.close()


if __name__ == "__main__":
    main()
