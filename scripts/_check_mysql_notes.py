"""MySQL 专栏验收：每讲行数、全文行数、禁词、代码围栏配平、来源行。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes" / "mysql"

QUOTA = 90
BANNED = ("已实测", "已跑通", "直播回顾", "心路历程", "labs/mysql")


def main() -> None:
    total = 0
    ok = True
    for path in sorted(NOTES.glob("my*.md")):
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        total += len(lines)
        sections = re.split(r"^## ", text, flags=re.M)[1:]
        per = []
        for sec in sections:
            title = sec.splitlines()[0].strip()
            per.append((title, len(sec.splitlines()) + 1))
        fences = text.count("```")
        banned = [w for w in BANNED if w in text]
        lectures = [(t, n) for t, n in per if t.startswith("第 ")]
        short = [(t, n) for t, n in lectures if n < QUOTA]
        print(f"{path.name}: total={len(lines)} sections={len(per)} fences_even={fences % 2 == 0}")
        for title, count in per:
            flag = "" if (not title.startswith("第 ") or count >= QUOTA) else "  <90!"
            print(f"   {count:>4}  {title[:52]}{flag}")
        if short:
            ok = False
            print("   !! 不足 90 行的讲:", short)
        if banned:
            ok = False
            print("   !! 禁词:", banned)
        if fences % 2:
            ok = False
            print("   !! 代码围栏不成对")
    print("-----")
    print("全书行数:", total, "（目标 ≥4000）", "OK" if total >= 4000 else "不足")
    print("整体:", "PASS" if ok and total >= 4000 else "FAIL")


if __name__ == "__main__":
    main()
