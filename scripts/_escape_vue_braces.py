"""把笔记/知识库页里含 {{ }} 的行内代码改成 <code v-pre>，避免 Vue 当成插值。

用法：python scripts/_escape_vue_braces.py [--fix]
不加 --fix 只报告。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = sorted((ROOT / "notes").glob("*.md")) + sorted((ROOT / "site" / "kb").rglob("*.md"))
SPAN = re.compile(r"`([^`\n]*\{\{[^`\n]*)`")


def scan(path: Path) -> list[tuple[int, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    in_fence = False
    hits = []
    for i, line in enumerate(lines, 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if "{{" in line:
            hits.append((i, line))
    return hits


def fix(path: Path) -> int:
    text = path.read_text(encoding="utf-8")
    out_lines = []
    in_fence = False
    changed = 0
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if not in_fence and "{{" in line:
            new = SPAN.sub(lambda m: f"<code v-pre>{m.group(1)}</code>", line)
            # 行内代码之外的 {{ 仍有风险：整行兜底成 v-pre 行内包裹
            if "{{" in new:
                new = re.sub(r"(\{\{[^{}]*\}\})", r"<span v-pre>\1</span>", new)
            if new != line:
                changed += 1
            out_lines.append(new)
            continue
        out_lines.append(line)
    if changed:
        path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return changed


def main() -> None:
    do_fix = "--fix" in sys.argv
    total = 0
    for path in TARGETS:
        hits = scan(path)
        if not hits:
            continue
        total += len(hits)
        print(f"{path.relative_to(ROOT)}: {len(hits)} 行含 {{{{")
        if do_fix:
            print(f"  -> 改写 {fix(path)} 行")
    print(f"合计 {total} 行")


if __name__ == "__main__":
    main()
