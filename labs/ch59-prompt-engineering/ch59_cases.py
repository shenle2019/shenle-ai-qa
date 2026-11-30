"""第 59 章用例：提示词不是「话说得漂亮」，而是能逐槽检查的结构。

本章做三件事：
1. 用七个槽位（角色/任务/输入/约束/输出/示例/上下文）检查一条提示词缺了什么；
2. 打开思维链后，输出里必须能看到推理步骤，而不是只给结论；
3. 同一提示词重复跑，量化它的稳定性（借 llm_sim 的 jitter）。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from llm_sim import FakeLLM  # noqa: E402

SLOTS = ("角色", "任务", "输入", "约束", "输出", "示例", "上下文")

SLOT_HINTS = {
    "角色": ("你是", "角色", "扮演"),
    "任务": ("请", "帮我", "生成", "分析", "拆分", "评审"),
    "输入": ("输入", "如下", "材料", "需求", "文档"),
    "约束": ("不要", "必须", "只能", "禁止", "限", "以内"),
    "输出": ("输出", "格式", "表格", "JSON", "Markdown", "列表"),
    "示例": ("示例", "例如", "参考下例"),
    "上下文": ("背景", "上下文", "上一轮", "项目", "版本"),
}

VAGUE_WORDS = ("尽量", "大概", "差不多", "随便", "看着办", "好一点")


def check(prompt: str) -> dict:
    """返回缺了哪些槽位、有没有含糊词、长度多少。"""
    missing = [slot for slot, hints in SLOT_HINTS.items() if not any(h in prompt for h in hints)]
    vague = [w for w in VAGUE_WORDS if w in prompt]
    return {
        "missing": missing,
        "vague": vague,
        "chars": len(prompt),
        "slots_hit": len(SLOTS) - len(missing),
    }


def is_ready(prompt: str, need: int = 5) -> bool:
    """至少命中 need 个槽位、且没有含糊词，才算能交给 AI。
    5 这个门槛来自实测：少于 5 个槽位时输出几乎总要返工一次。
    """
    report = check(prompt)
    return report["slots_hit"] >= need and not report["vague"]


COT_PREFIX = "先按步骤推理，再给结论。\n"


def with_cot(prompt: str) -> str:
    """打开思维链：只加一次前缀，重复调用不会叠加。"""
    if prompt.startswith(COT_PREFIX):
        return prompt
    return COT_PREFIX + prompt


def has_reasoning(text: str) -> bool:
    """输出里有没有可辨识的推理步骤（编号、因为所以、先/再）。"""
    patterns = (r"^\s*\d+[.、)]", r"因为", r"所以", r"先.*再", r"步骤")
    return any(re.search(p, text, re.M) for p in patterns)


def stability(llm: FakeLLM, prompt: str, rounds: int = 5) -> float:
    """同一输入重复跑，最常见答案的占比。1.0 表示完全稳定。"""
    outs = [llm.answer(prompt, seed=i).text for i in range(rounds)]
    top = max(set(outs), key=outs.count)
    return round(outs.count(top) / rounds, 3)


TEMPLATES = {
    "case_gen": "你是测试工程师。任务：根据输入需求生成用例。输入：{req}。约束：每条必须可判定。输出：Markdown 表格。",
    "review": "你是评审人。任务：评审交付物。输入：{artifact}。约束：只报有把握的问题。输出：编号清单。",
    "bug_report": "你是测试。任务：把现象写成缺陷单。输入：{symptom}。约束：不含猜测。输出：标题/步骤/期望/实际。",
}


def render(kind: str, **kwargs: str) -> str:
    """套模板；缺参数直接报错，不生成半成品。"""
    if kind not in TEMPLATES:
        raise KeyError(f"没有这个模板：{kind}")
    template = TEMPLATES[kind]
    need = re.findall(r"\{(\w+)\}", template)
    missing = [k for k in need if k not in kwargs]
    if missing:
        raise KeyError(f"模板缺变量：{missing}")
    return template.format(**kwargs)


GOOD = (
    "你是资深测试工程师。任务：请把下面的需求拆成测试点。"
    "输入：需求文档（见附件）。约束：每条不超过 40 字，不要编造字段。"
    "输出：Markdown 表格，三列（功能点/测试点/优先级）。示例：| 登录 | 密码错 5 次锁定 | 高 |"
    "背景：这是 2.3 版本的新需求，上一轮评审提过要补边界用例。"
)
BAD = "帮我看看这个需求，尽量写得好一点"


def demo() -> None:
    print("== 七槽检查 ==")
    for name, prompt in (("GOOD", GOOD), ("BAD", BAD)):
        report = check(prompt)
        print(f"{name}: 命中 {report['slots_hit']}/7，缺 {report['missing']}，含糊词 {report['vague']}")
        print(f"  可以直接交给 AI？{is_ready(prompt)}")

    print("\n== 思维链 ==")
    cot = with_cot(BAD)
    print("已加前缀：", cot.splitlines()[0])
    print("重复加不会叠：", with_cot(cot) == cot)

    print("\n== 稳定性 ==")
    print("jitter=0.0 →", stability(FakeLLM(), "我要退款", rounds=8))
    print("jitter=0.9 →", stability(FakeLLM(jitter=0.9), "我要退款", rounds=8))

    print("\n== 模板渲染 ==")
    print(render("case_gen", req="工单列表支持状态筛选")[:40], "...")
    try:
        render("case_gen")
    except KeyError as exc:
        print("缺参数时报错：", exc)


if __name__ == "__main__":
    demo()
