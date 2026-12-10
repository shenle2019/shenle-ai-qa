"""第 48 章 · 13 讲的逐讲示例：把「AI 性能」拆成 TTFT / TPOT / 并发 / 拐点。

用法：
    python labs/ch48-token-perf/ch48_lessons_cases.py
"""

from __future__ import annotations

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from llm_sim import FakeLLM  # noqa: E402


def _llm(latency=120, tpot=18, **kw) -> FakeLLM:
    return FakeLLM(latency_ms=latency, tpot_ms=tpot, jitter=0.0, **kw)


# ------------------------------------------------------ 3.1 概述
def l01_overview() -> list[str]:
    """性能测试要回答三个问题：快不快、撑不撑得住、贵不贵。"""
    layers = {
        "用户体验": ["TTFT", "TPOT", "总响应时间"],
        "系统性能": ["并发会话", "Token 吞吐", "成功率"],
        "资源消耗": ["GPU 利用率", "显存占用", "带宽"],
    }
    covered = {"TTFT": True, "TPOT": True, "总响应时间": True, "并发会话": True,
               "Token 吞吐": True, "成功率": False, "GPU 利用率": False,
               "显存占用": False, "带宽": False}
    by_layer = {k: f"{sum(covered[i] for i in v)}/{len(v)}" for k, v in layers.items()}
    return [f"{k}: {v}" for k, v in by_layer.items()] + [
        f"整体覆盖 {sum(covered.values())}/{len(covered)}，缺的都是资源层"
    ]


# ------------------------------------------- 3.2 为什么不等于 QPS
def l02_not_qps() -> list[str]:
    """QPS 恒定不代表体验恒定：同一 QPS 下，输出越长用户等得越久。"""
    latency, tpot = 120, 18
    rows = []
    for n in (10, 60, 200):
        total = latency + tpot * (n - 1)  # 与 FakeLLM 同一套计时公式（输出侧）
        rows.append(f"输出 {n:3d} token → 总耗时 {total:6.0f}ms（QPS 相同）")
    return rows + [
        "QPS 只数「每秒几个请求」，不区分每个请求要等多久；AI 的耗时随输出长度线性涨",
    ]


# ------------------------------------------- 3.3 指标体系
def l03_metrics() -> list[str]:
    """三层指标各取代表，算出健康度。"""
    m = {"TTFT_ms": 820, "TPOT_ms": 21, "并发": 8, "成功率": 0.97, "GPU利用率": 0.72}
    ok = {
        "TTFT_ms": m["TTFT_ms"] < 1000,
        "TPOT_ms": m["TPOT_ms"] < 150,
        "并发": m["并发"] >= 8,
        "成功率": m["成功率"] > 0.99,
        "GPU利用率": 0.5 < m["GPU利用率"] < 0.9,
    }
    return [f"{k}={v} → {'达标' if ok[k] else '不达标'}" for k, v in m.items()] + [
        f"通过 {sum(ok.values())}/5，瓶颈优先看未达标项"
    ]


# ------------------------------------------- 3.4 Token 级延迟
def l04_token_latency() -> list[str]:
    """逐 token 延迟：首 token 与后续 token 不是一回事。"""
    llm = _llm(latency=300, tpot=20)
    r = llm.answer("介绍一下退款流程并给出三个注意事项", seed=0, max_tokens=20)
    first, rest = r.ttft_ms, [r.tpot_ms] * (len(r.tokens) - 1)
    return [
        f"首 token {first:.0f}ms，后续 {len(rest)} 个 token 各 {rest[0]:.0f}ms",
        f"端到端 {r.total_ms:.0f}ms，其中首字等待占 {first / r.total_ms * 100:.0f}%",
        f"抖动: 后续 token 标准差 {statistics.pstdev(rest):.2f}ms（模拟器为 0，真实模型会抖）",
    ]


# ------------------------------------------- 3.5 TTFT
def l05_ttft() -> list[str]:
    """TTFT 是「第一印象」：超过 1 秒用户开始怀疑系统没反应。"""
    rows = []
    for lat in (200, 800, 1500):
        r = _llm(latency=lat).answer("在吗", seed=0, max_tokens=5)
        verdict = "无感" if lat < 500 else ("可接受" if lat < 1000 else "焦虑")
        rows.append(f"TTFT {lat:4d}ms → {verdict}")
    return rows + ["业内经验阈值: 1 秒以内；超过就要加「正在思考」的占位反馈"]


# ------------------------------------------- 3.6 TPOT
def l06_tpot() -> list[str]:
    """TPOT 决定「读得顺不顺」：中文阅读约 5–8 字/秒。"""
    reading_per_sec = 7
    rows = []
    for tpot in (20, 80, 200):
        chars_per_sec = 1000 / tpot * 1.5  # 1 token ≈ 1.5 汉字
        if chars_per_sec > reading_per_sec * 1.5:
            state = "比读得快，要缓冲"
        elif chars_per_sec > reading_per_sec:
            state = "略快于阅读"
        elif chars_per_sec > 3:
            state = "接近阅读速度"
        else:
            state = "肉眼可见地卡"
        rows.append(f"TPOT {tpot:3d}ms → {chars_per_sec:5.1f} 字/秒 → {state}")
    return rows + ["TPOT 越低越贵：200ms 是「能忍」，20ms 是「像人在打字」"]


