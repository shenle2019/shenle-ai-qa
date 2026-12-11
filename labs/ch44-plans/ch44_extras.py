"""ch44 补充演示：状态机、幂等提交、取消竞态、进度分母与重试语义。

纯标准库。只调用 ``labs/_shared/platform_kit`` 里的公开接口，不改 kit。
每个演示都用独立的 ``:memory:`` 库，输出可直接粘进笔记。
"""

from __future__ import annotations

import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import plans, store  # noqa: E402


def _store() -> store.Store:
    st = store.open_store(":memory:")
    with st.tx() as conn:
        conn.execute(
            "INSERT INTO projects (id,name,created_at) VALUES (?,?,?)",
            ("p1", "订单", store.utcnow()),
        )
        for case_id, name in (("c1", "用例1"), ("c2", "用例2"), ("c3", "用例3")):
            conn.execute(
                "INSERT INTO cases (id,project_id,name,module,steps_json,source,created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (case_id, "p1", name, "api", "[]", "manual", store.utcnow()),
            )
    return st


def _plan(st: store.Store, plan_id: str, case_ids=("c1", "c2", "c3"), **kwargs) -> plans.Plan:
    plan = plans.Plan(
        id=plan_id,
        name=plan_id,
        project_id="p1",
        env="local",
        case_ids=list(case_ids),
        **kwargs,
    )
    plans.save_plan(st, plan)
    return plan


def _runner(fail: tuple[str, ...] = (), on_call=None):
    calls: list[tuple[str, int]] = []

    def run_case(case):
        case_id = str(case["id"])
        calls.append((case_id, int(case["attempt"])))
        if on_call is not None:
            on_call(case_id)
        return case_id not in fail

    run_case.calls = calls  # type: ignore[attr-defined]
    return run_case


def demo_states() -> None:
    print("== 1. 五个状态、终态与非法迁移 ==")
    print("STATUSES:", plans.STATUSES)
    print("TERMINAL:", plans.TERMINAL)
    print("TRANSITIONS:", {key: sorted(value) for key, value in plans.TRANSITIONS.items()})

    st = _store()
    plan = _plan(st, "p-states", ("c1",))
    run_id, _ = plans.submit(st, plan, idem_key="states")
    plans.transition(st, run_id, "running")
    try:
        plans.transition(st, run_id, "queued")
    except plans.PlanError as exc:
        print("非法迁移 1:", exc)
    plans.transition(st, run_id, "passed")
    try:
        plans.transition(st, run_id, "running")
    except plans.PlanError as exc:
        print("非法迁移 2:", exc)
    try:
        plans.transition(st, "run-missing", "running")
    except plans.PlanError as exc:
        print("不存在的执行:", exc)
    print("passed 的迁移集合:", plans.TRANSITIONS["passed"])
    st.close()


def demo_idempotent() -> None:
    print("\n== 2. 同一次计划点两次算几次 ==")
    st = _store()
    plan = _plan(st, "p-idem", ("c1", "c2"))

    first, created_first = plans.submit(st, plan, idem_key="nightly-2026-12-11")
    second, created_second = plans.submit(st, plan, idem_key="nightly-2026-12-11")
    rows = st.scalar("SELECT COUNT(*) FROM executions WHERE plan_id=?", ("p-idem",))
    print(f"同键两次: created={created_first}/{created_second} same={first == second} rows={rows}")

    one, created_one = plans.submit(st, plan, idem_key="")
    two, created_two = plans.submit(st, plan, idem_key="")
    rows = st.scalar("SELECT COUNT(*) FROM executions WHERE plan_id=?", ("p-idem",))
    print(f"空键两次: created={created_one}/{created_two} same={one == two} rows={rows}")

    third, created_third = plans.submit(st, plan, idem_key="nightly-2026-12-12")
    rows = st.scalar("SELECT COUNT(*) FROM executions WHERE plan_id=?", ("p-idem",))
    print(f"换一个键: created={created_third} new={third != first} rows={rows}")
    st.close()


def demo_cancel_marks() -> None:
    print("\n== 3. 运行中取消：正在跑的那条怎么办 ==")
    st = _store()
    plan = _plan(st, "p-cancel-mem", ("c1", "c2", "c3"))
    holder: dict[str, object] = {}

    def on_call(case_id: str) -> None:
        if case_id == "c2":
            holder["dispatcher"].request_cancel(holder["run_id"])  # type: ignore[attr-defined]

    runner = _runner(on_call=on_call)
    dispatcher = plans.Dispatcher(st, runner)
    run_id = dispatcher.enqueue(plan)
    holder.update(dispatcher=dispatcher, run_id=run_id)
    executed = dispatcher.run_pending()
    progress = plans.progress(st, run_id)
    print("跑过的用例:", [case_id for case_id, _ in runner.calls])
    print("run_pending 返回:", executed, "history:", dispatcher.history)
    print("progress:", progress)
    print("库里终态:", st.one("SELECT status FROM executions WHERE id=?", (run_id,))["status"])
    st.close()


