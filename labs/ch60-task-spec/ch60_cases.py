"""第 60 章用例：Task Spec（七要素）与规则文件（AGENTS.md）的可执行检查。

Task Spec 解决的是「一句话需求」的五类致命缺陷；AGENTS.md 解决的是「每次都要重说一遍」。
本章把两者都做成能跑的函数：漏要素就报错，规则文件写虚了就点名。
"""

from __future__ import annotations

import re

SPEC_KEYS = ("角色", "输入", "约束", "输出格式", "技能", "上下文", "元信息")

# 五类致命缺陷 → 对应哪些要素能救它
FATAL_TO_SLOT = {
    "目标含糊": "角色",
    "输入不明": "输入",
    "边界不清": "约束",
    "格式随便": "输出格式",
    "没法验证": "元信息",
}

TEMPLATES = {
    "case_gen": "角色：{role}\n输入：{input}\n约束：{constraints}\n输出格式：{output}\n技能：{skill}",
    "code_review": "角色：{role}\n输入：{input}\n约束：{constraints}\n输出格式：{output}\n技能：{skill}",
    "doc_write": "角色：{role}\n输入：{input}\n约束：{constraints}\n输出格式：{output}\n技能：{skill}",
    "bug_report": "角色：{role}\n输入：{input}\n约束：{constraints}\n输出格式：{output}\n技能：{skill}",
    "regression": "角色：{role}\n输入：{input}\n约束：{constraints}\n输出格式：{output}\n技能：{skill}",
    "perf": "角色：{role}\n输入：{input}\n约束：{constraints}\n输出格式：{output}\n技能：{skill}",
}


def validate(spec: dict) -> list[str]:
    """逐要素检查，返回问题清单。空列表=能交给 AI。"""
    problems: list[str] = []
    for key in SPEC_KEYS:
        value = str(spec.get(key, "")).strip()
        if not value:
            problems.append(f"缺要素：{key}")
        elif key == "输出格式" and not re.search(r"表格|JSON|Markdown|列表|清单", value):
            problems.append("输出格式没说要什么形状")
        elif key == "约束" and not re.search(r"不要|必须|只能|禁止|不超过|以内", value):
            problems.append("约束里没有硬边界（不要/必须/不超过）")
    if spec.get("角色") and len(str(spec["角色"])) < 4:
        problems.append("角色写得太短，等于没写")
    return problems


def diagnose(one_liner: str) -> list[str]:
    """把一句话需求映射成它会中的哪几类致命缺陷。"""
    hits = []
    if len(one_liner) < 15 or "看看" in one_liner or "优化" in one_liner:
        hits.append("目标含糊")
    if not re.search(r"附件|需求|日志|\.md|req\.", one_liner):
        hits.append("输入不明")
    if not re.search(r"不要|必须|只能|限|以内", one_liner):
        hits.append("边界不清")
    if not re.search(r"表格|JSON|Markdown|清单|列表", one_liner):
        hits.append("格式随便")
    if not re.search(r"\d+|版本|轮次", one_liner):
        hits.append("没法验证")
    return hits


def render(kind: str, **kwargs: str) -> str:
    if kind not in TEMPLATES:
        raise KeyError(f"没有这个模板：{kind}")
    template = TEMPLATES[kind]
    missing = [k for k in re.findall(r"\{(\w+)\}", template) if k not in kwargs]
    if missing:
        raise KeyError(f"模板缺变量：{missing}")
    return template.format(**kwargs)


# AGENTS.md 的「八写」：能落地的最小集合
RULES_CHECKS = {
    "构建/测试命令": r"pytest|npm run|go test|cargo test|make ",
    "目录说明": r"目录|结构|src/|labs/|notes/",
    "代码风格": r"风格|命名|格式|ruff|black|eslint|prettier",
    "禁区": r"NEVER|不要|禁止",
    "流程": r"流程|先.*再|步骤|顺序",
    "验证方式": r"验证|跑一遍|确认输出|断言",
    "提交约定": r"commit|提交|分支|PR",
    "环境要求": r"Python 3|node|版本|环境变量",
}


def rules_lint(text: str) -> list[str]:
    """八项逐条检查，缺哪项就点名。"""
    return [name for name, pattern in RULES_CHECKS.items() if not re.search(pattern, text, re.I)]


def rules_score(text: str) -> int:
    """0-8，八项各 1 分。"""
    return len(RULES_CHECKS) - len(rules_lint(text))


def is_slim(text: str, max_lines: int = 150) -> bool:
    """规则文件超过 150 行就该拆：它每次都要进上下文。"""
    return len([l for l in text.splitlines() if l.strip()]) <= max_lines


SAMPLE_SPEC = {
    "角色": "资深测试工程师，只做需求到用例的转换",
    "输入": "需求文档 req.md，含验收标准",
    "约束": "每条用例必须可判定，不要编造字段，不超过 30 条",
    "输出格式": "Markdown 表格：ID/标题/步骤/期望",
    "技能": "shenle-web-case-generator",
    "上下文": "2.3 版本，上一轮漏了边界用例",
    "元信息": "生成后附一条命令：pytest labs -q",
}

SAMPLE_RULES = """# AGENTS.md

## 目录
- `notes/` 笔记，`labs/` 实操，`site/` 站点

## 命令
```bash
pytest labs -q
```

## 风格
- Python 用 ruff 检查，行长 100

## 禁区
- NEVER 提交 .env —— 因为里面有 key

## 流程
- 先写测试，再写实现

## 验证
- 改完必须跑一遍 pytest 并贴输出

## 提交
- 一个改动一个 commit，分支命名 fix/xxx

## 环境
- Python 3.11，node >= 18
"""


def demo() -> None:
    print("== Task Spec 校验 ==")
    print("完整 spec 的问题：", validate(SAMPLE_SPEC))
    broken = {"角色": "测试", "输入": "", "约束": "写清楚点"}
    print("残缺 spec 的问题：")
    for item in validate(broken):
        print(" -", item)

    print("\n== 一句话需求诊断 ==")
    for line in ("帮我看看这个需求", "优化一下提示词", "按 req.md 生成用例，输出表格，不要超过 20 条，2.3 版本"):
        print(f"{line} → {diagnose(line)}")

    print("\n== AGENTS.md 八写 ==")
    print("缺项：", rules_lint(SAMPLE_RULES), "得分：", rules_score(SAMPLE_RULES), "/8")
    print("苗条：", is_slim(SAMPLE_RULES))


if __name__ == "__main__":
    demo()
