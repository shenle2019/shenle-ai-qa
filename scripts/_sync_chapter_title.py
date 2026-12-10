"""把站点里的章节页标题与侧栏标题同步成笔记里的 H1。

用法：python scripts/_sync_chapter_title.py ch55
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    chapter = sys.argv[1]
    note = next((ROOT / "notes").glob(f"{chapter}-*.md"))
    h1 = next(line for line in note.read_text(encoding="utf-8").splitlines() if line.startswith("# "))
    title = h1.lstrip("# ").strip()
    short = title.split("·", 1)[-1].strip() if "·" in title else title
    number = chapter.replace("ch", "")

    page = ROOT / "site" / "chapters" / f"{chapter}.md"
    text = page.read_text(encoding="utf-8")
    new_text = re.sub(r"^title: .*$", f"title: {number} {short}", text, count=1, flags=re.M)
    if new_text != text:
        page.write_text(new_text, encoding="utf-8")
    print("page title:", new_text.splitlines()[1])

    cfg = ROOT / "site" / ".vitepress" / "config.mts"
    conf = cfg.read_text(encoding="utf-8")
    pattern = re.compile(r"\{ text: '" + number + r" [^']*', link: '/chapters/" + chapter + r"' \}")
    match = pattern.search(conf)
    if match:
        conf = pattern.sub("{ text: '" + number + " " + short.replace("'", "\\'") + "', link: '/chapters/" + chapter + "' }", conf)
        cfg.write_text(conf, encoding="utf-8")
        print("sidebar:", match.group(0), "->", number, short)
    else:
        print("sidebar entry not found for", chapter)


if __name__ == "__main__":
    main()
