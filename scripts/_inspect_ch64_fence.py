"""检查 ch64 笔记里 0142 附近的代码围栏是否成对。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
text = (ROOT / "notes" / "ch64-context-engineering.md").read_text(encoding="utf-8")
fence = "```"
print("fence count:", text.count(fence), "even?", text.count(fence) % 2 == 0)

start = text.index("## 0142")
print(text[start : start + 800])
