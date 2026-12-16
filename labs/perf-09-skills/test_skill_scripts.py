"""四个性能压测 skill 的脚本冒烟测试。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / ".claude" / "skills"


def _run(argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, *argv], cwd=str(ROOT), text=True, capture_output=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def test_skill_dirs_and_references_exist():
    for name in ["shenle-locust-scenario", "shenle-locust-script", "shenle-locust-report", "shenle-locust-perf"]:
        d = SKILLS / name
        assert (d / "SKILL.md").exists(), name
        assert (d / "references").is_dir(), name


def test_check_scenario_script_passes():
    code, out = _run([str(SKILLS / "shenle-locust-scenario/scripts/check_scenario.py"), str(ROOT / "perf-lab/scenario.yaml")])
    assert code == 0, out
    payload = json.loads(out)
    assert payload["ok"] is True
    assert payload["stages"]


def test_gen_locustfile_script_and_validate(tmp_path):
    out_path = tmp_path / "locustfile.py"
    code, out = _run([str(SKILLS / "shenle-locust-script/scripts/gen_locustfile.py"), str(ROOT / "perf-lab/scenario.yaml"), str(out_path)])
    assert code == 0, out
    assert json.loads(out)["ok"] is True
    assert out_path.exists()
    code, out = _run([str(SKILLS / "shenle-locust-script/scripts/gen_locustfile.py"), str(ROOT / "perf-lab/scenario.yaml"), str(out_path), "--validate-only"])
    assert code == 0, out
    assert json.loads(out)["problems"] == []


def test_summarize_script_with_existing_csv(tmp_path):
    csv_path = ROOT / "perf-lab/out/locust_stats.csv"
    if not csv_path.exists():
        import pytest

        pytest.skip("需要先跑一次 run_demo.py 生成本地 stats csv")
    code, out = _run([str(SKILLS / "shenle-locust-report/scripts/summarize.py"), str(csv_path), "--out", str(tmp_path), "--thresholds", str(ROOT / "perf-lab/scenario.yaml")])
    payload = json.loads(out)
    assert payload["ok"] is True
    assert (tmp_path / "summary.json").exists()
    assert (tmp_path / "report.html").exists()
