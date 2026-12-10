"""给某章 META 补 `note` 键（笔记文件名，不含 .md）。

用法：python scripts/_add_note_key.py ch55 ch55-collab-value
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

chapter, note = sys.argv[1], sys.argv[2]
path = next((ROOT / "labs").glob(f"{chapter}-*")) / f"{chapter}_lessons_cases.py"
text = path.read_text(encoding="utf-8")

if '"note"' in text.split("META = {", 1)[1][:200]:
    print("already has note key")
else:
    text = text.replace('META = {\n', f'META = {{\n    "note": "{note}",\n', 1)
    path.write_text(text, encoding="utf-8")
    print(f"note key added: {note}")
