"""ch62 讲次文件的回归：讲次数、正文长度、示例可跑、以及几条关键结论。

每条用例都盯着「正文里写的数字能不能从输出里复现」——这是本章最容易写飘的地方。
"""

from __future__ import annotations

import io
import contextlib

import pytest

import ch62_lessons_cases as mod


def run(fn_name: str) -> list[str]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        getattr(mod, fn_name)()
    return [line for line in buffer.getvalue().splitlines() if line.strip()]


def test_nineteen_lessons_in_order():
    codes = [code for code, _, _, _ in mod.LESSONS]
    assert codes == [f"01{n:02d}" for n in range(5, 24)], codes
    assert len(mod.LESSONS) == 19


def test_body_length_between_250_and_400():
    over = [(code, len(body)) for code, _, body, _ in mod.LESSONS if not 250 <= len(body) <= 400]
    assert over == [], over


def test_every_lesson_prints_one_to_fifteen_lines():
    empty, too_long = [], []
    for code, _, _, fn_name in mod.LESSONS:
        lines = run(fn_name)
        if not lines:
            empty.append(code)
        if len(lines) > 15:
            too_long.append((code, len(lines)))
    assert empty == [] and too_long == []


def test_eight_writes_scores_six_of_eight():
    text = "\n".join(run("l0109_eight_writes"))
    assert "得分 6/8" in text
    assert "缺 2 项" in text
    assert "默认" in text and "留痕" in text


def test_twelve_principles_are_four_groups_of_three():
    lines = run("l0110_twelve_principles")
    groups = [line for line in lines if "组 3 条" in line]
    assert len(groups) == 4, groups
    assert any("合计 12 项" in line for line in lines)


def test_quadrant_covers_four_combinations():
    lines = run("l0121_quadrant")
    modes = {line.split("→ ")[-1] for line in lines if "→ " in line}
    assert modes == {"GRR", "Plan + GRR", "EPAV", "Plan + EPAV + GRR"}
    assert "没有第五种" in "\n".join(lines)


def test_stop_rules_pass_at_third_round_and_handoff():
    text = "\n".join(run("l0120_stop_rules"))
    assert "剧本一：第 3 轮过 0.9 → 停" in text
    assert "剧本二：跑满 3 轮未过 0.9 → 停并转人工" in text


def test_two_lines_catch_seven_before_delivery():
    text = "\n".join(run("l0119_two_lines"))
    assert "拦下 5 个问题" in text and "拦下 2 个问题" in text
    assert "共拦 7 个，交付前剩 0 个" in text


def test_grr_three_rounds_climb_to_threshold():
    text = "\n".join(run("l0117_grr_overview"))
    assert "0.55 → 0.8 → 0.93" in text
    assert "修复只改被点名的 2 处" in text


def test_single_shot_runs_are_not_identical():
    text = "\n".join(run("l0113_single_shot_quality"))
    assert "出了 3 种条数" in text
    assert "缺期望结果 2 条" in text


def test_meta_is_complete_and_note_name_matches():
    keys = {"note", "h1", "lead", "drill_lead", "drill", "selftest", "answers", "faq", "interview", "extend", "source"}
    assert keys <= set(mod.META)
    assert mod.META["note"] == "ch62-rules-grr"
    assert "第 62 章" in mod.META["h1"]
    assert len(mod.META["selftest"]) == len(mod.META["answers"]) == 5
    assert len(mod.META["faq"]) == len(mod.META["interview"]) == 5
    assert len(mod.META["extend"]) == 4
    assert any("ch62_lessons_cases.py" in item for item in mod.META["drill"])


def test_meta_examples_reference_real_files():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    assert (root / "labs" / "ch62-rules-grr" / "ch62_lessons_cases.py").is_file()
    assert mod.META["note"] == "ch62-rules-grr"


@pytest.mark.parametrize("code", ["0109", "0110", "0120", "0121"])
def test_key_lessons_body_is_single_paragraph(code):
    body = dict((c, b) for c, _, b, _ in mod.LESSONS)[code]
    assert "\n" not in body.strip()
    assert "本章将" not in body
