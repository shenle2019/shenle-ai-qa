"""找出笔记里会被 Vue 当成插值的 {{ }} 位置（跳过代码围栏）。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rel = sys.argv[1]
lines = (ROOT / rel).read_text(encoding="utf-8").splitlines()
in_fence = False
hits = []
for i, line in enumerate(lines, 1):
    if line.lstrip().startswith("```"):
        in_fence = not in_fence
        continue
    if in_fence:
        continue
    if "{{" in line or "}}" in line:
        hits.append((i, line))
print(f"{rel}: {len(hits)} hits")
for i, line in hits[:20]:
    print(i, line[:160])
