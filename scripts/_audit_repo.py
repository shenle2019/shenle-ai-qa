"""按 AGENTS.md 的规则做一次机械审计，把「需要修改的内容」量化出来。

只读，不改任何文件。输出一份可直接贴进汇报的表。
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")

REQUIRED_SECTIONS = ("本章实操", "自测", "附：自测答案", "学生常问", "面试题", "延伸知识")
COUNT_RE = re.compile(r"(\d+)\s*条")


def run(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def pytest_total() -> tuple[int, int]:
    code, out = run([PY, "-m", "pytest", "labs", "-q"])
    passed = re.search(r"(\d+) passed", out)
    skipped = re.search(r"(\d+) skipped", out)
    return (int(passed.group(1)) if passed else -1, int(skipped.group(1)) if skipped else 0)


def labs_dirs() -> list[Path]:
    return sorted(d for d in (ROOT / "labs").iterdir() if d.is_dir() and d.name.startswith("ch"))


def lesson_count(lab: Path) -> int:
    """讲次数：优先数 LESSONS 里的 ('0xxx' 字面量，退化成 @lesson( 计数。"""
    files = list(lab.glob("*_lessons_cases.py")) + list(lab.glob("ch*_cases.py"))
    if not files:
        return 0
    text = files[0].read_text(encoding="utf-8", errors="ignore")
    literal = len(re.findall(r'\(\s*"0\d{3}"', text))
    decorated = len(re.findall(r"@lesson\(", text))
    return max(literal, decorated)


def note_lines() -> dict[str, int]:
    return {
        path.stem.split("-")[0].upper(): len(path.read_text(encoding="utf-8").splitlines())
        for path in sorted((ROOT / "notes").glob("*.md"))
    }


def chapter_pages() -> dict[str, str]:
    pages = {}
    for path in sorted((ROOT / "site" / "chapters").glob("ch*.md")):
        text = path.read_text(encoding="utf-8")
        title = re.search(r"^title:\s*(.+)$", text, flags=re.M)
        pages[path.stem.upper()] = title.group(1).strip() if title else ""
    return pages


def index_numbers() -> dict[str, int | None]:
    """首页与实操总览里写的用例/实操数。"""
    out = {}
    home = (ROOT / "site" / "index.md").read_text(encoding="utf-8")
    labs = (ROOT / "site" / "labs" / "index.md").read_text(encoding="utf-8")
    m = re.search(r"(\d+)\s*条\s*pytest", home) or re.search(r"(\d+)\s*条", home)
    out["home_cases"] = int(m.group(1)) if m else None
    m2 = re.search(r"(\d+)\s*个实操", home)
    out["home_labs"] = int(m2.group(1)) if m2 else None
    m3 = re.search(r"合计\s*(\d+)\s*条", labs)
    out["labs_total"] = int(m3.group(1)) if m3 else None
    return out


def main() -> None:
    report: list[str] = []
    sys.stdout.reconfigure(encoding="utf-8")

    dirs = labs_dirs()
    total, skipped = pytest_total()
    notes = note_lines()

    report.append("## 机械审计结果\n")
    report.append(f"- labs 章目录：{len(dirs)} 个；pytest：{total} passed / {skipped} skipped；合计 {total + skipped}")
    nums = index_numbers()
    report.append(
        f"- 首页写的用例数：{nums['home_cases']}，实操数：{nums['home_labs']}；实操总览合计：{nums['labs_total']}"
    )

    # 1) 测试数 vs 首页数字
    if nums["home_cases"] and nums["home_cases"] != total + skipped:
        report.append(f"  - ⚠️ 首页用例数 {nums['home_cases']} ≠ 实际 {total + skipped}")
    if nums["home_labs"] and nums["home_labs"] != len(dirs):
        report.append(f"  - ⚠️ 首页实操数 {nums['home_labs']} ≠ 实际 {len(dirs)}")
    if nums["labs_total"] and nums["labs_total"] != total + skipped:
        report.append(f"  - ⚠️ 实操总览合计 {nums['labs_total']} ≠ 实际 {total + skipped}")

    # 2) 讲次数与笔记行数缺口
    report.append("\n### 讲次数 / 笔记行数\n")
    report.append("| 章 | 讲次 | 笔记行数 |")
    report.append("| --- | --- | --- |")
    short_notes = []
    zero_lessons = []
    for d in dirs:
        code = d.name.upper().split("-")[0]
        n = lesson_count(d)
        lines = notes.get(code, 0)
        report.append(f"| {code} | {n} | {lines} |")
        if lines and lines < 150:
            short_notes.append(f"{code}({lines} 行)")
        if n == 0 and lines > 0:
            zero_lessons.append(code)
    if short_notes:
        report.append(f"\n- ⚠️ 笔记偏短（<150 行）：{', '.join(short_notes)}")
    if zero_lessons:
        report.append(f"- ⚠️ 统计脚本数不到讲次：{', '.join(zero_lessons)}")

    # 3) 笔记必备小节
    report.append("\n### 笔记结构\n")
    missing = []
    for path in sorted((ROOT / "notes").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        lack = [s for s in REQUIRED_SECTIONS if s not in text]
        if lack:
            missing.append(f"{path.stem}: 缺 {'、'.join(lack)}")
    report.append(f"- 缺必备小节的笔记：{len(missing)}")
    for item in missing[:8]:
        report.append(f"  - {item}")

    # 4) 章节页 title
    report.append("\n### 章节页标题\n")
    pages = chapter_pages()
    no_title = [k for k, v in pages.items() if not v]
    report.append(f"- 章节页 {len(pages)} 个；缺 title 的 {len(no_title)} 个")

    # 5) 脚本卫生
    prefix_scripts = list((ROOT / "scripts").glob("*.py"))
    one_off = [p for p in prefix_scripts if p.name.startswith("_") and not p.name.startswith("_check_")]
    report.append("\n### 脚本卫生\n")
    report.append(f"- scripts/*.py 共 {len(prefix_scripts)} 个；一次性脚本（_ 前缀、非 _check_）{len(one_off)} 个")

    # 6) CI
    workflows = list((ROOT / ".github" / "workflows").glob("*.yml")) if (ROOT / ".github").exists() else []
    report.append(f"- GitHub Actions 工作流：{len(workflows)} 个")

    # 7) README 进度
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    readme_nums = COUNT_RE.findall(readme)
    report.append(f"- README 里出现的「N 条」：{readme_nums[:6]}")

    text = "\n".join(report)
    out = ROOT / "docs" / "_audit-report.md"
    out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
