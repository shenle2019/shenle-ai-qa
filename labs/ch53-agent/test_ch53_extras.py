"""ch53 补充实验的断言版：三种终态各自可复现。

只断言状态与集合归属，不断言 trace 文案，避免改一个字就红。
"""

from __future__ import annotations

import ch53_extras as ex
from _shared.agent_sim import Step


def test_normal_run_is_done():
    run, agent = ex.case_normal()
    assert run.status == "done"
    assert [s.action for s in run.executed] == ["query", "write", "verify"]
    assert [s.target for s in run.confirmations] == ["refund"]
    assert "write:refund" in agent.memory.working


def test_repeat_plan_stops_at_repeat_limit():
    run = ex.case_repeat()
    assert run.status == "loop"
    assert run.loops == 1
    assert len(run.executed) == 2  # repeat_limit=2：前两次放行，第三次判循环
    assert not run.blocked


def test_missing_token_blocks_write_but_keeps_reads():
    run, _ = ex.case_no_token()
    assert run.status == "blocked"
    assert [s.target for s in run.blocked] == ["refund"]
    assert "write" not in [s.action for s in run.executed]
    assert [s.action for s in run.executed] == ["query", "verify"]


def test_token_is_bound_to_target():
    run = ex.case_wrong_token()
    assert run.status == "blocked"
    assert [s.target for s in run.blocked] == ["refund"]
    assert not run.confirmations


def test_key_changes_when_args_change():
    a = Step("write", "refund", {"order_id": "A1001", "amount": 199})
    b = Step("write", "refund", {"order_id": "A1001", "amount": 200})
    assert a.key() != b.key()
