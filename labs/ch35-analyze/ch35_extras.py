#!/usr/bin/env python
"""第 35 章扩展实验：给五组压测快照做「按优先级归因」。

不联网、不依赖第三方库，直接跑：

    python labs/ch35-analyze/ch35_extras.py

和同目录 analyze.attribute() 的关系：
- analyze 只看三样证据：服务端 5xx 占比、连接池是否满、平台期那一档的 error_rate；
- 本文件把证据拆细：状态码分布（2xx / 4xx / 429 / 5xx）、in_flight、pool_wait、
  服务端 RT 与上一档基线、施压端 CPU，并按
  5xx > 池排队 > 限流(429) > 服务慢 > 施压端 的顺序逐条排除。

判定顺序就是优先级：先命中的直接返回，后面的证据不再看。
这也是本章最容易被跳过的一步——顺序错了，证据再多也会归到错的那一层。
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import analyze  # noqa: E402  同目录的本章 lab，只读，不修改

LIMIT_5XX = 0.01        # 服务端 5xx 占比上限
LIMIT_429 = 0.01        # 限流（429）占比上限
PLATEAU_GAIN = 0.10     # TPS 相对上一档涨幅低于它，算平台期
RT_RATIO = 1.5          # 服务端 RT 相对基线涨到它，算「服务变慢」
CPU_LIMIT = 90.0        # 施压端 CPU 到它，先怀疑压测机


@dataclass(frozen=True)
class Case:
    """一次压测在某一档上的快照。样本总数由四个状态码相加得出。"""

    name: str
    concurrency: int
    s2xx: int
    s4xx: int
    s429: int
    s5xx: int
    in_flight: int
    pool_wait_ms: float
    server_rt_ms: float
    baseline_rt_ms: float
    tps: float
    prev_tps: float
    loadgen_cpu: float

    @property
    def total(self) -> int:
        return self.s2xx + self.s4xx + self.s429 + self.s5xx

    @property
    def five_ratio(self) -> float:
        return self.s5xx / self.total if self.total else 0.0

    @property
    def rate_ratio(self) -> float:
        return self.s429 / self.total if self.total else 0.0

    @property
    def tps_gain(self) -> float:
        return (self.tps - self.prev_tps) / self.prev_tps if self.prev_tps else 0.0

    @property
    def rt_ratio(self) -> float:
        return self.server_rt_ms / self.baseline_rt_ms if self.baseline_rt_ms else 0.0


VERDICT_MEANING = {
    "server_error": "服务端已经在返回 5xx，先修错误，容量数字全部作废",
    "pool_queue": "连接池占满，请求在池外等；扩池或缩短持有时间",
    "rate_limited": "429 占比过线，是限流/熔断在拒绝，不是服务端处理慢",
    "server_slow": "有平台期且服务端 RT 明显抬高；去 CPU / GC / 锁 / 慢 SQL 里找",
    "client_limited": "施压端 CPU 打满，TPS 的平台是压测机造成的",
    "unknown": "五条证据都不成立，补快照或再加一档，别硬下结论",
    "not_saturated": "TPS 还在涨、没到平台期，此时不能写「容量上限」",
}

NEXT_STEPS = {
    "server_error": ["按状态码分组看 5xx 的具体错误", "对照错误出现档位与资源曲线", "确认是否触发了限流或熔断"],
    "pool_queue": ["看连接池上限与单请求持有时长", "查是否有慢 SQL 占着连接", "扩池前先排除连接泄漏"],
    "rate_limited": ["看网关/服务的限流阈值", "分清 429 是本地限流还是上游返回", "退回上一档确认 TPS 是否恢复"],
    "server_slow": ["看 CPU、GC、锁等待", "抓该档的慢请求样本", "对比上一档的 RT 分布"],
    "client_limited": ["看施压机 CPU 与连接数", "减少断言与日志开销", "施压端与被测端分机"],
    "unknown": ["补抓一次服务端快照", "再加一档确认是否真有平台期"],
    "not_saturated": ["继续加档，直到 TPS 增量低于 10%", "不要用当前数据反推容量"],
}


def attribute(case: Case) -> tuple[str, list[str]]:
    """按优先级判定，并返回完整判定链（每条都说明为什么排除或命中）。"""
    chain: list[str] = []

    if case.five_ratio > LIMIT_5XX:
        chain.append(
            f"① 5xx {case.s5xx}/{case.total} = {case.five_ratio:.2%} > 1% → 命中 server_error"
        )
        return "server_error", chain
    chain.append(
        f"① 5xx {case.s5xx}/{case.total} = {case.five_ratio:.2%} ≤ 1% → 排除服务端错误"
    )

    if case.pool_wait_ms > 0 and case.in_flight >= case.concurrency:
        chain.append(
            f"② in_flight {case.in_flight}/{case.concurrency} 占满、"
            f"pool_wait {case.pool_wait_ms:.0f}ms > 0 → 命中 pool_queue"
        )
        return "pool_queue", chain
    chain.append(
        f"② in_flight {case.in_flight}/{case.concurrency}、"
        f"pool_wait {case.pool_wait_ms:.0f}ms → 未同时满足「池满 + 有等待」，排除池排队"
    )

    if case.rate_ratio > LIMIT_429:
        chain.append(
            f"③ 429 {case.s429}/{case.total} = {case.rate_ratio:.2%} > 1% → 命中 rate_limited"
        )
        return "rate_limited", chain
    chain.append(
        f"③ 429 {case.s429}/{case.total} = {case.rate_ratio:.2%} ≤ 1% → 排除限流"
    )

    if case.tps_gain >= PLATEAU_GAIN:
        chain.append(
            f"④ TPS {case.prev_tps:g}→{case.tps:g}，+{case.tps_gain:.1%} ≥ 10% → 没有平台期"
        )
        if case.loadgen_cpu >= CPU_LIMIT:
            chain.append(f"⑤ 施压端 CPU {case.loadgen_cpu:.0f}% ≥ 90% → 命中 client_limited")
            return "client_limited", chain
        chain.append(
            f"⑤ 施压端 CPU {case.loadgen_cpu:.0f}% < 90%，还没压到服务 → not_saturated"
        )
        return "not_saturated", chain

    chain.append(
        f"④ TPS {case.prev_tps:g}→{case.tps:g}，+{case.tps_gain:.1%} < 10% → 有平台期"
    )
    if case.rt_ratio >= RT_RATIO:
        chain.append(
            f"⑤ 服务端 RT {case.server_rt_ms:.0f}ms / 基线 {case.baseline_rt_ms:.0f}ms"
            f" = {case.rt_ratio:.2f}× ≥ 1.5× → 命中 server_slow"
        )
        return "server_slow", chain
    chain.append(f"⑤ 服务端 RT 只有 {case.rt_ratio:.2f}× < 1.5×，服务没有变慢")
    if case.loadgen_cpu >= CPU_LIMIT:
        chain.append(f"⑥ 施压端 CPU {case.loadgen_cpu:.0f}% ≥ 90% → 命中 client_limited")
        return "client_limited", chain
    chain.append(
        f"⑥ 施压端 CPU {case.loadgen_cpu:.0f}% < 90%，五条证据都不成立 → unknown"
    )
    return "unknown", chain


CASES = [
    Case("大促首分钟", 64, 726, 12, 0, 12, 60, 20, 180, 150, 310, 305, 42),
    Case("连接池上限 32", 32, 1180, 0, 0, 0, 32, 180, 95, 92, 240, 235, 38),
    Case("网关限流", 48, 1104, 0, 96, 0, 20, 0, 75, 74, 268, 265, 51),
    Case("慢查询拖住", 24, 480, 0, 0, 0, 18, 0, 890, 210, 96, 94, 44),
    Case("施压机 1 核", 128, 1600, 0, 0, 0, 6, 0, 60, 58, 210, 202, 97),
]


def print_case(index: int, case: Case) -> None:
    """打印一组快照的判定链：先排除的候选也要写清依据。"""
    verdict, chain = attribute(case)
    print(
        f"[{index}/5] {case.name}  并发={case.concurrency}  样本={case.total}"
        f"  施压端CPU={case.loadgen_cpu:.0f}%"
    )
    print("  判定链：")
    for step in chain:
        print("    " + step)
    print(f"  结论：{verdict} —— {VERDICT_MEANING[verdict]}")
    print(f"  下一步：{'；'.join(NEXT_STEPS[verdict])}")
    print()


def demo_order_matters() -> None:
    """三种信号同时出现时，先看哪个决定结论。"""
    case = Case("复合故障（5xx + 池满 + CPU 高）", 64, 686, 0, 0, 14, 64, 90, 120, 110, 300, 298, 96)
    correct, _ = attribute(case)
    cpu_first = "client_limited"  # 只看施压端 CPU 就会得到这个结论
    print("== 顺序决定结论：三种信号同时出现 ==")
    print(f"  快照：5xx {case.five_ratio:.2%}、in_flight {case.in_flight}/{case.concurrency}、"
          f"pool_wait {case.pool_wait_ms:.0f}ms、施压端 CPU {case.loadgen_cpu:.0f}%")
    print(f"  按「5xx → 池 → 限流 → 服务慢 → 施压端」→ {correct}")
    print(f"  按「施压端 → 其他」→ {cpu_first}（先去换压测机，5xx 继续涨）")
    print()


def demo_threshold() -> None:
    """1% 是「严格大于」；样本量小的时候，一个 5xx 就能越线。"""
    print("== 1% 阈值与样本量 ==")
    for s5xx, total in [(7, 800), (8, 800), (9, 800), (1, 50), (1004, 100000)]:
        ratio = s5xx / total
        verdict = "触发" if ratio > LIMIT_5XX else "不触发"
        print(f"  5xx {s5xx:>4}/{total:<6} = {ratio:.3%} → {verdict}")
    snap = analyze.Snapshot(concurrency=64, server_5xx=1004, total=100000)
    print(
        f"  analyze 的 error_ratio 先 round(..., 4)：{1004 / 100000:.5f} → {snap.error_ratio}"
        f" → {snap.error_ratio} {'>' if snap.error_ratio > 0.01 else '≤'} 0.01"
    )
    print()


def demo_pool_condition() -> None:
    """「池满」和「有等待」只满足一个，都不算池排队。"""
    def pool_case(in_flight: int, wait: float) -> Case:
        return Case("池条件实验", 32, 1000, 0, 0, 0, in_flight, wait, 95, 92, 240, 235, 30)

    print("== 「池满」与「有等待」必须同时成立 ==")
    for in_flight, wait in [(32, 140.0), (12, 140.0), (32, 0.0)]:
        verdict, _ = attribute(pool_case(in_flight, wait))
        print(f"  in_flight={in_flight:>2}/32，pool_wait={wait:>3.0f}ms → {verdict}")
    print()


def demo_compare_with_lab() -> None:
    """同一份快照，analyze.attribute() 与本文件可能给出不同粒度的结论。"""
    print("== 同一份快照：analyze.attribute() vs 本文件 ==")

    stages = [
        analyze.Stage(2, 10.0, 50.0, 0.0),
        analyze.Stage(4, 19.0, 55.0, 0.0),
        analyze.Stage(8, 19.5, 120.0, 0.08),
    ]
    report = analyze.diagnose(
        stages,
        [analyze.Snapshot(concurrency=8, in_flight=3, pool_wait_ms=0, server_5xx=0, total=100)],
    )
    lab_429 = analyze.attribute(report)
    case_429 = Case("网关限流（同一档）", 8, 92, 0, 8, 0, 3, 0, 120, 118, 19.5, 19.0, 40)
    extra_429, _ = attribute(case_429)
    print(f"  429 占 8%：analyze → {lab_429}；本文件 → {extra_429}")

    stages_5xx = [
        analyze.Stage(2, 10.0, 50.0, 0.0),
        analyze.Stage(4, 19.0, 55.0, 0.0),
        analyze.Stage(8, 19.5, 120.0, 0.02),
    ]
    report_5xx = analyze.diagnose(
        stages_5xx,
        [analyze.Snapshot(concurrency=8, in_flight=8, pool_wait_ms=30, server_5xx=20, total=1000)],
    )
    lab_5xx = analyze.attribute(report_5xx)
    case_5xx = Case("大促 5xx", 8, 950, 30, 0, 20, 8, 30, 180, 150, 19.5, 19.0, 40)
    extra_5xx, _ = attribute(case_5xx)
    print(f"  5xx 占 2%、池也满：analyze → {lab_5xx}；本文件 → {extra_5xx}")
    print()


def demo_total_zero() -> None:
    """快照只给了 5xx 数、没给 total 时，占比会静默变成 0。"""
    print("== total=0 会让 5xx 静默归零 ==")
    snap = analyze.Snapshot(concurrency=8, in_flight=3, server_5xx=20, total=0)
    stages = [
        analyze.Stage(2, 10.0, 50.0, 0.0),
        analyze.Stage(4, 19.0, 55.0, 0.0),
        analyze.Stage(8, 19.5, 120.0, 0.0),
    ]
    verdict = analyze.attribute(analyze.diagnose(stages, [snap]))
    print(f"  Snapshot(server_5xx=20, total=0).error_ratio = {snap.error_ratio}")
    print(f"  analyze.attribute → {verdict}（20 个 5xx 没有被算进占比）")
    print()


def demo_first_dip() -> None:
    """第一个低点不等于容量上限：后面还可能重新涨起来。"""
    stages = [
        analyze.Stage(2, 10.0, 50.0, 0.0),
        analyze.Stage(4, 13.0, 55.0, 0.0),
        analyze.Stage(8, 13.2, 60.0, 0.0),
        analyze.Stage(16, 20.0, 70.0, 0.0),
    ]
    report = analyze.diagnose(stages, [])
    gains = [item["gain"] for item in report["gain"]]
    print("== 第一个低点不等于平台期 ==")
    print(f"  逐档 gain = {gains}")
    print(
        f"  plateau_at = {report['plateau_at']}；16 档相对 8 档又涨了 "
        f"{report['gain'][-1]['gain']:.1%}"
    )
    print()


def demo_snapshot_order() -> None:
    """analyze.attribute() 的优先级是「每档内部 5xx → 池」，不是全局 5xx 优先。"""
    stages = [
        analyze.Stage(2, 10.0, 50.0, 0.0),
        analyze.Stage(4, 19.0, 55.0, 0.0),
        analyze.Stage(8, 19.5, 120.0, 0.0),
    ]
    pool_full = analyze.Snapshot(concurrency=8, in_flight=8, pool_wait_ms=120)
    has_5xx = analyze.Snapshot(concurrency=8, in_flight=3, server_5xx=20, total=100)
    print("== 快照顺序会改变 analyze.attribute() 的结论 ==")
    for label, snaps in [("池满档在前", [pool_full, has_5xx]), ("5xx 档在前", [has_5xx, pool_full])]:
        verdict = analyze.attribute(analyze.diagnose(stages, snaps))
        print(f"  {label}：analyze.attribute → {verdict}")
    print()


def main() -> None:
    print("== 五组压测快照：按 5xx > 池排队 > 限流 > 服务慢 > 施压端 的顺序判定 ==\n")
    for index, case in enumerate(CASES, 1):
        print_case(index, case)
    demo_order_matters()
    demo_threshold()
    demo_pool_condition()
    demo_compare_with_lab()
    demo_total_zero()
    demo_first_dip()
    demo_snapshot_order()


if __name__ == "__main__":
    main()
