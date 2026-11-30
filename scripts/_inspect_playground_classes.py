# -*- coding: utf-8 -*-
"""看 Playground.vue 里的 class 名与按钮结构，供线上脚本定位。"""

import re
from pathlib import Path

text = (Path(__file__).resolve().parent.parent / "site" / ".vitepress" / "theme" / "components" / "Playground.vue").read_text(
    encoding="utf-8"
)
print("classes:", sorted(set(re.findall(r'"([a-z-]*pg-[a-z-]*)"', text))))
print("buttons:")
for m in re.finditer(r"<button[^>]*>", text):
    print("  ", m.group(0))
print("data-state:", "data-state" in text)
print("run handler:", re.findall(r'@click="([^"]+)"', text))
