from pathlib import Path

p = Path(__file__).resolve().parent.parent / "labs" / "ch60-task-spec" / "test_ch60_spec.py"
text = p.read_text(encoding="utf-8")

old = '''def test_score_is_complement_of_lint():
    text = SAMPLE_RULES.replace("## 风格\\n- Python 用 ruff 检查，行长 100\\n", "")
    assert rules_score(text) == 8 - len(rules_lint(text))
    assert rules_score(text) == 7'''
new = '''def test_score_is_complement_of_lint():
    # 去掉「代码风格」这一项：同时删掉风格小节与「分支命名」里的「命名」二字
    text = SAMPLE_RULES.replace("## 风格\\n- Python 用 ruff 检查，行长 100\\n", "").replace(
        "分支命名 fix/xxx", "分支用 fix 前缀"
    )
    assert rules_score(text) == 8 - len(rules_lint(text))
    assert rules_score(text) == 7'''
assert old in text
p.write_text(text.replace(old, new), encoding="utf-8")
print("patched ch60 test again")