# ------------------------------------------- 3.7 TPOT 2
def l07_tpot_parts() -> list[str]:
    """端到端 = 首字等待 + 后续 token × (n-1)，长回答的关键在后者。"""
    latency, tpot = 200, 25
    rows = []
    for n in (5, 50, 200):
        total = latency + tpot * (n - 1)
        rows.append(f"n={n:3d} → {total:6.0f}ms（首字 {latency} + 后续 {total - latency}）")
    return rows + ["输出长度是唯一能自己控制的变量：限长、摘要、分段"]


# ------------------------------------------- 3.8 用户感知延迟
def l08_perceived() -> list[str]:
    """用户感知的是「多久看到字」而不是「多久跑完」。"""
    llm = _llm(latency=600, tpot=30)
    r = llm.answer("写一段 80 字的介绍", seed=0, max_tokens=60)
    return [
        f"首字 {r.ttft_ms:.0f}ms（用户开始有反馈）",
        f"跑完 {r.total_ms:.0f}ms（用户可能已经不再看）",
        f"流式的意义: 把「等待 {r.total_ms:.0f}ms」变成「{r.ttft_ms:.0f}ms 后持续出字」",
    ]


# ------------------------------------------- 3.9 长上下文
def l09_long_context() -> list[str]:
    """注意力是 O(n²)：长度翻倍，计算量翻四倍。"""
    rows = []
    for n in (1_000, 4_000, 16_000):
        attn = n * n / 1_000_000
        rows.append(f"上下文 {n:6d} token → 注意力规模 {attn:8.1f}（相对 1k 的 {attn:.0f} 倍）")
    return rows + ["显存里还有 KV cache，长度与并发一起乘，先撑不住的是显存"]


# ------------------------------------------- 3.10 退化曲线
def l10_curve() -> list[str]:
    """三阶段 + 拐点：拐点前线性，拐点后指数量级。"""
    def latency(n: int) -> float:
        return 200 + n * 0.05 if n <= 8000 else 200 + n * 0.05 + (n - 8000) ** 2 / 40_000

    points = [(2000, latency(2000)), (8000, latency(8000)), (16000, latency(16000)), (32000, latency(32000))]
    rows = [f"{n:5d} token → {v:8.0f}ms" for n, v in points]
    return rows + ["拐点大约在 8k：之前线性，之后平方项压过来"]


# ------------------------------------------- 3.11 并发隔离
def l11_isolation() -> list[str]:
    """并发下最怕串台：A 的上下文出现在 B 的回答里。"""
    sessions = {"A": "订单 A100", "B": "订单 B200"}

    def respond(session_id: str, buggy: bool) -> str:
        if buggy:  # 反例：进程内一份共享上下文，后写的覆盖先写的
            shared = {}
            for text in sessions.values():
                shared["last"] = text
            return f"你上次说的是 {shared['last']}"
        store = dict(sessions)  # 正例：按会话隔离
        return f"你上次说的是 {store[session_id]}"

    rows = []
    for buggy in (True, False):
        answers = {sid: respond(sid, buggy) for sid in sessions}
        leaked = [sid for sid, own in sessions.items() if answers[sid].split()[-1] != own.split()[-1]]
        rows.append(f"{'共享上下文' if buggy else '按会话隔离'}: {answers} 串台会话={leaked or '无'}")
    return rows + ["隔离要点: 会话 ID 绑定上下文、不共享可变状态、日志按 session 落盘"]


# ------------------------------------------- 3.12 压测策略
def l12_load_strategy() -> list[str]:
    """混合请求 + 多轮采样，别只压一种长度。"""
    mix = {"短问答": (0.6, 20), "长生成": (0.3, 300), "多轮": (0.1, 120)}
    latency, tpot = 150, 20
    rows, weighted = [], 0.0
    for name, (ratio, tokens) in mix.items():
        total = latency + tpot * (tokens - 1)
        weighted += ratio * total
        rows.append(f"{name} 占{ratio:.0%}，单请求 {total:.0f}ms")
    short_only = latency + tpot * 19
    return rows + [
        f"加权平均延迟 {weighted:.0f}ms；只压短问答会低估 {weighted / short_only:.1f} 倍",
    ]


# ------------------------------------------- 3.13 总结
def l13_summary() -> list[str]:
    """把本章六个数字收成一张卡。"""
    llm = _llm(latency=250, tpot=22)
    r = llm.answer("总结", seed=0, max_tokens=80)
    return [
        f"TTFT {r.ttft_ms:.0f}ms / TPOT {r.tpot_ms:.0f}ms / 端到端 {r.total_ms:.0f}ms",
        "拐点 8k token；并发 <8 时显存与排队是主因",
        "一句话: AI 性能不是「每秒几个请求」，是「多久看到第一个字、每个字多快」",
    ]


LESSONS = [
    ("3.1 AI应用性能测试概述", l01_overview),
    ("3.2 为什么性能测试不等于QPS？", l02_not_qps),
    ("3.3 AI性能指标体系概览", l03_metrics),
    ("3.4 深入理解：Token级延迟", l04_token_latency),
    ("3.5 TTFT：首次Token时间", l05_ttft),
    ("3.6 TPOT：生成一个Token的时间", l06_tpot),
    ("3.7 TPOT：生成一个Token的时间2", l07_tpot_parts),
    ("3.8 用户感知延迟分析", l08_perceived),
    ("3.9 长上下文的性能挑战", l09_long_context),
    ("3.10 性能退化曲线示例", l10_curve),
    ("3.11 并发挑战：上下文隔离", l11_isolation),
    ("3.12 并发压测策略", l12_load_strategy),
    ("3.13 本章总结", l13_summary),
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
        assert all(isinstance(x, str) for x in out)
    assert len(LESSONS) == 13


if __name__ == "__main__":
    run_all()
