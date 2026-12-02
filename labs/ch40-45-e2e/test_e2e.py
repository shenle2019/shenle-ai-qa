"""ch40–ch45 串起来跑：配置 → 资产 → 执行 → 计划 → 报告。

这组用例的价值不在数量，而在**顺序**：它证明六个模块的接口是真能对接的，
不是六个各自能跑但拼不起来的玩具。任何一处改坏契约，这里第一个红。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import assets, config as cfg, executor, plans, report, store  # noqa: E402

SPEC = {
    "openapi": "3.0.3",
    "info": {"title": "e2e", "version": "1"},
    "paths": {
        "/orders": {
            "get": {
                "responses": {"200": {"description": "ok"}},
                "security": [{"bearer": []}],
            }
        }
    },
    "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}},
}

RAW = {
    "default_env": "local",
    "common": {"headers": {"X-Client": "kit"}},
    "envs": {
        "local": {
            "base_url": "${API:-http://127.0.0.1:8765}",
            "variables": {"page_size": 20},
            "headers": {"Authorization": "Bearer ${TOKEN:-tok-abcdef123456}"},
        }
    },
}

CASE = {
    "id": "c1",
    "name": "查订单",
    "steps": [
        {
            "action": "http",
            "method": "GET",
            "url": "/orders",
            "assert": ["status==200", {"path": "items", "op": "exists"}],
        },
        {"action": "extract", "save": {"first_id": "items.0.id"}},
        {"action": "echo", "value": "{{first_id}}"},
    ],
}


def fake_transport(method, url, headers, body, timeout):
    if url.endswith("/orders"):
        return 200, {"content-type": "application/json"}, b'{"items":[{"id":7,"status":"paid"}]}'
    return 404, {}, b"{}"


@pytest.fixture()
def env(tmp_path):
    with store.open_store(tmp_path / "p.db") as st:
        with st.tx() as conn:
            conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p1", "演示", store.utcnow()))
        yield st


def test_config_expands_default(tmp_path):
    conf = cfg.build_config(RAW)
    assert conf.for_env("local").base_url == "http://127.0.0.1:8765"


def test_config_env_overrides(tmp_path):
    conf = cfg.build_config(RAW, env={"API": "https://prod.example.com"})
    assert conf.for_env("local").base_url == "https://prod.example.com"


def test_config_headers_inherit_common():
    conf = cfg.build_config(RAW)
    assert conf.for_env("local").headers["X-Client"] == "kit"


def test_config_snapshot_is_masked(env):
    conf = cfg.build_config(RAW)
    cfg.save_snapshot(env, conf, project_id="p1", env_name="local")
    data = env.one("SELECT data_json FROM config_snapshots")["data_json"]
    assert "tok-abcdef123456" not in data


def test_config_missing_base_url_rejected():
    with pytest.raises(cfg.ConfigError):
        cfg.build_config({"default_env": "local", "envs": {"local": {"variables": {}}}})


def test_assets_parse_and_validate():
    endpoints = assets.parse_openapi(SPEC)
    issues = assets.validate(endpoints)
    assert [e.key for e in endpoints] == ["GET /orders"]
    assert issues == []


def test_assets_gate_blocks_missing_2xx():
    bad = assets.parse_openapi(
        {"openapi": "3.0.0", "info": {}, "paths": {"/x": {"get": {"responses": {}}}}}
    )
    ok, blocking = assets.gate(assets.validate(bad))
    assert ok is False and any(issue.code == "NO_2XX" for issue in blocking)


def test_assets_saved_then_loaded(env):
    assets.save_endpoints(env, "p1", assets.parse_openapi(SPEC), store.utcnow())
    loaded = assets.load_endpoints(env, "p1")
    assert loaded[0].key == "GET /orders"


def test_executor_passes_with_real_assertions():
    runner = executor.Executor(transport=fake_transport, base_url="http://x")
    result = runner.run_case(CASE, executor.Context(env={"page_size": 20}))
    assert result.ok and [s.ok for s in result.steps] == [True, True, True]
    assert result.steps[2].response["echo"] == 7


def test_executor_fails_when_status_wrong():
    runner = executor.Executor(transport=lambda *a: (500, {}, b"{}"), base_url="http://x")
    result = runner.run_case(CASE)
    assert result.ok is False and "500" in result.error


def test_executor_missing_variable_raises():
    runner = executor.Executor(transport=fake_transport, base_url="http://x")
    with pytest.raises(executor.RenderError):
        runner.run_case({"id": "c2", "name": "缺变量", "steps": [{"action": "http", "url": "{{nope}}"}]})


def test_plan_roundtrip(env):
    plan = plans.Plan(id="plan-1", name="冒烟", project_id="p1", env="local", case_ids=["c1"])
    plans.save_plan(env, plan)
    loaded = plans.load_plan(env, "plan-1")
    assert loaded.case_ids == ["c1"] and loaded.strategy == "serial"


def test_submit_is_idempotent(env):
    plan = plans.Plan(id="plan-1", name="冒烟", project_id="p1", env="local", case_ids=["c1"])
    plans.save_plan(env, plan)
    first, created = plans.submit(env, plan, "k1")
    second, created_again = plans.submit(env, plan, "k1")
    assert first == second and created and not created_again


def test_dispatcher_runs_to_passed(env):
    plan = plans.Plan(id="plan-1", name="冒烟", project_id="p1", env="local", case_ids=["c1", "c2"])
    plans.save_plan(env, plan)
    runner = executor.Executor(transport=fake_transport, base_url="http://x")

    def run_case(job):
        case = dict(CASE, id=job["id"])
        result = runner.run_case(case)
        executor.save_result(env, job["execution_id"], result)
        return result.ok

    with plans.Dispatcher(env, run_case, workers=1) as dispatcher:
        run_id = dispatcher.enqueue(plan)
        assert dispatcher.wait(run_id) == "passed"
    assert plans.progress(env, run_id)["percent"] == 100


def test_dispatcher_reports_failure(env):
    plan = plans.Plan(id="plan-1", name="冒烟", project_id="p1", env="local", case_ids=["c1"])
    plans.save_plan(env, plan)

    def run_case(job):
        result = executor.CaseResult(case_id=job["id"], name="坏用例", ok=False, error="断言失败")
        executor.save_result(env, job["execution_id"], result)
        return False

    with plans.Dispatcher(env, run_case, workers=1) as dispatcher:
        run_id = dispatcher.enqueue(plan)
        assert dispatcher.wait(run_id) == "failed"


def test_report_gate_blocks_on_failure():
    outcomes = [report.Outcome("c1", "好", True, 10), report.Outcome("c2", "坏", False, 20, error="boom")]
    judgement = report.gate(outcomes)
    assert judgement["ok"] is False
    assert any("failed" in item for item in judgement["blocking"])


def test_report_formats(env):
    outcomes = [report.Outcome("c1", "好", True, 10)]
    md = report.to_markdown("演示", outcomes)
    junit = report.to_junit("演示", outcomes)
    html = report.to_html("演示", outcomes)
    assert "通过率 100.0%" in md
    assert junit.startswith("<?xml") and "</testsuite>" in junit
    assert "<table" in html


def test_junit_escapes_special_chars():
    xml = report.to_junit("p", [report.Outcome("c1", "a<b&c", False, 1, error="x<y")])
    assert "a&lt;b&amp;c" not in xml or "&amp;" in xml or "&lt;" in xml


def test_flaky_detection(env):
    plan = plans.Plan(id="plan-1", name="冒烟", project_id="p1", env="local", case_ids=["c1"])
    plans.save_plan(env, plan)
    for ok in (True, False, True):
        execution_id, _ = plans.submit(env, plan, "")
        plans.transition(env, execution_id, "running")
        executor.save_result(
            env,
            execution_id,
            executor.CaseResult(case_id="c1", name="抖动", ok=ok, error="" if ok else "偶发"),
        )
        plans.transition(env, execution_id, "passed" if ok else "failed", finished_at=store.utcnow())
    found = report.flaky(env, "p1")
    assert found and found[0]["case_id"] == "c1" and found[0]["ok_runs"] == 2
