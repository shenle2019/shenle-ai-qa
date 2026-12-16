"""标准 prompt 模板的结构契约测试。"""

from __future__ import annotations

import json
from pathlib import Path

from labs._shared.perf_cli import build_llm_prompt
from labs._shared.perf_scenario import load_scenario

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "perf-lab" / "prompts"
SCENARIO = ROOT / "perf-lab" / "scenario.yaml"


def _frontmatter_text(name: str) -> str:
    text = (PROMPTS / name).read_text(encoding="utf-8")
    assert text.startswith("---\n")
    return text.split("---", 2)[1]


def test_generate_prompt_structure():
    fm = _frontmatter_text("generate-locustfile.md")
    assert "scenario_json" in fm
    body = (PROMPTS / "generate-locustfile.md").read_text(encoding="utf-8")
    for marker in [
        "{{scenario_json}}",
        "HttpUser",
        "wait_time",
        "ACCOUNTS",
        "@task(1)",
        "_Rendezvous",
        "LoadTestShape",
        "SMOKE_SECONDS = 10",
        "locustfile.py",
    ]:
        assert marker in body, marker


def test_run_prompt_structure():
    fm = _frontmatter_text("run-loadtest.md")
    for key in ["scenario_json", "locustfile", "summary_path"]:
        assert key in fm, key
    body = (PROMPTS / "run-loadtest.md").read_text(encoding="utf-8")
    for marker in [
        "{{scenario_json}}",
        "{{locustfile}}",
        "{{summary_path}}",
        "10 秒 smoke",
        "--headless",
        "summary.json",
        "gate",
        "p95_ms",
        "error_rate",
        "rps",
    ]:
        assert marker in body, marker


def test_build_prompt_fills_scenario_json():
    prompt = build_llm_prompt(load_scenario(SCENARIO))
    assert "{{scenario_json}}" not in prompt
    scenario = load_scenario(SCENARIO)
    for key in ["mini-shop", "spawn_rate", "endpoints", "thresholds"]:
        assert key in prompt, key
    assert json.dumps(scenario["users"]) in prompt
