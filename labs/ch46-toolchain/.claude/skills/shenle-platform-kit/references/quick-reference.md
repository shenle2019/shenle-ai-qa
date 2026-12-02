# platform_kit 六模块 API 一览

动手前先看这一页，正文只讲取舍。

## store.py

| 名字 | 签名 | 说明 |
| --- | --- | --- |
| `open_store` | `open_store(db_path: str = ":memory:") -> Store` | 建连接 + 建表 + 写 schema 版本 |
| `Store.tx` | `tx()` | 显式事务，可嵌套（SAVEPOINT） |
| `Store.rows` | `rows(sql, params=())` | 返回 `sqlite3.Row` 列表 |
| `Store.audit` | `audit(actor, action, target, detail=None)` | 跟随外层事务 |
| `init_db` | `init_db(conn)` | 幂等；版本不匹配抛 `StoreError` |
| `utcnow` | `utcnow() -> str` | `2026-12-02T07:10:00Z` |

八张表：`projects / endpoints / cases / plans / executions / results / config_snapshots / audit_logs`。
`executions` 上的 `(plan_id, idem_key)` 唯一索引是幂等的地基。

## config.py

| 名字 | 签名 | 说明 |
| --- | --- | --- |
| `load_config` | `load_config(path) -> Config` | `defaults:` 会被当成 `common` |
| `Config.for_env` | `for_env(name) -> EnvConfig` | 默认环境已展开，其它懒展开 |
| `Config.snapshot` | `snapshot() -> dict` | 只含默认环境，指纹跨机稳定 |
| `Config.masked` | `masked() -> dict` | 密钥值打码 |
| `expand` | `expand(value, env=None, _depth=0)` | `${VAR}` / `${VAR:-默认}` |
| `save_snapshot` | `save_snapshot(store, cfg, project_id, env_name)` | id = `cfg-<fingerprint>` |

## assets.py

| 名字 | 签名 | 说明 |
| --- | --- | --- |
| `parse_openapi` | `parse_openapi(spec, prefix="") -> list[Endpoint]` | 只认 3.x |
| `validate` | `validate(endpoints) -> list[Issue]` | 三条 error、三条 warning |
| `gate` | `gate(issues) -> (bool, list[Issue])` | 只有 error 阻塞 |
| `save_endpoints` | `save_endpoints(store, project_id, endpoints, now)` | upsert，版本自增 |
| `diff` | `diff(old, new) -> {added, removed, changed}` | 按 fingerprint 比 |

## executor.py

| 名字 | 签名 | 说明 |
| --- | --- | --- |
| `Context` | `Context(case, env, global_)` | `.get(key)` 窄→宽，`.put(key, value, scope)` |
| `render` | `render(value, ctx)` | `{{var}}`；整串单占位符返回原值 |
| `pick` | `pick(source, "data.token")` | 也支持 `items.0.id` |
| `parse_assertions` | `parse_assertions(["status==200", "data.n>=3"])` | `== != >= <= > < ~` |
| `Executor.run_case` | `run_case(case, ctx=None) -> CaseResult` | `retry` 只对网络层失败生效 |

## plans.py

| 名字 | 签名 | 说明 |
| --- | --- | --- |
| `Plan` | `Plan(id, name, project_id, env, case_ids, priority, max_attempts, strategy)` | 构造即校验 |
| `submit` | `submit(store, plan, idem_key="") -> (id, created)` | 幂等 |
| `transition` | `transition(store, id, to, **fields)` | 非法迁移抛 `PlanError` |
| `Dispatcher` | `Dispatcher(store, run_case, workers=1)` | `.enqueue(plan)` / `.run_pending()` / `.start()` |
| `progress` | `progress(store, execution_id) -> dict` | `failed` 是整数 |

## report.py

| 名字 | 签名 | 说明 |
| --- | --- | --- |
| `summarize` | `summarize(outcomes) -> dict` | pass_rate / p95 / flaky |
| `to_markdown` / `to_junit` / `to_html` | `to_markdown(outcomes)` | 单文件，无外链 |
| `gate` | `gate(outcomes, rules=None) -> dict` | `{ok, blocking, warnings, stats}` |
| `compare` | `compare(current, previous)` | broke / fixed / new / gone |
| `flaky` | `flaky(store, project_id, window=20)` | 抽查最近 N 次 |
