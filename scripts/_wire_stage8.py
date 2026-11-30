# -*- coding: utf-8 -*-
"""把第八阶段（ch55–ch62）接进站点：侧栏分组 + 8 个章节页。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "site" / ".vitepress" / "config.mts"

CHAPTERS = [
    ("55", "从手工作坊到 AI 工厂：把价值算成账", "ch55-collab-value"),
    ("56", "工具三角：IDE、CLI、Agent 的边界", "ch56-tool-triangle"),
    ("57", "Skill 工程：能力包与结构检查", "ch57-skill-engineering"),
    ("58", "AI 用例生成流水线：拆分到覆盖", "ch58-case-pipeline"),
    ("59", "提示词工程：七槽结构与稳定性", "ch59-prompt-engineering"),
    ("60", "Task Spec 与规则文件", "ch60-task-spec"),
    ("61", "协作模式与 GRR 质量闭环", "ch61-grr-loop"),
    ("62", "三层审核门禁与多 Agent 交接", "ch62-review-gate"),
]

cfg = CFG.read_text(encoding="utf-8")

if "第八阶段" not in cfg:
    anchor = """            { text: '54 大模型评估与部署', link: '/chapters/ch54' },
          ]
        },"""
    assert anchor in cfg, "第七阶段锚点没找到"
    items = "\n".join(
        f"            {{ text: '{num} {title}', link: '/chapters/ch{num}' }}," for num, title, _ in CHAPTERS
    )
    block = (
        anchor
        + """
        {
          text: '第八阶段 · AI 协作模式与质量工程',
          items: [
"""
        + items
        + """
          ]
        },"""
    )
    cfg = cfg.replace(anchor, block, 1)
    CFG.write_text(cfg, encoding="utf-8")
    print("sidebar: 第八阶段 已插入")
else:
    print("sidebar: 已存在，跳过")

for num, title, slug in CHAPTERS:
    page = ROOT / "site" / "chapters" / f"ch{num}.md"
    page.write_text(
        f"---\ntitle: {num} {title}\n---\n\n<!--@include: ../../notes/{slug}.md-->\n",
        encoding="utf-8",
    )
print("chapters: 已写", len(CHAPTERS), "页")
