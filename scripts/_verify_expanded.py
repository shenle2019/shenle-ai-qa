"""核对笔记扩写结果：行数、BOM、标题重复、必备小节。"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = 400


def check(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    heads = []
    in_fence = False
    for line in lines:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence and re.match(r"^#{1,6} ", line):
            heads.append(line.rstrip())
    dup = sorted({h for h in heads if heads.count(h) > 1})
    return {
        "chapter": path.stem,
        "lines": len(lines),
        "bom": raw.startswith("\ufeff"),
        "headings": len(heads),
        "dup_headings": dup[:5],
        "has_drill": "本章实操" in raw,
        "ok": len(lines) >= TARGET and not raw.startswith("\ufeff") and not dup,
    }


def main() -> None:
    pats = sys.argv[1:] or ["ch*"]
    bad = []
    rows = []
    for pat in pats:
        for p in sorted((ROOT / "notes").glob(f"{pat}.md")):
            rows.append(check(p))
    for r in rows:
        flag = "OK " if r["ok"] else "!! "
        print(
            f"{flag}{r['chapter']:<22} {r['lines']:>4} lines  h={r['headings']:>3}  "
            f"drill={'Y' if r['has_drill'] else 'N'}  dup={r['dup_headings']}"
        )
        if not r["ok"]:
            bad.append(r["chapter"])
    print(f"\n总计 {len(rows)} 章，未达标 {len(bad)}：{', '.join(bad) if bad else '无'}")


if __name__ == "__main__":
    main()
