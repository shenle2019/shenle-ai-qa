"""ch60「提示词工程」十三讲的输出断言。"""

import pytest

import ch60_lessons_cases as m


def run(capsys, fn):
    fn()
    return capsys.readouterr().out


def test_intro_three_tasks(capsys):
    out = run(capsys, m.l0083_prompt_engineering_intro)
    assert "用例生成" in out and "缺陷描述" in out


def test_parts_count(capsys):
    out = run(capsys, m.l0084_what_is_prompt)
    assert "提示词由 5 部分组成" in out


def test_black_box_hit_rate(capsys):
    out = run(capsys, m.l0085_black_box)
    assert "采样 3 次" in out
    assert "结构命中 2/3" in out


def test_misconceptions(capsys):
    out = run(capsys, m.l0086_common_misconceptions)
    assert "越长越好" in out and "补成大众版本" in out


def test_principles_show_bad_and_good(capsys):
    out = run(capsys, m.l0087_core_principles)
    assert "反例（原句）" in out and "正例（改写）" in out


def test_structure_four_sections(capsys):
    out = run(capsys, m.l0088_general_structure)
    assert "四段结构（4 段）" in out
    assert "Who 角色" in out


def test_strategies_four(capsys):
    out = run(capsys, m.l0089_core_strategies)
    assert "1. 分步" in out
    assert "4. 自检" in out


def test_cot_two_branches(capsys):
    out = run(capsys, m.l0090_chain_of_thought)
    assert out.startswith("适合：")
    assert "不适合：" in out


def test_skeleton_json(capsys):
    out = run(capsys, m.l0091_template_skeletons)
    assert '"用例生成"' in out
    assert "断言表达" in out


def test_extract_rules(capsys):
    out = run(capsys, m.l0092_extract_material)
    assert "原文 3 行 → 可用规则句 2 行" in out


def test_anti_hallucination_marks_untrusted(capsys):
    out = run(capsys, m.l0093_anti_hallucination)
    assert "可信：导出 5000 条以上转异步" in out
    assert "不可信：导出支持 Excel" in out


def test_context_state_block(capsys):
    out = run(capsys, m.l0094_context_strategy)
    assert "口径" in out and "待澄清" in out


def test_iterate_metrics(capsys):
    out = run(capsys, m.l0095_iterate_and_evaluate)
    assert "回归集 4 条，命中 2" in out


@pytest.mark.parametrize("code", [c for c, *_ in m.LESSONS])
def test_every_lesson_prints(code, capsys):
    fn = getattr(m, dict((c, n) for c, _, _, n in m.LESSONS)[code])
    assert run(capsys, fn).strip(), f"{code} 没有输出"
