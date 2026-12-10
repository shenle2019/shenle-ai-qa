"""查看 ch62-review-gate 的讲次标题与正文长度。"""

import re
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "labs" / "ch62-review-gate" / "ch62_lessons_cases.py"
text = PATH.read_text(encoding="utf-8")
print("lines", len(text.splitlines()), "lessons", text.count("@lesson("))
for m in re.finditer(r'@lesson\(\s*"([^"]+)",\s*"([^"]+)"', text):
    print(m.group(1), m.group(2)[:40])
