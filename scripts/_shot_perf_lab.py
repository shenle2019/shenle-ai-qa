"""本地 preview 核对 perf-lab 页面与 PerfReport 组件。"""

import json

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:4790/shenle-ai-qa"
OUT = "docs/shots"


def main() -> None:
    report = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 1100})
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        for path, name in [
            ("/perf-lab/", "local-perf-index"),
            ("/perf-lab/ch01", "local-perf-ch01"),
            ("/perf-lab/ch02", "local-perf-ch02"),
            ("/perf-lab/ch03", "local-perf-ch03"),
            ("/perf-lab/report", "local-perf-report"),
            ("/perf-lab/prompts", "local-perf-prompts"),
            ("/skills/", "local-skills-26"),
        ]:
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(600)
            h1 = page.locator("h1").first.inner_text() if page.locator("h1").count() else ""
            report[path] = {"h1": h1.replace("\n", " ")[:40], "h2": page.locator("h2").count()}
            page.screenshot(path=f"{OUT}/{name}.png")

        # report 组件必须把 summary.json 读出来，而不是显示失败提示
        page.goto(BASE + "/perf-lab/report", wait_until="networkidle")
        page.wait_for_timeout(800)
        report["report_component"] = {
            "has_fail_text": page.locator("text=还没有执行结果").count() > 0,
            "has_66": page.locator("text=66").count() > 0,
            "has_gate_pass": page.locator("text=通过").count() > 0,
        }

        page.set_viewport_size({"width": 390, "height": 844})
        for path, name in [("/perf-lab/", "narrow-perf-index"), ("/perf-lab/report", "narrow-perf-report")]:
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(500)
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
            report[name] = {"overflow_px": overflow}
            page.screenshot(path=f"{OUT}/{name}.png")

        report["console_errors"] = errors[:5]
        browser.close()

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
