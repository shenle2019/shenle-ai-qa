"""把第六章七行条数与全站合计同步到实际值（本轮 lab 重写后）。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABS = ROOT / "site" / "labs" / "index.md"
HOME = ROOT / "site" / "index.md"

STAGE6_ROWS = [
    ("40", "22"),
    ("41", "14"),
    ("42", "12"),
    ("43", "12"),
    ("44", "10"),
    ("45", "11"),
    ("46", "23"),
]

TOTAL_OLD = "735"
TOTAL_NEW = "783"
OFFLINE_OLD = "720"
OFFLINE_NEW = "768"


def fix_stage6_rows(text: str) -> str:
    lines = text.splitlines()
    in_stage6 = False
    out = []
    for line in lines:
        if line.startswith("## 第六阶段"):
            in_stage6 = True
            out.append(line)
            continue
        if in_stage6 and line.startswith("## "):
            in_stage6 = False
        if in_stage6 and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and cells[0] in {n for n, _ in STAGE6_ROWS} and len(cells) >= 4:
                counts = dict(STAGE6_ROWS)
                new_line = "| " + " | ".join(cells[:-1] + [counts[cells[0]]]) + " |"
                if new_line != line:
                    out.append(new_line)
                    continue
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def main() -> None:
    for path in (LABS, HOME):
        text = path.read_text(encoding="utf-8")
        before = text
        text = text.replace(f"**{TOTAL_OLD} 条测试**", f"**{TOTAL_NEW} 条测试**")
        text = text.replace(f"{TOTAL_OLD} 条 pytest 用例", f"{TOTAL_NEW} 条 pytest 用例")
        text = text.replace(f"（{OFFLINE_OLD} 条离线全绿", f"（{OFFLINE_NEW} 条离线全绿")
        text = text.replace(f"{OFFLINE_OLD} 条离线全绿", f"{OFFLINE_NEW} 条离线全绿")
        if path is LABS:
            text = fix_stage6_rows(text)
        changed = text != before
        path.write_text(text, encoding="utf-8")
        print(f"{path.name}: {'updated' if changed else 'unchanged'}")

    # 校验第六章七行
    text = LABS.read_text(encoding="utf-8")
    start = text.find("## 第六阶段")
    end = text.find("## 第七阶段", start)
    block = text[start:end]
    for num, want in STAGE6_ROWS:
        hit = [ln for ln in block.splitlines() if ln.startswith(f"| {num} |")]
        print(num, "->", hit[0] if hit else "MISSING", "want", want)


if __name__ == "__main__":
    main()
