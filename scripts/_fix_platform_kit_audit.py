"""修 platform_kit 被审计发现的六个缺陷，外加 plans.submit 的前置条件。"""

from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "labs" / "_shared" / "platform_kit"


def patch(name: str, old: str, new: str, label: str) -> None:
    path = KIT / name
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{label}: anchor missing"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"ok  {label}")


# ① expand 只统计占位符递归，不算结构嵌套
patch(
    "config.py",
    'def expand(value: Any, env: Mapping[str, str] | None = None, *, _depth: int = 0) -> Any:\n    """递归展开 ``${VAR}`` 与 ``${VAR:-默认值}``；字典/列表按结构走，字符串整体替换。"""',
    'def expand(value: Any, env: Mapping[str, str] | None = None, *, _depth: int = 0) -> Any:\n'
    '    """递归展开 ``${VAR}`` 与 ``${VAR:-默认值}``；字典/列表按结构走，字符串整体替换。\n\n'
    '    ``_depth`` 只统计**占位符的展开层数**（拦住 ``${A}`` → ``${B}`` → ``${A}`` 这种循环），\n'
    '    普通字典/列表的嵌套深度不参与计数——否则一个 6 层的正常配置就会被误判成循环引用。\n'
    '    """',
    "expand 层数语义",
)

# ② endpoints 主键要带 project_id，否则同一份 spec 导进第二个项目撞主键
patch(
    "assets.py",
    '(f"ep-{ep.fingerprint()}", project_id, ep.key, ep.method, ep.path, ep.summary,',
    '(f"ep-{project_id}-{ep.key}", project_id, ep.key, ep.method, ep.path, ep.summary,',
    "save_endpoints 主键",
)

# ③ audit 跟随调用方事务，不自己开一个
patch(
    "store.py",
    '        if not isinstance(detail, str):\n'
    '            detail = json.dumps(detail, ensure_ascii=False, sort_keys=True)\n'
    '        with self.tx() as conn:\n'
    '            conn.execute(\n'
    '                "INSERT INTO audit_logs (actor, action, target, detail, created_at) VALUES (?,?,?,?,?)",\n'
    '                (actor, action, target, detail, utcnow()),\n'
    '            )',
    '        if not isinstance(detail, str):\n'
    '            detail = json.dumps(detail, ensure_ascii=False, sort_keys=True)\n'
    '        # 审计是「顺手记一笔」，不该改变调用方的事务边界：\n'
    '        # 外层有 tx() 时跟着它提交/回滚，没有才自己开一个。\n'
    '        sql = ("INSERT INTO audit_logs (actor, action, target, detail, created_at)"\n'
    '               " VALUES (?,?,?,?,?)")\n'
    '        params = (actor, action, target, detail, utcnow())\n'
    '        if self._in_tx:\n'
    '            self.conn.execute(sql, params)\n'
    '            return\n'
    '        with self.tx() as conn:\n'
    '            conn.execute(sql, params)',
    "audit 事务",
)

# ④ __exit__ 只关连接，不替调用方提交
patch(
    "store.py",
    '        try:\n'
    '            self.conn.commit()\n'
    '        finally:\n'
    '            self.conn.close()',
    '        # 不在这里 commit：with 块里有写入没走 tx() 时，提交与否交给 SQLite 的隐式事务；\n'
    '        # 但「with 块抛异常」时绝不能替调用方把半截写入提交掉。\n'
    '        self.conn.close()',
    "__exit__ 不提交",
)

# ⑤ Config 声明只读，就用 frozen 兑现
patch(
    "config.py",
    "@dataclass\nclass Config:",
    "@dataclass(frozen=True)\nclass Config:",
    "Config frozen",
)

# ⑥ 版本冲突用库自己的异常类型
patch(
    "store.py",
    'raise RuntimeError(f"数据库版本 {version} 比代码 {SCHEMA_VERSION} 新，拒绝启动")',
    'raise StoreError(f"数据库版本 {version} 比代码 {SCHEMA_VERSION} 新，拒绝启动")',
    "init_db 异常类型",
)

# ⑦ submit 前先把计划本行写进去（executions.plan_id 有外键）
patch(
    "plans.py",
    '    execution_id = f"run-{uuid.uuid4().hex[:10]}"\n    with store.tx() as conn:',
    '    save_plan(store, plan)  # executions.plan_id 有外键，计划必须先落库\n'
    '    execution_id = f"run-{uuid.uuid4().hex[:10]}"\n    with store.tx() as conn:',
    "submit 先存计划",
)

print("done")
