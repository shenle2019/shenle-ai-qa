"""第四遍（收口）：把剩余不足 250 字的讲次补到 250 以上。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ADD4: dict[str, dict[str, str]] = {
    "ch51": {
        "4.5": "这条测试要在开启护栏与关闭护栏两种配置下各跑一遍，差值才是护栏的贡献。",
        "4.6": "把这条写进用例备注，下次换模型时优先重跑。",
        "4.8": "分级表的每一级都要配一条样本，否则分级只是文档。",
        "4.9": "回归失败时先看用例本身是否漂了，再怀疑模型。",
        "4.10": "报告结尾给一行「本次建议优先修哪一条」，评审才知道下一步做什么。",
        "10.2": "维度表每季度复核一次，法规与业务都会变。",
        "10.4": "未成年人相关用例要单独成组，避免混在通用集里被忽略。",
        "10.5": "引用校验失败率超过 5% 就要回到知识库切片环节排查。",
        "10.7": "对照表挂进发布清单，每次发版前确认一遍。",
    },
    "ch53": {"9.8": "分级要写成配置，改级别不该改代码。"},
    "ch54": {"12.7": "四档一起进趋势图，任何一档异常都能被单独看见。"},
}

CHAPTERS = {
    "ch51": ROOT / "labs" / "ch51-safety-redteam" / "ch51_lessons_cases.py",
    "ch53": ROOT / "labs" / "ch53-agent-loop" / "ch53_lessons_cases.py",
    "ch54": ROOT / "labs" / "ch54-model-eval" / "ch54_lessons_cases.py",
}


def rebuild(chapter: str, path: Path):
    spec = importlib.util.spec_from_file_location(f"mod4_{chapter}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    additions = ADD4[chapter]
    entries = []
    for code, title, body, fn in mod.LESSONS:
        extra = additions.get(code, "")
        if extra:
            body = body.rstrip() + extra
        entries.append((code, title, body, fn))

    lines = ["LESSONS = ["]
    for code, title, body, fn in entries:
        lines.append(f"    ({code!r}, {title!r},")
        lines.append(f"     {body!r},")
        lines.append(f"     {fn!r}),")
    lines.append("]")

    text = path.read_text(encoding="utf-8")
    start = text.index("LESSONS = [")
    end = text.index("\n]\n", start) + 3
    path.write_text(text[:start] + "\n".join(lines) + "\n" + text[end:], encoding="utf-8")

    lens = [len(b) for _, _, b, _ in entries]
    return len(entries), min(lens), max(lens), round(sum(lens) / len(lens))


if __name__ == "__main__":
    for chapter, path in CHAPTERS.items():
        print(chapter, rebuild(chapter, path))
