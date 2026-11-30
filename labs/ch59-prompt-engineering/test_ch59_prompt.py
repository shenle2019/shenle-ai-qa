from ch59_cases import (  # noqa: F401
    BAD,
    COT_PREFIX,
    GOOD,
    SLOTS,
    SLOT_HINTS,
    TEMPLATES,
    check,
    has_reasoning,
    is_ready,
    render,
    stability,
    with_cot,
)

import pytest

from llm_sim import FakeLLM


def test_slots_are_seven():
    assert len(SLOTS) == 7
    assert set(SLOT_HINTS) == set(SLOTS)


def test_good_prompt_hits_all_slots():
    assert check(GOOD)["missing"] == []


def test_good_prompt_is_ready():
    assert is_ready(GOOD) is True


def test_bad_prompt_misses_many_slots():
    assert check(BAD)["slots_hit"] < 5
    assert is_ready(BAD) is False


def test_vague_words_are_detected():
    assert check(BAD)["vague"] == ["尽量", "好一点"]


def test_vague_word_blocks_readiness_even_with_slots():
    prompt = GOOD + "尽量写详细"
    assert check(prompt)["vague"] == ["尽量"]
    assert is_ready(prompt) is False


def test_slots_hit_counts_correctly():
    assert check(GOOD)["slots_hit"] == 7 - len(check(GOOD)["missing"])


def test_with_cot_adds_prefix():
    assert with_cot("查一下").startswith(COT_PREFIX)


def test_with_cot_is_idempotent():
    once = with_cot("查一下")
    assert with_cot(once) == once


def test_has_reasoning_detects_numbered_steps():
    assert has_reasoning("1. 先看订单\n2. 再退款") is True


def test_has_reasoning_detects_causal_words():
    assert has_reasoning("因为库存不足，所以下单失败") is True


def test_has_reasoning_rejects_bare_conclusion():
    assert has_reasoning("可以退款。") is False


def test_stability_is_one_without_jitter():
    assert stability(FakeLLM(), "我要退款", rounds=8) == 1.0


def test_stability_drops_with_jitter():
    assert stability(FakeLLM(jitter=0.9), "我要退款", rounds=8) < 1.0


def test_render_fills_template():
    out = render("case_gen", req="状态筛选")
    assert "状态筛选" in out
    assert "Markdown 表格" in out


def test_render_raises_on_missing_variable():
    with pytest.raises(KeyError) as exc:
        render("case_gen")
    assert "缺变量" in str(exc.value)


def test_render_raises_on_unknown_template():
    with pytest.raises(KeyError):
        render("no-such-template", req="x")


def test_three_templates_exist():
    assert set(TEMPLATES) == {"case_gen", "review", "bug_report"}


def test_bug_report_template_has_no_guess_slot():
    out = render("bug_report", symptom="点击没反应")
    assert "不含猜测" in out
