"""收尾：ch40 的模块表改紧凑 4 列，并把 ch40 标题改成「平台总览」叙事。"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "site" / "data" / "portfolio.json").read_text(encoding="utf-8"))
MODULES = DATA["modules"]
NOTE = ROOT / "notes" / "ch40-platform.md"
PAGE = ROOT / "site" / "chapters" / "ch40.md"
CONFIG = ROOT / "site" / ".vitepress" / "config.mts"

OLD_TITLE = "平台架构与最小可用"
NEW_TITLE = "平台总览：8 个模块与最小可用"


def compact_table() -> str:
    lines = ["| # | 模块 | 参考项目 | 覆盖范围 |", "| --- | --- | --- | --- |"]
    for m in MODULES:
        stage = m["site"]["chapter_label"].split("（")[0]
        lines.append(
            f"| {m['id']} | [{m['name']}]({m['site']['chapter']}) | "
            f"[{m['reference']}]({m['href']}) ★{m['stars']} | {m['scope']} |"
        )
    return "\n".join(lines)


def main() -> None:
    text = NOTE.read_text(encoding="utf-8")
    start = text.index("| # | 模块 | 参考项目 | 覆盖范围 | 本站验收 |")
    end = text.index("\n\n左侧栏的 14 个功能页", start)
    text = text[:start] + compact_table() + text[end:]
    text = text.replace(f"# 第 40 章 · {OLD_TITLE}", f"# 第 40 章 · {NEW_TITLE}", 1)
    NOTE.write_text(text, encoding="utf-8")
    print("note patched")

    page = PAGE.read_text(encoding="utf-8")
    page = re.sub(r"^title: .*$", f"title: 40 {NEW_TITLE}", page, count=1, flags=re.M)
    PAGE.write_text(page, encoding="utf-8")
    print("chapter page title:", page.splitlines()[1])

    cfg = CONFIG.read_text(encoding="utf-8")
    before = f"{{ text: '40 {OLD_TITLE}', link: '/chapters/ch40' }}"
    after = f"{{ text: '40 {NEW_TITLE}', link: '/chapters/ch40' }}"
    if before in cfg:
        cfg = cfg.replace(before, after, 1)
        CONFIG.write_text(cfg, encoding="utf-8")
        print("sidebar title updated")
    else:
        print("sidebar entry not found; left as is")


if __name__ == "__main__":
    main()
