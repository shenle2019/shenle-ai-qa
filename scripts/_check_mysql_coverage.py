"""统计每一讲出现在哪几章，找出重复与缺失。"""

import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes" / "mysql"

seen = defaultdict(list)
for path in sorted(NOTES.glob("my*.md")):
    text = path.read_text(encoding="utf-8")
    for num in re.findall(r"^## 第 (\d+) 讲", text, flags=re.M):
        seen[int(num)].append(path.stem)

missing = [n for n in range(1, 46) if n not in seen]
dups = {n: v for n, v in seen.items() if len(v) > 1}
print("covered:", len(seen), "/45")
print("missing:", missing)
print("duplicated:", dups)
for n in sorted(seen):
    print(f"  {n:>2} -> {','.join(seen[n])}")
