# -*- coding: utf-8 -*-
"""审计第八阶段八篇笔记：行数、必备小节、出处、禁用词。"""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
NOTES = [
    "ch55-collab-value",
    "ch56-tool-triangle",
    "ch57-skill-engineering",
    "ch58-case-pipeline",
    "ch59-prompt-engineering",
    "ch60-task-spec",
    "ch61-grr-loop",
    "ch62-review-gate",
]

REQUIRED = ["## 自测", "## 附：自测答案", "## 学生常问", "## 面试题", "## 延伸知识"]
SOURCE_HINTS = (r"labs/ch\d\d", r"题目\s*\d+", r"_shared/", r"\.py:\d+")


def check(slug: str) -> list[str]:
    path = ROOT / "notes" / f"{slug}.md"
    if not path.exists():
        return [f"{slug}: 文件不存在"]
    text = path.read_text(encoding="utf-8")
    lines = len(text.splitlines())
    problems = []
    if lines < 130 or lines > 200:
        problems.append(f"{slug}: 行数 {lines}（要求 130–200）")
    for section in REQUIRED:
        if section not in text:
            problems.append(f"{slug}: 缺小节 {section}")
    if "华测" in text or "huace" in text.lower():
        problems.append(f"{slug}: 出现禁用词")
    hits = sum(len(re.findall(p, text)) for p in SOURCE_HINTS)
    if hits < 3:
        problems.append(f"{slug}: 出处引用只有 {hits} 处（要求 ≥3）")
    if not text.startswith("# 第 "):
        problems.append(f"{slug}: 标题不是「# 第 NN 章 · …」")
    return problems


def main() -> None:
    all_problems: list[str] = []
    for slug in NOTES:
        problems = check(slug)
        path = ROOT / "notes" / f"{slug}.md"
        lines = len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0
        print(f"{slug:32s} {lines:4d} 行  {'OK' if not problems else '问题 ' + str(len(problems))}")
        all_problems.extend(problems)
    print("\n合计问题", len(all_problems), "条")
    for item in all_problems:
        print(" -", item)


if __name__ == "__main__":
    main()
