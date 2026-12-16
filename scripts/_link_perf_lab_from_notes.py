"""在 ch32–ch39 笔记末尾指路 /perf-lab/（只加一次）。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARK = "> 性能压测实验室（Locust 实战）：[/perf-lab/](/perf-lab/)"
count = 0
for p in sorted((ROOT / "notes").glob("ch3[2-9]-*.md")):
    text = p.read_text(encoding="utf-8")
    if MARK in text:
        continue
    p.write_text(text.rstrip() + f"\n\n---\n\n{MARK}\n", encoding="utf-8")
    count += 1
print("patched files:", count)
