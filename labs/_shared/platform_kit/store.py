"""落库：sqlite3 + 表结构 + 迁移版本（ch40 的地基，ch41–ch45 都用它）。

为什么不用内存对象演示平台：内存版在「重启即丢」这一点上和真实平台差太远，
而读者最常问的恰好是「用例和计划到底存哪」「并发执行时怎么不串号」。
sqlite3 是标准库，一条 ``sqlite3.connect(path)`` 就能把状态机、幂等键、报告历史讲实。
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

# 一张表一句话：
# projects      工作区（多项目隔离的最小单位）
# endpoints     接口资产（ch42）
# cases         用例（ch43 执行器的输入）
# plans         计划（ch44）
# executions    一次计划执行（ch44 状态机的一行）
# results       每个用例的执行结果（ch43 产出、ch45 汇总）
# config_snapshots 配置快照（ch41「当时用的哪份配置」）
# audit_logs    谁在什么时候改了什么（ch40 权限与审计的地基）
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    owner      TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS endpoints (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    key        TEXT NOT NULL,
    method     TEXT NOT NULL,
    path       TEXT NOT NULL,
    summary    TEXT NOT NULL DEFAULT '',
    spec_json  TEXT NOT NULL DEFAULT '{}',
    version    INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, key)
);

CREATE TABLE IF NOT EXISTS cases (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    module     TEXT NOT NULL DEFAULT '',
    steps_json TEXT NOT NULL,
    source     TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plans (
    id             TEXT PRIMARY KEY,
    project_id     TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name           TEXT NOT NULL,
    env            TEXT NOT NULL DEFAULT 'default',
    case_ids_json  TEXT NOT NULL,
    strategy       TEXT NOT NULL DEFAULT 'serial',
    max_attempts   INTEGER NOT NULL DEFAULT 1,
    priority       INTEGER NOT NULL DEFAULT 5,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS executions (
    id           TEXT PRIMARY KEY,
    plan_id      TEXT NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    status       TEXT NOT NULL,
    idem_key     TEXT,
    queued_at    TEXT NOT NULL,
    started_at   TEXT,
    finished_at  TEXT,
    total        INTEGER NOT NULL DEFAULT 0,
    passed       INTEGER NOT NULL DEFAULT 0,
    failed       INTEGER NOT NULL DEFAULT 0,
    error        TEXT NOT NULL DEFAULT ''
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_executions_idem
    ON executions (plan_id, idem_key)
    WHERE idem_key IS NOT NULL AND idem_key <> '';

CREATE TABLE IF NOT EXISTS results (
    id            TEXT PRIMARY KEY,
    execution_id  TEXT NOT NULL REFERENCES executions(id) ON DELETE CASCADE,
    case_id       TEXT NOT NULL,
    name          TEXT NOT NULL,
    ok            INTEGER NOT NULL,
    attempts      INTEGER NOT NULL DEFAULT 1,
    duration_ms   INTEGER NOT NULL DEFAULT 0,
    steps_json    TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    error         TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS config_snapshots (
    id         TEXT PRIMARY KEY,
    project_id TEXT,
    env        TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    data_json  TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    actor      TEXT NOT NULL,
    action     TEXT NOT NULL,
    target     TEXT NOT NULL,
    detail     TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


def utcnow() -> str:
    """统一时间格式：UTC、秒级、带 Z 后缀，落库和报告都用它。"""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class StoreError(RuntimeError):
    """库层面的错误：版本不匹配、结构损坏。归进 __init__.py 约定的三类异常里。"""


class Store:
    """薄封装：一个连接 + 事务上下文 + 几个常用查询。

    故意不引 ORM：读者要看清「一条 SQL 到底做了什么」，而不是被 Session 挡在中间。
    ``check_same_thread=False`` 是给 ch44 的多 worker 用的；写操作仍由调用方串行化
    （见 ``plans.PlanRunner`` 的写锁），因为 sqlite 的写锁不适合当并发模型用。
    """

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.path = str(db_path)
        # isolation_level=None 关掉 sqlite3 模块的隐式事务：不关的话，一次 SELECT 会留一个
        # 读事务在连接上，WAL 模式下别的线程提交了新状态，这边还在读旧快照（ch44 踩过）。
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
        self._in_tx = False
        self._tx_depth = 0
        init_db(self.conn)

    # ---- 事务 ----

    @contextmanager
    def tx(self):
        # _in_tx 让 audit() 之类的「顺手写」能判断自己是不是已经在事务里，
        # 避免在 tx() 内部再开一层、把外层提前提交掉。
        outer = self._in_tx
        savepoint = f"sp_{self._tx_depth}"
        if outer:
            # 嵌套：用 savepoint，别把外层事务提前提交
            self._tx_depth += 1
            self.conn.execute(f"SAVEPOINT {savepoint}")
        else:
            self._tx_depth = 1
            self.conn.execute("BEGIN IMMEDIATE")
        self._in_tx = True
        try:
            yield self.conn
            if outer:
                self.conn.execute(f"RELEASE {savepoint}")
            else:
                self.conn.execute("COMMIT")
        except Exception:
            if outer:
                self.conn.execute(f"ROLLBACK TO {savepoint}")
                self.conn.execute(f"RELEASE {savepoint}")
            else:
                self.conn.execute("ROLLBACK")
            raise
        finally:
            self._tx_depth = max(0, self._tx_depth - 1)
            self._in_tx = outer

    # ---- 通用读 ----

    def rows(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return list(self.conn.execute(sql, params))

    def one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        cur = self.conn.execute(sql, params)
        return cur.fetchone()

    def scalar(self, sql: str, params: tuple = ()):
        row = self.one(sql, params)
        return None if row is None else row[0]

    # ---- 审计 ----

    def audit(self, actor: str, action: str, target: str, detail: str | dict | list = "") -> None:
        """审计一行。``detail`` 允许直接给 dict/list——调用方十次有九次想写结构化内容。"""
        if not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False, sort_keys=True)
        # 审计是「顺手记一笔」，不该改变调用方的事务边界：
        # 外层有 tx() 时跟着它提交/回滚，没有才自己开一个。
        sql = ("INSERT INTO audit_logs (actor, action, target, detail, created_at)"
               " VALUES (?,?,?,?,?)")
        params = (actor, action, target, detail, utcnow())
        if self._in_tx:
            self.conn.execute(sql, params)
            return
        with self.tx() as conn:
            conn.execute(sql, params)

    def close(self) -> None:
        self.conn.close()

    # 让 Store 能直接用在 with 里：脚本里最常写的形态是
    # ``with open_store(path) as st:``，忘了 close 在 Windows 上会锁住 .db 文件，
    # 后续删目录/覆盖文件直接 WinError 32。显式实现协议，比要求调用方记得 close 可靠。
    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc_info: object) -> None:
        # 不在这里 commit：with 块里有写入没走 tx() 时，提交与否交给 SQLite 的隐式事务；
        # 但「with 块抛异常」时绝不能替调用方把半截写入提交掉。
        self.conn.close()


def init_db(conn: sqlite3.Connection) -> None:
    """建表 + 写 schema 版本。

    真实平台这里会是 Alembic；教学版用 ``meta.schema_version`` 一个键就够，
    但**迁移这件事本身**要在场——不然读者以为「建表就完了」。
    """
    conn.executescript(SCHEMA)
    current = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    if current is None:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),)
        )
    else:
        version = int(current[0])
        if version > SCHEMA_VERSION:
            raise StoreError(f"数据库版本 {version} 比代码 {SCHEMA_VERSION} 新，拒绝启动")
        # 教学版只有 1 个版本，占位保留迁移位点
    conn.commit()


def open_store(db_path: str | Path = ":memory:") -> Store:
    return Store(db_path)
