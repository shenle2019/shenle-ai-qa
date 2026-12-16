"""把 Locust stats CSV 汇总成 summary.json + report.html。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labs._shared.perf_report import (  # noqa: E402
    gate,
    parse_locust_stats_csv,
    render_html,
    summarize,
    to_summary_json,
)
from labs._shared.perf_scenario import load_scenario  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("stats_csv")
    parser.add_argument("--out", default="")
    parser.add_argument("--thresholds", default="", help="scenario.yaml 路径（取 thresholds）")
    parser.add_argument("--name", default="")
    args = parser.parse_args(argv)

    stats_csv = Path(args.stats_csv)
    if not stats_csv.exists():
        print(json.dumps({"ok": False, "errors": [f"stats csv not found: {stats_csv}"]}, ensure_ascii=False))
        return 2

    rows = parse_locust_stats_csv(stats_csv)
    summary = summarize(rows)
    thresholds = {}
    if args.thresholds:
        scenario = load_scenario(Path(args.thresholds))
        thresholds = scenario["thresholds"]
        name = args.name or scenario["name"]
    else:
        name = args.name

    verdict = gate(summary["totals"], thresholds)
    out_dir = Path(args.out) if args.out else stats_csv.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = to_summary_json(summary, thresholds, name)
    (out_dir / "summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "report.html").write_text(
        render_html({**summary["totals"], "per_endpoint": rows, "gate": verdict}),
        encoding="utf-8",
    )
    print(json.dumps({"ok": True, "gate": verdict, "totals": summary["totals"]}, ensure_ascii=False))
    return 0 if verdict["ok"] or not thresholds else 1


if __name__ == "__main__":
    raise SystemExit(main())
