from ch61_cases import (  # noqa: F401
    MODES,
    Attempt,
    LoopResult,
    grr,
    needs_human,
    quadrant,
    scripted_demo,
    should_stop,
    stalled_demo,
    two_lines,
)

import pytest


def test_passes_on_first_round_when_score_is_high():
    result = grr(lambda r: "x", lambda d: (0.95, []), lambda d, i: d, max_rounds=3)
    assert result.status == "passed"
    assert len(result.attempts) == 1


def test_revises_then_passes():
    result = scripted_demo()
    assert [a.score for a in result.attempts] == [0.6, 0.95]
    assert result.status == "passed"


def test_best_score_is_recorded():
    result = scripted_demo()
    assert result.best_score == 0.95


def test_stalls_when_no_progress():
    result = stalled_demo()
    assert result.status == "stalled"
    assert len(result.attempts) == 2


def test_stops_at_max_rounds_when_improving_but_not_enough():
    scores = iter([0.1, 0.2, 0.3, 0.4, 0.5])

    def review(_draft):
        return next(scores), ["还不行"]

    result = grr(lambda r: "x", review, lambda d, i: d, max_rounds=4, threshold=0.99)
    assert result.status == "max_rounds"
    assert len(result.attempts) == 4


def test_max_rounds_must_be_positive():
    with pytest.raises(ValueError):
        grr(lambda r: "x", lambda d: (1.0, []), lambda d, i: d, max_rounds=0)


def test_threshold_must_be_in_range():
    with pytest.raises(ValueError):
        grr(lambda r: "x", lambda d: (1.0, []), lambda d, i: d, threshold=1.5)


def test_reason_text_matches_status():
    assert scripted_demo().reason() == "分数达标"
    assert stalled_demo().reason().startswith("连续两轮没进步")


def test_should_stop_for_passed():
    assert should_stop(scripted_demo()) is True


def test_should_stop_for_stalled():
    assert should_stop(stalled_demo()) is True


def test_needs_human_when_not_passed():
    assert needs_human(stalled_demo()) is True
    assert needs_human(scripted_demo()) is False


def test_quadrant_covers_all_four_modes():
    got = {
        quadrant(risk, ambiguity)
        for risk in ("low", "high")
        for ambiguity in ("low", "high")
    }
    assert got == set(MODES)


def test_quadrant_high_risk_clear_goes_plan():
    assert quadrant("high", "low") == "plan"


def test_quadrant_high_risk_vague_goes_grr():
    assert quadrant("high", "high") == "grr"


def test_quadrant_rejects_bad_input():
    with pytest.raises(ValueError):
        quadrant("medium", "low")


def test_two_lines_mentions_both_defenses():
    lines = two_lines("passed")
    assert "GRR" in lines["微观"]
    assert "三层审核" in lines["宏观"]


def test_attempt_keeps_issue_list_copy():
    issues = ["a"]
    attempt = Attempt(1, 0.5, issues)
    issues.append("b")
    assert attempt.issues == ["a"]
