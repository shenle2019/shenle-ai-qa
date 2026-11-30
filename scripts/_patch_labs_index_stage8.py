# -*- coding: utf-8 -*-
"""给实操索引补第八阶段（ch55–ch62），并把合计数字改成实测值。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site" / "labs" / "index.md"

ROWS = [
    ("55", "labs/ch55-collab-value", "痛点量化、ROI 与回本轮次、缺陷逃逸率、四层能力取最短板", 16),
    ("56", "labs/ch56-tool-triangle", "任务形状选工具、破坏性动作拦截、边界四问、批量分派", 18),
    ("57", "labs/ch57-skill-engineering", "frontmatter 校验、四维 20 分打分、反模式带原因、正文瘦身阈值", 16),
    ("58", "labs/ch58-case-pipeline", "需求拆功能点、三件套测试点、用例编号、覆盖率缺口、去重与优先级", 16),
    ("59", "labs/ch59-prompt-engineering", "七槽检查、含糊词拦截、思维链幂等、稳定性采样、模板缺参报错", 19),
    ("60", "labs/ch60-task-spec", "七要素校验、五类致命缺陷映射、六类模板、AGENTS.md 八写", 20),
    ("61", "labs/ch61-grr-loop", "GRR 三终止条件、停滞检测、交人判定、四象限选模式", 17),
    ("62", "labs/ch62-review-gate", "三层门禁、退回重入、越权交接、不可逆动作确认令牌", 23),
]

text = PAGE.read_text(encoding="utf-8")

if "第八阶段" not in text:
    anchor = "## 怎么跑"
    assert anchor in text, "找不到「## 怎么跑」锚点"
    total = sum(r[3] for r in ROWS)
    table = ["## 第八阶段 · AI 协作模式与质量工程", "", "| 章 | 实操目录 | 覆盖的知识点 | 测试 |", "| --- | --- | --- | --- |"]
    for num, path, desc, count in ROWS:
        table.append(f"| {num} | `{path}` | {desc} | {count} |")
    table.append("")
    block = "\n".join(table) + "\n" + anchor
    text = text.replace(anchor, block, 1)
    print(f"labs/index: 第八阶段 已插入（{total} 条）")
else:
    print("labs/index: 已存在，跳过")

# 合计数字：570 → 719（704 离线 + 15 真机），五十四个 → 六十二个
before = text
text = text.replace("570 条测试", "719 条测试")
text = text.replace("555 条离线全绿", "704 条离线全绿")
text = text.replace("五十四个实操", "六十二个实操")
text = text.replace("54 个实操", "62 个实操")
if text != before:
    print("labs/index: 合计数字已更新")

PAGE.write_text(text, encoding="utf-8")
print("done, lines =", len(text.splitlines()))
