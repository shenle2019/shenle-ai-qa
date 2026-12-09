"""把课程目录里的 131 个视频文件名，抽成「模块 → 讲 → 章节」对照表。

输出 docs/ch47-54-lesson-map.md，作为 ch47–ch54 重写的骨架：
每个模块的每一讲都必须在某一章里有一个小节，一个不漏。
"""

from __future__ import annotations

import re
from collections import OrderedDict
from pathlib import Path

COURSE = Path(r"D:\huaceedu\华测AI\Agent专项测试与大模型评估")
OUT = Path(__file__).resolve().parent.parent / "docs" / "ch47-54-lesson-map.md"

# 模块号 → (章节, 章节名)
MODULE_TO_CHAPTER = {
    "1": ("ch47", "AI 应用功能测试：把 Prompt 当接口"),
    "2": ("ch47", "AI 应用功能测试：把 Prompt 当接口"),
    "3": ("ch48", "Token 级性能：TTFT、TPOT 与退化曲线"),
    "5": ("ch49", "Prompt 专项与回归"),
    "6": ("ch49", "Prompt 专项与回归"),
    "7": ("ch50", "RAG 专项：召回、阈值与生成层"),
    "4": ("ch51", "安全与合规红队"),
    "10": ("ch51", "安全与合规红队"),
    "8": ("ch52", "MCP 工具调用协议与边界"),
    "9": ("ch53", "Agent：规划、循环、记忆与不可逆"),
    "11": ("ch54", "大模型评估、训练阶段与工程体系"),
    "12": ("ch54", "大模型评估、训练阶段与工程体系"),
    "13": ("ch54", "大模型评估、训练阶段与工程体系"),
    "14": ("ch54", "大模型评估、训练阶段与工程体系"),
    "15": ("ch54", "大模型评估、训练阶段与工程体系"),
}

PATTERN = re.compile(r"^(\d{4})-(\d+)\.(\d+)\s*(.*?)-original\s*\.sz$", re.I)


def parse(name: str):
    m = PATTERN.match(name)
    if not m:
        return None
    order, module, lesson, title = m.groups()
    title = title.strip(" -")
    return {
        "order": int(order),
        "module": str(int(module)),
        "lesson": f"{int(module)}.{lesson}",
        "title": title or f"模块{module} 第{lesson}讲",
    }


def main() -> None:
    files = sorted(p.name for p in COURSE.iterdir() if p.is_file())
    rows = [r for r in (parse(n) for n in files) if r]
    rows.sort(key=lambda r: r["order"])

    modules: "OrderedDict[str, list[dict]]" = OrderedDict()
    for r in rows:
        modules.setdefault(r["module"], []).append(r)

    missing = sorted(set(modules) - set(MODULE_TO_CHAPTER))
    if missing:
        raise SystemExit(f"有模块没有分配章节：{missing}")

    lines = [
        "# ch47–ch54 讲次对照表（课程 15 个模块 → 8 章）",
        "",
        f"来源：`{COURSE}`，共 **{len(rows)}** 讲（全部 `-original .sz` 视频，无课件正文）。",
        "",
        "用法：每一讲在对应章节里**必须有一个小节**，小节标题用课程原话；写完勾掉。",
        "",
        "| 章 | 模块 | 讲数 |",
        "| --- | --- | --- |",
    ]
    per_chapter: "OrderedDict[str, int]" = OrderedDict()
    for mod, items in modules.items():
        chapter, _ = MODULE_TO_CHAPTER[mod]
        per_chapter[chapter] = per_chapter.get(chapter, 0) + len(items)
        lines.append(f"| {chapter} | 模块 {mod} | {len(items)} |")

    lines += ["", "| 章 | 讲数合计 |", "| --- | --- |"]
    for chapter, count in sorted(per_chapter.items()):
        lines.append(f"| {chapter} | {count} |")

    for mod, items in modules.items():
        chapter, name = MODULE_TO_CHAPTER[mod]
        lines += [
            "",
            f"## 模块 {mod} → {chapter}（{name}）",
            "",
            "| # | 讲 | 标题 | 状态 |",
            "| --- | --- | --- | --- |",
        ]
        for r in items:
            lines.append(f"| {r['order']:04d} | {r['lesson']} | {r['title']} | 待写 |")

    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"lessons={len(rows)} modules={len(modules)} out={OUT}")
    print("per chapter:", dict(sorted(per_chapter.items())))
    unknown = [n for n in files if not parse(n)]
    if unknown:
        print("未匹配文件名:", unknown)


if __name__ == "__main__":
    main()
