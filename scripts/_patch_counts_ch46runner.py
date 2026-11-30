# -*- coding: utf-8 -*-
"""ch46 增加 16 条 runner 测试后，把索引/首页里的数字改准，并重发技能页。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"

OLD_TOTAL, NEW_TOTAL = "719", "735"
OLD_PASS, NEW_PASS = "704", "720"


def patch(rel: str, pairs):
    path = SITE / rel
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert old in text, f"{rel} 找不到：{old[:60]!r}"
        text = text.replace(old, new, 1)
    path.write_text(text, encoding="utf-8")
    print("patched", rel)


# 1) 实操索引：ch46 那行 7 -> 23，合计 719 -> 735 / 704 -> 720
labs_index = SITE / "labs/index.md"
text = labs_index.read_text(encoding="utf-8")
line_pat = re.compile(r"(\|\s*46\s*\|[^\n]*?\|\s*)7(\s*\|)")
text_new, n = line_pat.subn(r"\g<1>23\g<2>", text)
assert n == 1, f"ch46 行匹配到 {n} 次"
labs_index.write_text(text_new, encoding="utf-8")
print("labs/index.md: ch46 7 -> 23")

patch(
    "labs/index.md",
    [
        (f"{OLD_TOTAL} 条测试", f"{NEW_TOTAL} 条测试"),
        (f"{OLD_PASS} 条离线全绿", f"{NEW_PASS} 条离线全绿"),
    ],
)

# 2) 首页
patch(
    "index.md",
    [
        (f"{OLD_TOTAL} 条 pytest 用例", f"{NEW_TOTAL} 条 pytest 用例"),
        (f"{OLD_PASS} 条离线", f"{NEW_PASS} 条离线"),
    ],
)

# 3) 第一章/总览里如果有 719 也一起换
for rel in ["index.md", "labs/index.md", "kb/rules.md"]:
    path = SITE / rel
    if not path.exists():
        continue
    text = path.read_text(encoding="utf-8")
    if OLD_TOTAL in text or OLD_PASS in text:
        text = text.replace(OLD_TOTAL, NEW_TOTAL).replace(OLD_PASS, NEW_PASS)
        path.write_text(text, encoding="utf-8")
        print("swept numbers in", rel)

print("done")
