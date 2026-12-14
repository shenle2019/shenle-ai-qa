"""打印 config.mts 里 '/labs/' 侧栏块，供核对第七/八阶段是否缺失。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
text = (ROOT / "site" / ".vitepress" / "config.mts").read_text(encoding="utf-8")
start = text.find("'/labs/'")
print(text[start : start + 1800])
