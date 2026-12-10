"""汇总第八阶段十章的讲次、笔记行数与测试数，供交付报告使用。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PAIRS = [
    ("55", "ch55-collab-value"),
    ("56", "ch56-tool-triangle"),
    ("57", "ch57-cli-toolchain"),
    ("58", "ch58-skill-doc-pipeline"),
    ("59", "ch59-prompt-engineering"),
    ("60", "ch60-prompt-engineering"),
    ("61", "ch61-task-spec"),
    ("62", "ch62-rules-grr"),
    ("63", "ch63-review-gate"),
    ("64", "ch64-context-engineering"),
]

TOTAL_LESSONS = 0
TOTAL_LINES = 0
TOTAL_TESTS = 0

for chapter, directory in PAIRS:
    note = sorted((ROOT / "notes").glob(f"ch{chapter}-*.md"))[0]
    lines = len(note.read_text(encoding="utf-8").splitlines())
    src = [p for p in (ROOT / "labs" / directory).glob("ch*.py") if not p.name.startswith("test_")][0]
    text = src.read_text(encoding="utf-8")
    lessons = len(re.findall(r"@lesson\(", text)) or len(re.findall(r'^\s*\("0\d{3}",', text, re.M))

    test_file = [p for p in (ROOT / "labs" / directory).glob("test_*.py")]
    import subprocess
    import sys
    out = subprocess.run(
        [sys.executable, "-m", "pytest", str((ROOT / "labs" / directory).relative_to(ROOT)), "-q", "--collect-only"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    ).stdout
    match = re.search(r"(\d+) tests? collected", out)
    tests = int(match.group(1)) if match else 0

    TOTAL_LESSONS += lessons
    TOTAL_LINES += lines
    TOTAL_TESTS += tests
    print(f"| {chapter} | {lessons} | {lines} | {tests} |")

print(f"TOTAL lessons={TOTAL_LESSONS} lines={TOTAL_LINES} tests={TOTAL_TESTS}")
