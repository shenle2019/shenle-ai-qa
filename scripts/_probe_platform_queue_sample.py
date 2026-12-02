"""把 samples.ts 里的 platformQueue 抽出来在本机跑，看第 12 块为什么 error。"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "site" / ".vitepress" / "theme" / "samples.ts"


def extract(name: str) -> str:
    text = SAMPLES.read_text(encoding="utf-8")
    m = re.search(rf"export const {name} = (`.*?`);", text, re.S)
    if not m:
        raise SystemExit(f"没找到 {name}")
    raw = m.group(1)[1:-1]
    return raw.encode().decode("unicode_escape").encode("latin-1", "ignore").decode("utf-8", "ignore")


def main() -> None:
    code = extract("platformQueue")
    print("---- 代码 ----")
    print(code)
    print("---- 运行 ----")
    proc = subprocess.run([sys.executable, "-"], input=code, text=True, capture_output=True)
    print("rc =", proc.returncode)
    print(proc.stdout)
    print(proc.stderr[-3000:])


if __name__ == "__main__":
    main()
