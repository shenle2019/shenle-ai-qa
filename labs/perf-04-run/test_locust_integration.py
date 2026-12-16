"""Locust 集成：生成的 locustfile 能被 Locust 加载。

注意：`import locust` 会触发 gevent monkey patch（socket / threading），在同一个 pytest 进程里
会把其它用线程起本地服务的测试挂死，所以这里把检查放到子进程里跑。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from labs._shared.perf_cli import generate
from labs._shared.perf_scenario import load_scenario

ROOT = Path(__file__).resolve().parents[2]
SCENARIO = ROOT / "perf-lab" / "scenario.yaml"

CHILD = r"""
import importlib.util, json, sys
try:
    import locust
except ImportError:
    print(json.dumps({"skip": "no locust"}))
    raise SystemExit(0)
path = sys.argv[1]
spec = importlib.util.spec_from_file_location("perf_locustfile_under_test", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
user_classes = [
    v for v in vars(module).values()
    if isinstance(v, type) and issubclass(v, locust.HttpUser) and v is not locust.HttpUser
]
print(json.dumps({
    "user_classes": len(user_classes),
    "task_methods": len([n for n in dir(user_classes[0]) if n.startswith("task_")]) if user_classes else 0,
    "has_wait_time": bool(user_classes and hasattr(user_classes[0], "wait_time")),
    "smoke": getattr(module, "SMOKE_SECONDS", None),
    "shapes": len([v for v in vars(module).values() if isinstance(v, type) and getattr(v, "__module__", "") == module.__name__ and issubclass(v, locust.LoadTestShape)]),
}))
"""


def test_generated_locustfile_loads_with_locust(tmp_path):
    scenario = load_scenario(SCENARIO)
    scenario = {**scenario, "users": 2, "duration_s": 10, "shape": "constant"}
    out = tmp_path / "locustfile.py"
    generate(scenario, out)

    proc = subprocess.run([sys.executable, "-c", CHILD, str(out)], text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["user_classes"] == 1
    assert payload["task_methods"] == 3
    assert payload["has_wait_time"] is True
    assert payload["smoke"] == 10
    assert payload["shapes"] == 1
