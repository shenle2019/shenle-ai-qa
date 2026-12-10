"""ch59「AI 生成测试用例」十七讲的输出断言。"""

import pytest

import ch59_lessons_cases as m


def run(capsys, fn):
    fn()
    return capsys.readouterr().out


def test_course_intro_has_four_steps(capsys):
    out = run(capsys, m.l0065_course_intro)
    assert "4 级路线" in out
    assert "Web 用例（录制）" in out


def test_small_requirement_lists_points(capsys):
    out = run(capsys, m.l0066_small_requirement)
    assert "输出字段（5 个）" in out
    assert "超过 24 小时失效" in out


def test_large_requirement_three_problems(capsys):
    out = run(capsys, m.l0067_large_requirement_issues)
    assert "点太粗" in out and "漏分支" in out
    assert "根因" in out


def test_split_by_function(capsys):
    out = run(capsys, m.l0068_split_strategy)
    assert "按页面拆（3 段）" in out
    assert "按功能拆（3 段）" in out


def test_split_skill_card_fields(capsys):
    out = run(capsys, m.l0069_split_skill)
    assert "待澄清" in out
    assert "邮件发送失败是否可重试" in out


def test_points_coverage_gap(capsys):
    out = run(capsys, m.l0071_points_from_split)
    assert "测试点 7 个" in out
    assert "覆盖不足的规则：无" in out


def test_web_case_has_wait_and_assert(capsys):
    out = run(capsys, m.l0072_web_case)
    assert "等 toast 出现" in out
    assert "一条用例一个动作链" in out


def test_subagent_merge_total(capsys):
    out = run(capsys, m.l0073_subagent_split)
    assert "合计 81 条" in out
    assert "去重" in out


def test_swagger_required_and_enum(capsys):
    out = run(capsys, m.l0076_swagger_doc)
    assert "必填 2 个" in out
    assert "SMS" in out and "EMAIL" in out


def test_api_case_asserts_business_field(capsys):
    out = run(capsys, m.l0077_api_case_doc)
    assert "items 非空" in out
    assert "status 均为 paid" in out


def test_recorder_cleanup_counts(capsys):
    out = run(capsys, m.l0079_api_recorder_use)
    assert "原始 3 条 → 清洗后 2 条" in out
    assert "<TOKEN>" in out


@pytest.mark.parametrize("code", [c for c, *_ in m.LESSONS])
def test_every_lesson_prints(code, capsys):
    fn = getattr(m, dict((c, n) for c, _, _, n in m.LESSONS)[code])
    out = run(capsys, fn)
    assert out.strip(), f"{code} 没有输出"
