"""ch45 报告、门槛与部署：把「跑完了」变成「能不能发」。

报告要回答三个问题：够不够、哪些没过、结论是什么。三者里最容易偷工减料的是第三条——
只报总数不报失败原因，等于把判断工作推给读报告的人。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import report, store  # noqa: E402

OUTCOMES = [
    report.Outcome(case_id="c1", name="正常登录", ok=True, duration_ms=120, attempts=1),
    report.Outcome(case_id="c2", name="错误密码", ok=True, duration_ms=90, attempts=1),
    report.Outcome(case_id="c3", name="超长昵称", ok=False, duration_ms=3100, attempts=2,
                   error="断言失败 eq status：期望 400，实际 500"),
    report.Outcome(case_id="c4", name="并发下单", ok=True, duration_ms=450, attempts=1),
]


def _seed_history(st: store.Store, project_id: str = "p1") -> None:
    """造一条计划 + 若干执行 + 结果，供 load_outcomes / flaky 使用。"""
    from labs._shared.platform_kit import plans

    plan = plans.Plan(id="plan-1", name="回归", project_id=project_id, env="local", case_ids=["c1", "c3"])
    plans.save_plan(st, plan)
    with st.tx() as conn:
        for index in range(4):
            conn.execute(
                "INSERT INTO executions (id,plan_id,status,queued_at,total,passed,failed) VALUES (?,?,?,?,?,?,?)",
                (f"run-{index}", "plan-1", "failed", store.utcnow(), 2, 1, 1),
            )
            # c1 每次结果不同 → 典型 flaky；c3 一直失败
            conn.execute(
                "INSERT INTO results (id,execution_id,case_id,name,ok,attempts,duration_ms,steps_json,evidence_json)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (f"run-{index}-c1", f"run-{index}", "c1", "正常登录", 1 if index % 2 else 0, 1, 120, "[]", "{}"),
            )
            conn.execute(
                "INSERT INTO results (id,execution_id,case_id,name,ok,attempts,duration_ms,steps_json,evidence_json)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (f"run-{index}-c3", f"run-{index}", "c3", "超长昵称", 0, 2, 3100, "[]", "{}"),
            )


def main() -> int:
    stats = report.summarize(OUTCOMES)
    print("汇总：", json.dumps(stats, ensure_ascii=False))

    markdown = report.to_markdown("回归计划", OUTCOMES)
    print("Markdown 前 3 行：")
    for line in markdown.splitlines()[:3]:
        print("  ", line)

    verdict = report.gate(OUTCOMES)
    print("默认门槛：", verdict["ok"], "| 阻塞：", verdict["blocking"], "| 警告：", verdict["warnings"])

    strict = [report.GateRule("failed", "<=", 0)]
    strict_verdict = report.gate(OUTCOMES, strict)
    print("严格门槛：", strict_verdict["ok"], "| 阻塞：", strict_verdict["blocking"])

    previous = [
        report.Outcome(case_id="c1", name="正常登录", ok=True, duration_ms=100, attempts=1),
        report.Outcome(case_id="c2", name="错误密码", ok=False, duration_ms=80, attempts=1, error="超时"),
        report.Outcome(case_id="c5", name="已下线用例", ok=True, duration_ms=70, attempts=1),
    ]
    print("与上次比：", json.dumps(report.compare(OUTCOMES, previous), ensure_ascii=False))

    with store.open_store(":memory:") as st:
        with st.tx() as conn:
            conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p1", "订单", store.utcnow()))
        _seed_history(st)
        print("从库里读回条数：", len(report.load_outcomes(st, "run-0")))
        flaky_cases = [item["case_id"] for item in report.flaky(st, "p1")]
        print("flaky 扫描：", flaky_cases)

    print("JUnit 长度：", len(report.to_junit("回归计划", OUTCOMES)), "| HTML 长度：", len(report.to_html("回归计划", OUTCOMES)))
    return 0


def test_summarize_counts() -> None:
    stats = report.summarize(OUTCOMES)
    assert stats["total"] == 4 and stats["passed"] == 3 and stats["failed"] == 1
    assert stats["pass_rate"] == 0.75


def test_summarize_p95_is_tail_not_average() -> None:
    stats = report.summarize(OUTCOMES)
    assert stats["p95_ms"] >= 450


def test_markdown_has_failure_reason() -> None:
    text = report.to_markdown("回归计划", OUTCOMES)
    assert "超长昵称" in text and "期望 400" in text


def test_junit_is_wellformed_and_escapes() -> None:
    import xml.etree.ElementTree as ET

    outcomes = [report.Outcome(case_id="c", name="<html> & 错误页", ok=False, duration_ms=10, error='期望 "a" 实际 <b>')]
    xml = report.to_junit("回归计划", outcomes)
    root = ET.fromstring(xml)
    assert root.get("failures") == "1"
    assert "<html>" not in xml


def test_html_is_single_file_without_cdn() -> None:
    html = report.to_html("回归计划", OUTCOMES)
    head = html.split("<body")[0]
    assert "<style>" in html and "http" not in head


def test_gate_blocks_on_pass_rate() -> None:
    verdict = report.gate(OUTCOMES)
    assert verdict["ok"] is False and verdict["blocking"]


def test_gate_passes_when_all_green() -> None:
    green = [report.Outcome(case_id=f"c{i}", name=f"用例{i}", ok=True, duration_ms=100) for i in range(20)]
    verdict = report.gate(green)
    assert verdict["ok"] is True and verdict["blocking"] == [] and verdict["warnings"] == []


def test_gate_warns_on_slow_but_still_passes() -> None:
    slow = [report.Outcome(case_id=f"c{i}", name=f"用例{i}", ok=True, duration_ms=4000) for i in range(20)]
    verdict = report.gate(slow)
    assert verdict["ok"] is True and verdict["blocking"] == [] and verdict["warnings"]


def test_compare_finds_fixed_and_broke() -> None:
    previous = [report.Outcome(case_id="c2", name="错误密码", ok=False, duration_ms=80, error="超时")]
    delta = report.compare(OUTCOMES, previous)
    assert "c2" in delta["fixed"]


def test_load_outcomes_from_db() -> None:
    with store.open_store(":memory:") as st:
        with st.tx() as conn:
            conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p1", "订单", store.utcnow()))
        _seed_history(st)
        loaded = report.load_outcomes(st, "run-0")
        assert len(loaded) == 2 and {item.case_id for item in loaded} == {"c1", "c3"}


def test_flaky_needs_both_states() -> None:
    with store.open_store(":memory:") as st:
        with st.tx() as conn:
            conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p1", "订单", store.utcnow()))
        _seed_history(st)
        found = [item["case_id"] for item in report.flaky(st, "p1")]
        assert found == ["c1"]  # c3 一直挂，不算 flaky


if __name__ == "__main__":
    raise SystemExit(main())
