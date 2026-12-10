from ch63_cases import (  # noqa: F401
    LAYERS,
    SCOPE_RANK,
    Check,
    GateResult,
    can_handoff,
    gate,
    guard,
    handoff,
    irreversible,
    reject_reason,
    resubmit,
    SAMPLE_BAD,
    SAMPLE_OK,
)

import pytest


def test_three_layers_in_order():
    assert LAYERS == ("业务一致性", "技术规范", "运行验证")


def test_all_ok_passes():
    result = gate(SAMPLE_OK)
    assert result.passed() is True
    assert result.passed_layers == list(LAYERS)


def test_business_failure_stops_before_other_layers():
    checks = [Check("业务一致性", False, "需求理解错"), Check("技术规范", True), Check("运行验证", True)]
    result = gate(checks)
    assert result.rejected_at == "业务一致性"
    assert result.passed_layers == []


def test_tech_failure_rejects_at_second_layer():
    result = gate(SAMPLE_BAD)
    assert result.rejected_at == "技术规范"
    assert result.passed_layers == ["业务一致性"]


def test_reject_reason_names_layer_and_round():
    reason = reject_reason(gate(SAMPLE_BAD))
    assert "技术规范" in reason
    assert "第 1 轮" in reason
    assert "用例缺期望结果" in reason


def test_reject_reason_when_passed():
    assert reject_reason(gate(SAMPLE_OK)).startswith("无")


def test_missing_layer_checks_raise():
    with pytest.raises(ValueError):
        gate([Check("业务一致性", True)])


def test_unknown_layer_raises():
    with pytest.raises(ValueError):
        Check("玄学层", True)


def test_resubmit_starts_new_round_and_passes():
    again = resubmit(gate(SAMPLE_BAD), ["技术规范"])
    assert again.round == 2
    assert again.passed() is True


def test_resubmit_on_passed_result_raises():
    with pytest.raises(ValueError):
        resubmit(gate(SAMPLE_OK), ["技术规范"])


def test_resubmit_requires_declared_fix():
    with pytest.raises(ValueError):
        resubmit(gate(SAMPLE_BAD), [])


def test_resubmit_rejects_unknown_layer():
    with pytest.raises(ValueError):
        resubmit(gate(SAMPLE_BAD), ["运气"])


def test_scope_rank_is_ordered():
    assert SCOPE_RANK["read"] < SCOPE_RANK["write"] < SCOPE_RANK["admin"]


def test_handoff_allowed_when_scope_covers():
    grants = {"writer": "write"}
    assert can_handoff("planner", "writer", "write", grants) is True


def test_handoff_blocked_when_scope_too_low():
    grants = {"reader": "read"}
    assert can_handoff("planner", "reader", "write", grants) is False


def test_handoff_blocked_for_unknown_agent():
    assert can_handoff("planner", "ghost", "read", {}) is False


def test_handoff_to_self_raises():
    with pytest.raises(ValueError):
        can_handoff("planner", "planner", "read", {"planner": "admin"})


def test_handoff_record_has_verdict():
    record = handoff("planner", "reader", "x" * 10, side_effect=True, grants={"reader": "read"})
    assert record["need_scope"] == "write"
    assert record["allowed"] is False
    assert record["verdict"].startswith("越权")


def test_handoff_read_only_is_allowed():
    record = handoff("planner", "reader", "abc", side_effect=False, grants={"reader": "read"})
    assert record["allowed"] is True


def test_irreversible_whitelist():
    assert irreversible("删除") is True
    assert irreversible("改文案") is False


def test_guard_requires_confirm_token():
    assert guard("删除", None) is False
    assert guard("删除", "confirm-删除") is True


def test_guard_allows_reversible_actions():
    assert guard("读列表", None) is True


def test_gate_rejects_partial_layer_success():
    checks = [Check("业务一致性", True), Check("业务一致性", False, "两条冲突"), Check("技术规范", True), Check("运行验证", True)]
    result = gate(checks)
    assert result.rejected_at == "业务一致性"
