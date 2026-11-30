# -*- coding: utf-8 -*-
"""ch46 runner 上线后的线上核对 + 全站 playground 逐块真跑（选择器按组件真实 class）。"""

from __future__ import annotations

import json
import re

from playwright.sync_api import sync_playwright

BASE = "https://shenle2019.github.io/shenle-ai-qa"
OUT = "docs/shots"


def main() -> None:
    report: dict[str, object] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1100})
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        page.goto(BASE + "/chapters/ch46", wait_until="networkidle")
        text = page.inner_text("body")
        report["ch46"] = {
            "has_runner_section": "让 runner 真跑一遍" in text,
            "mentions_minimal": "最小实现" in text,
            "mentions_not_agent": "不是一整套 agent" in text,
            "old_phrase_gone": "跟着技能走的编排脚本" not in text,
            "has_23_passed": "23 passed" in text,
        }
        page.evaluate(
            "() => { const h = [...document.querySelectorAll('h2')].find(x => x.textContent.includes('让 runner 真跑一遍')); h && h.scrollIntoView(); }"
        )
        page.wait_for_timeout(400)
        page.screenshot(path=f"{OUT}/live-ch46-runner.png")

        page.goto(BASE + "/kb/skills/test-runner", wait_until="networkidle")
        kb = page.inner_text("body")
        report["kb_page"] = {
            "has_real_command": "ch46_runner.py" in kb,
            "no_fake_retry": "失败可重试" not in kb,
            "has_exit_codes": "退出码" in kb,
        }
        page.screenshot(path=f"{OUT}/live-kb-test-runner.png")

        page.goto(BASE + "/skills/shenle-test-runner", wait_until="networkidle")
        skill = page.inner_text("body")
        report["skills_page"] = {
            "has_runner_path": "ch46_runner.py" in skill,
            "no_reading_house": "读书屋" not in skill,
        }

        page.goto(BASE + "/", wait_until="networkidle")
        home = page.inner_text("body")
        report["home_numbers"] = {"735": "735" in home, "720": "720" in home}

        page.goto(BASE + "/labs/", wait_until="networkidle")
        labs = page.inner_text("body")
        report["labs_index"] = {
            "has_735": "735 条测试" in labs,
            "ch46_row_23": bool(re.search(r"46[^\n]*\|[^\n]*23", labs)),
        }

        # playground：逐个点「运行」，等 data-state 落定
        page.goto(BASE + "/labs/playground", wait_until="networkidle")
        page.evaluate("() => document.querySelectorAll('details').forEach(d => (d.open = true))")
        page.wait_for_timeout(300)
        total = page.locator("div.pg").count()
        report["playground_total"] = total
        results = []
        for i in range(total):
            block = page.locator("div.pg").nth(i)
            block.locator("button.pg-btn").last.click()
            state = "timeout"
            for _ in range(120):
                page.wait_for_timeout(500)
                state = block.locator(".pg-dot").first.get_attribute("data-state") or ""
                if state in {"done", "error"}:
                    break
            out = block.locator(".pg-out").inner_text().strip().splitlines()
            results.append({"i": i + 1, "state": state, "first": out[0][:70] if out else ""})
        report["playground"] = results
        report["console_errors"] = list(errors)
        page.screenshot(path=f"{OUT}/live-playground-after-ch46.png")

        browser.close()

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
