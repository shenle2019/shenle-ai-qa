from pathlib import Path

p = Path(__file__).resolve().parent.parent / "labs" / "ch57-skill-engineering" / "test_ch57_skill.py"
text = p.read_text(encoding="utf-8")

old1 = '''def test_short_description_is_reported():
    text = SAMPLE_GOOD.replace(
        "把需求文档拆成测试用例。使用场景：当用户说「生成用例」「补用例」时触发。", "短"
    )'''
new1 = '''def test_short_description_is_reported():
    text = SAMPLE_GOOD.replace(
        "把需求文档拆成可执行用例，输出 md 与 .py 两份产物。使用场景：当用户说「生成用例」「补用例」时触发。",
        "短",
    )'''
assert old1 in text
text = text.replace(old1, new1)

old2 = '''def test_missing_reason_is_reported():
    text = SAMPLE_GOOD.replace("—— 因为无法判定就无法回归", "").replace(
        "—— 因为失败时定位不到", ""
    )
    assert any("带原因" in p for p in lint(text))'''
new2 = '''def test_missing_reason_is_reported():
    import re

    text = re.sub(r"—— 因为.*", "", SAMPLE_GOOD)
    assert any("带原因" in p for p in lint(text))'''
assert old2 in text
text = text.replace(old2, new2)

old3 = '''def test_triggers_need_when_words_and_keywords():
    text = SAMPLE_GOOD.replace("使用场景：", "").replace("当用户说", "")
    assert score(text)["triggers"] <= 1'''
new3 = '''def test_triggers_need_when_words_and_keywords():
    baseline = score(SAMPLE_GOOD)["triggers"]
    text = SAMPLE_GOOD.replace("使用场景：", "").replace("当用户说", "")
    assert score(text)["triggers"] < baseline'''
assert old3 in text
text = text.replace(old3, new3)

p.write_text(text, encoding="utf-8")
print("patched test_ch57_skill.py")
