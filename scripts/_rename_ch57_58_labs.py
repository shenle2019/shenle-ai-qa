"""把 ch57/ch58 的 labs 目录改成与内容一致的名字，并清理残留品牌字串。"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RENAME = {
    "ch57-skill-engineering": "ch57-cli-toolchain",
    "ch58-case-pipeline": "ch58-skill-doc-pipeline",
}

for old, new in RENAME.items():
    src, dst = ROOT / "labs" / old, ROOT / "labs" / new
    if dst.exists():
        print("skip (target exists)", new)
        continue
    result = subprocess.run(["git", "mv", str(src), str(dst)], cwd=ROOT, capture_output=True, text=True)
    print(old, "->", new, "rc", result.returncode, (result.stderr or "").strip()[:80])

# 引用改名
TARGETS = [*ROOT.glob("site/**/*.md"), *ROOT.glob("notes/*.md"), *ROOT.glob("labs/**/*.py")]
for path in TARGETS:
    if not path.is_file():
        continue
    text = path.read_text(encoding="utf-8", errors="ignore")
    fixed = text
    for old, new in RENAME.items():
        fixed = fixed.replace(old, new)
    if fixed != text:
        path.write_text(fixed, encoding="utf-8")
        print("refs updated in", path.relative_to(ROOT))

# 品牌串清理（讲次文件与笔记）
for path in list((ROOT / "labs").glob("ch5[5-9]-*/*.py")) + list((ROOT / "labs").glob("ch6[0-4]-*/*.py")):
    text = path.read_text(encoding="utf-8", errors="ignore")
    if "华测" in text:
        fixed = re.sub(r"D:/huaceedu/[^\"']*", "课程资料（第八阶段课件目录）", text).replace("华测AI", "AI 协作")
        path.write_text(fixed, encoding="utf-8")
        print("brand cleaned", path.relative_to(ROOT))

for script in ("_build_note_from_lessons.py",):
    for chapter in ("ch57", "ch58"):
        result = subprocess.run(
            [sys.executable, f"scripts/{script}", chapter],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        )
        print(chapter, script, "->", (result.stdout or result.stderr).strip().splitlines()[-1][:110])
