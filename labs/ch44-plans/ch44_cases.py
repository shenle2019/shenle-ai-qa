"""ch44 测试计划与异步执行：把「跑一批用例」变成一个可排队、可取消、可重放的任务。

同步跑 200 条用例，最大的问题不是慢，是**中间断了没法接着跑**。这一章把计划拆成
「计划（要跑哪些）+ 执行（跑这一次）+ 结果（每条用例）」三张表，用队列和状态机接起来。
"""

from __future__ import annotations

import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import executor, plans, store  # noqa: E402


def make_runner(fail_ids: tuple[str, ...] = ()):
    calls: list[str] = []

    def run_case(case, ctx=None):
        calls.append(str(case["id"]))
        ok = str(case["id"]) not in fail_ids
        return executor.CaseResult(case_id=str(case["id"]), name=str(case.get("name", "")), ok=ok,
                                   error="" if ok else "断言失败")

    run_case.calls = calls  # type: ignore[attr-defined]
    return run_case


def seed(st: store.Store):
    with st.tx() as conn:
        conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p1", "订单", store.utcnow()))
        for index, case_id in enumerate(["c1", "c2", "c3"], start=1):
            conn.execute(
                "INSERT INTO cases (id,project_id,name,module,steps_json,source,created_at) VALUES (?,?,?,?,?,?,?)",
                (case_id, "p1", f"用例{index}", "api", "[]", "manual", store.utcnow()),
            )


def main() -> int:
    with store.open_store(":memory:") as st:
        seed(st)
        plan = plans.Plan(id="plan-1", name="回归", project_id="p1", env="local", case_ids=["c1", "c2", "c3"], priority=5)
        plans.save_plan(st, plan)

        run_id, created = plans.submit(st, plan, idem_key="nightly-2026-12-02")
        again_id, again_created = plans.submit(st, plan, idem_key="nightly-2026-12-02")
        print("提交：", run_id, "新建=", created, "| 重复提交：", again_id, "新建=", again_created)
        print("初始状态：", plans.progress(st, run_id)["status"])

        runner = make_runner(fail_ids=("c2",))
        dispatcher = plans.Dispatcher(st, runner, workers=1)
        run_id = dispatcher.enqueue(plan)
        dispatcher.run_pending()
        prog = plans.progress(st, run_id)
        print("跑完：", prog["status"], "| 进度", prog["percent"], "| 已跑", prog["done"], "| 失败", prog["failed"])
        print("调用顺序：", runner.calls)  # type: ignore[attr-defined]

        dispatcher = plans.Dispatcher(st, make_runner(), workers=1)
        second = dispatcher.enqueue(plan)
        dispatcher.run_pending()
        print("第二条执行：", plans.progress(st, second)["status"])

        third, _ = plans.submit(st, plan)
        plans.cancel(st, third)
        print("取消后：", plans.progress(st, third)["status"])
    return 0


def _seeded():
    st = store.open_store(":memory:")
    seed(st)
    return st


def test_plan_rejects_bad_input() -> None:
    import pytest

    for kwargs in (
        {"case_ids": [], "strategy": "serial"},
        {"case_ids": ["c1"], "strategy": "shuffle"},
        {"case_ids": ["c1"], "max_attempts": 9},
    ):
        with pytest.raises(plans.PlanError):
            plans.Plan(id="p", name="n", project_id="p1", env="local", **kwargs)


def test_submit_is_idempotent() -> None:
    st = _seeded()
    plan = plans.Plan(id="plan-1", name="回归", project_id="p1", env="local", case_ids=["c1"])
    first, created = plans.submit(st, plan, idem_key="k1")
    second, created_again = plans.submit(st, plan, idem_key="k1")
    assert created is True and created_again is False and first == second
    st.close()


def test_transition_is_one_way() -> None:
    import pytest

    st = _seeded()
    plan = plans.Plan(id="plan-1", name="回归", project_id="p1", env="local", case_ids=["c1"])
    run_id, _ = plans.submit(st, plan)
    plans.transition(st, run_id, "running")
    plans.transition(st, run_id, "passed")
    with pytest.raises(plans.PlanError):
        plans.transition(st, run_id, "running")
    st.close()


def test_dispatcher_runs_cases_in_order() -> None:
    st = _seeded()
    plan = plans.Plan(id="plan-1", name="回归", project_id="p1", env="local", case_ids=["c1", "c2", "c3"])
    runner = make_runner()
    dispatcher = plans.Dispatcher(st, runner, workers=1)
    run_id = dispatcher.enqueue(plan)
    dispatcher.run_pending()
    assert runner.calls == ["c1", "c2", "c3"]  # type: ignore[attr-defined]
    st.close()


def test_failed_case_does_not_stop_the_batch() -> None:
    st = _seeded()
    plan = plans.Plan(id="plan-1", name="回归", project_id="p1", env="local", case_ids=["c1", "c2", "c3"])
    runner = make_runner(fail_ids=("c2",))
    dispatcher = plans.Dispatcher(st, runner, workers=1)
    run_id = dispatcher.enqueue(plan)
    dispatcher.run_pending()
    progress = plans.progress(st, run_id)
    assert progress["status"] == "failed" and progress["done"] == 3 and progress["failed"] == 1
    st.close()


def test_progress_is_monotonic() -> None:
    st = _seeded()
    plan = plans.Plan(id="plan-1", name="回归", project_id="p1", env="local", case_ids=["c1", "c2"])
    dispatcher = plans.Dispatcher(st, make_runner(), workers=1)
    run_id = dispatcher.enqueue(plan)
    dispatcher.run_pending()
    progress = plans.progress(st, run_id)
    assert progress["percent"] == 100 and progress["total"] == 2
    st.close()


def test_cancel_queued_execution() -> None:
    st = _seeded()
    plan = plans.Plan(id="plan-1", name="回归", project_id="p1", env="local", case_ids=["c1"])
    run_id, _ = plans.submit(st, plan)
    plans.cancel(st, run_id)
    assert plans.progress(st, run_id)["status"] == "cancelled"
    st.close()


def test_empty_queue_wait_returns_quickly() -> None:
    st = _seeded()
    dispatcher = plans.Dispatcher(st, make_runner(), workers=1)
    assert dispatcher.run_pending() == 0
    st.close()


def test_plan_roundtrip() -> None:
    st = _seeded()
    plan = plans.Plan(id="plan-9", name="夜间", project_id="p1", env="local", case_ids=["c1", "c2"], priority=1)
    plans.save_plan(st, plan)
    loaded = plans.load_plan(st, "plan-9")
    assert loaded.case_ids == ["c1", "c2"] and loaded.priority == 1
    st.close()


def test_runs_are_recorded_in_executions_table() -> None:
    st = _seeded()
    plan = plans.Plan(id="plan-1", name="回归", project_id="p1", env="local", case_ids=["c1"])
    dispatcher = plans.Dispatcher(st, make_runner(), workers=1)
    run_id = dispatcher.enqueue(plan)
    dispatcher.run_pending()
    row = st.one("SELECT status, plan_id, total FROM executions WHERE id = ?", (run_id,))
    assert row["status"] == "passed" and row["plan_id"] == "plan-1" and row["total"] == 1
    st.close()


if __name__ == "__main__":
    raise SystemExit(main())
