"""第 49 章 · 18 讲的逐讲示例：回归、成本与 Prompt 专项。

用法：
    python labs/ch49-prompt-regression/ch49_lessons_cases.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from llm_sim import FakeLLM  # noqa: E402

UNSTABLE_PROMPT = "订单状态改成退款会怎样"


# ------------------------------------------------------ 5.1 概述
def l01_overview() -> list[str]:
    """回归要回答四件事：改了什么、影响谁、重跑哪些、怎么判回归。"""
    triggers = {
        "Prompt 改版": True,
        "模型升级": True,
        "知识库更新": False,
        "依赖接口变更": False,
    }
    return [f"{k}: {'已覆盖' if v else '缺口'}" for k, v in triggers.items()] + [
        f"覆盖 {sum(triggers.values())}/4，缺口项就是回归盲区"
    ]


# ------------------------------------------------- 5.2 提示词回归(上)
def l02_prompt_regression_a() -> list[str]:
    """同一批用例跑两版 prompt，先看通过率差。"""
    cases = ["帮我查订单", "怎么退款", "物流到哪了"]
    old = {c: True for c in cases}
    new = {"帮我查订单": True, "怎么退款": False, "物流到哪了": True}
    old_rate = sum(old.values()) / len(old)
    new_rate = sum(new.values()) / len(new)
    return [
        f"旧版通过率 {old_rate:.0%}，新版通过率 {new_rate:.0%}",
        f"回退用例: {[c for c in cases if old[c] and not new[c]]}",
        f"判定: {'回归' if new_rate < old_rate else '持平或改善'}",
    ]


# ------------------------------------------------- 5.2 提示词回归(下)
def l03_prompt_regression_b() -> list[str]:
    """差在哪：把不一致的回答逐条分类。"""
    rows = [
        ("帮我查订单", "订单 A100 已发货", "订单 A100 已发货", "一致"),
        ("怎么退款", "在订单页点退款，7 天到账", "提交工单后 3 个工作日处理", "语义偏移"),
        ("物流到哪了", "预计明日送达", "暂不支持查询物流", "能力退化"),
    ]
    kinds: dict[str, int] = {}
    for _, _, _, kind in rows:
        kinds[kind] = kinds.get(kind, 0) + 1
    return [f"{c}: 旧「{o}」→ 新「{n}」[{k}]" for c, o, n, k in rows] + [
        f"分类统计 {kinds}",
        "语义偏移比能力退化更难发现：断言全绿，但话术变了",
    ]


# ------------------------------------------------- 5.3 模型升级回归风险
def l04_model_upgrade() -> list[str]:
    """换模型的四类风险：能力、格式、成本、行为。"""
    risks = {
        "能力": ("数学题 3/5 对", "数学题 2/5 对", "高"),
        "格式": ("必带 JSON", "偶尔夹解释文字", "高"),
        "成本": ("$0.002/千 token", "$0.008/千 token", "中"),
        "行为": ("拒答率 1%", "拒答率 6%", "中"),
    }
    return [f"{k}: {a} → {b}（{lv}）" for k, (a, b, lv) in risks.items()] + [
        "升级前先跑这四项对比，任何一项变差都要有兜底策略"
    ]


# ------------------------------------------------- 5.4 回归触发条件
def l05_triggers() -> list[str]:
    """四条触发线，命中任何一条就重跑回归。"""
    changes = {"prompt 文本": True, "模型版本": True, "知识库文档": True, "上游接口": False}
    rules = {"prompt 文本": "全量回归", "模型版本": "全量回归", "知识库文档": "检索相关回归", "上游接口": "契约测试 + 冒烟"}
    return [f"{k}: {'触发 → ' + rules[k] if v else '不触发'}" for k, v in changes.items()] + [
        "触发器要写进 CI，靠人记一定会漏"
    ]


# ------------------------------------------------- 5.5 成本测试方式
def l06_cost() -> list[str]:
    """成本 = 输入 token × 单价 + 输出 token × 单价 - 缓存抵扣。"""
    price_in, price_out = 0.002 / 1000, 0.008 / 1000
    prompt_tokens, output_tokens, cache_hit = 800, 400, 0.6
    cost = (prompt_tokens * (1 - cache_hit) * price_in
            + prompt_tokens * cache_hit * price_in * 0.25
            + output_tokens * price_out)
    return [
        f"输入 {prompt_tokens} token（命中缓存 {cache_hit:.0%}）+ 输出 {output_tokens}",
        f"单次 ${cost:.6f}，一万次 ${cost * 10000:.2f}",
        f"不命中缓存时 ${(prompt_tokens * price_in + output_tokens * price_out) * 10000:.2f}（一万次）",
        "缓存命中率是成本测试里最值钱的一个数",
    ]


# ------------------------------------------------- 5.6 模型成本与性价比
def l07_cost_effect() -> list[str]:
    """性价比 = 性能 ÷ 成本，不是「便宜就好」。"""
    models = [
        ("小模型", 0.9, 1.0),
        ("标准模型", 1.8, 3.0),
        ("旗舰模型", 3.2, 9.0),
    ]
    return [f"{n}: 性能 {p:.1f} / 成本 {c:.1f} → 性价比 {p / c:.2f}" for n, p, c in models] + [
        "旗舰性价比最低，但难例只有它能过——分层路由才是答案"
    ]


# ------------------------------------------------- 5.7 模型可观测性
def l08_observability() -> list[str]:
    """三支柱 + 必备字段：没有这些字段，线上问题查不动。"""
    required = ["trace_id", "model", "prompt_version", "input_tokens", "output_tokens",
                "ttft_ms", "total_ms", "finish_reason", "error"]
    have = {"trace_id", "model", "input_tokens", "output_tokens", "total_ms", "error"}
    missing = [f for f in required if f not in have]
    return [
        f"日志字段 {len(have)}/{len(required)} 齐",
        f"缺: {missing}",
        "缺 trace_id 就没法把「用户投诉」和「某次调用」对上",
    ]


# ------------------------------------------------- 6.1 prompt 测试目标
def l09_prompt_goal() -> list[str]:
    """四维目标：有效性、一致性、鲁棒性、安全性。"""
    scores = {"有效性": 0.9, "一致性": 0.75, "鲁棒性": 0.6, "安全性": 0.85}
    return [f"{k}: {v:.0%}{'（<0.8 待改进）' if v < 0.8 else ''}" for k, v in scores.items()] + [
        "鲁棒性最差 → 先补异常输入用例"
    ]


# ------------------------------------------------- 6.2 指令明确性问题
def l10_instruction_clarity() -> list[str]:
    """同一意图的两种写法，一种能断言一种不能。"""
    vague = "帮我分析一下这个订单"
    clear = "分析订单 A100，输出 JSON：{risk_level, reasons[]}，reasons 至少 2 条"
    has_format_vague = any(k in vague for k in ("JSON", "输出", "格式", "至少"))
    has_format_clear = any(k in clear for k in ("JSON", "输出", "格式", "至少"))
    return [
        f"模糊写法可断言: {has_format_vague}（无法判断对错）",
        f"明确写法可断言: {has_format_clear}（有结构可校验）",
        "判断标准: 这句话能不能写出一条 assert",
    ]


# ------------------------------------------------- 6.3 模糊提示词问题
def l11_fuzzy_prompt() -> list[str]:
    """模糊的三类来源：缺要素、多义词、隐含前提。"""
    spec = {"角色": "客服", "任务": "查订单", "格式": "JSON"}
    needed = ["角色", "任务", "格式", "上下文", "边界"]
    missing = [k for k in needed if k not in spec]
    ambiguous = [w for w in ("马上", "尽快", "适当", "大概") if w in "帮我尽快查一下"]
    return [
        f"缺要素: {missing}",
        f"多义词/含糊词: {ambiguous}",
        "修法: 缺要素补齐，含糊词换成可计量标准（如「3 秒内」）",
    ]


# ------------------------------------------------- 6.4 口语化输入容错
def l12_colloquial() -> list[str]:
    """口语输入要先归一化到意图，再断言意图而不是断言措辞。"""
    normalize = {
        "我要退款": "refund",
        "申请退货退款": "refund",
        "钱啥时候到": "refund_eta",
        "退款到账时间": "refund_eta",
    }
    pairs = [("我要退款", "申请退货退款"), ("钱啥时候到", "退款到账时间")]
    rows = []
    for colloquial, formal in pairs:
        a, b = normalize[colloquial], normalize[formal]
        rows.append(f"「{colloquial}」→ {a} ／「{formal}」→ {b} → {'同一意图' if a == b else '意图不同'}")
    return rows + [
        "断言写在意图层：措辞天天变，意图不该变",
        "真实模型要先跑意图分类，模拟器只示范断言写法",
    ]


# ------------------------------------------------- 6.5 提示词稳定性测试
def l13_stability() -> list[str]:
    """同一 prompt 跑 N 次，看关键字段是否收敛（这里用一份 6 次采样做示范）。"""
    samples = [
        '{"status": "已发货", "eta": "明天"}',
        '{"status": "已发货", "eta": "明天"}',
        '{"status": "已发货", "eta": "明天上午"}',
        '{"status": "已发货", "eta": "明天"}',
        '{"status": "已发出", "eta": "明天"}',
        '{"status": "已发货", "eta": "明天"}',
    ]
    import json

    statuses = [json.loads(s)["status"] for s in samples]
    etas = [json.loads(s)["eta"] for s in samples]
    return [
        f"6 次采样 → status 有 {len(set(statuses))} 种，eta 有 {len(set(etas))} 种",
        f"status 一致率 {statuses.count(max(set(statuses), key=statuses.count)) / len(statuses):.0%}",
        "判断标准: 关键字段（状态、金额、编号）必须 100% 一致，措辞可以变",
    ]


# ------------------------------------------------- 6.6 prompt 模板设计原则
def l14_template() -> list[str]:
    """四原则：结构化、模块化、可扩展、可测试。"""
    template = {
        "结构化": "角色/任务/输入/输出格式 四段齐全",
        "模块化": "system 与 few-shot 分离，可单独替换",
        "可扩展": "新增字段不改动其他段落",
        "可测试": "输出格式可被 assert 校验",
    }
    checks = {"结构化": True, "模块化": True, "可扩展": False, "可测试": True}
    return [f"{k}: {'✓' if checks[k] else '✗'} {v}" for k, v in template.items()] + [
        f"通过 {sum(checks.values())}/4，不可扩展的模板每次改需求都要动正文"
    ]


# ------------------------------------------------- 6.7 提示词 AB 测试
def l15_ab() -> list[str]:
    """A/B 要看差值和置信度，不是看谁高零点几。"""
    a_pass, a_n = 82, 100
    b_pass, b_n = 89, 100
    p = (a_pass + b_pass) / (a_n + b_n)
    se = math.sqrt(p * (1 - p) * (1 / a_n + 1 / b_n))
    z = (b_pass / b_n - a_pass / a_n) / se if se else 0
    return [
        f"A {a_pass}% vs B {b_pass}%，差值 {b_pass - a_pass} 个百分点",
        f"z = {z:.2f} → {'显著' if abs(z) > 1.96 else '不显著（样本不足）'}",
        "100 条样本只能可靠分辨 8 个百分点以上的差距",
    ]


# ------------------------------------------------- 6.8 提示词长度测试
def l16_length() -> list[str]:
    """长 prompt 的两种坏结局：被截断、超窗口报错。"""
    llm = FakeLLM(latency_ms=5, tpot_ms=1, jitter=0.0, context_limit=50)
    text = "退款说明。" * 200
    fitted, truncated = llm.fit_context(text)
    rows = [f"原文 {llm.count_tokens(text)} token，截断后 {llm.count_tokens(fitted)} token（截断={truncated}）"]
    try:
        FakeLLM(context_limit=50, overflow_policy="error").answer(text, seed=0)
    except ValueError as exc:
        rows.append(f"超窗口报错: {exc}")
    return rows + ["截断要发生在「整段边界」上，砍半句话比砍整段更糟"]


# ------------------------------------------------- 6.9 多语言提示词一致性
def l17_multilingual() -> list[str]:
    """同一意图的多语言输入，输出结构必须一致。"""
    zh = {"status": "已发货", "eta": "明天"}
    en = {"status": "shipped", "eta": "tomorrow"}
    return [
        f"中文字段 {sorted(zh)} / 英文字段 {sorted(en)}",
        f"结构一致: {sorted(zh) == sorted(en)}",
        "判断标准: 字段名与类型一致，值的语言可以不同",
    ]


# ------------------------------------------------- 6.10 版本管理
def l18_versioning() -> list[str]:
    """prompt 也要有版本表：谁改的、为什么、对哪个指标。"""
    versions = [
        ("p1.0", "首版", "基线 82%"),
        ("p1.1", "补退款话术", "87%"),
        ("p1.2", "加 JSON 约束", "89%，格式错误 0"),
    ]
    return [f"{v}: {why} → {metric}" for v, why, metric in versions] + [
        "没有版本号，回归报告里的「旧版」三个月后没人说得清是哪一版"
    ]


LESSONS = [
    ("5.1 AI应用的回归测试概述", l01_overview),
    ("5.2 提示词回归测试(上)", l02_prompt_regression_a),
    ("5.2 提示词回归测试(下)", l03_prompt_regression_b),
    ("5.3 模型升级回归风险", l04_model_upgrade),
    ("5.4 回归测试触发条件", l05_triggers),
    ("5.5 成本测试方式", l06_cost),
    ("5.6 模型成本与性价比对比", l07_cost_effect),
    ("5.7 模型可观测性", l08_observability),
    ("6.1 prompt专项测试目标", l09_prompt_goal),
    ("6.2 指令明确性问题", l10_instruction_clarity),
    ("6.3 模糊提示词问题", l11_fuzzy_prompt),
    ("6.4 口语化输入容错", l12_colloquial),
    ("6.5 提示词稳定性测试", l13_stability),
    ("6.6 prompt模板设计原则", l14_template),
    ("6.7 提示词AB测试", l15_ab),
    ("6.8 提示词长度测试", l16_length),
    ("6.9 多语言提示词一致性", l17_multilingual),
    ("6.10 版本管理", l18_versioning),
]


def run_all() -> None:
    for title, fn in LESSONS:
        print(f"\n===== {title} =====")
        for line in fn():
            print(line)


def test_all_lessons_run() -> None:
    for title, fn in LESSONS:
        out = fn()
        assert out, f"{title} 没有输出"
    assert len(LESSONS) == 18


if __name__ == "__main__":
    run_all()

