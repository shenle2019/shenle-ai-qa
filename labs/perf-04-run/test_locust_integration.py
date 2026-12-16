"""Locust 集成：生成物可被 Locust 加载（缺 locust 自动 skip）。"""

from __future__ import annotations

from pathlib import Path

import pytest

locust = pytest.importorskip("locust")

from labs._shared.perf_cli import generate  # noqa: E402
from labs._shared.perf_runner import load_locustfile  # noqa: E402
from labs._shared.perf_scenario import load_scenario  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SCENARIO = ROOT / "perf-lab" / "scenario.yaml"


def test_generated_locustfile_loads_with_locust(tmp_path):
    scenario = load_scenario(SCENARIO)
    scenario = {**scenario, "users": 2, "duration_s": 10, "shape": "constant"}
    out = tmp_path / "locustfile.py"
    generate(scenario, out)

    module = load_locustfile(out)
    user_classes = [
        v
        for v in vars(module).values()
        if isinstance(v, type)
        and issubclass(v, locust.HttpUser)
        and v is not locust.HttpUser
    ]
    assert len(user_classes) == 1
    user_cls = user_classes[0]
    task_methods = [name for name in dir(user_cls) if name.startswith("task_")]
    assert len(task_methods) == 3
    assert hasattr(user_cls, "wait_time")
    assert hasattr(module, "SMOKE_SECONDS")
    assert module.SMOKE_SECONDS == 10
    assert any(issubclass(v, locust.LoadTestShape) for v in vars(module).values() if isinstance(v, type))
