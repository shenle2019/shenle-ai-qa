from ch55_cases import (  # noqa: F401
    DIMENSIONS,
    PainPoint,
    breakeven_iterations,
    capability_level,
    escape_rate,
    hours_saved,
    maturity_gaps,
    roi,
    saving_ratio,
    weakest,
)

import pytest


POINTS = [
    PainPoint("写用例", 8.0, 3.0),
    PainPoint("回归", 4.0, 1.0),
]


def test_saved_hours_is_positive_per_point():
    assert PainPoint("写用例", 8.0, 3.0).saved() == 5.0


def test_hours_saved_sums_every_point():
    assert hours_saved(POINTS) == 8.0


def test_saving_ratio_uses_before_total():
    # 省 8 小时，原来 12 小时
    assert saving_ratio(POINTS) == pytest.approx(0.667, abs=1e-3)


def test_saving_ratio_guards_empty_input():
    assert saving_ratio([]) == 0.0


def test_roi_multiplies_by_iterations():
    assert roi(POINTS, setup_hours=8, iterations=2) == 2.0


def test_roi_rejects_zero_setup():
    with pytest.raises(ValueError):
        roi(POINTS, setup_hours=0)


def test_breakeven_rounds_up():
    # 每轮 8 小时，投入 20 小时 → 3 轮（2.5 向上取整）
    assert breakeven_iterations(POINTS, 20) == 3


def test_breakeven_exact_division():
    assert breakeven_iterations(POINTS, 16) == 2


def test_breakeven_returns_minus_one_when_no_gain():
    flat = [PainPoint("写用例", 3.0, 3.0)]
    assert breakeven_iterations(flat, 10) == -1


def test_escape_rate_basic():
    assert escape_rate(3, 40) == 0.075


def test_escape_rate_rejects_impossible_numbers():
    with pytest.raises(ValueError):
        escape_rate(5, 4)


def test_capability_level_is_decided_by_weakest_dimension():
    scores = {"工具熟练": 5, "Skill 沉淀": 4, "流程闭环": 4, "度量与回归": 2}
    assert capability_level(scores) == "L2"


def test_capability_level_requires_all_dimensions():
    with pytest.raises(KeyError):
        capability_level({"工具熟练": 3})


def test_maturity_gaps_counts_only_shortfall():
    gaps = maturity_gaps({"工具熟练": 4, "Skill 沉淀": 2, "流程闭环": 3, "度量与回归": 1})
    assert gaps == {"工具熟练": 0, "Skill 沉淀": 2, "流程闭环": 1, "度量与回归": 3}


def test_weakest_can_return_ties():
    scores = {"工具熟练": 1, "Skill 沉淀": 3, "流程闭环": 1, "度量与回归": 5}
    assert weakest(scores) == ["工具熟练", "流程闭环"]


def test_dimensions_are_the_four_axes():
    assert DIMENSIONS == ["工具熟练", "Skill 沉淀", "流程闭环", "度量与回归"]
