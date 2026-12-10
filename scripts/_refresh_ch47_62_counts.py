"""核对并回填 labs 索引里第七/第八阶段的测试条数与总计数。"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
IDS = list(range(47, 63))
DIRS = {
    47: "ch47-prompt-cases",
    48: "ch48-token-perf",
    49: "ch49-prompt-regression",
    50: "ch50-rag-eval",
    51: "ch51-safety-redteam",
    52: "ch52-mcp-tools",
    53: "ch53-agent-loop",
    54: "ch54-model-eval",
    55: "ch55-collab-value",
    56: "ch56-tool-triangle",
    57: "ch57-skill-engineering",
    58: "ch58-case-pipeline",
    59: "ch59-prompt-engineering",
    60: "ch60-task-spec",
    61: "ch61-grr-loop",
    62: "ch62-review-gate",
}


def count_passed(chapter: int) -> int:
    out = subprocess.run(
        [PY, "-m", "pytest", f"labs/{DIRS[chapter]}", "-q"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stdout
    m = re.search(r"(\d+) passed", out)
    return int(m.group(1)) if m else 0


def main() -> None:
    counts = {c: count_passed(c) for c in IDS}
    print("per-chapter:", counts)

    page = ROOT / "site" / "labs" / "index.md"
    text = page.read_text(encoding="utf-8")
    for c, n in counts.items():
        pattern = re.compile(rf"^(\| {c} \| `labs/[^`]+` \|[^\n]*\| )(\d+)( \|)$", re.M)
        text, n_sub = pattern.subn(lambda m: f"{m.group(1)}{n}{m.group(3)}", text, count=1)
        if not n_sub:
            print("row not matched:", c)

    total = sum(counts.values())
    print("stage 7-8 subtotal:", total)
    page.write_text(text, encoding="utf-8")
    print("labs/index.md rows updated")


if __name__ == "__main__":
    main()
