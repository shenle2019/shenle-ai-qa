from ch57_cases import (  # noqa: F401
    SAMPLE_GOOD,
    SECTIONS,
    lint,
    parse,
    score,
    slim_advice,
    total,
)


def test_parse_reads_frontmatter():
    meta, body = parse(SAMPLE_GOOD)
    assert meta["name"] == "demo-case-generator"
    assert body.lstrip().startswith("# demo")


def test_parse_without_frontmatter_returns_empty_meta():
    meta, body = parse("# 只有正文\n")
    assert meta == {}
    assert "只有正文" in body


def test_good_sample_has_no_problems():
    assert lint(SAMPLE_GOOD) == []


def test_good_sample_scores_full_marks():
    assert total(SAMPLE_GOOD) == 20


def test_missing_name_is_reported():
    text = SAMPLE_GOOD.replace("name: demo-case-generator\n", "")
    assert any("缺 name" in p for p in lint(text))


def test_bad_name_is_reported():
    text = SAMPLE_GOOD.replace("demo-case-generator", "Bad_Name")
    assert any("name 不合法" in p for p in lint(text))


def test_short_description_is_reported():
    text = SAMPLE_GOOD.replace(
        "把需求文档拆成可执行用例，输出 md 与 .py 两份产物。使用场景：当用户说「生成用例」「补用例」时触发。",
        "短",
    )
    problems = lint(text)
    assert any("太短" in p for p in problems)
    assert any("什么时候用" in p for p in problems)


def test_missing_section_is_reported():
    text = SAMPLE_GOOD.replace(SECTIONS["fallback"], "## 别的东西")
    assert any("## 失败兜底" in p for p in lint(text))


def test_too_few_anti_patterns_is_reported():
    text = SAMPLE_GOOD.replace(
        "- **NEVER** 生成没有期望结果的用例 —— 因为无法判定就无法回归\n", ""
    ).replace("- **NEVER** 一条用例覆盖三个功能点 —— 因为失败时定位不到\n", "")
    assert any("至少 3 条" in p for p in lint(text))


def test_missing_reason_is_reported():
    import re

    text = re.sub(r"—— 因为.*", "", SAMPLE_GOOD)
    assert any("带原因" in p for p in lint(text))


def test_missing_code_block_is_reported():
    text = SAMPLE_GOOD.replace("```bash\npython gen.py --input req.md\n```", "跑一下就知道了")
    assert any("代码块" in p for p in lint(text))


def test_score_drops_when_structure_is_thin():
    thin = SAMPLE_GOOD.replace(SECTIONS["order"], "## 别的").replace(SECTIONS["anti"], "## 别的")
    assert score(thin)["structure"] <= 3


def test_triggers_need_when_words_and_keywords():
    baseline = score(SAMPLE_GOOD)["triggers"]
    text = SAMPLE_GOOD.replace("使用场景：", "").replace("当用户说", "")
    assert score(text)["triggers"] < baseline


def test_slim_advice_for_short_body():
    assert "不用瘦身" in slim_advice(SAMPLE_GOOD)


def test_slim_advice_mentions_references_when_long():
    long_body = SAMPLE_GOOD + "\n" + "\n".join(f"第 {i} 行" for i in range(200)) + "\n"
    advice = slim_advice(long_body)
    assert "references/" in advice
    assert "MANDATORY" in advice


def test_total_is_sum_of_four_dimensions():
    parts = score(SAMPLE_GOOD)
    assert set(parts) == {"structure", "triggers", "anti", "slim"}
    assert sum(parts.values()) == total(SAMPLE_GOOD)
