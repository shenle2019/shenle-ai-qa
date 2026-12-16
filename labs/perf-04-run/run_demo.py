"""run_demo：起 mini_shop → 生成 Locustfile → 真跑 locust headless → 汇总 + 门禁 + 报告。

用法：
  .venv\\Scripts\\python.exe labs/perf-04-run/run_demo.py [--out-dir DIR] [--users N] [--duration S]
"""

from __future__ import annotations

import argparse
import importlib.util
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
from labs._shared.perf_runner import load_locustfile  # noqa: E402
from labs._shared.perf_scenario import load_scenario  # noqa: E402  (load_locustfile re-exported for callers)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default=str(ROOT / "perf-lab" / "scenario.yaml"))
    parser.add_argument("--out-dir", default=str(ROOT / "perf-lab" / "out"))
    parser.add_argument("--users", type=int, default=2)
    parser.add_argument("--duration", type=float, default=10)
    parser.add_argument("--host", default="")
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    scenario = load_scenario(args.scenario)
    scenario = {**scenario, "users": args.users, "duration_s": args.duration, "shape": "constant"}

    reset()
    with serve() as base:
        if args.host:
            base = args.host
        locustfile = out_dir / "locustfile.py"
        generate(scenario, locustfile)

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
            str(out_dir / "locust"),
            "--only-summary",
            "--stop-timeout",
            "1",
        ]
        print("$", " ".join(cmd))
        proc = subprocess.run(cmd, cwd=str(out_dir), text=True, capture_output=True)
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
