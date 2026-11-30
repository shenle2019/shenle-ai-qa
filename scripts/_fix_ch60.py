from pathlib import Path

base = Path(__file__).resolve().parent.parent / "labs" / "ch60-task-spec"

# 1) 让 diagnose 认「带 .md 文件名」也算给了输入
p = base / "ch60_cases.py"
text = p.read_text(encoding="utf-8")
old = '''    if "附件" not in one_liner and "需求" not in one_liner and "日志" not in one_liner:'''
new = '''    if not re.search(r"附件|需求|日志|\\.md|req\\.", one_liner):'''
assert old in text
p.write_text(text.replace(old, new), encoding="utf-8")

# 2) 修两条断言写法
p = base / "test_ch60_spec.py"
text = p.read_text(encoding="utf-8")

old1 = '''def test_missing_commands_is_reported():
    text = SAMPLE_RULES.replace("pytest labs -q", "自己想办法")
    assert "构建/测试命令" in rules_lint(text)'''
new1 = '''def test_missing_commands_is_reported():
    text = "## 目录\\n- notes/\\n\\n## 风格\\n- ruff\\n\\n## 禁区\\n- NEVER 提交 key\\n"
    assert "构建/测试命令" in rules_lint(text)'''
assert old1 in text
text = text.replace(old1, new1)

old2 = '''def test_score_is_complement_of_lint():
    text = SAMPLE_RULES.replace("ruff", "某工具")
    assert rules_score(text) == 8 - len(rules_lint(text))
    assert rules_score(text) == 7'''
new2 = '''def test_score_is_complement_of_lint():
    text = SAMPLE_RULES.replace("## 风格\\n- Python 用 ruff 检查，行长 100\\n", "")
    assert rules_score(text) == 8 - len(rules_lint(text))
    assert rules_score(text) == 7'''
assert old2 in text
text = text.replace(old2, new2)

p.write_text(text, encoding="utf-8")
print("patched ch60")
