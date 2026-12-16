"""只读检查：notes（含子目录）里引用的代码位置是否存在、行号是否越界。"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REFS = [
    re.compile(r"(labs/[\w./-]+\.py):(\d+)"),
    re.compile(r"(\.claude/skills/[\w./-]+/SKILL\.md):(\d+)"),
]


def main() -> int:
    problems = []
    total = 0
    notes = sorted((ROOT / "notes").rglob("*.md"))
    for note in notes:
        text = note.read_text(encoding="utf-8")
        rel_note = note.relative_to(ROOT).as_posix()
        for pattern in REFS:
            for raw, line in pattern.findall(text):
                total += 1
                target = ROOT / raw
                if not target.exists():
                    problems.append(f"{rel_note}: 文件不存在 {raw}")
                    continue
                lines = target.read_text(encoding="utf-8", errors="ignore").splitlines()
                if int(line) < 1 or int(line) > len(lines):
                    problems.append(
                        f"{rel_note}: 行号越界 {raw}:{line}（共 {len(lines)} 行）"
                    )

    print(f"notes={len(notes)} 引用总数 {total}，问题 {len(problems)}")
    for item in problems[:30]:
        print(" -", item)
    if problems:
        print(json.dumps(problems, ensure_ascii=False))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
