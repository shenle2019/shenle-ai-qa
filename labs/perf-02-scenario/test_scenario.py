"""scenario.yaml 模型：校验 + 梯度 + Locustfile 渲染。"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from labs._shared.perf_scenario import (
    REQUIRED,
    SHAPES,
    ScenarioError,
    load_scenario,
    render_locustfile,
    shape_stages,
    validate,
)


def _valid() -> dict:
    return {
        "name": "mini-shop",
        "users": 10,
        "spawn_rate": 2,
        "duration_s": 10,
        "shape": "step",
        "think_time": [0.2, 0.8],
        "accounts": [
            {"username": "alice", "password": "pw-alice"},
            {"username": "bob", "password": "pw-bob"},
            {"username": "carol", "password": "pw-carol"},
        ],
        "thresholds": {"p95_ms": 300, "error_rate": 0.05},
        "endpoints": [
            {"name": "products", "method": "GET", "path": "/api/products"},
            {"name": "create_order", "method": "POST", "path": "/api/orders"},
            {"name": "order_detail", "method": "GET", "path": "/api/orders/1"},
        ],
    }


def test_constants():
    assert REQUIRED == {
        "name",
        "users",
        "spawn_rate",
        "duration_s",
        "shape",
        "think_time",
        "accounts",
        "thresholds",
        "endpoints",
    }
    assert SHAPES == {"constant", "step", "spike"}


def test_valid_scenario_passes():
    assert validate(_valid()) == []


@pytest.mark.parametrize(
    "field, value, expect_in_error",
    [
        ("users", 0, "users"),
        ("spawn_rate", 99, "spawn_rate"),
        ("shape", "bogus", "shape"),
        ("think_time", [-1, 2], "think_time"),
    ],
)
def test_invalid_fields_report_field_name(field, value, expect_in_error):
    data = _valid()
    data[field] = value
    errors = validate(data)
    assert errors, f"{field} 应该报错"
    assert any(expect_in_error in e for e in errors)


def test_thresholds_p95_must_be_positive():
    data = _valid()
    data["thresholds"]["p95_ms"] = 0
    errors = validate(data)
    assert any("thresholds" in e for e in errors)


def test_missing_field_reports_name():
    data = _valid()
    del data["users"]
    errors = validate(data)
    assert any("users" in e for e in errors)


def test_load_scenario_default_yaml():
    scenario = load_scenario(Path("perf-lab/scenario.yaml"))
    assert validate(scenario) == []
    assert scenario["name"]
    assert len(scenario["accounts"]) == 3


def test_load_invalid_yaml_raises_scenario_error(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("name: x\nusers: 0\n", encoding="utf-8")
    with pytest.raises(ScenarioError):
        load_scenario(p)


def test_shape_stages_step_monotonic_and_totals():
    stages = shape_stages(_valid())
    assert stages, "step 应有多个阶段"
    assert [s[1] for s in stages] == sorted(s[1] for s in stages)
    assert stages[-1][1] == 10
    assert round(sum(s[0] for s in stages), 6) == 10
    assert all(s[2] > 0 for s in stages)


def test_shape_stages_constant_single_stage():
    data = _valid()
    data["shape"] = "constant"
    stages = shape_stages(data)
    assert stages == [(10, 10, 2)]


def test_render_locustfile_compiles_and_has_video_contract():
    src = render_locustfile(_valid())
    compile(src, "<locustfile>", "exec")
    for marker in (
        "HttpUser",
        "wait_time",
        "alice",
        "bob",
        "carol",
        "_rendezvous",
        "LoadTestShape",
        "SMOKE_SECONDS = 10",
    ):
        assert marker in src, f"缺少约定标记: {marker}"
    assert src.count("@task(") == 3


def test_render_locustfile_uses_think_time():
    data = _valid()
    data["think_time"] = [0.5, 1.5]
    src = render_locustfile(data)
    assert "between(0.5, 1.5)" in src
