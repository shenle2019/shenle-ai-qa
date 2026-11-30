# -*- coding: utf-8 -*-
"""给 playground 追加第八阶段两个可跑样例（GRR 循环 / Task Spec + AGENTS.md 检查）。

samples.ts 里加两个模板串，playground.md 里加两节。
写完用本机 CPython 真跑一遍，确保输出与笔记里的说法一致。
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "site" / ".vitepress" / "theme" / "samples.ts"
PAGE = ROOT / "site" / "labs" / "playground.md"

GRR = r'''THRESHOLD = 0.9
MAX_ROUNDS = 3


def review(draft):
    """假想评审：草稿里出现「边界」和「期望」才算补齐。"""
    issues = []
    if "边界" not in draft:
        issues.append("缺边界用例")
    if "期望" not in draft:
        issues.append("没有期望结果")
    return (0.6 if issues else 0.95), issues


draft = "登录用例：输入正确密码能登录"
history = []

for round_no in range(1, MAX_ROUNDS + 1):
    score, issues = review(draft)
    history.append(score)
    print(f"第 {round_no} 轮：{score}，问题 {issues}")
    if score >= THRESHOLD:
        print("结论：达标，可以交付")
        break
    if len(history) >= 2 and history[-1] <= history[-2]:
        print("结论：连续两轮没进步，停下交人")
        break
    draft = draft + "（补：边界用例、期望结果）"
else:
    print("结论：到达轮次上限，交人判断")

print("历史分数：", history)
'''

SPEC = r'''SPEC = {
    "角色": "资深测试工程师",
    "输入": "需求文档 req.md",
    "约束": "每条必须可判定，不超过 20 条",
    "输出格式": "Markdown 表格",
    "技能": "shenle-web-case-generator",
}

KEYS = ("角色", "输入", "约束", "输出格式", "技能", "上下文", "元信息")

problems = []
for key in KEYS:
    if not SPEC.get(key):
        problems.append("缺要素：" + key)
if "不要" not in SPEC["约束"] and "不超过" not in SPEC["约束"]:
    problems.append("约束里没有硬边界")

print("问题清单：", problems if problems else "无，可以交给 AI")

RULES = """# AGENTS.md
## 命令
pytest labs -q
## 禁区
NEVER 提交 .env —— 因为里面有 key
## 流程
先写测试，再写实现
"""

CHECKS = {
    "构建/测试命令": "pytest",
    "禁区": "NEVER",
    "流程": "先写测试",
    "代码风格": "ruff",
}

missing = [name for name, need in CHECKS.items() if need not in RULES]
print("AGENTS.md 缺项：", missing)
print("得分：", len(CHECKS) - len(missing), "/", len(CHECKS))
'''


def main() -> None:
    samples = SAMPLES.read_text(encoding="utf-8")
    if "export const grrLoop" not in samples:
        samples = samples.rstrip() + "\n\nexport const grrLoop = `" + GRR + "`\n\nexport const taskSpec = `" + SPEC + "`\n"
        SAMPLES.write_text(samples, encoding="utf-8")
        print("samples.ts: 已追加 grrLoop / taskSpec")
    else:
        print("samples.ts: 已存在，跳过")

    page = PAGE.read_text(encoding="utf-8")
    if "## 7." not in page:
        block = []
        block.append("## 7. GRR：边生成边审，三条终止条件\n\n")
        block.append("```python\n" + GRR + "```\n\n")
        block.append('<details class="pg-wrap">\n<summary>在浏览器里跑这段</summary>\n\n')
        block.append('<ClientOnly>\n  <Playground :code="grrLoop" :height="300" />\n</ClientOnly>\n\n</details>\n\n')
        block.append("## 8. Task Spec 与 AGENTS.md：缺什么会当场被点名\n\n")
        block.append("```python\n" + SPEC + "```\n\n")
        block.append('<details class="pg-wrap">\n<summary>在浏览器里跑这段</summary>\n\n')
        block.append('<ClientOnly>\n  <Playground :code="taskSpec" :height="320" />\n</ClientOnly>\n\n</details>\n\n')
        anchor = "## 说明"
        assert anchor in page
        page = page.replace(anchor, "".join(block) + anchor, 1)
        PAGE.write_text(page, encoding="utf-8")
        print("playground.md: 已追加第 7、8 节")
    else:
        print("playground.md: 已存在第 7 节，跳过")


if __name__ == "__main__":
    main()
