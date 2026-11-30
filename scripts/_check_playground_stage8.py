# -*- coding: utf-8 -*-
"""本地预览上真跑八个 playground 块，确认第 7、8 块跑的是 GRR 与 Task Spec。"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "site" / ".vitepress" / "dist"
PREVIEW = ROOT / "_site_preview"
RUN_BTN = "button.pg-btn:not(.ghost)"
URL = "http://127.0.0.1:5210/shenle-ai-qa/labs/playground"


def prepare() -> None:
    target = PREVIEW / "shenle-ai-qa"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(DIST, target)


def wait_server() -> None:
    for _ in range(40):
        try:
            with urllib.request.urlopen(URL, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    raise RuntimeError("预览服务器没起来")


def main() -> None:
    prepare()
    server = subprocess.Popen(
        ["node", "scripts/serve-preview.mjs", "./_site_preview", "5210"],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_server()
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1100})
            errors: list[str] = []
            page.on("console", lambda m: errors.append(m.text) if m.type in {"error", "warning"} else None)
            page.goto(URL, wait_until="networkidle")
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
                out = page.locator(".pg-out").nth(i).inner_text().splitlines()[:3]
                runs.append({"i": i + 1, "state": state, "out": out})
            page.screenshot(path=str(ROOT / "docs" / "shots" / "local-playground-stage8.png"))
            browser.close()
        print(json.dumps({"blocks": total, "runs": runs, "console": errors}, ensure_ascii=False, indent=2))
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
