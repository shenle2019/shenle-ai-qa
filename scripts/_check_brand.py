"""只读检查：笔记 / 站点 / 实操三处不许出现机构品牌词。

docs/ 与 scripts/ 是内部工作目录（交接文档、一次性脚本），单列统计、不计入红线。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TERMS = ("华" + "测", "huace" + "edu")  # 拆开写，避免本文件自己被算成命中
HARD_DIRS = ("notes", "site", "labs")
SKIP_PARTS = {".git", "node_modules", ".venv", "__pycache__", ".pw-browsers", "corpus", "_ref_corpus", "dist"}
SUFFIXES = {".md", ".py", ".ts", ".mts", ".vue", ".json", ".yaml", ".yml", ".txt"}


def scan(base: Path) -> list[str]:
    hits: list[str] = []
    for path in base.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in SUFFIXES:
            continue
        if any(part in SKIP_PARTS for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for term in TERMS:
            if term in text:
                hits.append(f"{path.relative_to(ROOT)}: {term}")
    return hits


def main() -> int:
    hard: list[str] = []
    for name in HARD_DIRS:
        base = ROOT / name
        if base.exists():
            hard.extend(scan(base))

    soft: list[str] = []
    for name in ("docs", "scripts"):
        base = ROOT / name
        if base.exists():
            soft.extend(scan(base))

    print(f"红线区（notes/site/labs）命中 {len(hard)} 处")
    for item in hard[:20]:
        print(" -", item)
    print(f"内部区（docs/scripts）命中 {len(soft)} 处（不计红线）")
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
