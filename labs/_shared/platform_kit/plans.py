"""计划与异步执行（ch44）：优先级队列、幂等提交、取消、重试、进度。

三个必须做对的地方：

1. **幂等键在数据库上有唯一约束**，不是靠内存里的字典——进程重启后重复提交同一个键，
   仍然拿到同一个执行号，不会跑第二遍（``idx_executions_idem``）。
2. **状态机只有单向迁移**：``queued → running → passed/failed/cancelled``，
   任何回退都要抛 ``PlanError``；否则「已完成的执行又变成排队中」这种脏状态会污染统计。
3. **取消是协作式的**：worker 只在用例之间检查取消标记，不会打断正在跑的那一条——
   中断一个 HTTP 请求只会留下半个结果，比多跑一条更糟。
"""

from __future__ import annotations

import json
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

STATUSES = ("queued", "running", "passed", "failed", "cancelled")
TERMINAL = ("passed", "failed", "cancelled")
TRANSITIONS = {
    "queued": {"running", "cancelled"},
    "running": {"passed", "failed", "cancelled"},
    "passed": set(),
    "failed": set(),
    "cancelled": set(),
}


class PlanError(RuntimeError):
    """计划本身有问题（找不到、非法迁移、没有用例）。退出码 2 的范畴。"""


@dataclass
class Plan:
    id: str
    name: str
    project_id: str
    env: str
    case_ids: list[str]
    priority: int = 5
    max_attempts: int = 1
    strategy: str = "serial"

    def __post_init__(self) -> None:
        if not self.case_ids:
            raise PlanError(f"计划 {self.id} 没有用例")
        if self.strategy not in ("serial", "retry-failed"):
            raise PlanError(f"未知策略：{self.strategy}（可选 serial / retry-failed）")
        if not 1 <= self.max_attempts <= 3:
            raise PlanError("max_attempts 只能是 1–3，再多就是掩盖问题")

    def as_row(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "project_id": self.project_id,
            "env": self.env,
            "case_ids": json.dumps(self.case_ids, ensure_ascii=False),
            "priority": self.priority,
            "max_attempts": self.max_attempts,
            "strategy": self.strategy,
        }


def save_plan(store, plan: Plan) -> str:
    with store.tx() as conn:
        conn.execute(
            "INSERT INTO plans (id,name,project_id,env,case_ids_json,priority,max_attempts,strategy,created_at)"
            " VALUES (:id,:name,:project_id,:env,:case_ids,:priority,:max_attempts,:strategy,:created_at)"
            " ON CONFLICT(id) DO UPDATE SET name=excluded.name, case_ids_json=excluded.case_ids_json,"
            " priority=excluded.priority, max_attempts=excluded.max_attempts, strategy=excluded.strategy",
            {**plan.as_row(), "created_at": _now()},
        )
    return plan.id


def load_plan(store, plan_id: str) -> Plan:
    row = store.one("SELECT * FROM plans WHERE id=?", (plan_id,))
    if row is None:
        raise PlanError(f"没有这个计划：{plan_id}")
    return Plan(
        id=row["id"],
        name=row["name"],
        project_id=row["project_id"],
        env=row["env"],
        case_ids=json.loads(row["case_ids_json"]),
        priority=row["priority"],
        max_attempts=row["max_attempts"],
        strategy=row["strategy"],
    )


# ---------------------------------------------------------------- 执行记录


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def transition(store, execution_id: str, to: str, **fields: Any) -> None:
    row = store.one("SELECT status FROM executions WHERE id=?", (execution_id,))
    if row is None:
        raise PlanError(f"没有这个执行：{execution_id}")
    current = row["status"]
    if to not in TRANSITIONS.get(current, set()):
        raise PlanError(f"非法状态迁移：{current} → {to}（{execution_id}）")
    sets = ", ".join(f"{k}=?" for k in fields)
    sql = f"UPDATE executions SET status=?{', ' + sets if sets else ''} WHERE id=?"
    with store.tx() as conn:
        conn.execute(sql, (to, *fields.values(), execution_id))


