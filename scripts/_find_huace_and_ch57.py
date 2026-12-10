"""定位 dist 里的「华测」以及 ch57 的标题不一致。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "site" / ".vitepress" / "dist"

hits = []
for path in DIST.rglob("*.html"):
    text = path.read_text(encoding="utf-8", errors="ignore")
    for match in re.finditer("华测", text):
        start = max(0, match.start() - 60)
        hits.append((str(path.relative_to(DIST)), text[start : match.start() + 60].replace("\n", " ")))

for where, snippet in hits[:12]:
    print(where, "|", snippet)

print("total hits:", len(hits))

note = ROOT / "notes" / "ch57-skill-engineering.md"
lines = note.read_text(encoding="utf-8").splitlines()
print("ch57 h1:", lines[0])
print("ch57 h2 count:", sum(1 for l in lines if l.startswith("## ")))
for line in lines:
    if line.startswith("## "):
        print("  ", line[:60])
