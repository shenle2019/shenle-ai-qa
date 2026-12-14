"""去掉重复讲次：my06 的「31 讲」、my07 的「32 讲」，让 45 讲各归一章。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes" / "mysql"

DROP = {"my06": ["31"], "my07": ["32"]}


def drop_section(text: str, num: str) -> tuple[str, int]:
    pattern = re.compile(rf"^## 第 {num} 讲.*?(?=^## |\Z)", flags=re.M | re.S)
    new, count = pattern.subn("", text)
    return new, count


def main() -> None:
    for stem, nums in DROP.items():
        path = NOTES / f"{stem}.md"
        text = path.read_text(encoding="utf-8")
        for num in nums:
            text, count = drop_section(text, num)
            print(f"{stem}: dropped 第 {num} 讲 sections={count}")
        text = re.sub(r"\n{3,}", "\n\n", text)
        path.write_text(text, encoding="utf-8")
        print(f"{stem}: now {len(text.splitlines())} lines")


if __name__ == "__main__":
    main()
