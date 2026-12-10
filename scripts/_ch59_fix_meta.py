"""把 ch59 META 的 faq/interview 从 "Q: …\\n\\nA: …" 字符串改成 (Q, A) 元组。"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
path = ROOT / "labs" / "ch59-prompt-engineering" / "ch59_lessons_cases.py"
text = path.read_text(encoding="utf-8")


def to_pairs(block: str) -> str:
    items = re.findall(r'"((?:[^"\\]|\\.)*)"', block)
    out = []
    for raw in items:
        q, _, a = raw.partition("\\n\\nA: ")
        q = q.split("Q: ", 1)[-1]
        out.append(f'        ("{q}", "{a}"),')
    return "\n".join(out)


for key in ("faq", "interview"):
    pattern = re.compile(rf'("{key}": \[)(.*?)(\n    \],)', re.S)
    match = pattern.search(text)
    if not match:
        print("missing", key)
        continue
    body = match.group(2)
    text = text[: match.start(2)] + "\n" + to_pairs(body) + text[match.end(2) :]

path.write_text(text, encoding="utf-8")
print("patched")
