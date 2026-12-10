"""检查 ch63/ch64 的四件套与侧栏是否齐备。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

TARGETS = [
    "notes/ch64-context-engineering.md",
    "site/chapters/ch63.md",
    "site/chapters/ch64.md",
    "labs/ch64-context-engineering/ch64_lessons_cases.py",
    "labs/ch64-context-engineering/test_ch64_lessons.py",
    "labs/ch63-review-gate/ch63_cases.py",
]

for rel in TARGETS:
    path = ROOT / rel
    print(f"{rel}: {'OK' if path.exists() else 'MISSING'} {path.stat().st_size if path.exists() else ''}")

config = (ROOT / "site" / ".vitepress" / "config.mts").read_text(encoding="utf-8")
for chapter in ("63", "64"):
    key = f"/chapters/ch{chapter}"
    print(f"sidebar {chapter}: {key in config}")

note = ROOT / "notes" / "ch64-context-engineering.md"
if note.exists():
    lines = note.read_text(encoding="utf-8").splitlines()
    print("note lines", len(lines))
    print("h1:", lines[0][:80])
    print("h2:", sum(1 for line in lines if line.startswith("## ")))
