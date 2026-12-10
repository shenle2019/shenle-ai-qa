"""抽查 ch57 笔记里 028 的代码块是否已去掉装饰器，并确认围栏成对。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
text = (ROOT / "notes" / "ch57-cli-toolchain.md").read_text(encoding="utf-8")
start = text.index("## 028")
print(text[start : start + 520])
print("---")
print("fences even:", text.count("```") % 2 == 0)
print("leftover @lesson(:", text.count("@lesson("))
