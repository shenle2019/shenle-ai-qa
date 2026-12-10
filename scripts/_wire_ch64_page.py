"""给 ch64 建章节页并插入侧栏条目（沿用 ch63 的页面形态）。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTE = ROOT / "notes" / "ch64-context-engineering.md"
PAGE = ROOT / "site" / "chapters" / "ch64.md"
CONFIG = ROOT / "site" / ".vitepress" / "config.mts"

title = NOTE.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
short = title.split("路", 1)[-1]
page = (
    "---\n"
    f"title: {short}\n"
    "---\n\n"
    "<!--@include: ../../notes/ch64-context-engineering.md-->\n\n"
    '<p class="chapter-code" id="chapter-code-64">本章编号 <code>ch64</code> · 直达 <code>/chapters/ch64</code></p>\n'
)
PAGE.write_text(page, encoding="utf-8")
print("page:", PAGE.exists(), page.splitlines()[1])

config = CONFIG.read_text(encoding="utf-8")
anchor = "            { text: '63 三层审核门禁与多 Agent 交接边界', link: '/chapters/ch63' },\n"
entry = f"            {{ text: '{short}', link: '/chapters/ch64' }},\n"
if anchor in config and "'/chapters/ch64'" not in config:
    CONFIG.write_text(config.replace(anchor, anchor + entry, 1), encoding="utf-8")
    print("sidebar inserted")
else:
    print("sidebar: anchor missing or already present", anchor in config, "'/chapters/ch64'" in config)
