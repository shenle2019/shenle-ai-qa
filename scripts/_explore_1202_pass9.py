"""探索式测试 · 第九遍（线上复核修完的两类链接）。"""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
OUT = Path("docs/explore/2026-12-02-user-walk")
SHOTS = OUT / "shots"


def main() -> None:
    r = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1440, "height": 1000})
        page.goto(BASE + "/platform/", wait_until="networkidle")

        # 卡片：章节链接落地页 h1（等 SPA 渲染完）
        page.locator(".pf-card").nth(6).locator(".pf-links a").first.click()
        page.wait_for_timeout(900)
        r["card7_landing"] = {
            "url": page.url.replace(BASE, ""),
            "h1": page.locator("h1").first.inner_text().strip()[:40],
        }

        # 平台外链是否带域名
        page.goto(BASE + "/platform/", wait_until="networkidle")
        hrefs = page.eval_on_selector_all(
            ".pf-card a[target=_blank]", "els => els.map(e => e.getAttribute('href')).filter(h => h && h.includes('/ui/'))"
        )
        r["platform_link_sample"] = hrefs[:3]
        r["all_have_host"] = all(h.startswith("https://") for h in hrefs)

        # 侧栏里 ch40 的新标题
        page.goto(BASE + "/chapters/ch40", wait_until="networkidle")
        labels = page.eval_on_selector_all(
            ".VPSidebarItem .text", "els => els.map(e => e.innerText.trim()).filter(t => t.startsWith('40'))"
        )
        r["sidebar_ch40_label"] = labels
        page.screenshot(path=str(SHOTS / "ch40-sidebar.png"))

        # 返回看板截图
        page.goto(BASE + "/platform/", wait_until="networkidle")
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS / "platform-fixed.png"))
        b.close()

    (OUT / "pass9.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
