"""修正 ch64 标题（用 · 分隔），让页面 title 与侧栏都变成「64 XXX」。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTE = ROOT / "notes" / "ch64-context-engineering.md"
PAGE = ROOT / "site" / "chapters" / "ch64.md"
CONFIG = ROOT / "site" / ".vitepress" / "config.mts"

h1 = NOTE.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
right = h1.split("·")[-1].strip()
short = f"64 {right}"

page = PAGE.read_text(encoding="utf-8").splitlines()
page[1] = f"title: {short}"
PAGE.write_text("\n".join(page) + "\n", encoding="utf-8")

config = CONFIG.read_text(encoding="utf-8")
old = "{ text: '第 64 章 · 上下文管理与 AI 测试工程化', link: '/chapters/ch64' }"
new = f"{{ text: '{short}', link: '/chapters/ch64' }}"
if old in config:
    CONFIG.write_text(config.replace(old, new, 1), encoding="utf-8")
    print("sidebar fixed:", new)
else:
    print("sidebar entry not matched")

print("page title:", PAGE.read_text(encoding="utf-8").splitlines()[1])
print("h1:", h1)
