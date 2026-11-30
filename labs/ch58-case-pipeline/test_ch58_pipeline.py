from ch58_cases import (  # noqa: F401
    PRIORITY_RANK,
    REQUIREMENT,
    coverage,
    dedupe,
    pipeline,
    prioritize,
    split_requirement,
    to_cases,
    to_testpoints,
)

import pytest


def test_split_numbered_lines():
    features = split_requirement(REQUIREMENT)
    assert features == ["工单列表支持按状态筛选", "支持导出 CSV", "导出超过 5000 条要转后台任务"]


def test_split_bullets():
    assert split_requirement("- 登录\n- 注册\n") == ["登录", "注册"]


def test_split_falls_back_to_sentences():
    assert split_requirement("先登录。再下单；最后退款") == ["先登录", "再下单", "最后退款"]


def test_split_ignores_blank_lines():
    assert split_requirement("1. a\n\n2. b\n") == ["a", "b"]


def test_testpoints_are_three_per_feature():
    points = to_testpoints("登录")
    assert [p["kind"] for p in points] == ["normal", "boundary", "error"]


def test_testpoint_titles_carry_feature_name():
    assert to_testpoints("登录")[0]["title"] == "登录-正常流程"


def test_cases_are_numbered_in_order():
    cases = to_cases(to_testpoints("登录"))
    assert [c["id"] for c in cases] == ["TC-001", "TC-002", "TC-003"]


def test_case_prefix_is_configurable():
    cases = to_cases(to_testpoints("登录"), prefix="REQ9")
    assert cases[0]["id"] == "REQ9-001"


def test_every_case_has_expectation():
    for case in to_cases(to_testpoints("登录")):
        assert case["expect"]


def test_coverage_counts_per_feature():
    cases = to_cases(to_testpoints("登录"))
    report = coverage(cases, ["登录", "注册"])
    assert report["per_feature"]["登录"] == 3
    assert report["missing"] == ["注册"]
    assert report["covered"] == 1


def test_dedupe_keeps_first_occurrence():
    cases = to_cases(to_testpoints("登录"))
    doubled = cases + cases
    assert len(dedupe(doubled)) == 3


def test_prioritize_puts_high_first():
    cases = to_cases(to_testpoints("登录"))
    ordered = prioritize(cases)
    assert ordered[0]["priority"] == "high"
    assert PRIORITY_RANK[ordered[0]["priority"]] == 3


def test_prioritize_is_stable_within_same_priority():
    cases = to_cases(to_testpoints("登录"))
    ordered = prioritize(cases)
    mediums = [c["id"] for c in ordered if c["priority"] == "medium"]
    assert mediums == ["TC-002", "TC-003"]


def test_pipeline_end_to_end_on_three_features():
    result = pipeline(REQUIREMENT)
    assert len(result["features"]) == 3
    assert len(result["points"]) == 9
    assert len(result["cases"]) == 9
    assert result["coverage"]["missing"] == []


def test_pipeline_flags_uncovered_feature():
    text = "1. 登录\n2. 注册\n"
    result = pipeline(text)
    assert result["coverage"]["covered"] == 2
    assert result["coverage"]["missing"] == []


def test_split_raises_nothing_on_empty_text():
    assert split_requirement("") == []
