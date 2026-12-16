"""run_demo：起 mini_shop → 生成 Locustfile → 10s smoke → 按场景形状正式压测 → 汇总 + 门禁。

用法：
  .venv\\Scripts\\python.exe labs/perf-04-run/run_demo.py [--out-dir DIR] [--users N] [--duration S] [--skip-smoke]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labs._shared.mini_shop import reset, serve  # noqa: E402
from labs._shared.perf_cli import generate  # noqa: E402
from labs._shared.perf_report import (  # noqa: E402
    gate,
    parse_locust_stats_csv,
    render_html,
    summarize,
    to_summary_json,
)
from labs._shared.perf_runner import load_locustfile  # noqa: E402,F401  (re-export for callers)
from labs._shared.perf_scenario import load_scenario, validate  # noqa: E402


def _run_locust(locustfile: Path, base: str, csv_prefix: Path, cwd: Path) -> subprocess.CompletedProcess:
    cmd = [
        sys.executable,
        "-m",
        "locust",
        "-f",
        str(locustfile),
        "--headless",
        "--host",
        base,
        "--csv",
        str(csv_prefix),
        "--only-summary",
        "--stop-timeout",
        "1",
    ]
    return subprocess.run(cmd, cwd=str(cwd), text=True, capture_output=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default=str(ROOT / "perf-lab" / "scenario.yaml"))
    parser.add_argument("--out-dir", default=str(ROOT / "perf-lab" / "out"))
    parser.add_argument("--users", type=int, default=None)
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--host", default="")
    parser.add_argument("--skip-smoke", action="store_true")
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    scenario = load_scenario(args.scenario)
    if args.users:
        scenario = {**scenario, "users": args.users}
    if args.duration:
        scenario = {**scenario, "duration_s": args.duration}
    errors = validate(scenario)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False))
        return 2

    reset()
    with serve() as base:
        if args.host:
            base = args.host

        # 1) smoke：1 用户 / 10 秒 / constant，失败即停
        if not args.skip_smoke:
            smoke_scenario = {**scenario, "users": 1, "spawn_rate": 1, "duration_s": 10, "shape": "constant"}
            smoke_file = out_dir / "locustfile.smoke.py"
            generate(smoke_scenario, smoke_file)
            proc = _run_locust(smoke_file, base, out_dir / "smoke", out_dir)
            smoke_csv = out_dir / "smoke_stats.csv"
            if not smoke_csv.exists():
                print("smoke: 没有产出 stats（locust 启动失败？）")
                print("\n".join((proc.stdout + proc.stderr).splitlines()[-12:]))
                return 2
            smoke_rows = parse_locust_stats_csv(smoke_csv)
            smoke_summary = summarize(smoke_rows)
            smoke_failures = smoke_summary["totals"]["failures"]
            print(f"smoke: requests={smoke_summary['totals']['requests']} failures={smoke_failures}")
            if smoke_failures > 0 or not smoke_rows:
                print("smoke 失败：先修环境/脚本，不进入正式压测")
                return 2

        # 2) 正式压测：用场景自己的 shape / users / duration
        locustfile = out_dir / "locustfile.py"
        generate(scenario, locustfile)
        proc = _run_locust(locustfile, base, out_dir / "locust", out_dir)
        tail = (proc.stdout + proc.stderr).splitlines()[-12:]
        print("\n".join(tail))

        stats_csv = out_dir / "locust_stats.csv"
        if not stats_csv.exists():
            print("no stats csv produced")
            return 2
        rows = parse_locust_stats_csv(stats_csv)
        summary = summarize(rows)
        thresholds = scenario["thresholds"]
        verdict = gate(summary["totals"], thresholds)
        report = {
            **summary["totals"],
            "per_endpoint": rows,
            "gate": verdict,
        }
        (out_dir / "summary.json").write_text(
            json.dumps(to_summary_json(summary, thresholds, scenario["name"]), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (out_dir / "report.html").write_text(render_html(report), encoding="utf-8")
        print("gate:", json.dumps(verdict, ensure_ascii=False))
        print("summary:", out_dir / "summary.json")
        return 0 if verdict["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
