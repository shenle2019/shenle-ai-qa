"""编排：校验场景 → 生成 locustfile → 起 mini_shop 真跑 locust → 汇总 + gate。"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _run(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, cwd=str(ROOT), text=True, capture_output=True)
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, out.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default=str(ROOT / "perf-lab" / "scenario.yaml"))
    parser.add_argument("--users", type=int, default=None)
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--out", default=str(ROOT / "perf-lab" / "out"))
    args = parser.parse_args(argv)

    py = sys.executable
    scenario = Path(args.scenario)
    out_dir = Path(args.out)
    locustfile = out_dir / "locustfile.py"

    # 1. 校验
    code, out = _run([py, str(ROOT / ".claude/skills/shenle-locust-scenario/scripts/check_scenario.py"), str(scenario)])
    print("[1/4] check_scenario:", out.replace("\n", " ")[:200])
    if code != 0:
        print(json.dumps({"ok": False, "stage": "scenario", "out": out}, ensure_ascii=False))
        return 2

    # 2. 生成（先确保输出目录存在）
    out_dir.mkdir(parents=True, exist_ok=True)
    code, out = _run([py, str(ROOT / ".claude/skills/shenle-locust-script/scripts/gen_locustfile.py"), str(scenario), str(locustfile)])
    print("[2/4] gen_locustfile:", out.replace("\n", " ")[:200])
    if code != 0 or not locustfile.exists():
        print(json.dumps({"ok": False, "stage": "generate", "out": out}, ensure_ascii=False))
        return 2

    # 3. 执行（run_demo 内含：起 mini_shop、10s smoke、按场景形状正式压测、汇总）
    cmd = [
        py,
        str(ROOT / "labs/perf-04-run/run_demo.py"),
        "--scenario",
        str(scenario),
        "--out-dir",
        str(out_dir),
    ]
    if args.users:
        cmd += ["--users", str(args.users)]
    if args.duration:
        cmd += ["--duration", str(args.duration)]
    code, out = _run(cmd)
    tail = out.splitlines()[-8:]
    print("[3/4] run_demo:")
    print("\n".join(tail))
    if not (out_dir / "summary.json").exists():
        print(json.dumps({"ok": False, "stage": "execute", "out": "\n".join(tail)}, ensure_ascii=False))
        return 2

    # 4. 汇总确认
    code, out = _run(
        [
            py,
            str(ROOT / ".claude/skills/shenle-locust-report/scripts/summarize.py"),
            str(out_dir / "locust_stats.csv"),
            "--out",
            str(out_dir),
            "--thresholds",
            str(scenario),
        ]
    )
    print("[4/4] summarize:", out.replace("\n", " ")[:260])
    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    print(json.dumps({"ok": summary["gate"]["ok"], "gate": summary["gate"], "summary": str(out_dir / "summary.json")}, ensure_ascii=False))
    return 0 if summary["gate"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