def demo_cancel_write() -> None:
    print("\n== 4. 运行中 cancel() 直接改库：终态守卫 ==")
    st = _store()
    plan = _plan(st, "p-cancel-db", ("c1", "c2", "c3"))
    holder: dict[str, object] = {}

    def on_call(case_id: str) -> None:
        if case_id == "c2":
            plans.cancel(st, holder["run_id"])  # type: ignore[arg-type]

    runner = _runner(on_call=on_call)
    dispatcher = plans.Dispatcher(st, runner)
    run_id = dispatcher.enqueue(plan)
    holder.update(run_id=run_id)
    executed = dispatcher.run_pending()  # 旧版在这里会抛 cancelled -> passed
    progress = plans.progress(st, run_id)
    print("跑过的用例:", [case_id for case_id, _ in runner.calls])
    print("run_pending 返回:", executed, "history:", dispatcher.history)
    print("progress:", progress)
    print("cancelled 的迁移集合:", plans.TRANSITIONS["cancelled"])
    st.close()


def demo_progress() -> None:
    print("\n== 5. 进度分母：total 在提交时冻结 ==")
    st = _store()
    plan = _plan(st, "p-progress", ("c1", "c2", "c3"))
    runner = _runner(fail=("c2",))
    dispatcher = plans.Dispatcher(st, runner)
    run_id = dispatcher.enqueue(plan)
    dispatcher.run_pending()
    progress = plans.progress(st, run_id)
    print("失败批:", progress)

    columns = [row["name"] for row in st.rows("PRAGMA table_info(executions)")]
    print("executions 列:", columns)

    total, passed, failed, skipped = 3, 1, 1, 1
    done = passed + failed
    print(
        "若 3 条中 1 条 skipped: 当前公式 done=%d percent=%d | 扣掉 skipped 后 percent=%d"
        % (done, round(done / total * 100), round(done / (total - skipped) * 100))
    )
    st.close()

    st = _store()
    plan = _plan(st, "p-frozen", ("c1", "c2", "c3"))
    dispatcher = plans.Dispatcher(st, _runner())
    run_id = dispatcher.enqueue(plan, idem_key="frozen")
    _plan(st, "p-frozen", ("c1", "c2", "c3", "c4"))  # 执行前把计划改成 4 条
    dispatcher.run_pending()
    print("提交后改计划:", plans.progress(st, run_id))
    st.close()


def demo_retry() -> None:
    print("\n== 6. max_attempts 在两种 strategy 下的实际行为 ==")
    for strategy in ("serial", "retry-failed"):
        st = _store()
        plan = _plan(st, f"p-{strategy}", ("c1", "c2", "c3"), max_attempts=3, strategy=strategy)
        runner = _runner(fail=("c2",))
        dispatcher = plans.Dispatcher(st, runner)
        run_id = dispatcher.enqueue(plan)
        dispatcher.run_pending()
        progress = plans.progress(st, run_id)
        print(f"{strategy}: 调用={runner.calls} status={progress['status']} done={progress['done']}")
        st.close()


def demo_double_enqueue() -> None:
    print("\n== 7. 同一个幂等键重复 enqueue：一条记录、两个队列元素 ==")
    st = _store()
    plan = _plan(st, "p-double", ("c1",))
    dispatcher = plans.Dispatcher(st, _runner())
    first = dispatcher.enqueue(plan, idem_key="dup")
    second = dispatcher.enqueue(plan, idem_key="dup")
    print("执行号相同:", first == second, "队列长度:", dispatcher.q.qsize())
    try:
        dispatcher.run_pending()
    except plans.PlanError as exc:
        print("第二次执行:", exc)
    print("执行记录数:", st.scalar("SELECT COUNT(*) FROM executions WHERE plan_id=?", ("p-double",)))
    st.close()


def demo_wait_timeout() -> None:
    print("\n== 8. 等一条没人跑的执行 ==")
    st = _store()
    plan = _plan(st, "p-wait", ("c1",))
    run_id, _ = plans.submit(st, plan, idem_key="wait")
    dispatcher = plans.Dispatcher(st, _runner())
    try:
        dispatcher.wait(run_id, timeout=0.05)
    except plans.PlanError as exc:
        print("wait 超时:", exc)
    st.close()


def main() -> int:
    demo_states()
    demo_idempotent()
    demo_cancel_marks()
    demo_cancel_write()
    demo_progress()
    demo_retry()
    demo_double_enqueue()
    demo_wait_timeout()
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
