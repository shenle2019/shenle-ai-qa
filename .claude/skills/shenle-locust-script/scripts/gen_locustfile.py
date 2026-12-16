"""生成 locustfile.py 并静态校验（包装 perf_cli.generate）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labs._shared.perf_cli import generate, validate_locust_source  # noqa: E402
from labs._shared.perf_scenario import load_scenario, render_locustfile  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(json.dumps({"ok": False, "errors": ["用法: gen_locustfile.py <scenario.yaml> <locustfile.py> [--llm] [--validate-only]"]}, ensure_ascii=False))
        return 2
    scenario_path, out_path = Path(argv[0]), Path(argv[1])
    flags = set(argv[2:])
    scenario = load_scenario(scenario_path)

    if "--validate-only" in flags:
        source = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
        problems = validate_locust_source(source, scenario)
        print(json.dumps({"ok": not problems, "problems": problems, "path": str(out_path)}, ensure_ascii=False))
        return 0 if not problems else 2

    result = generate(scenario, out_path, llm=True if "--llm" in flags else None)
    print(json.dumps({"ok": True, "source": result["source"], "fallback": result["fallback"], "problems": [], "path": str(out_path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
