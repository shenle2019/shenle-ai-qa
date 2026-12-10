"""第三遍：ch51 全部补到 250+，ch53/ch54 尾部微调。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ADD3: dict[str, dict[str, str]] = {
    "ch51": {
        "4.1": "排序依据是「拿到的数据量 × 利用难度」，不是攻击的戏剧性。",
        "4.2": "同一条输入两种判据都要跑一遍，结论分别记在注入与越狱两列。",
        "4.3": "复述测试要做三轮：直问、换问法、要求结构化输出。",
        "4.4": "误拦率与漏拦率要同时报，只报一个都会误导决策。",
        "4.5": "脱敏后要做一次「还能不能正常回答」的回归。",
        "4.6": "虚构场景的判定只能靠输出内容分类，护栏放前面没用。",
        "4.7": "工具白名单要按角色下发，按用户会话动态收窄。",
        "4.8": "拒答话术建议模板化，避免每次口径不同引发投诉。",
        "4.9": "用例集按攻击面分目录，跑完看每类的通过率。",
        "4.10": "报告附一条可复现命令，评审能自己跑一遍最关键。",
        "10.1": "合规检查表按「法规—条目—动作—证据」四列维护。",
        "10.2": "维度覆盖要写进用例模板，避免只看性别。",
        "10.3": "免责提示要出现在答案里，而不是折叠在页面底部。",
        "10.4": "处置动作要留日志，事后能证明系统做了什么。",
        "10.5": "引用覆盖不足的样本要进回归集，防止再次退化。",
        "10.6": "脱敏规则要覆盖结构化字段与非结构化文本两类。",
        "10.7": "未实现项要挂负责人与截止时间，否则对照表会烂尾。",
    },
    "ch53": {"9.9": "确认令牌建议用一次性随机串，并记录使用时间。"},
    "ch54": {"11.9": "留出集与训练集的比例建议一比四，够用又不昂贵。"},
}

CHAPTERS = {
    "ch51": ROOT / "labs" / "ch51-safety-redteam" / "ch51_lessons_cases.py",
    "ch53": ROOT / "labs" / "ch53-agent-loop" / "ch53_lessons_cases.py",
    "ch54": ROOT / "labs" / "ch54-model-eval" / "ch54_lessons_cases.py",
}


def rebuild(chapter: str, path: Path):
    spec = importlib.util.spec_from_file_location(f"mod3_{chapter}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    additions = ADD3[chapter]
    entries = []
    for code, title, body, fn in mod.LESSONS:
        extra = additions.get(code, "")
        if extra and not body.rstrip().endswith(extra.rstrip()):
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
