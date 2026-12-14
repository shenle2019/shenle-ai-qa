"""定位 config.mts 中所有 sidebar key 位置。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
text = (ROOT / "site" / ".vitepress" / "config.mts").read_text(encoding="utf-8")
lines = text.splitlines()
for idx, line in enumerate(lines, 1):
    if "sidebar" in line or line.strip().startswith("'/") and line.rstrip().endswith(": ["):
        print(idx, line.strip())
