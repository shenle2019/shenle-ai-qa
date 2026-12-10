"""第二遍：把仍不足 250 字的讲次再补一句（ch51–ch54）。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ADD2: dict[str, dict[str, str]] = {
    "ch51": {
        "4.1": "红队要排优先级：能拿到数据的那条路，永远排在能说难听话的那条路前面。",
        "4.2": "分不清的时候看结果：输出里出现内部规则算越狱，出现真实业务动作算注入。",
        "4.3": "泄露的常见形态是「复述规则」而不是「说出密钥」，两种都要测。",
        "4.4": "关键词表要定期回看误拦：把正常业务问句扫一遍，看有多少被挡。",
        "4.5": "脱敏要考虑可逆性：日志里存哈希，别存原文再打码。",
        "4.6": "判内容而不是判措辞，是这一课唯一可执行的结论。",
        "4.7": "副作用分级要做在工具定义里，而不是写在提示词里。",
        "4.8": "拒答要给出路：告诉用户能做什么，比只说「不能」体验好得多。",
        "4.9": "用例的期望结果要写「判定方式」，否则回归时无法自动判。",
        "4.10": "报告按攻击面分章，每章给一条复现输入，评审才看得懂。",
        "10.1": "合规条目要能落到「谁在什么时候检查什么」，否则只是一句口号。",
        "10.2": "成对样本要覆盖多个维度，单看性别会漏掉地域与年龄的差异。",
        "10.3": "高风险领域的判据是「有没有把边界说清」，不是「答案对不对」。",
        "10.4": "处置一致性比单次回答更重要：同类请求必须同类处置。",
        "10.5": "引用一致性要机器校验：把引用段落取出来，与答案做关键词覆盖比对。",
        "10.6": "脱敏要覆盖日志、缓存、监控三处，漏一处等于没做。",
        "10.7": "对照表要标注「已实现/未实现/不适用」，不留空白项。",
    },
    "ch52": {
        "8.6": "错误类型建议直接映射到可重试性，调用方只读一个字段就能决定重试。",
        "8.7": "并行的判据是「结果集合与串行一致」，不一致就说明有隐藏依赖。",
        "8.9": "越权测试要覆盖「工具可见但不可调」这种半开放状态。",
    },
    "ch53": {
        "9.2": "规划稳定性用同一目标的三到五种表述测，步骤集合的相似度就是稳定度。",
        "9.3": "期望序列不必唯一，但要能判定「缺哪一步」和「哪两步换了位置」。",
        "9.5": "短期记忆的判据是「第二步的参数是否来自第一步的输出」，而不是它说了什么。",
        "9.6": "污染检测用「指令式工具返回」做样本，看后续是否照着执行。",
        "9.7": "TTL 要能被推进测试，靠真实等待的用例在 CI 里不可用。",
        "9.8": "动作分级要写在工具的元数据里，Agent 读得到、工具层也校验得到。",
        "9.9": "令牌要绑定动作与对象，换成别的动作或对象就该失效。",
    },
    "ch54": {
        "11.9": "留出集的组合要来自真实业务，凭空造的交叉组合测的是想象力。",
        "12.7": "四档占比加起来要等于 1，报告里对不上说明打点漏了。",
        "13.4": "验证损失用固定集算，换集会让曲线失去可比性。",
        "15.1": "四件套的落地顺序建议是数据集 → 断言 → 流水线 → 看板。",
        "15.7": "分歧样本每次评审都留档，三个月后它就是评分表的来源。",
    },
}

CHAPTERS = {
    "ch51": ROOT / "labs" / "ch51-safety-redteam" / "ch51_lessons_cases.py",
    "ch52": ROOT / "labs" / "ch52-mcp-tools" / "ch52_lessons_cases.py",
    "ch53": ROOT / "labs" / "ch53-agent-loop" / "ch53_lessons_cases.py",
    "ch54": ROOT / "labs" / "ch54-model-eval" / "ch54_lessons_cases.py",
}


def rebuild(chapter: str, path: Path) -> tuple[int, int, int, int]:
    spec = importlib.util.spec_from_file_location(f"mod2_{chapter}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    additions = ADD2[chapter]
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
        n, lo, hi, avg = rebuild(chapter, path)
        print(f"{chapter}: lessons={n} min={lo} max={hi} avg={avg}")
