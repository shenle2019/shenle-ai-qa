"""校验 scenario.yaml 并打印 JSON 结论（只读）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labs._shared.perf_scenario import load_scenario, shape_stages, validate  # noqa: E402


def main(argv: list[str]) -> int:
    scenario_path = Path(argv[0]) if argv else ROOT / "perf-lab" / "scenario.yaml"
    if not scenario_path.exists():
        print(json.dumps({"ok": False, "errors": [f"scenario 文件不存在: {scenario_path}"]}, ensure_ascii=False))
        return 2
    scenario = load_scenario(scenario_path)
    errors = validate(scenario)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 2
    stages = shape_stages(scenario)
    print(json.dumps({"ok": True, "errors": [], "stages": stages}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
