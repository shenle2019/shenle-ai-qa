"""给"反面教材"文件加顶部标注：教学用，勿直接复制上线。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BANNER = '"""教学用反面实现：本章故意保留已知缺陷，配合第 14 章的讲解阅读，勿直接用于生产。"""'
MARK = "教学用反面实现"

TARGETS = [
    ROOT / "labs/ch14-report-assert/report.py",
    ROOT / "labs/ch35-analyze/analyze.py",
    ROOT / "labs/ch36-middleware/middleware.py",
]


def patch(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        return "skip (already marked)"
    if text.lstrip().startswith('"""'):
        end = text.index('"""', text.index('"""') + 3) + 3
        new = text[:end] + "\n\n# " + BANNER[3:-3] + "\n" + text[end:]
    else:
        new = "# " + BANNER[3:-3] + "\n" + text
    path.write_text(new, encoding="utf-8")
    return "patched"


def main() -> None:
    for path in TARGETS:
        if not path.exists():
            print("missing", path)
            continue
        print(f"{path.relative_to(ROOT)}: {patch(path)}")


if __name__ == "__main__":
    main()
