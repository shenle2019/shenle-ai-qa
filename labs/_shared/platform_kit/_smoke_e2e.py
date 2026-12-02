"""platform_kit 端到端自检：配置 → 资产 → 执行 → 计划 → 报告，一次跑完。

不是 pytest（那些在 labs/ch40-45-e2e/tests），这里只做「装完就能跑」的冒烟。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import assets, config as cfg, executor, plans, report, store  # noqa: E402

SPEC = {
    "openapi": "3.0.3",
    "info": {"title": "demo", "version": "1"},
    "servers": [{"url": "https://demo.example.com"}],
    "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}},
    "paths": {
        "/orders": {
            "get": {
                "responses": {"200": {"description": "ok"}},
                "parameters": [
                    {"name": "page_size", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 100}},
                    {"name": "status", "in": "query", "schema": {"type": "string", "enum": ["paid", "new"]}},
                ],
                "security": [{"bearer": []}],
            }
        },
        "/orders/{id}": {
            "get": {
                "responses": {"200": {"description": "ok"}},
                "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}],
            }
        },
    },
}

RAW_CONFIG = {
    "default_env": "local",
    "common": {"headers": {"X-Client": "platform-kit"}},
    "envs": {
        "local": {
            "base_url": "${API_BASE:-http://127.0.0.1:8765}",
            "variables": {"page_size": 20, "api_token": "tok-local-123456"},
            "headers": {"Authorization": "Bearer ${API_TOKEN:-tok-local-123456}"},
        },
    },
}


def ok(label: str, value: object) -> None:
    print(f"[OK] {label}: {value}")


def main() -> int:
    conf = cfg.build_config(RAW_CONFIG)
    ok("配置继承 common.headers", conf.for_env("local").headers.get("X-Client"))
    ok("配置展开 ${API_BASE:-…}", conf.for_env("local").base_url)
    ok("指纹", conf.fingerprint())

    endpoints = assets.parse_openapi(SPEC)
    ok("资产解析条数", len(endpoints))
    issues = assets.validate(endpoints)
    ok("校验问题", [(i.code, i.level) for i in issues])
    ok("门槛放行", assets.gate(issues)[0])

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "platform.db"
        with store.open_store(db) as st:
            snap = cfg.save_snapshot(st, conf, project_id="p1", env_name="local")
            ok("快照 id", snap)
            payload = st.one("SELECT data_json FROM config_snapshots")["data_json"]
            ok("快照已脱敏", "tok-local-123456" not in payload)

            with st.tx() as conn:
                conn.execute(
                    "INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p1", "演示", plans._now())
                )
            ok("接口入库", assets.save_endpoints(st, "p1", endpoints, plans._now()))

            def fake(method, url, hdrs, body, timeout):
                if url.endswith("/orders"):
                    return 200, {"content-type": "application/json"}, b'{"items":[{"id":1,"status":"paid"}]}'
                return 200, {}, b'{"id":1,"status":"paid"}'

            runner = executor.Executor(transport=fake, base_url="https://demo.example.com")
            ctx = executor.Context(env=conf.for_env("local").variables)
            case = {
                "id": "c1",
                "name": "查订单",
                "steps": [
                    {"action": "http", "method": "GET", "url": "/orders", "assert": ["status==200"]},
                    {"action": "extract", "save": {"order_id": "items.0.id"}},
                    {"action": "echo", "value": "{{order_id}}"},
                ],
            }
            result = runner.run_case(case, ctx)
            ok("用例结果", (result.ok, [s.ok for s in result.steps]))
            ok("抽取到的 id", ctx.get("order_id"))

            with st.tx() as conn:
                conn.execute(
                    "INSERT INTO cases (id,project_id,name,steps_json,created_at) VALUES (?,?,?,?,?)",
                    ("c1", "p1", "查订单", json.dumps(case["steps"]), plans._now()),
                )

            plan = plans.Plan(id="plan-demo", name="演示计划", project_id="p1", env="local", case_ids=["c1"])
            plans.save_plan(st, plan)
            done: list[str] = []

            def run_case(job):
                executor.save_result(st, job["execution_id"], result)
                done.append(job["id"])
                return result.ok

            dispatcher = plans.Dispatcher(st, run_case, workers=1).start()
            run_id = dispatcher.enqueue(plan, idem_key="smoke-1")
            ok("执行状态", dispatcher.wait(run_id))
            ok("进度", plans.progress(st, run_id))
            same_id, created = plans.submit(st, plan, "smoke-1")
            ok("幂等复用执行号", (same_id == run_id, created))
            dispatcher.stop()

            outcomes = report.load_outcomes(st, run_id)
            ok("报告汇总", report.summarize(outcomes))
            judgement = report.gate(outcomes)
            ok("门槛", (judgement["ok"], judgement["blocking"], judgement["warnings"]))
            md = report.to_markdown("演示计划", outcomes)
            junit = report.to_junit("演示计划", outcomes)
            html = report.to_html("演示计划", outcomes)
            ok("三种格式长度", (len(md), len(junit), len(html)))
            ok("JUnit 结构", junit.startswith("<?xml") and junit.rstrip().endswith("</testsuite>"))
            ok("flaky 扫描", report.flaky(st, "p1"))

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
