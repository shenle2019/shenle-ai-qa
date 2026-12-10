"""把 ch57 讲次文件里的品牌路径改掉，重建笔记。"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABS = ROOT / "labs" / "ch57-cli-toolchain"

for path in LABS.glob("*.py"):
    text = path.read_text(encoding="utf-8")
    if "华测" not in text:
        continue
    fixed = re.sub(r"D:/huaceedu/[^\"']*", "课程资料（第八阶段课件目录）", text)
    path.write_text(fixed, encoding="utf-8")
    print("cleaned", path.name, "| 华测 left:", fixed.count("华测"))

for script, arg in (("_build_note_from_lessons.py", "ch57"), ("_sync_chapter_title.py", "ch57")):
    result = subprocess.run(
        [sys.executable, f"scripts/{script}", arg],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    )
    print(script, "->", (result.stdout or result.stderr).strip().splitlines()[-1][:110])

note = ROOT / "notes" / "ch57-cli-toolchain.md"
print("note 华测:", note.read_text(encoding="utf-8").count("华测"))
