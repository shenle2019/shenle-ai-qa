"""读取 ch55–ch64 章节页的 include 行，并给出没有被任何页引用的笔记（疑似过期）。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

included: set[str] = set()
for chapter in [str(n) for n in range(47, 65)]:
    page = ROOT / "site" / "chapters" / f"ch{chapter}.md"
    if not page.exists():
        print(f"ch{chapter}: page missing")
        continue
    text = page.read_text(encoding="utf-8")
    match = re.search(r"@include:\s*\.\./\.\./notes/(.+?)\s*-->", text)
    name = match.group(1) if match else "NONE"
    if match:
        included.add(name)
    print(f"ch{chapter}: {name}")

all_notes = {p.name for p in (ROOT / "notes").glob("ch*.md")}
print("\n未被引用的笔记:", sorted(all_notes - included))
