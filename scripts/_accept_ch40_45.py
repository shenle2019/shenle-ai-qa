"""目标验收：一次性核对 ch40–ch45 重写的全部交付项。"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECTIONS = [
    "知识地图",
    "核心概念",
    "设计取舍",
    "契约",
    "常见坑",
    "Skill 封装",
    "本章实操",
    "自测问答",
    "延伸知识",
]
CHAPTERS = [
    "ch40-platform",
    "ch41-config",
    "ch42-assets",
    "ch43-executor",
    "ch44-plans",
    "ch45-report",
]


def check_notes() -> None:
    for name in CHAPTERS:
        text = (ROOT / "notes" / f"{name}.md").read_text(encoding="utf-8")
        heads = re.findall(r"^##\s+(.+)$", text, re.M)
        missing = [s for s in SECTIONS if not any(s in h for h in heads)]
        lines = len(text.splitlines())
        print(f"{name:16s} lines={lines:3d} h2={len(heads):2d} missing={missing or '-'}")


def check_kit() -> None:
    kit = ROOT / "labs" / "_shared" / "platform_kit"
    mods = sorted(p.name for p in kit.glob("*.py"))
    print("platform_kit:", mods)
    e2e = ROOT / "labs" / "ch40-45-e2e" / "test_e2e.py"
    print("e2e exists:", e2e.exists())


def check_skill() -> None:
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "_score_skills.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=ROOT,
    ).stdout
    for line in out.splitlines():
        if "shenle-platform-kit" in line or line.startswith("below108"):
            print(line.strip())


def check_audit() -> None:
    doc = ROOT / "docs" / "audit-ch40-45-2026-12-02.md"
    print("audit doc:", doc.exists(), doc.stat().st_size if doc.exists() else 0, "bytes")


def check_ch46() -> None:
    note = (ROOT / "notes" / "ch46-toolchain.md").read_text(encoding="utf-8")
    print("ch46 22 个技能:", note.count("22 个技能"), "| 残留 10 个技能:", note.count("10 个技能"))
    lower = subprocess.run(
        ["git", "ls-files", ".claude/skills/*/skill.md"], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    print("小写 skill.md 在版本库中:", lower or "无")


def check_playground() -> None:
    play = (ROOT / "site" / "labs" / "playground.md").read_text(encoding="utf-8")
    print("playground 段数:", len(re.findall(r"^## \d+\.", play, re.M)), "| 块数:", play.count("<Playground"))


def check_counts() -> None:
    labs = (ROOT / "site" / "labs" / "index.md").read_text(encoding="utf-8")
    home = (ROOT / "site" / "index.md").read_text(encoding="utf-8")
    print("labs 783:", "783 条测试" in labs, "| home 783:", "783 条 pytest" in home)


if __name__ == "__main__":
    check_notes()
    check_kit()
    check_skill()
    check_audit()
    check_ch46()
    check_playground()
    check_counts()
