"""按数据结构重建 ch54 的 LESSONS 块（正文扩到 250–400 字）。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "labs" / "ch54-model-eval" / "ch54_lessons_cases.py"
sys.path.insert(0, str(ROOT))

spec = importlib.util.spec_from_file_location("ch54_mod", TARGET)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

from scripts._expand_ch54_bodies import BODIES  # noqa: E402

entries: list[tuple[str, str, str, str]] = []
for code, title, body, fn in mod.LESSONS:
    entries.append((code, title, BODIES.get(code, body), fn))

lines = ["LESSONS = ["]
for code, title, body, fn in entries:
    lines.append(f"    ({code!r}, {title!r},")
    lines.append(f"     {body!r},")
    lines.append(f"     {fn!r}),")
lines.append("]")

text = TARGET.read_text(encoding="utf-8")
start = text.index("LESSONS = [")
end = text.index("\n]\n", start) + 3
new_text = text[:start] + "\n".join(lines) + "\n" + text[end:]
TARGET.write_text(new_text, encoding="utf-8")

lens = [len(b) for _, _, b, _ in entries]
print("entries", len(entries), "min", min(lens), "max", max(lens), "avg", round(sum(lens) / len(lens)))