def submit(store, plan: Plan, idem_key: str = "", *, actor: str = "system") -> tuple[str, bool]:
    """提交一次执行。返回 ``(execution_id, created)``。

    ``idem_key`` 相同且已存在时直接返回旧执行号（``created=False``）——这是「网络抖一下
    重复点了两次提交」不产生两条记录的**唯一**可靠做法：把唯一性交给数据库。
    """
    if not idem_key:
        idem_key = ""
    existing = None
    if idem_key:
        existing = store.one(
            "SELECT id FROM executions WHERE plan_id=? AND idem_key=? AND idem_key<>''",
            (plan.id, idem_key),
        )
    if existing:
        return existing["id"], False

    save_plan(store, plan)  # executions.plan_id 有外键，计划必须先落库
    execution_id = f"run-{uuid.uuid4().hex[:10]}"
    with store.tx() as conn:
        try:
            conn.execute(
                "INSERT INTO executions (id,plan_id,status,idem_key,queued_at,total,passed,failed)"
                " VALUES (?,?,?,?,?,?,0,0)",
                (execution_id, plan.id, "queued", idem_key, _now(), len(plan.case_ids)),
            )
        except Exception as exc:  # 唯一索引撞车：并发下两个线程同时提交
            row = store.one(
                "SELECT id FROM executions WHERE plan_id=? AND idem_key=? AND idem_key<>''",
                (plan.id, idem_key),
            )
            if row:
                return row["id"], False
            raise PlanError(f"提交失败：{exc}") from exc
    store.audit(actor, "submit", execution_id, {"plan": plan.id, "idem_key": idem_key})
    return execution_id, True


def cancel(store, execution_id: str) -> bool:
    """把排队中的执行直接置为 cancelled；运行中的只打标记，让 worker 自己收尾。"""
    row = store.one("SELECT status FROM executions WHERE id=?", (execution_id,))
    if row is None:
        raise PlanError(f"没有这个执行：{execution_id}")
    if row["status"] in TERMINAL:
        return False
    transition(store, execution_id, "cancelled", finished_at=_now())
    return True


# ---------------------------------------------------------------- 队列与 worker


@dataclass(order=True)
class _Job:
    sort_key: tuple[int, str] = field(compare=True)
    execution_id: str = field(compare=False)


