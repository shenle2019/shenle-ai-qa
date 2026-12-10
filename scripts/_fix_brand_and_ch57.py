"""去品牌化 ch56 的来源行，并用讲次文件重建 ch57 笔记。"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes"


def strip_brand(chapter: str) -> None:
    for note in sorted(NOTES.glob(f"ch{chapter}-*.md")):
        text = note.read_text(encoding="utf-8")
        if "华测" not in text:
            continue
        fixed = re.sub(r"`D:/huaceedu/[^`]*`", "课程资料（第八阶段课件目录）", text)
        fixed = fixed.replace("华测AI", "AI 协作")
        note.write_text(fixed, encoding="utf-8")
        print("cleaned", note.name, "remaining 华测:", fixed.count("华测"))


def main() -> None:
    for chapter in ("55", "56", "57", "58", "59", "60", "61", "62", "63", "64"):
        strip_brand(chapter)

    for script in ("_build_note_from_lessons.py", "_sync_chapter_title.py"):
        result = subprocess.run(
            [sys.executable, f"scripts/{script}", "ch57"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        )
        print(script, "->", (result.stdout or result.stderr).strip().splitlines()[-1][:120])


if __name__ == "__main__":
    main()
