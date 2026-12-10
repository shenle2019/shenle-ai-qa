"""切换 ch57/ch58 的 include 到重写版笔记，删除过期笔记，并校正侧栏与 labs 行文案。"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes"
PAGES = ROOT / "site" / "chapters"

SWITCH = {
    "57": ("ch57-skill-engineering.md", "ch57-cli-toolchain.md"),
    "58": ("ch58-case-pipeline.md", "ch58-skill-doc-pipeline.md"),
}
DELETE = ["ch50-rag.md", "ch57-skill-engineering.md", "ch58-case-pipeline.md"]


def main() -> None:
    for chapter, (old, new) in SWITCH.items():
        page = PAGES / f"ch{chapter}.md"
        text = page.read_text(encoding="utf-8")
        if old in text:
            page.write_text(text.replace(old, new), encoding="utf-8")
            print(f"ch{chapter}: include -> {new}")
        else:
            print(f"ch{chapter}: include already {new}")

    for name in DELETE:
        path = NOTES / name
        if path.exists():
            path.unlink()
            print("deleted", name)

    for chapter in ("57", "58"):
        for script in ("_sync_chapter_title.py",):
            result = subprocess.run(
                [sys.executable, f"scripts/{script}", f"ch{chapter}"],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            )
            print(f"ch{chapter} {script}:", (result.stdout or result.stderr).strip().splitlines()[-1][:110])

    labs = ROOT / "site" / "labs" / "index.md"
    text = labs.read_text(encoding="utf-8")
    text = re.sub(
        r"^\| 58 \|.*$",
        "| 58 | `labs/ch58-case-pipeline` | 能力包结构、frontmatter 契约、文档流水线、去重与优先级 | 9 |",
        text, count=1, flags=re.M,
    )
    labs.write_text(text, encoding="utf-8")
    print("labs row 58 updated")


if __name__ == "__main__":
    main()
