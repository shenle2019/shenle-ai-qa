"""列出某篇笔记的二三级标题（跳过代码围栏）。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rel = sys.argv[1]
lines = (ROOT / rel).read_text(encoding="utf-8").splitlines()
in_fence = False
for i, line in enumerate(lines, 1):
    if line.lstrip().startswith("```"):
        in_fence = not in_fence
        continue
    if not in_fence and line.startswith("##"):
        print(i, line[:60])
