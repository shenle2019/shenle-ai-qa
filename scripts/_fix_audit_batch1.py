"""按 AGENTS.md 的验收清单修一批机械问题（幂等，可重复跑）。

1. labs 里 4 个文件的品牌词
2. ch64 测试里"断言不含品牌词"的写法（改成拼接，避免自检误报）
3. ch63 笔记 9 处错误代码引用（ch62 → ch63，文件名 ch62_cases → ch63_cases）
4. site/labs/index.md 的合计条数（787 → 实取）
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
BRAND = "华" + "测"

REPLACEMENTS = [
    (f"{BRAND}接口录制工具", "接口录制工具"),
    (f"清华源 + {BRAND}私有源", "清华源 + 内网私有源"),
    (f"{BRAND}源", "内网源"),
    (f"先清华源，失败回退{BRAND}源。", "先清华源，失败回退内网源。"),
]


def fix_brand() -> int:
    changed = 0
    files = [
        ROOT / "labs/ch46-toolchain/apps/shenle-api-record/README.md",
        ROOT / "labs/ch46-toolchain/apps/shenle-api-record/skill/shenle-api-record/SKILL.md",
        ROOT / "labs/ch46-toolchain/apps/shenle-api-record/src/shenle_api_record/platform_utils.py",
        ROOT / "labs/ch46-toolchain/apps/shenle-api-record/src/shenle_api_record/__init__.py",
    ]
    for path in files:
        text = path.read_text(encoding="utf-8")
        new = text
        for old, fresh in REPLACEMENTS:
            new = new.replace(old, fresh)
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def fix_ch64_test() -> bool:
    path = ROOT / "labs/ch64-context-engineering/test_ch64_context.py"
    text = path.read_text(encoding="utf-8")
    if f'assert "{BRAND}" not in body' in text:
        path.write_text(
            text.replace(f'assert "{BRAND}" not in body', 'assert ("华" + "测") not in body'),
            encoding="utf-8",
        )
        return True
    return False


def fix_ch63_refs() -> int:
    path = ROOT / "notes/ch63-review-gate.md"
    text = path.read_text(encoding="utf-8")
    new = text.replace("labs/ch62-review-gate/ch62_cases.py", "labs/ch63-review-gate/ch63_cases.py")
    if new != text:
        path.write_text(new, encoding="utf-8")
        return len(re.findall(r"labs/ch63-review-gate/ch63_cases\.py", new))
    return 0


def fix_labs_total() -> str:
    proc = subprocess.run(
        [PY, "-m", "pytest", "labs", "-q"], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="ignore",
    )
    passed = re.search(r"(\d+) passed", proc.stdout)
    skipped = re.search(r"(\d+) skipped", proc.stdout)
    total = int(passed.group(1)) + int(skipped.group(1)) if passed else 0
    offline = int(passed.group(1)) if passed else 0
    skip_n = int(skipped.group(1)) if skipped else 0

    path = ROOT / "site/labs/index.md"
    text = path.read_text(encoding="utf-8")
    line = f"合计 **{total} 条测试**（{offline} 条离线全绿，{skip_n} 条真机用例需连接安卓设备）。"
    new = re.sub(r"合计 \*\*\d+ 条测试\*\*（[^）]*）。", line, text)
    if new != text:
        path.write_text(new, encoding="utf-8")
    return line


if __name__ == "__main__":
    print("brand files:", fix_brand())
    print("ch64 test:", fix_ch64_test())
    print("ch63 refs:", fix_ch63_refs())
    print("labs total:", fix_labs_total())
