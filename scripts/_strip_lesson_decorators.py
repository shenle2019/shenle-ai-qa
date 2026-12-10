"""把笔记代码块里的 @lesson(...) 装饰器头去掉，只留函数体。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes"


def strip_decorator(text: str) -> tuple[str, int]:
    lines = text.splitlines()
    out: list[str] = []
    inside = False
    skipping = False
    removed = 0
    for index, line in enumerate(lines):
        if line.startswith("```"):
            inside = not inside
            skipping = False
            out.append(line)
            continue
        if inside and not skipping and line.strip() == "@lesson(":
            # 向后找以 ")" 结尾的装饰器行，且下一非空行是 def
            cursor = index + 1
            while cursor < len(lines) and lines[cursor].strip() != ")":
                cursor += 1
            after = cursor + 1
            while after < len(lines) and not lines[after].strip():
                after += 1
            if after < len(lines) and lines[after].lstrip().startswith("def "):
                skipping = True
                removed += 1
                continue
        if skipping:
            if line.strip() == ")":
                skipping = False
            continue
        out.append(line)
    return "\n".join(out) + "\n", removed


total = 0
for chapter in ["55", "56", "57", "58", "59", "60", "61", "62", "64"]:
    matches = sorted(NOTES.glob(f"ch{chapter}-*.md"))
    if not matches:
        print("no note for", chapter)
        continue
    note = matches[0]
    text = note.read_text(encoding="utf-8")
    fixed, removed = strip_decorator(text)
    if removed:
        note.write_text(fixed, encoding="utf-8")
    print(note.name, "removed", removed)
    total += removed

print("total removed", total)
