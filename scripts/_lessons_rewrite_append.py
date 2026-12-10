"""给「@lesson 装饰器形态」的讲次文件追加正文（ch56 起用的是这种写法）。

用法：apply_body_extras("ch56", {"004": "追加句", ...})
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _chapter_file(chapter: str) -> Path:
    for path in (ROOT / "labs").glob(f"{chapter}-*/{chapter}_lessons_cases.py"):
        return path
    raise SystemExit(f"找不到 {chapter} 的讲次文件")


def apply_body_extras(chapter: str, extras: dict[str, str]) -> None:
    path = _chapter_file(chapter)
    text = path.read_text(encoding="utf-8")
    chunks = text.split("\n@lesson(\n")
    done = []
    for index in range(1, len(chunks)):
        chunk = chunks[index]
        match = re.match(r'\s*"([^"]+)"', chunk)
        if not match:
            continue
        code = match.group(1)
        extra = extras.get(code)
        if not extra or extra in chunk:
            continue
        cut = chunk.rfind('"\n)')
        if cut == -1:
            print("!! 找不到字符串结尾:", code)
            continue
        chunks[index] = chunk[:cut] + extra + chunk[cut:]
        done.append(code)
    path.write_text("\n@lesson(\n".join(chunks), encoding="utf-8")
    print(f"{chapter}: 追加 {len(done)} 讲 {done}")


if __name__ == "__main__":
    import sys

    apply_body_extras(sys.argv[1], {})
