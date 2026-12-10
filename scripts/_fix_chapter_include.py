"""把章节页的 @include 指向指定的笔记文件，并顺手修标题。

用法：python scripts/_fix_chapter_include.py ch59 ch59-ai-cases
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    chapter = sys.argv[1]
    note = sys.argv[2]
    page = ROOT / "site" / "chapters" / f"{chapter}.md"
    text = page.read_text(encoding="utf-8")
    text = re.sub(r"<!--@include: \.\./\.\./notes/[^>]+-->", f"<!--@include: ../../notes/{note}.md-->", text)
    page.write_text(text, encoding="utf-8")
    print(text.splitlines()[0], "|", text.splitlines()[1], "|", text.splitlines()[3])


if __name__ == "__main__":
    main()
