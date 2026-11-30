# -*- coding: utf-8 -*-
"""把笔记里所有 labs/...:行号 引用抽出来，打印那一行的真实内容，便于人工核对。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATTERN = re.compile(r"(labs/[A-Za-z0-9_./-]+\.py):(\d+)(?:-(\d+))?")

for slug in [
    "ch55-collab-value",
    "ch56-tool-triangle",
    "ch57-skill-engineering",
    "ch58-case-pipeline",
    "ch59-prompt-engineering",
    "ch60-task-spec",
    "ch61-grr-loop",
    "ch62-review-gate",
]:
    text = (ROOT / "notes" / f"{slug}.md").read_text(encoding="utf-8")
    refs = PATTERN.findall(text)
    print(f"===== {slug}  {len(refs)} 处引用")
    seen = set()
    for path, line, end in refs[:12]:
        key = (path, line)
        if key in seen:
            continue
        seen.add(key)
        target = ROOT / path
        if not target.exists():
            print(f"  !! 文件不存在 {path}:{line}")
            continue
        lines = target.read_text(encoding="utf-8").splitlines()
        idx = int(line) - 1
        if idx >= len(lines):
            print(f"  !! 行号越界 {path}:{line}（共 {len(lines)} 行）")
            continue
        print(f"  {path}:{line} -> {lines[idx].strip()[:90]}")
