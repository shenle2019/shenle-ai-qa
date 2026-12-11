"""第 22 章补充实验：不联网、不启动浏览器，把「生成 → 校验」的关键判断跑出来。

用法（在仓库根目录）::

    .\.venv\Scripts\python.exe labs\ch22-ai-cases\ch22_extras.py

打印的都是本文件当场算出来的数字，笔记里引用的输出就是它。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _path in (str(HERE), str(ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

_BROWSERS = ROOT / ".pw-browsers"
if _BROWSERS.is_dir():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_BROWSERS))

from labs._shared.mini_site import LOGIN_PAGE  # noqa: E402
from llm import FakeClient  # noqa: E402
from validate import (  # noqa: E402
    ACTIONS,
    CaseError,
    extract_json,
    known_testids,
    validate_cases,
    validate_steps,
)
from web_prompt import SYSTEM, build_messages  # noqa: E402

# 和 labs/_shared/mini_site.py 的登录页一致：三个控件、三个 data-testid。
SNAP = {
    "url": "http://127.0.0.1:8000/login",
    "title": "登录 · 任务清单",
    "headings": ["任务清单"],
    "controls": [
        {"tag": "input", "role": "input", "name": "", "testid": "username", "type": "", "placeholder": ""},
        {"tag": "input", "role": "input", "name": "", "testid": "password", "type": "password", "placeholder": ""},
        {"tag": "button", "role": "button", "name": "登录", "testid": "login-submit", "type": "submit", "placeholder": ""},
    ],
    "text": "任务清单 用户名 密码 登录",
}

SAMPLE_REPLY = """好的，下面是生成的用例：
```json
{
  "cases": [
    {
      "title": "登录后能看到当前用户",
      "steps": [
        {"action": "goto", "path": "/login"},
        {"action": "fill", "testid": "username", "value": "alice"},
        {"action": "fill", "testid": "password", "value": "secret"},
        {"action": "click", "testid": "login-submit"},
        {"action": "expect_text", "testid": "current-user", "value": "alice"}
      ],
      "expected": "跳转到待办页并显示 alice"
    },
    {
      "title": "密码错误时停在登录页",
      "steps": [
        {"action": "goto", "path": "/login"},
        {"action": "fill", "testid": "username", "value": "alice"},
        {"action": "fill", "testid": "password", "value": "wrong"},
        {"action": "click", "testid": "login-submit"},
        {"action": "expect_visible", "testid": "error"}
      ],
      "expected": "显示用户名或密码错误"
    }
  ]
}
```
这两条覆盖了成功与失败路径。"""


def rule(text: str) -> None:
    print(f"\n=== {text} ===")


def demo_prompt_budget() -> None:
    rule("1. 快照与提示词的体积")
    messages = build_messages(SNAP, "验证登录成功与失败")
    prompt = messages[1]["content"]
    rendered = prompt.split("【任务】")[0]
    testids = known_testids(SNAP)
    print(f"整页 HTML：{len(LOGIN_PAGE)} 字符")
    print(f"快照正文：{len(rendered)} 字符 / {len(rendered.splitlines())} 行")
    print(f"完整提示词：{len(prompt)} 字符 / {len(prompt.splitlines())} 行")
    print(f"控件 {len(SNAP['controls'])} 个；带 testid {len(testids)} 个：{sorted(testids)}")
    has_cases_key = '"cases"' in prompt
    print(f"SYSTEM 含「data-testid」：{'data-testid' in SYSTEM}；用户提示词含「testid=」：{'testid=' in prompt}")
    print(f"提示词含「cases」：{has_cases_key}")
    print(f"SYSTEM：{len(SYSTEM.splitlines())} 行 / {len(SYSTEM)} 字符；白名单动作 {len(ACTIONS)} 个")


def demo_parse_variants() -> None:
    rule("2. 解析容错：四种模型回复")
    payload = json.dumps(
        {"cases": [{"title": "能登录", "steps": [{"action": "goto", "path": "/login"}], "expected": "停在登录页"}]},
        ensure_ascii=False,
    )
    variants = {
        "裸 JSON": payload,
        "围栏 + 客套": f"好的，结果如下：\n```json\n{payload}\n```\n以上。",
        "无围栏 + 前后话": f"这是结果：{payload} 请查收。",
        "JSON 后又出现花括号": f'{payload}\n提示：返回格式应为 {{"cases": [...]}}。',
    }
    for name, raw in variants.items():
        try:
            data = extract_json(raw)
        except CaseError as exc:
            print(f"{name:<18} 拒绝  {exc}")
        else:
            print(f"{name:<18} 通过  cases={len(data['cases'])}")


def demo_validate_matrix() -> None:
    rule("3. 校验矩阵：同一套规则，两种宽严")
    allowed = known_testids(SNAP)
    checks = [
        ("fill 未知 testid", [{"action": "fill", "testid": "login-btn", "value": "x"}]),
        ("expect_text 未知 testid", [{"action": "expect_text", "testid": "current-user", "value": "alice"}]),
        ("expect_visible 已知 testid", [{"action": "expect_visible", "testid": "login-submit"}]),
        ("fill 缺 value", [{"action": "fill", "testid": "username"}]),
        ("动作 hover", [{"action": "hover", "testid": "username"}]),
        ("goto 缺前导 /", [{"action": "goto", "path": "login"}]),
    ]
    for name, steps in checks:
        try:
            cleaned = validate_steps(steps, allowed, "t")
        except CaseError as exc:
            print(f"{name:<24} 拒绝  {exc}")
        else:
            step = cleaned[0]
            mark = f"unverified={step['unverified']}" if "unverified" in step else "unverified=-"
            print(f"{name:<24} 放行  {mark}")


def demo_fake_pipeline() -> list[dict]:
    rule("4. 离线流水线：FakeClient → validate_cases")
    client = FakeClient([SAMPLE_REPLY])
    messages = build_messages(SNAP, "验证登录成功与失败")
    reply = client.complete(messages)
    cases = validate_cases(reply, SNAP)
    actions: dict[str, int] = {}
    unverified = 0
    for case in cases:
        for step in case["steps"]:
            actions[step["action"]] = actions.get(step["action"], 0) + 1
            if step.get("unverified"):
                unverified += 1
    print(f"请求 {sum(len(m['content']) for m in messages)} 字符 → 回复 {len(reply)} 字符")
    print(f"用例 {len(cases)} 条：{' / '.join(c['title'] for c in cases)}")
    print(f"动作分布：{dict(sorted(actions.items()))}")
    print(f"断言 {sum(actions.get(a, 0) for a in ('expect_text', 'expect_visible'))} 条；unverified {unverified} 条")
    print(f"失败路径用例：{sum(1 for c in cases if any(s.get('testid') == 'error' for s in c['steps']))} 条")
    return cases


def signature(case: dict) -> tuple:
    return tuple((s["action"], s.get("testid", ""), s.get("value", ""), s.get("path", "")) for s in case["steps"])


def demo_audit(cases: list[dict]) -> None:
    rule("5. 重复与覆盖审计")
    duplicate = {"title": "登录成功（重复）", "steps": cases[0]["steps"], "expected": cases[0]["expected"]}
    batch = [*cases, duplicate]
    signatures = [signature(case) for case in batch]
    unique = len(set(signatures))
    repeated = len(signatures) - unique
    print(f"{len(batch)} 条用例 → {unique} 组唯一签名；重复 {repeated} 条")
    if repeated:
        print(f"重复的两条：{batch[0]['title']} ≡ {batch[-1]['title']}")

    dims = {"成功": 0, "失败": 0, "边界": 0}
    for case in batch:
        steps = case["steps"]
        if any(s.get("testid") == "error" for s in steps):
            dims["失败"] += 1
        elif any(s["action"] == "fill" and str(s.get("value", "")).strip() == "" for s in steps):
            dims["边界"] += 1
        else:
            dims["成功"] += 1
    missing = [name for name, count in dims.items() if count == 0]
    print(f"覆盖维度（按 testid=error / 空输入粗判）：{dims}；缺口 {missing}")


def demo_live() -> None:
    rule("6. 真跑：校验通过 ≠ 跑通（--live）")
    from playwright.sync_api import sync_playwright

    from execute import run_cases
    from labs._shared.mini_site import serve
    from snapshot import snapshot

    with serve() as base:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_context().new_page()
            page.goto(f"{base}/login")
            snap = snapshot(page)
            cases = validate_cases(SAMPLE_REPLY, snap)
            report = run_cases(page, base, cases)
            print(f"正常用例：{[(item['title'], item['ok']) for item in report]}")

            broken_reply = SAMPLE_REPLY.replace('"testid": "current-user"', '"testid": "error-banner"')
            broken = validate_cases(broken_reply, snap)
            mark = [step.get("unverified") for step in broken[0]["steps"] if "unverified" in step]
            print(f"把断言目标改成快照里没有的 error-banner：校验依旧放行，unverified={mark}")
            failed = run_cases(page, base, broken)
            print(f"真跑结果：ok={failed[0]['ok']}")
            print(f"report detail：{failed[0]['detail'][:120]}")
            browser.close()


def main() -> int:
    print("ch22 extras：离线跑「快照 → 提示词 → 校验 → 审计」")
    demo_prompt_budget()
    demo_parse_variants()
    demo_validate_matrix()
    cases = demo_fake_pipeline()
    demo_audit(cases)
    if "--live" in sys.argv[1:]:
        demo_live()
    print("\n结论：提示词只带控件清单；解析容忍围栏；操作严、断言宽；重复和缺口要单独审。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