class Dispatcher:
    """一个进程内的计划调度器：优先级队列 + N 个 worker 线程。

    优先级数字**小**的先跑（1 最高）。同优先级按提交顺序（执行号含 uuid，不保证时序，
    所以排序键里带上提交时刻字符串）。
    """

    def __init__(self, store, run_case: Callable[[dict[str, Any]], bool], *, workers: int = 1, poll: float = 0.02):
        self.store = store
        self.run_case = run_case
        self.workers = max(1, workers)
        self.poll = poll
        self.q: queue.PriorityQueue[_Job | None] = queue.PriorityQueue()
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._cancelled: set[str] = set()
        self.history: list[tuple[str, str]] = []  # (execution_id, status) 便于测试断言顺序
        self._lock = threading.Lock()

    # ---- 生命周期 ----

    def start(self) -> "Dispatcher":
        for index in range(self.workers):
            thread = threading.Thread(target=self._loop, name=f"worker-{index}", daemon=True)
            thread.start()
            self._threads.append(thread)
        return self

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        for _ in self._threads:
            self.q.put(None)
        for thread in self._threads:
            thread.join(timeout=timeout)
        self._threads.clear()

    def __enter__(self) -> "Dispatcher":
        return self.start()

    def __exit__(self, *exc_info: Any) -> None:
        self.stop()

    # ---- 投递 ----

    def enqueue(self, plan: Plan, idem_key: str = "") -> str:
        execution_id, created = submit(self.store, plan, idem_key)
        # 幂等命中时 created=False，但这条执行如果还是 queued（比如进程重启后重新投递），
        # 仍然要进队列——否则 wait() 会一直等一条永远没人跑的执行。
        if created:
            self.q.put(_Job(sort_key=(plan.priority, _now()), execution_id=execution_id))
            return execution_id
        row = self.store.one("SELECT status FROM executions WHERE id=?", (execution_id,))
        if row is not None and row["status"] == "queued":
            self.q.put(_Job(sort_key=(plan.priority, _now()), execution_id=execution_id))
        return execution_id

    def run_pending(self, limit: int = 0) -> int:
        """把队列里排队的执行**同步**跑完，返回跑了几条。

        教学版里线程 + sqlite 的可见性对读者是个额外干扰（worker 提交了新状态，
        主线程读到的可能是旧快照）。要讲的是状态机和幂等，不是并发调优，
        所以测试和演示走这条同步路径；真并发仍用 start()/stop()。
        """
        done = 0
        while True:
            try:
                job = self.q.get_nowait()
            except queue.Empty:
                break
            if job is None:
                continue
            self._execute(job.execution_id)
            done += 1
            if limit and done >= limit:
                break
        return done

    def request_cancel(self, execution_id: str) -> None:
        with self._lock:
            self._cancelled.add(execution_id)

    def is_cancelled(self, execution_id: str) -> bool:
        with self._lock:
            return execution_id in self._cancelled

    # ---- 执行 ----

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                job = self.q.get(timeout=self.poll)
            except queue.Empty:
                continue
            if job is None:
                return
            self._execute(job.execution_id)

    def _execute(self, execution_id: str) -> None:
        row = self.store.one("SELECT * FROM executions WHERE id=?", (execution_id,))
        if row is None:
            return
        plan = load_plan(self.store, row["plan_id"])
        if self.is_cancelled(execution_id) or row["status"] == "cancelled":
            with self._lock:
                self.history.append((execution_id, "cancelled"))
            return
        transition(self.store, execution_id, "running", started_at=_now())
        passed = failed = 0
        for case_id in plan.case_ids:
            if self.is_cancelled(execution_id):
                break
            attempts = 0
            ok = False
            while attempts < plan.max_attempts:
                attempts += 1
                outcome = self.run_case({"id": case_id, "execution_id": execution_id, "attempt": attempts})
                # run_case 既可以返回 bool，也可以返回带 .ok 的结果对象（CaseResult）
                ok = bool(getattr(outcome, "ok", outcome))
                if ok or plan.strategy == "serial":
                    break
            if ok:
                passed += 1
            else:
                failed += 1
            self._progress(execution_id, passed, failed)
        final = "passed" if failed == 0 else "failed"
        if self.is_cancelled(execution_id):
            final = "cancelled"
        # 取消可能已经从外面把状态推到了终态（cancel() 直接改库），
        # 这时不能再 transition 一次，否则 cancelled -> cancelled 会抛 PlanError 把 worker 打死。
        current = self.store.one("SELECT status FROM executions WHERE id=?", (execution_id,))
        if current is not None and current["status"] in TERMINAL:
            self.history.append((execution_id, current["status"]))
            return
        transition(self.store, execution_id, final, finished_at=_now(), passed=passed, failed=failed)
        with self._lock:
            self.history.append((execution_id, final))
        self.store.audit("worker", "finish", execution_id, {"passed": passed, "failed": failed})

    def _progress(self, execution_id: str, passed: int, failed: int) -> None:
        with self.store.tx() as conn:
            conn.execute(
                "UPDATE executions SET passed=?, failed=? WHERE id=?",
                (passed, failed, execution_id),
            )

    def wait(self, execution_id: str, timeout: float = 30.0) -> str:
        deadline = time.time() + timeout
        while time.time() < deadline:
            row = self.store.one("SELECT status FROM executions WHERE id=?", (execution_id,))
            if row and row["status"] in TERMINAL:
                return row["status"]
            time.sleep(0.02)
        raise PlanError(f"等待执行超时：{execution_id}")


def progress(store, execution_id: str) -> dict[str, Any]:
    row = store.one("SELECT * FROM executions WHERE id=?", (execution_id,))
    if row is None:
        raise PlanError(f"没有这个执行：{execution_id}")
    total = row["total"] or 0
    done = (row["passed"] or 0) + (row["failed"] or 0)
    return {
        "id": execution_id,
        "status": row["status"],
        "total": total,
        "done": done,
        "passed": row["passed"] or 0,
        "failed": row["failed"] or 0,
        "percent": round(done / total * 100) if total else 0,
    }
