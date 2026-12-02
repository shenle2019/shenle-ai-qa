"""检查 ch46 里三处技能数字是否还矛盾，以及是否有小写 skill.md。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTE = ROOT / "notes" / "ch46-toolchain.md"
SKILLS = ROOT / ".claude" / "skills"


def main() -> None:
    text = NOTE.read_text(encoding="utf-8")
    print("== ch46 里出现的技能数量说法 ==")
    for m in re.finditer(r"\d+\s*个技能|技能[^\n]{0,12}?\d+\s*个|EXPECTED_SKILLS", text):
        s = max(0, m.start() - 60)
        print("  ", text[s : m.end() + 60].replace("\n", " "))

    dirs = sorted(p.name for p in SKILLS.iterdir() if p.is_dir())
    print("== .claude/skills ==", len(dirs), "个目录")
    lower = sorted(str(p.relative_to(ROOT)) for p in SKILLS.glob("*/skill.md"))
    print("小写 skill.md:", lower or "无")
    missing_upper = [d for d in dirs if not (SKILLS / d / "SKILL.md").exists()]
    print("缺 SKILL.md 的目录:", missing_upper or "无")


if __name__ == "__main__":
    main()
