"""第 57 章用例：把「这个 Skill 写得好不好」变成可打印的检查结果。

Skill 不是提示词的长版本，它是有结构的能力包：声明（frontmatter）+ 触发条件 + 执行顺序
+ 反模式 + 兜底 + 示例。本章用一个十几行的 linter 把这六件事逐条检出来，
再算一个 20 分制的分，最后给出「该瘦身了」的判断。
"""

from __future__ import annotations

import re

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
WHEN_WORDS = ("使用场景", "当用户", "Use when", "触发词")
KEYWORD_RE = re.compile(r"cli|yaml|\.py|json|adapter|runner|record")
NEVER_RE = re.compile(r"^- \*\*NEVER\*\*", re.M)
REASONED_RE = re.compile(r"NEVER.*?——")
SECTIONS = {
    "order": "## 执行顺序",
    "anti": "## 反模式",
    "fallback": "## 失败兜底",
    "example": "## 示例",
}


def parse(text: str) -> tuple[dict[str, str], str]:
    """拆出 frontmatter 与正文；没有 frontmatter 就返回空 meta。"""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    head = text[3:end]
    meta: dict[str, str] = {}
    for line in head.splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, text[end + 4 :]


def lint(text: str) -> list[str]:
    """把问题逐条列出来，空列表表示通过。"""
    meta, body = parse(text)
    problems: list[str] = []

    name = meta.get("name", "")
    if not name:
        problems.append("frontmatter 缺 name")
    elif not NAME_RE.match(name):
        problems.append(f"name 不合法：{name}")

    desc = meta.get("description", "")
    if not desc:
        problems.append("frontmatter 缺 description")
    else:
        if len(desc) < 40:
            problems.append(f"description 太短（{len(desc)} 字），触发率会很低")
        if not any(word in desc for word in WHEN_WORDS):
            problems.append("description 没有写「什么时候用」")

    for key, section in SECTIONS.items():
        if section not in body:
            problems.append(f"缺小节：{section}")

    nevers = NEVER_RE.findall(body)
    if len(nevers) < 3:
        problems.append(f"反模式只有 {len(nevers)} 条，至少 3 条")

    reasoned = REASONED_RE.findall(body)
    need = max(2, (len(nevers) + 1) // 2)
    if nevers and len(reasoned) < need:
        problems.append(f"反模式里带原因的太少（{len(reasoned)}/{len(nevers)} 条写了原因）")

    if "```" not in body:
        problems.append("没有代码块，Agent 学不到具体命令")

    return problems


def score(text: str) -> dict[str, int]:
    """20 分制：结构 5 + 触发 5 + 反模式 5 + 苗条 5。"""
    meta, body = parse(text)

    have = sum(1 for section in SECTIONS.values() if section in body)
    structure = 5 if have == len(SECTIONS) else 3 if have >= 2 else 1

    desc = meta.get("description", "")
    triggers = 0
    if any(word in desc for word in WHEN_WORDS):
        triggers += 2
    if len(desc) >= 40:
        triggers += 1
    if KEYWORD_RE.search(desc):
        triggers += 2

    nevers = len(NEVER_RE.findall(body))
    reasoned = len(REASONED_RE.findall(body))
    anti = min(5, nevers + (1 if reasoned >= 3 else 0))

    lines = len(body.splitlines())
    slim = 5 if lines <= 150 else 3 if lines <= 220 else 1

    return {"structure": structure, "triggers": triggers, "anti": anti, "slim": slim}


def total(text: str) -> int:
    return sum(score(text).values())


def slim_advice(text: str, max_lines: int = 150) -> str:
    """超长时给一句可执行的建议，而不是「删点东西」。"""
    lines = len(parse(text)[1].splitlines())
    if lines <= max_lines:
        return f"正文 {lines} 行，不用瘦身"
    return (
        f"正文 {lines} 行超过 {max_lines}：把「一页速查」和长命令示例拆进 "
        f"references/，正文只留判断规则并写 MANDATORY 先读"
    )


SAMPLE_GOOD = """---
name: demo-case-generator
description: 把需求文档拆成可执行用例，输出 md 与 .py 两份产物。使用场景：当用户说「生成用例」「补用例」时触发。
---

# demo

## 执行顺序

1. 先读需求

## 反模式

- **NEVER** 直接照抄需求当用例 —— 因为需求说的是实现，用例要说的可判定的期望
- **NEVER** 生成没有期望结果的用例 —— 因为无法判定就无法回归
- **NEVER** 一条用例覆盖三个功能点 —— 因为失败时定位不到
- **NEVER** 只写正向路径 —— 因为边界和异常才是缺陷高发区

## 失败兜底

读不到文件时直接报错并给出路径。

## 示例

```bash
python gen.py --input req.md
```
"""


def demo() -> None:
    print("== 满分样例 ==")
    print("lint:", lint(SAMPLE_GOOD))
    print("score:", score(SAMPLE_GOOD), "总分", total(SAMPLE_GOOD))
    print(slim_advice(SAMPLE_GOOD))

    broken = """---
name: Bad_Name
description: 短
---

# x
"""
    print("\n== 反面样例 ==")
    for item in lint(broken):
        print("-", item)
    print("score:", score(broken), "总分", total(broken))


if __name__ == "__main__":
    demo()
