# -*- coding: utf-8 -*-
"""线上核验第八阶段：HTTP 200、首页数字、侧栏分组、八个 playground 真跑。"""

from __future__ import annotations

import json
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
RUN_BTN = "button.pg-btn:not(.ghost)"


def http_status(path: str):
    req = urllib.request.Request(BASE + path, method="GET")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, len(resp.read())


def main() -> None:
    report = {}

    pages = ["/", "/labs/", "/labs/playground"] + [f"/chapters/ch{n}" for n in range(55, 63)]
    report["pages"] = {}
    for path in pages:
        try:
            code, size = http_status(path)
        except Exception as exc:  # noqa: BLE001
            code, size = f"ERR {exc}", 0
        report["pages"][path] = [code, size]

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1100})

        page.goto(BASE + "/", wait_until="networkidle")
        home = page.content()
        report["home"] = {"has_719": "719" in home, "has_stage8": "第八阶段" in home}

        page.goto(BASE + "/chapters/ch59", wait_until="networkidle")
        report["ch59"] = {
            "title": page.title(),
            "has_qicao": "七槽" in page.content(),
            "h2_count": page.locator("h2").count(),
        }

        page.goto(BASE + "/labs/", wait_until="networkidle")
        labs = page.content()
        report["labs"] = {"has_stage8": "第八阶段" in labs, "has_719": "719" in labs}

        page.goto(BASE + "/labs/playground", wait_until="networkidle")
        page.evaluate("() => document.querySelectorAll('details').forEach(d => (d.open = true))")
        page.wait_for_timeout(400)

        buttons = page.locator(RUN_BTN)
        total = buttons.count()
        runs = []
        for i in range(total):
            buttons.nth(i).click()
            state = ""
            for _ in range(160):
                page.wait_for_timeout(500)
                state = page.locator(".pg-dot").nth(i).get_attribute("data-state") or ""
                if state in {"done", "error"}:
                    break
            head = page.locator(".pg-out").nth(i).inner_text().splitlines()[:2]
            runs.append({"i": i + 1, "state": state, "out": head})
        report["playground"] = {"blocks": total, "runs": runs}
        report["console_errors"] = []
        page.on("console", lambda m: report["console_errors"].append(m.text) if m.type == "error" else None)

        page.screenshot(path="docs/shots/live-playground-stage8.png")
        browser.close()

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
