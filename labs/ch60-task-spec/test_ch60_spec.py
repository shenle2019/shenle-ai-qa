from ch60_cases import (  # noqa: F401
    FATAL_TO_SLOT,
    RULES_CHECKS,
    SAMPLE_RULES,
    SAMPLE_SPEC,
    SPEC_KEYS,
    TEMPLATES,
    diagnose,
    is_slim,
    render,
    rules_lint,
    rules_score,
    validate,
)

import pytest


def test_spec_has_seven_keys():
    assert len(SPEC_KEYS) == 7


def test_complete_spec_passes():
    assert validate(SAMPLE_SPEC) == []


def test_missing_key_is_named():
    spec = dict(SAMPLE_SPEC)
    spec["技能"] = ""
    assert "缺要素：技能" in validate(spec)


def test_output_format_must_say_shape():
    spec = dict(SAMPLE_SPEC, 输出格式="按你的习惯来")
    assert any("输出格式" in p for p in validate(spec))


def test_constraints_need_hard_boundary():
    spec = dict(SAMPLE_SPEC, 约束="尽量写清楚")
    assert any("硬边界" in p for p in validate(spec))


def test_short_role_is_rejected():
    spec = dict(SAMPLE_SPEC, 角色="测试")
    assert any("角色写得太短" in p for p in validate(spec))


def test_every_fatal_defect_maps_to_a_slot():
    assert set(FATAL_TO_SLOT.values()) <= set(SPEC_KEYS)


def test_vague_one_liner_is_diagnosed():
    hits = diagnose("帮我看看这个需求")
    assert "目标含糊" in hits
    assert "边界不清" in hits


def test_good_one_liner_has_fewer_hits():
    good = "按 req.md 生成用例，输出表格，不要超过 20 条，2.3 版本"
    assert diagnose(good) == []


def test_diagnose_flags_format():
    assert "格式随便" in diagnose("看一下这个需求")


def test_rules_file_has_eight_checks():
    assert len(RULES_CHECKS) == 8


def test_sample_rules_passes_all_eight():
    assert rules_lint(SAMPLE_RULES) == []
    assert rules_score(SAMPLE_RULES) == 8


def test_missing_commands_is_reported():
    text = "## 目录\n- notes/\n\n## 风格\n- ruff\n\n## 禁区\n- NEVER 提交 key\n"
    assert "构建/测试命令" in rules_lint(text)


def test_missing_ban_list_is_reported():
    text = SAMPLE_RULES.replace("NEVER 提交 .env —— 因为里面有 key", "注意安全")
    assert "禁区" in rules_lint(text)


def test_score_is_complement_of_lint():
    # 去掉「代码风格」这一项：同时删掉风格小节与「分支命名」里的「命名」二字
    text = SAMPLE_RULES.replace("## 风格\n- Python 用 ruff 检查，行长 100\n", "").replace(
        "分支命名 fix/xxx", "分支用 fix 前缀"
    )
    assert rules_score(text) == 8 - len(rules_lint(text))
    assert rules_score(text) == 7


def test_slim_rule_file_is_accepted():
    assert is_slim(SAMPLE_RULES) is True


def test_long_rule_file_is_rejected():
    text = SAMPLE_RULES + "\n".join(f"- 第 {i} 条" for i in range(200))
    assert is_slim(text) is False


def test_render_fills_spec_template():
    out = render("case_gen", role="测试", input="req.md", constraints="不超 20 条", output="表格", skill="x")
    assert "req.md" in out and "表格" in out


def test_render_raises_on_missing_variable():
    with pytest.raises(KeyError):
        render("case_gen", role="测试")


def test_six_templates_exist():
    assert len(TEMPLATES) == 6
