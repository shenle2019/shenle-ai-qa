"""对比可疑重复笔记的体量，然后切换 include 并删除过期文件。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes"

SUSPECTS = [
    "ch50-rag.md",
    "ch50-rag-eval.md",
    "ch57-skill-engineering.md",
    "ch57-cli-toolchain.md",
    "ch58-case-pipeline.md",
    "ch58-skill-doc-pipeline.md",
]

for name in SUSPECTS:
    path = NOTES / name
    if not path.exists():
        print(name, "MISSING")
        continue
    lines = path.read_text(encoding="utf-8").splitlines()
    print(f"{name}: {len(lines)} 行 | h1={lines[0][:44]} | h2={sum(1 for l in lines if l.startswith('## '))}")
