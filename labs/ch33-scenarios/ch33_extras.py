#!/usr/bin/env python
"""第 33 章扩展实验：纯标准库的容量模型，用来练「扫并发、找拐点」。

不出网、不依赖 requests，直接跑：

    python labs/ch33-scenarios/ch33_extras.py

模型的三条假设（玩具假设，不是任何真实服务的实测值）：
1. 服务有 5 个并发槽（对应本章 demo 里连接池上限 5），一个请求占槽 250ms；
2. 同时超过 5 个就排到下一轮，所以 P95 = ceil(并发 / 5) * 250ms；
3. 吞吐上限 = 5 / 0.25s = 20 TPS，并发超过 5 之后 TPS 不再涨。

平均 RT 不单独假设，用排队论的小定律反推：RT = 并发 / TPS。
它比 P95 平缓得多——这就是「只看平均 RT 找不到拐点」的原因。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

SERVICE_MS = 250.0          # 一个请求占一个槽多久
SLOTS = 5                   # 并发槽数（连接池上限）
MAX_CONCURRENCY = 20        # 扫到多少并发
SLA_P95_MS = 300.0          # 假设的验收线：P95 不超过 300ms
SLA_TPS = 15.0              # 假设的验收线：TPS 不低于 15


@dataclass
class Row:
    concurrency: int
    avg_ms: float
    p95_ms: float
    tps: float
    error_rate: float = 0.0
    segment: str = ""


def tps_at(concurrency: int) -> float:
    """吞吐：未占满时线性增长，占满后封顶在 SLOTS / SERVICE_MS。"""
    return round(min(concurrency, SLOTS) * 1000.0 / SERVICE_MS, 2)


def p95_at(concurrency: int) -> float:
    """P95：按轮次阶梯上升，6 个并发要等两轮，11 个要等三轮。"""
    return math.ceil(concurrency / SLOTS) * SERVICE_MS


def avg_rt_at(concurrency: int) -> float:
    """平均 RT 用 Little 定律反推：RT(ms) = 并发 / TPS * 1000。"""
    return round(concurrency / tps_at(concurrency) * 1000.0, 1)


def build_rows(levels: list[int]) -> list[Row]:
    """把一组并发档位算成一行行结果，等价于压测里的一档。"""
    rows: list[Row] = []
    for concurrency in levels:
        segment = "线性段" if concurrency <= SLOTS else "排队段"
        rows.append(
            Row(
                concurrency=concurrency,
                avg_ms=avg_rt_at(concurrency),
                p95_ms=p95_at(concurrency),
                tps=tps_at(concurrency),
                segment=segment,
            )
        )
    return rows


def find_knee(rows: list[Row], rt_ratio: float = 1.5, error_rate: float = 0.01) -> dict[str, object]:
    """与 scenario.find_knee 同一条规则：错误率优先，其次 P95 相对上一档 ≥ 1.5 倍。"""
    previous: Row | None = None
    for row in rows:
        if row.error_rate > error_rate:
            return {"concurrency": row.concurrency, "reason": "error_rate", "value": row.error_rate}
        if previous and previous.p95_ms > 0 and row.p95_ms / previous.p95_ms >= rt_ratio:
            return {
                "concurrency": row.concurrency,
                "reason": "latency",
                "value": round(row.p95_ms / previous.p95_ms, 2),
            }
        previous = row
    if not rows:
        return {"concurrency": 0, "reason": "empty", "value": 0}
    last = rows[-1]
    return {"concurrency": last.concurrency, "reason": "none", "value": last.tps}


def classify(knee: dict[str, object]) -> str:
    """和 scenario.classify 一样的三种结论，方便与真实 lab 的输出对照。"""
    if knee["reason"] == "none":
        return "未到拐点：当前最高并发仍能维持，可继续加压"
    if knee["reason"] == "error_rate":
        return f"在并发 {knee['concurrency']} 时错误率超阈值（{knee['value']}），先查错误类型"
    return f"在并发 {knee['concurrency']} 时 P95 翻 {knee['value']} 倍，容量上限大约在这一档之前"


def print_table(rows: list[Row], knee: dict[str, object]) -> None:
    """打印「并发 → 平均 RT / P95 / TPS」，并在拐点那一行标出来。"""
    print("并发  平均RT(ms)   P95(ms)   TPS   错误率   段       位置")
    knee_at = int(knee["concurrency"]) if knee["reason"] not in ("empty", "none") else -1
    for row in rows:
        position = "拐点前"
        if row.concurrency == knee_at:
            position = "← 拐点"
        elif knee_at > 0 and row.concurrency > knee_at:
            position = "拐点后"
        print(
            f"{row.concurrency:>4}  {row.avg_ms:>9.1f}  {row.p95_ms:>8.1f}  {row.tps:>5.1f}"
            f"  {row.error_rate:>6.2%}   {row.segment:<6}  {position}"
        )


def demo_levels_matter() -> None:
    """同样的模型，浅扫与全扫给出相反结论。"""
    shallow = build_rows([1, 2, 4])
    deep = build_rows(list(range(1, MAX_CONCURRENCY + 1)))
    print("== 档位决定结论：浅扫 vs 全扫 ==")
    print(f"浅扫 levels=[1, 2, 4]：P95 = {[r.p95_ms for r in shallow]}，判定 → {classify(find_knee(shallow))}")
    print(f"全扫 levels=1..{MAX_CONCURRENCY}：判定 → {classify(find_knee(deep))}")
    print()


def demo_single_point(rows: list[Row]) -> None:
    """只测并发 4 会得到「通过」，扫到 16 才看见 4 倍延迟。"""
    probe = next(row for row in rows if row.concurrency == 4)
    passed = probe.p95_ms <= SLA_P95_MS and probe.tps >= SLA_TPS
    print("== 只测一个点会误判 ==")
    print(
        f"只测并发 4：P95 {probe.p95_ms:.1f}ms，TPS {probe.tps:.1f}，"
        f"对 SLA（P95≤{SLA_P95_MS:.0f}ms、TPS≥{SLA_TPS:.0f}）→ {'通过' if passed else '不通过'}"
    )
    print(f"  按 find_knee 判定 → {classify(find_knee([probe]))}")
    top = next(row for row in rows if row.concurrency == 16)
    print(f"扫到并发 16：P95 {top.p95_ms:.1f}ms，TPS {top.tps:.1f}，延迟是并发 4 的 {top.p95_ms / probe.p95_ms:.0f} 倍")
    at_six = next(row for row in rows if row.concurrency == 6)
    print(f"  4 到 6 的 P95：{probe.p95_ms:.1f}ms → {at_six.p95_ms:.1f}ms（×{at_six.p95_ms / probe.p95_ms:.2f}）")
    print()


def demo_error_priority() -> None:
    """同一个档位 P95 翻倍、错误率也越界时，规则先报错误率。"""
    stages = [
        Row(4, 245.0, 250.0, 16.0, 0.000),
        Row(8, 500.0, 900.0, 16.0, 0.030),
    ]
    knee = find_knee(stages)
    print("== 错误率优先：两个条件同时命中时先报哪个 ==")
    for row in stages:
        print(f"并发 {row.concurrency}：P95 {row.p95_ms:.1f}ms，错误率 {row.error_rate:.1%}")
    print(f"最末档 P95 是上一档的 {stages[1].p95_ms / stages[0].p95_ms:.2f} 倍，同时错误率 3%")
    print(f"find_knee → {knee}")
    print(f"classify → {classify(knee)}")
    print()


def main() -> None:
    demo_levels_matter()
    rows = build_rows(list(range(1, MAX_CONCURRENCY + 1)))
    knee = find_knee(rows)
    print(f"== 容量模型：{SLOTS} 个槽 × {SERVICE_MS:.0f}ms，扫并发 1..{MAX_CONCURRENCY} ==")
    print_table(rows, knee)
    print()
    print(f"拐点判定：{knee}")
    print(f"结论：{classify(knee)}")
    print()
    demo_single_point(rows)
    demo_error_priority()


if __name__ == "__main__":
    main()
