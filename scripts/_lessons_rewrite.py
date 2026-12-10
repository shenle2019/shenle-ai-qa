"""通用工具：给某章 LESSONS 的指定讲次追加正文，并重写源码里的 LESSONS 块。

用法（在脚本里）：
    from _lessons_rewrite import apply_extras
    apply_extras("ch55", {"1.1.2": "追加的一句……"})
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START = "# ---------------------------------------------------------------- 讲次数据"
END = "META = {"


def chapter_module(chapter: str) -> Path:
    return next((ROOT / "labs").glob(f"{chapter}-*")) / f"{chapter}_lessons_cases.py"


def load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def apply_extras(chapter: str, extras: dict[str, str]) -> None:
    path = chapter_module(chapter)
    module = load(path)
    lessons = []
    for code, title, body, fn_name in module.LESSONS:
        extra = extras.get(code, "")
        lessons.append((code, title, body.rstrip() + (" " + extra if extra else ""), fn_name))

    lines = ["LESSONS = ["]
    for code, title, body, fn_name in lessons:
        lines.append("    (" + json.dumps(code, ensure_ascii=False) + ", " + json.dumps(title, ensure_ascii=False) + ",")
        lines.append("     " + json.dumps(body, ensure_ascii=False) + ",")
        lines.append("     " + json.dumps(fn_name, ensure_ascii=False) + "),")
    lines.append("]")
    block = "\n".join(lines)

    text = path.read_text(encoding="utf-8")
    start = text.index(START) + len(START) + 1
    end = text.index(END, start)
    path.write_text(text[:start] + "\n" + block + "\n\n" + text[end:], encoding="utf-8")
    print(f"{chapter}: LESSONS 重写完成，{len(lessons)} 讲；追加 {len(extras)} 讲")
