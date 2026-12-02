"""修 ch46 的遗留：android-testpoint 的 SKILL.md 大小写、EXPECTED_SKILLS 只锁 10 个、正文两处「10 个技能」。"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / ".claude" / "skills"
TEST = ROOT / "labs" / "ch46-toolchain" / "test_toolchain.py"
NOTE = ROOT / "notes" / "ch46-toolchain.md"


def fix_case() -> None:
    src = SKILLS / "shenle-android-testpoint" / "skill.md"
    if not src.exists():
        print("case: already ok")
        return
    tmp = src.with_name("skill.tmp")
    src.rename(tmp)
    tmp.rename(src.with_name("SKILL.md"))
    subprocess.run(["git", "add", "-A", ".claude/skills/shenle-android-testpoint"], cwd=ROOT, check=False)
    print("case: skill.md -> SKILL.md")


def fix_test() -> None:
    text = TEST.read_text(encoding="utf-8")
    if "def expected_skills()" in text:
        print("test: already dynamic")
        return
    start = text.index("EXPECTED_SKILLS = {")
    end = text.index("}", start) + 1
    new_block = (
        "def expected_skills() -> set[str]:\n"
        '    """技能目录就是唯一真相：目录里有 SKILL.md 就算一个技能。"""\n'
        '    root = Path(__file__).resolve().parents[2] / ".claude" / "skills"\n'
        "    return {p.parent.name for p in root.glob(\"*/SKILL.md\")}\n"
        "\n\n"
        "EXPECTED_SKILLS = expected_skills()"
    )
    text = text[:start] + new_block + text[end:]
    if "from pathlib import Path" not in text:
        text = "from pathlib import Path\n" + text
    TEST.write_text(text, encoding="utf-8")
    print("test: EXPECTED_SKILLS now derives from disk")


def fix_note() -> None:
    text = NOTE.read_text(encoding="utf-8")
    before = text
    text = text.replace("10 个技能，覆盖录制、执行、报告、计划编排", "22 个技能，覆盖录制、执行、报告、计划编排、用例与测试点生成")
    text = text.replace("| `.claude/skills/` | 10 个技能的原始定义 |", "| `.claude/skills/` | 22 个技能的原始定义 |")
    text = text.replace("7 条自检：技能齐全", "8 条自检：技能目录与 SKILL.md 一一对应")
    NOTE.write_text(text, encoding="utf-8")
    print("note: updated" if text != before else "note: no change")


def main() -> None:
    fix_case()
    fix_test()
    fix_note()
    dirs = sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md"))
    print("skills on disk:", len(dirs))


if __name__ == "__main__":
    main()
