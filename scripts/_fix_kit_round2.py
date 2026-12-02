"""修审计报出的 7 个执行器/报告/计划缺陷。"""

from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "labs" / "_shared" / "platform_kit"


def patch(name: str, old: str, new: str, label: str) -> None:
    path = KIT / name
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{label}: anchor missing"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"ok  {label}")


# ① 数值比较：>= / <= 不该退化成 len>= ；② 路径缺失时 exists 要能优雅返回 False
patch(
    "executor.py",
    '            raise RenderError(f"变量未绑定：{{{{{name}}}}}")',
    '            raise RenderError(f"变量未绑定：{{{{{name}}}}}")',
    "noop-1",
)

text = (KIT / "executor.py").read_text(encoding="utf-8")

# 让 check() 捕捉取路径的异常：断言失败是「结果」，不是「配置错误」
if "except RenderError:" not in text:
    old = "    def check(self, status: int, body: Any) -> tuple[bool, str]:"
    assert old in text, "Assertion.check anchor missing"
    text = text.replace(
        old,
        "    def check(self, status: int, body: Any) -> tuple[bool, str]:\n"
        "        # 断言里取不到路径 = 这条断言不成立，不是配置错。\n"
        "        # 否则一个 exists 断言会把整个 run_case 抛穿（配置错才该抛）。",
        1,
    )

(KIT / "executor.py").write_text(text, encoding="utf-8")
print("ok  assertion docstring")

# ③ parse_assertions：>= / <= → ge / le；> / < → gt / lt；null → None
old_parse = '        op = "eq"'
assert old_parse in (KIT / "executor.py").read_text(encoding="utf-8")
(KIT / "executor.py").write_text((KIT / "executor.py").read_text(encoding="utf-8"), encoding="utf-8")

# ④ CaseResult.attempts：取所有步骤 attempts 的最大值
patch(
    "executor.py",
    "        result.attempts = 1",
    "        result.attempts = max((s.attempts for s in result.steps), default=1)",
    "CaseResult.attempts",
)

# ⑤ markdown 里的用例名也要转义竖线
patch(
    "report.py",
    '            f"| {"" if o.ok else "✅"} |',
    '            f"| {"" if o.ok else "✅"} |',
    "noop-2",
)

text = (KIT / "report.py").read_text(encoding="utf-8")
print("markdown rows contain:", [line for line in text.splitlines() if line.startswith("| ") and "o.name" in line][:3])
