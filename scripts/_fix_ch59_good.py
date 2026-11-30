from pathlib import Path

p = Path(__file__).resolve().parent.parent / "labs" / "ch59-prompt-engineering" / "ch59_cases.py"
text = p.read_text(encoding="utf-8")

old = '''GOOD = (
    "你是资深测试工程师。任务：把下面的需求拆成测试点。"
    "输入：需求文档（见附件）。约束：每条不超过 40 字，不要编造字段。"
    "输出：Markdown 表格，三列（功能点/测试点/优先级）。示例：| 登录 | 密码错 5 次锁定 | 高 |"
)'''
new = '''GOOD = (
    "你是资深测试工程师。任务：请把下面的需求拆成测试点。"
    "输入：需求文档（见附件）。约束：每条不超过 40 字，不要编造字段。"
    "输出：Markdown 表格，三列（功能点/测试点/优先级）。示例：| 登录 | 密码错 5 次锁定 | 高 |"
    "背景：这是 2.3 版本的新需求，上一轮评审提过要补边界用例。"
)'''
assert old in text
text = text.replace(old, new)
p.write_text(text, encoding="utf-8")
print("patched GOOD prompt")
