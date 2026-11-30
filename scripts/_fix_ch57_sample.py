from pathlib import Path

p = Path(__file__).resolve().parent.parent / "labs" / "ch57-skill-engineering" / "ch57_cases.py"
text = p.read_text(encoding="utf-8")

old_cond = """    reasoned = REASONED_RE.findall(body)
    if nevers and len(reasoned) < len(nevers) // 2:
        problems.append("反模式里带原因的太少（NEVER … —— 因为 …）")
"""
new_cond = """    reasoned = REASONED_RE.findall(body)
    need = max(2, (len(nevers) + 1) // 2)
    if nevers and len(reasoned) < need:
        problems.append(f"反模式里带原因的太少（{len(reasoned)}/{len(nevers)} 条写了原因）")
"""
assert old_cond in text
text = text.replace(old_cond, new_cond)

old_desc = "description: 把需求文档拆成测试用例。使用场景：当用户说「生成用例」「补用例」时触发。"
new_desc = (
    "description: 把需求文档拆成可执行用例，输出 md 与 .py 两份产物。"
    "使用场景：当用户说「生成用例」「补用例」时触发。"
)
assert old_desc in text
text = text.replace(old_desc, new_desc)

old_anti = """- **NEVER** 一条用例覆盖三个功能点 —— 因为失败时定位不到
"""
new_anti = """- **NEVER** 一条用例覆盖三个功能点 —— 因为失败时定位不到
- **NEVER** 只写正向路径 —— 因为边界和异常才是缺陷高发区
"""
assert old_anti in text
text = text.replace(old_anti, new_anti)

p.write_text(text, encoding="utf-8")
print("patched ch57_cases.py")
