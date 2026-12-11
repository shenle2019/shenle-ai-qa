"""ch40 补充演示：一套 sqlite、八张表、六个模块共用。

只依赖标准库与 ``labs._shared.platform_kit.store``。运行：

    .\.venv\Scripts\python.exe labs\ch40-platform\ch40_extras.py

演示七件事：表清单、项目内唯一、幂等索引、外键开关、缺 project_id 的代价、
事务内 audit 的归属、级联删除后谁留下。
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labs._shared.platform_kit import store  # noqa: E402

TABLES = (
    "meta",
    "projects",
    "endpoints",
    "cases",
    "plans",
    "executions",
    "results",
    "config_snapshots",
    "audit_logs",
)
NOW = "2026-01-01T00:00:00Z"


def counts(st: store.Store) -> str:
    return " ".join(f"{name}={st.scalar(f'SELECT COUNT(*) FROM {name}')}" for name in TABLES)


def seed(st: store.Store) -> None:
    with st.tx() as conn:
        conn.executemany(
            "INSERT INTO projects (id,name,owner,created_at) VALUES (?,?,?,?)",
            [("p1", "电商后台", "shenle", NOW), ("p2", "支付网关", "shenle", NOW)],
        )
        conn.executemany(
            "INSERT INTO endpoints"
            " (id,project_id,key,method,path,summary,spec_json,version,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            [
                ("ep-p1-orders", "p1", "GET /orders", "GET", "/orders", "订单列表", "{}", 1, NOW),
                ("ep-p2-orders", "p2", "GET /orders", "GET", "/orders", "订单列表", "{}", 1, NOW),
            ],
        )
        conn.executemany(
            "INSERT INTO cases (id,project_id,name,module,steps_json,source,created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            [
                ("c1", "p1", "登录", "账号", "[]", "manual", NOW),
                ("c2", "p2", "登录", "账号", "[]", "manual", NOW),
            ],
        )
        conn.executemany(
            "INSERT INTO plans"
            " (id,project_id,name,env,case_ids_json,strategy,max_attempts,priority,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            [
                ("plan-1", "p1", "冒烟", "local", '["c1"]', "serial", 1, 5, NOW),
                ("plan-2", "p2", "冒烟", "local", '["c2"]', "serial", 1, 5, NOW),
            ],
        )
        conn.executemany(
            "INSERT INTO executions"
            " (id,plan_id,status,idem_key,queued_at,started_at,finished_at,total,passed,failed)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            [
                ("run-1", "plan-1", "passed", "k1", NOW, NOW, NOW, 1, 1, 0),
                ("run-2", "plan-2", "passed", "", NOW, NOW, NOW, 1, 1, 0),
            ],
        )
        conn.executemany(
            "INSERT INTO results"
            " (id,execution_id,case_id,name,ok,attempts,duration_ms,steps_json,evidence_json,error)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            [
                ("run-1-c1", "run-1", "c1", "登录", 1, 1, 12, "[]", "{}", ""),
                ("run-2-c2", "run-2", "c2", "登录", 1, 1, 15, "[]", "{}", ""),
            ],
        )
        conn.executemany(
            "INSERT INTO config_snapshots (id,project_id,env,fingerprint,data_json,created_at)"
            " VALUES (?,?,?,?,?,?)",
            [
                ("cfg-1", "p1", "local", "aaaaaaaaaaaa", "{}", NOW),
                ("cfg-2", "p2", "local", "bbbbbbbbbbbb", "{}", NOW),
            ],
        )
    for actor, action, target in (
        ("shenle", "create", "project:p1"),
        ("shenle", "create", "project:p2"),
        ("system", "submit", "run-1"),
        ("worker", "finish", "run-1"),
        ("system", "submit", "run-2"),
        ("worker", "finish", "run-2"),
    ):
        st.audit(actor, action, target, {"seed": True})


def demo_schema(st: store.Store) -> None:
    names = [
        row["name"]
        for row in st.rows(
            "SELECT name FROM sqlite_master WHERE type='table'"
            " AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    print("[1] 一个文件库，八张表 + meta")
    print("表:", ", ".join(names))
    print("行数:", counts(st))
    print("schema_version:", st.scalar("SELECT value FROM meta WHERE key='schema_version'"))


def demo_project_unique(st: store.Store) -> None:
    print("\n[2] UNIQUE(project_id, key)：同项目不许重，跨项目可以重")
    try:
        with st.tx() as conn:
            conn.execute(
                "INSERT INTO endpoints"
                " (id,project_id,key,method,path,summary,spec_json,version,created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                ("ep-dup", "p1", "GET /orders", "GET", "/orders", "重复", "{}", 1, NOW),
            )
    except sqlite3.IntegrityError as exc:
        print("p1 重复 GET /orders ->", type(exc).__name__, ":", exc)
    for pid in ("p1", "p2"):
        with st.tx() as conn:
            conn.execute(
                "INSERT INTO endpoints"
                " (id,project_id,key,method,path,summary,spec_json,version,created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (f"ep-{pid}-users", pid, "GET /users", "GET", "/users", "用户", "{}", 1, NOW),
            )
    print("p1/p2 各存一条 GET /users -> ok；endpoints =", st.scalar("SELECT COUNT(*) FROM endpoints"))


def demo_idem(st: store.Store) -> None:
    print("\n[3] 幂等索引：同一 (plan_id, idem_key) 只允许一条")
    try:
        with st.tx() as conn:
            conn.execute(
                "INSERT INTO executions (id,plan_id,status,idem_key,queued_at,total)"
                " VALUES (?,?,?,?,?,?)",
                ("run-dup", "plan-1", "queued", "k1", NOW, 1),
            )
    except sqlite3.IntegrityError as exc:
        print("plan-1 + k1 再插一次 ->", type(exc).__name__, ":", exc)
    with st.tx() as conn:
        conn.execute(
            "INSERT INTO executions (id,plan_id,status,idem_key,queued_at,total)"
            " VALUES (?,?,?,?,?,?)",
            ("run-3", "plan-2", "queued", "", NOW, 1),
        )
    print("空 idem_key 再插一条 -> ok；executions =", st.scalar("SELECT COUNT(*) FROM executions"))


def demo_fk_switch(tmp: Path) -> None:
    print("\n[4] 外键只在连接上开了才算：PRAGMA 是每连接一次")
    ghost = tmp / "ghost.db"
    raw = sqlite3.connect(ghost)
    print("裸连接 foreign_keys =", raw.execute("PRAGMA foreign_keys").fetchone()[0])
    store.init_db(raw)
    raw.execute(
        "INSERT INTO cases (id,project_id,name,steps_json,created_at) VALUES (?,?,?,?,?)",
        ("cx", "ghost", "孤儿", "[]", NOW),
    )
    raw.commit()
    print("裸连接插 project_id=ghost 的 case -> ok（孤儿进来了）")
    raw.close()

    with store.open_store(ghost) as st:
        print("Store 连接 foreign_keys =", st.scalar("PRAGMA foreign_keys"))
        try:
            with st.tx() as conn:
                conn.execute(
                    "INSERT INTO cases (id,project_id,name,steps_json,created_at) VALUES (?,?,?,?,?)",
                    ("cy", "ghost", "孤儿2", "[]", NOW),
                )
        except sqlite3.IntegrityError as exc:
            print("Store 插同一条 ->", type(exc).__name__, ":", exc)
        print("库里已有孤儿 case:", st.scalar("SELECT COUNT(*) FROM cases WHERE project_id='ghost'"))


def demo_missing_project_id(st: store.Store) -> None:
    print("\n[5] 缺 project_id 的代价：同名用例分不清，反查要两跳")
    with st.tx() as conn:
        conn.execute("CREATE TABLE cases_no_project (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
        conn.executemany(
            "INSERT INTO cases_no_project (id,name) VALUES (?,?)",
            [("c1", "登录"), ("c2", "登录")],
        )
    print("没有 project_id：按名字查到",
          st.scalar("SELECT COUNT(*) FROM cases_no_project WHERE name='登录'"), "条，分不清 p1/p2")
    rows = st.rows("SELECT id, project_id FROM cases WHERE name='登录' ORDER BY id")
    print("有 project_id：", "  ".join(f"{row['id']}->{row['project_id']}" for row in rows))
    owner = st.scalar(
        "SELECT p.project_id FROM results r"
        " JOIN executions e ON e.id = r.execution_id"
        " JOIN plans p ON p.id = e.plan_id WHERE r.id='run-2-c2'"
    )
    print("results->projects 要 3 张表 2 次 JOIN：run-2-c2 ->", owner)


def demo_audit_tx() -> None:
    print("\n[6] tx() 内的 audit() 跟着外层走：回滚一起回滚，提交一起提交")
    with store.open_store(":memory:") as st:
        try:
            with st.tx() as conn:
                conn.execute(
                    "INSERT INTO projects (id,name,created_at) VALUES (?,?,?)",
                    ("p3", "要回滚", NOW),
                )
                st.audit("qa", "create", "project:p3", {"name": "要回滚"})
                raise RuntimeError("演示：事务内抛异常")
        except RuntimeError:
            pass
        print("回滚后 projects =", st.scalar("SELECT COUNT(*) FROM projects"),
              "audit =", st.scalar("SELECT COUNT(*) FROM audit_logs"))
        with st.tx() as conn:
            conn.execute(
                "INSERT INTO projects (id,name,created_at) VALUES (?,?,?)",
                ("p4", "要提交", NOW),
            )
            st.audit("qa", "create", "project:p4", {"name": "要提交"})
        print("提交后 projects =", st.scalar("SELECT COUNT(*) FROM projects"),
              "audit =", st.scalar("SELECT COUNT(*) FROM audit_logs"))


def demo_cascade(st: store.Store) -> None:
    print("\n[7] 级联删除：删 p1，业务行跟着走，快照和审计留下")
    with st.tx() as conn:
        conn.execute("DELETE FROM projects WHERE id='p1'")
        st.audit("shenle", "delete", "project:p1", {})
    print("删 p1 后:", counts(st))
    print("仍指向已删项目的快照:",
          st.scalar("SELECT COUNT(*) FROM config_snapshots WHERE project_id='p1'"))


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        with store.open_store(Path(tmp) / "platform.db") as st:
            seed(st)
            demo_schema(st)
            demo_project_unique(st)
            demo_idem(st)
            demo_fk_switch(Path(tmp))
            demo_missing_project_id(st)
            demo_audit_tx()
            demo_cascade(st)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
