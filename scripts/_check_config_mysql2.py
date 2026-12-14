"""简单直接核对：chapters 段内无 MySQL，labs 段含八阶段，mysql 段含 8 条链接，导航有入口。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
text = (ROOT / "site" / ".vitepress" / "config.mts").read_text(encoding="utf-8")

i_ch = text.index("'/chapters/': [")
i_lab = text.index("'/labs/': [")
i_my = text.index("'/mysql/': [")
i_kb = text.index("'/kb/': [")

print("chapters段有MySQL:", "MySQL 实战" in text[i_ch:i_lab])
print("labs段阶段数:", len(re.findall(r"第[一二三四五六七八]阶段", text[i_lab:i_my])))
print("mysql段链接数:", len(re.findall(r"link: '/mysql/", text[i_my:i_kb])))
print("导航有mysql:", "{ text: 'MySQL 45 讲', link: '/mysql/' }" in text[:i_ch])
