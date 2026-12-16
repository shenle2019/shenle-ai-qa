"""perf-lab 命令行：gen（模板 / --llm 生成 Locustfile）、validate（校验 scenario.yaml）。

用法：
  python -m labs._shared.perf_cli gen --scenario perf-lab/scenario.yaml --out perf-lab/locustfile_generated.py
  python -m labs._shared.perf_cli gen --scenario perf-lab/scenario.yaml --out x.py --llm
  python -m labs._shared.perf_cli validate --scenario perf-lab/scenario.yaml
"""

from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request
from pathlib import Path

from .perf_scenario import ScenarioError, load_scenario, render_locustfile, validate

ROOT = Path(__file__).resolve().parents[2]
PROMPT_FILE = ROOT / "perf-lab" / "prompts" / "generate-locustfile.md"

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"


def build_llm_prompt(scenario: dict) -> str:
    template = PROMPT_FILE.read_text(encoding="utf-8")
    rendered = json.dumps(scenario, ensure_ascii=False, indent=2)
    return template.replace("{{scenario_json}}", rendered)


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    m = re.match(r"^```(?:python)?\s*\n(.*)\n```\s*$", stripped, flags=re.S)
    return m.group(1) if m else stripped


def http_llm(prompt: str) -> str | None:
    """OpenAI 兼容 /chat/completions；没有 key 返回 None 由调用方降级模板。"""
    key = os.environ.get("PERF_LLM_API_KEY", "").strip()
    if not key:
        return None
    base = os.environ.get("PERF_LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    model = os.environ.get("PERF_LLM_MODEL", DEFAULT_MODEL)
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return _strip_code_fence(data["choices"][0]["message"]["content"])
    except Exception:
        return None


def validate_locust_source(source: str, scenario: dict) -> list[str]:
    """静态校验 LLM 产物：能 compile + 6 条约定 marker 检查。"""
    errors: list[str] = []
    try:
        compile(source, "<locustfile>", "exec")
    except SyntaxError as exc:
        return [f"compile 失败: {exc}"]

    required = ["HttpUser", "wait_time", "_rendezvous", "LoadTestShape", "SMOKE_SECONDS = 10"]
    for marker in required:
        if marker not in source:
            errors.append(f"缺少约定标记: {marker}")
    for acc in scenario.get("accounts", []):
        if acc.get("username") and acc["username"] not in source:
            errors.append(f"缺少账号参数化: {acc['username']}")
    business = [e for e in scenario.get("endpoints", []) if not e["path"].endswith("/api/login")]
    tasks = source.count("@task(")
    if tasks < len(business):
        errors.append(f"@task 数量不足: {tasks} < {len(business)}")
    return errors


def generate(scenario: dict, out_path: str | Path, llm=None) -> dict:
    """生成 Locustfile。llm=None 用模板；llm 返回 None/抛异常/校验不过都降级模板。"""
    errors = validate(scenario)
    if errors:
        raise ScenarioError("; ".join(errors))

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fallback = False

    if llm is not None:
        try:
            candidate = llm(build_llm_prompt(scenario))
        except Exception:
            candidate = None
        if candidate and not validate_locust_source(candidate, scenario):
            out.write_text(candidate, encoding="utf-8")
            return {"source": "llm", "fallback": False, "path": str(out)}
        fallback = True

    out.write_text(render_locustfile(scenario), encoding="utf-8")
    return {"source": "template", "fallback": fallback, "path": str(out)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="perf_cli", description="perf-lab 生成与校验")
    sub = parser.add_subparsers(dest="cmd", required=True)

    gen = sub.add_parser("gen", help="生成 Locustfile")
    gen.add_argument("--scenario", required=True)
    gen.add_argument("--out", required=True)
    gen.add_argument("--llm", action="store_true", help="调用 PERF_LLM_API_KEY 指向的 OpenAI 兼容接口")

    val = sub.add_parser("validate", help="校验 scenario.yaml")
    val.add_argument("--scenario", required=True)

    args = parser.parse_args(argv)
    try:
        scenario = load_scenario(args.scenario)
    except ScenarioError as exc:
        print(f"scenario 不合法: {exc}")
        return 2

    if args.cmd == "validate":
        print("scenario OK")
        return 0

    llm = http_llm if args.llm else None
    result = generate(scenario, args.out, llm=llm)
    print(f"wrote {result['path']} source={result['source']} fallback={result['fallback']}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
