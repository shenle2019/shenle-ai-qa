"""用 docs/_ch07_block.md 替换 ch07 里的「8.5 本章实操」整段（修掉转义坏掉的块）。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
note = ROOT / "notes" / "ch07-testkit.md"
block = (ROOT / "docs" / "_ch07_block.md").read_text(encoding="utf-8").rstrip() + "\n\n"

text = note.read_text(encoding="utf-8")
start = text.index("## 8.5 本章实操")
end = text.index("## 9. 自测", start)
fixed = text[:start] + block + text[end:]
note.write_text(fixed, encoding="utf-8")

print("lines:", len(fixed.splitlines()))
print("stray backslash-backtick:", fixed.count("\\`"))
