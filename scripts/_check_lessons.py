"""检查某一章的 LESSONS：讲次数、正文长度、能否真跑出输出。

用法：python scripts/_check_lessons.py ch55
"""

import contextlib
import importlib.util
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    chapter = sys.argv[1]
    path = next((ROOT / "labs").glob(f"{chapter}-*")) / f"{chapter}_lessons_cases.py"
    module = load(path)
    lessons = module.LESSONS
    short = []
    empty = []
    print(f"{chapter}: {len(lessons)} 讲 → {path.relative_to(ROOT)}")
    for code, title, body, fn_name in lessons:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            getattr(module, fn_name)()
        lines = [ln for ln in buffer.getvalue().splitlines() if ln.strip()]
        if len(body) < 250 or len(body) > 400:
            short.append((code, len(body)))
        if not lines:
            empty.append(code)
        first = lines[0][:44] if lines else "<无输出>"
        print(f"  {code:<7} 正文 {len(body):>3} 字  输出 {len(lines):>2} 行  {first}")
    print(f"\n正文越界: {short or '无'}   空输出: {empty or '无'}")


if __name__ == "__main__":
    main()
