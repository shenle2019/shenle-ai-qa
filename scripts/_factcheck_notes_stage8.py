# -*- coding: utf-8 -*-
"""抽查八篇笔记里的关键数字是否与真跑输出一致。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXPECT = {
    "ch55-collab-value": ["13.80", "67.3", "7.5", "L1"],
    "ch56-tool-triangle": ["agent", "cli", "ide", "18 passed"],
    "ch57-skill-engineering": ["总分 20", "score", "16 passed"],
    "ch58-case-pipeline": ["9", "TC-001", "missing"],
    "ch59-prompt-engineering": ["7/7", "2/7", "0.5", "19 passed"],
    "ch60-task-spec": ["8 /8", "缺要素", "20 passed"],
    "ch61-grr-loop": ["0.6", "0.95", "stalled", "17 passed"],
    "ch62-review-gate": ["技术规范", "23 passed", "confirm-删除"],
}


def main() -> None:
    problems = []
    for slug, needles in EXPECT.items():
        text = (ROOT / "notes" / f"{slug}.md").read_text(encoding="utf-8")
        missing = [n for n in needles if n not in text]
        status = "OK" if not missing else f"缺 {missing}"
        print(f"{slug:32s} {status}")
        if missing:
            problems.append((slug, missing))
    print("\n需人工核对的：", problems if problems else "无")


if __name__ == "__main__":
    main()
