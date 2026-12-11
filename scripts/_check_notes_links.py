"""只读检查：notes 里引用的 labs 代码位置是否存在、行号是否越界。"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = re.compile(r"(labs/[\w./-]+\.py):(\d+)")


def main() -> int:
    problems = []
    total = 0
    for note in sorted((ROOT / "notes").glob("*.md")):
        text = note.read_text(encoding="utf-8")
        for raw, line in REF.findall(text):
            total += 1
            target = ROOT / raw
            if not target.exists():
                problems.append(f"{note.name}: 文件不存在 {raw}")
                continue
            lines = target.read_text(encoding="utf-8", errors="ignore").splitlines()
            if int(line) > len(lines):
                problems.append(f"{note.name}: 行号越界 {raw}:{line}（共 {len(lines)} 行）")

    print(f"引用总数 {total}，问题 {len(problems)}")
    for item in problems[:20]:
        print(" -", item)
    if problems:
        print(json.dumps(problems, ensure_ascii=False))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
