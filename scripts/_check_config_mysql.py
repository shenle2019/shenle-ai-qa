"""核对 config.mts：导航有 MySQL、/chapters/ 里没有 MySQL 分组、/labs/ 八阶段齐全。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
text = (ROOT / "site" / ".vitepress" / "config.mts").read_text(encoding="utf-8")

head, _, tail = text.partition("sidebar: {")
print("nav link:", "{ text: 'MySQL 45 讲', link: '/mysql/' }" in head)


def key_block(key: str) -> str:
    start = tail.index(key)
    nxt = [tail.index(k, start + 1) for k in ("'/chapters/'", "'/labs/'", "'/mysql/'", "'/kb/'", "'/platform/'", "'/skills/'") if tail.find(k, start + 1) != -1]
    end = min(nxt) if nxt else len(tail)
    return tail[start:end]


chapters = key_block("'/chapters/'")
labs = key_block("'/labs/'")
mysql = key_block("'/mysql/'")
print("chapters has MySQL:", "MySQL 实战" in chapters)
print("labs stages:", len(re.findall(r"第[一二三四五六七八]阶段", labs)))
print("mysql items:", len(re.findall(r"link: '/mysql/", mysql)))
