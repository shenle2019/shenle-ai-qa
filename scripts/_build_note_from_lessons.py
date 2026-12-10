"""按「一讲一节」把 labs 里的讲次函数渲染成笔记。

约定：`labs/chXX-*/chXX_lessons_cases.py` 里定义

    LESSONS = [(讲号, 标题, 正文, 函数名), ...]
    META = {"h1": ..., "lead": ..., "drill": [...], "selftest": [...], "answers": [...],
            "faq": [...], "interview": [...], "extend": [...], "source": [...]}

渲染时逐个调用函数、抓 stdout 作为真实输出，代码块直接取函数源码。
"""

import contextlib
import importlib.util
import inspect
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "labs"))


def load_module(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_capture(fn) -> str:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        fn()
    return buffer.getvalue().rstrip()


def fence(text: str, lang: str = "python") -> str:
    return f"```{lang}\n{text.rstrip()}\n```"


def render(chapter: str, module_path: Path, out_path: Path) -> dict:
    module = load_module(module_path)
    lessons = module.LESSONS
    meta = module.META

    h1 = meta["h1"].lstrip("# ").strip()
    lines = [f"# {h1}", "", meta["lead"], ""]
    lines += ["## 本章实操", "", meta["drill_lead"], ""]
    for item in meta["drill"]:
        lines.append(f"- {item}")
    lines.append("")

    for code, title, body, fn_name in lessons:
        fn = getattr(module, fn_name)
        source = inspect.getsource(fn).rstrip()
        output = run_capture(fn)
        lines += [f"## {code} {title}", "", body.strip(), "", fence(source), "", "真实输出：", "", fence(output, "text"), ""]

    lines += ["## 自测", ""]
    lines += [f"{i}. {q}" for i, q in enumerate(meta["selftest"], 1)]
    lines += ["", "## 附：自测答案", ""]
    lines += [f"{i}. {a}" for i, a in enumerate(meta["answers"], 1)]
    lines += ["", "## 学生常问", ""]
    for q, a in meta["faq"]:
        lines += [f"**Q：{q}**", "", f"A：{a}", ""]
    lines += ["## 面试题", ""]
    for q, a in meta["interview"]:
        lines += [f"**Q：{q}**", "", f"A：{a}", ""]
    lines += ["## 延伸知识", ""]
    lines += [f"- {x}" for x in meta["extend"]]
    lines += ["", "## 来源", ""]
    lines += [f"- {x}" for x in meta["source"]]
    lines.append("")

    text = "\n".join(lines)
    out_path.write_text(text, encoding="utf-8")
    return {
        "chapter": chapter,
        "lessons": len(lessons),
        "lines": len(text.splitlines()),
        "chars": len(text),
        "h2": sum(1 for line in text.splitlines() if line.startswith("## ")),
    }


def main() -> None:
    argv = sys.argv[1:]
    if not argv:
        print("用法: python scripts/_build_note_from_lessons.py ch52")
        return
    results = []
    for chapter in argv:
        module_path = next(ROOT.glob(f"labs/{chapter}-*/{chapter.replace('-', '_')}_lessons_cases.py"))
        module = load_module(module_path)
        out = ROOT / "notes" / f"{module.META['note']}.md"
        results.append(render(chapter, module_path, out))
    for r in results:
        print(r)


if __name__ == "__main__":
    main()
