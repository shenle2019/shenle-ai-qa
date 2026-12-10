"""刷新 index.md 与 labs/index.md 里第八阶段（55–64）的行与首页数字（修正版）。"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ROWS = {
    "55": ("从手工作坊到 AI 工厂", "痛点量化、ROI 回本轮次、缺陷逃逸率、四层能力取最短本"),
    "56": ("工具三角", "任务形状选工具、IDE/CLI/Agent 分工、破坏性动作拦截"),
    "57": ("命令行工具链", "终端基础、CLI 安装与配置、四组常用命令、记忆工具"),
    "58": ("AI 用例生成流水线", "需求拆功能点、三件套测试点、用例编号、覆盖率缺口"),
    "59": ("AI 生成测试用例", "小需求直出、大需求拆分、Web 录制补定位、接口契约与录制"),
    "60": ("提示词工程", "四段结构、四策略、四技巧、回归集与稳定性"),
    "61": ("Task Spec", "七要素、五类致命缺陷、协同链路、六类模板"),
    "62": ("规则文件与 GRR", "八写、十二原则、三种协作模式、终止条件、四象限"),
    "63": ("三层审核门禁", "三层各问什么、退回重入、两道防线、越权交接"),
    "64": ("上下文与工程化", "上下文分层、多 Agent 边界、五层能力全景、测试脚手架"),
}


def lab_dir(chapter: str) -> str | None:
    for path in sorted((ROOT / "labs").glob(f"ch{chapter}-*")):
        if path.is_dir():
            return path.name
    return None


def lesson_count(chapter: str, directory: str) -> int:
    best = 0
    for path in (ROOT / "labs" / directory).glob("ch*.py"):
        if path.name.startswith("test_"):
            continue
        text = path.read_text(encoding="utf-8")
        best = max(best, text.count("@lesson("))
    return best


def test_count(directory: str) -> int:
    out = subprocess.run(
        [sys.executable, "-m", "pytest", f"labs/{directory}", "-q", "--collect-only"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    ).stdout
    match = re.search(r"(\d+) tests? collected", out)
    return int(match.group(1)) if match else 0


def main() -> None:
    rows_index, rows_labs = [], []
    total_tests = 0
    total_lessons = 0
    for chapter, (theme, cover) in ROWS.items():
        directory = lab_dir(chapter)
        if not directory:
            print("!! no lab dir for", chapter)
            continue
        tests = test_count(directory)
        lessons = lesson_count(chapter, directory)
        total_tests += tests
        total_lessons += lessons
        rows_index.append(f"| {chapter} | [{theme}](/chapters/ch{chapter}) | {cover} |")
        rows_labs.append(f"| {chapter} | `labs/{directory}` | {cover} | {tests} |")
        print(chapter, directory, "lessons", lessons, "tests", tests)

    index = ROOT / "site" / "index.md"
    text = index.read_text(encoding="utf-8")
    for chapter, line in zip(ROWS, rows_index):
        text = re.sub(rf"^\| {chapter} \|.*$", line, text, count=1, flags=re.M)
    index.write_text(text, encoding="utf-8")

    labs = ROOT / "site" / "labs" / "index.md"
    ltext = labs.read_text(encoding="utf-8")
    for chapter, line in zip(ROWS, rows_labs):
        ltext = re.sub(rf"^\| {chapter} \|.*$", line, ltext, count=1, flags=re.M)
    labs.write_text(ltext, encoding="utf-8")

    print("stage8 lessons", total_lessons, "tests", total_tests)


if __name__ == "__main__":
    main()
