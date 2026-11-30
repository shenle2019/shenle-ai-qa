# -*- coding: utf-8 -*-
"""首页：补第八阶段小节、更新合计数字、重写「下一步」。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site" / "index.md"

ROWS = [
    ("55", "把价值算成账", "痛点量化、ROI、四层能力取最短板", "/chapters/ch55"),
    ("56", "工具三角", "任务形状选工具、破坏性动作拦截", "/chapters/ch56"),
    ("57", "Skill 工程", "能力包结构、四维打分、瘦身阈值", "/chapters/ch57"),
    ("58", "用例生成流水线", "拆功能点、三件套测试点、覆盖率缺口", "/chapters/ch58"),
    ("59", "提示词工程", "七槽检查、思维链、稳定性采样", "/chapters/ch59"),
    ("60", "Task Spec 与规则文件", "七要素、六模板、AGENTS.md 八写", "/chapters/ch60"),
    ("61", "协作模式与 GRR", "三终止条件、四象限选模式", "/chapters/ch61"),
    ("62", "三层审核与交接边界", "门禁、退回重入、越权拦截", "/chapters/ch62"),
]

text = PAGE.read_text(encoding="utf-8")

# 1) 合计数字
old_counts = "570 条 pytest 用例（555 条离线全绿 + 15 条真机用例在未接手机时自动跳过），五十四个实操都能单独运行："
new_counts = "719 条 pytest 用例（704 条离线全绿 + 15 条真机用例在未接手机时自动跳过），六十二个实操都能单独运行："
assert old_counts in text, "首页合计行没找到"
text = text.replace(old_counts, new_counts)

# 2) 第八阶段小节插在「## 下一步」之前
if "第八阶段" not in text:
    anchor = "## 下一步"
    assert anchor in text
    block = ["## 第八阶段 · AI 协作模式与质量工程", ""]
    block.append("| 章 | 主题 | 这一章解决什么 |")
    block.append("| --- | --- | --- |")
    for num, title, desc, link in ROWS:
        block.append(f"| {num} | [{title}]({link}) | {desc} |")
    block.append("")
    block.append(
        "这一阶段不接真实大模型：`labs/ch55-*` 到 `labs/ch62-*` 全是纯标准库的规则引擎和小状态机，"
        "把「怎么选工具、怎么评 Skill、怎么卡质量门」写成能断言的函数。整套跑下来约 5 秒，不需要 API Key。"
    )
    block.append("")
    text = text.replace(anchor, "\n".join(block) + "\n" + anchor, 1)
    print("首页: 第八阶段 已插入")
else:
    print("首页: 第八阶段 已存在，跳过")

# 3) 重写「下一步」
old_next_start = text.find("## 下一步")
assert old_next_start != -1
head, tail = text[:old_next_start], text[old_next_start:]
next_block = """## 下一步

下一步不再往上堆章节，而是把八个阶段的动作压成一条能每天跑的流水线：
定 Task Spec → 生成用例 → 跑接口与 UI → 压测定基线 → 平台出报告 → 三层审核卡门 → 记一条回归基线。
这条链路里的每一环现在都有独立实操可跑，缺的是把它们串起来的那层编排——那是工作台要做的事。
"""
text = head + next_block

PAGE.write_text(text, encoding="utf-8")
print("done, lines =", len(text.splitlines()))
