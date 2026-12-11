"""第 32 章补充实验：用纯标准库把「平均值骗人」和「分位口径」算给你看。

跑法::

    .\.venv\Scripts\python.exe labs\ch32-perf-basics\ch32_extras.py
    .\.venv\Scripts\python.exe labs\ch32-perf-basics\ch32_extras.py --check

和 `metrics_demo.py` 的分工：那边要起 HTTP 服务、装 requests，证明「真压一遍是什么样」；
这边只用 random 造固定种子的样本，专门把三件事钉死：

1. 加一条长尾，均值只涨一点点，P99 直接翻倍；
2. 同一批样本、换一种分位算法（线性插值 vs 最近秩），结果差出几个百分点，
   而样本量越大差得越小；
3. TPS 除以「计划时长」还是「实际窗口」，能差出 4%——以及 Little's Law 用均值
   和用 P99 反推出来的容量差多少。

样本全部由 ``random.Random(BASE_SEED)`` 生成，同一台机器上重复跑结果逐位相同。
"""

from __future__ import annotations

import math
import random
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

BASE_SEED = 20261211
BATCH = 1000
# 尾部样本 11 个：11/1000 = 1.1%，刚好超过 1%，P99 才会落在尾部那批值上。
# 如果只放 10 个（正好 1%），(n-1)*0.99 会插值到「最后一个快样本」和「第一个慢样本」
# 之间，P99 反而贴着快样本，测不出长尾。
TAIL = 11
BASE_TAIL_MS = 180.0
LONG_TAIL_MS = 360.0

# 小样本批次：模拟「10 个并发各跑一轮，只收下 10 个样本」。
# 值刻意排好序，方便手算；真实跑出来的样本不会这么齐。
SMALL_BATCH = [96.0, 98.0, 99.0, 100.0, 101.0, 102.0, 104.0, 108.0, 210.0, 480.0]

# metrics_demo.py 那次实测的记录：194 个请求，计划跑 3 秒，实际窗口 3.13 秒。
MEASURED_COUNT = 194
PLANNED_WINDOW_S = 3.0
ACTUAL_WINDOW_S = 3.13
MEASURED_AVG_MS = 159.29


def make_samples(n: int = BATCH, seed: int = BASE_SEED) -> list[float]:
    """989 个 90~110ms 的快样本 + 11 个 180ms 的慢样本（未排序）。"""
    rng = random.Random(seed)
    fast = [round(90 + rng.random() * 20, 2) for _ in range(n - TAIL)]
    return fast + [BASE_TAIL_MS] * TAIL


def with_long_tail(samples: list[float]) -> list[float]:
    """把尾部 11 个样本从 180ms 拉到 360ms，样本量不变。"""
    body = list(samples[: len(samples) - TAIL])
    return body + [LONG_TAIL_MS] * TAIL


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def percentile_linear(values: list[float], p: float) -> float:
    """线性插值，和 `labs/_shared/perf.py:25` 的实现逐行一致。"""
    if not values:
        return 0.0
    if not 0 <= p <= 100:
        raise ValueError("p 必须在 0~100 之间")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * p / 100
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def percentile_nearest_rank(values: list[float], p: float) -> float:
    """最近秩（NIST 口径）：第 ceil(p/100 * N) 个样本，1-based，不插值。"""
    if not values:
        return 0.0
    if not 0 <= p <= 100:
        raise ValueError("p 必须在 0~100 之间")
    ordered = sorted(values)
    rank = math.ceil(p / 100 * len(ordered))
    index = min(max(rank - 1, 0), len(ordered) - 1)
    return ordered[index]


def tps(count: int, window_s: float) -> float:
    if window_s <= 0:
        raise ValueError("窗口必须大于 0")
    return count / window_s


def little_law(concurrency: float, avg_rt_s: float) -> float:
    if avg_rt_s <= 0:
        raise ValueError("平均响应时间必须大于 0")
    return concurrency / avg_rt_s


def _gap_pct(linear: float, nearest: float) -> float:
    """两个口径差多少（百分点，相对最近秩结果）。"""
    if nearest == 0:
        return 0.0
    return (linear - nearest) / nearest * 100


def _width(text: str) -> int:
    """终端显示宽度：中文算 2 列。"""
    return sum(2 if ord(ch) > 127 else 1 for ch in text)


def _pad(text: str, width: int, align: str = "<") -> str:
    fill = " " * max(width - _width(text), 0)
    return fill + text if align == ">" else text + fill


def demo_average_lies() -> None:
    base = make_samples()
    tail = with_long_tail(base)

    rows = [
        ("均值(ms)", mean(base), mean(tail)),
        ("P50(ms)", percentile_linear(base, 50), percentile_linear(tail, 50)),
        ("P90(ms)", percentile_linear(base, 90), percentile_linear(tail, 90)),
        ("P99(ms)", percentile_linear(base, 99), percentile_linear(tail, 99)),
        ("最大(ms)", max(base), max(tail)),
    ]
    print("== 1. 同一批样本，只把尾部 11 个从 180ms 拉到 360ms ==")
    print(f"样本量 {len(base)}，尾部占比 {TAIL / len(base):.1%}")
    print(_pad("指标", 12) + _pad("加长尾前", 12, ">") + _pad("加长尾后", 12, ">") + _pad("变化", 12, ">"))
    for name, before, after in rows:
        print(_pad(name, 12) + _pad(f"{before:.2f}", 12, ">") + _pad(f"{after:.2f}", 12, ">")
              + _pad(f"{(after - before) / before:.1%}", 12, ">"))
    mean_change = (mean(tail) - mean(base)) / mean(base)
    p99_change = (percentile_linear(tail, 99) - percentile_linear(base, 99)) / percentile_linear(base, 99)
    print(f"判断：均值只涨 {mean_change:.1%}，P99 涨 {p99_change:.0%}；")
    print(f"      只看均值会得出「几乎没变化」，而 {TAIL / len(base):.1%} 的用户从 180ms 变成 360ms。")


def demo_algorithm_gap() -> None:
    print("\n== 2. 同一批样本，线性插值 vs 最近秩 ==")
    print(f"小样本（n={len(SMALL_BATCH)}）：{' '.join(f'{v:g}' for v in SMALL_BATCH)}")
    print(_pad("分位", 8) + _pad("线性插值", 12, ">") + _pad("最近秩", 12, ">")
          + _pad("差值", 12, ">") + _pad("差(百分点)", 14, ">"))
    for p in (50, 90, 95, 99):
        linear = percentile_linear(SMALL_BATCH, p)
        nearest = percentile_nearest_rank(SMALL_BATCH, p)
        print(_pad(f"P{p}", 8) + _pad(f"{linear:.1f}", 12, ">") + _pad(f"{nearest:.1f}", 12, ">")
              + _pad(f"{linear - nearest:.1f}", 12, ">") + _pad(f"{_gap_pct(linear, nearest):.1f}%", 14, ">"))

    print("\n同样两种算法，换成 n=1000 的那一批：")
    full = make_samples()
    print(_pad("分位", 8) + _pad("线性插值", 12, ">") + _pad("最近秩", 12, ">")
          + _pad("差值(ms)", 12, ">") + _pad("差(百分点)", 14, ">"))
    for p in (50, 90, 95, 99):
        linear = percentile_linear(full, p)
        nearest = percentile_nearest_rank(full, p)
        print(_pad(f"P{p}", 8) + _pad(f"{linear:.2f}", 12, ">") + _pad(f"{nearest:.2f}", 12, ">")
              + _pad(f"{linear - nearest:.2f}", 12, ">") + _pad(f"{_gap_pct(linear, nearest):.2f}%", 14, ">"))
    print("判断：n=10 时同一个 P95 两口径差 121.5ms（25 个百分点），")
    print("      n=1000 时 P95 的插值权重只有 0.05 个样本间距，差值缩到 0.1ms 以内；")
    print("      差多少不是重点，报告里不写「用哪种、样本多少」才是问题。")


def demo_tps_window() -> None:
    print("\n== 3. TPS 除以哪个窗口 ==")
    planned = tps(MEASURED_COUNT, PLANNED_WINDOW_S)
    actual = tps(MEASURED_COUNT, ACTUAL_WINDOW_S)
    print(f"样本 {MEASURED_COUNT} 个，计划 3.00s，实际窗口 3.13s")
    print(f"按计划时长  {MEASURED_COUNT} / {PLANNED_WINDOW_S:.2f} = {planned:.2f} TPS")
    print(f"按实际窗口  {MEASURED_COUNT} / {ACTUAL_WINDOW_S:.2f} = {actual:.2f} TPS")
    print(f"差值 {planned - actual:.2f} TPS（{(planned - actual) / actual:+.1%}），样本越多、窗口越短，误差越大。")


def demo_little_law() -> None:
    print("\n== 4. Little's Law：用均值还是用 P99 估容量 ==")
    tail = with_long_tail(make_samples())
    avg_s = mean(tail) / 1000
    p99_s = percentile_linear(tail, 99) / 1000
    print(f"均值 {avg_s * 1000:.2f}ms，P99 {p99_s * 1000:.2f}ms（带长尾的那一批）")
    for concurrency in (5, 10, 20):
        print(f"并发 {concurrency:>2}  按均值 -> {little_law(concurrency, avg_s):6.1f} TPS"
              f"  按 P99 -> {little_law(concurrency, p99_s):6.1f} TPS")
    need_avg = 100 * avg_s
    need_p99 = 100 * p99_s
    print(f"要扛 100 TPS：按均值只需 {need_avg:.1f} 个并发，按 P99 要 {need_p99:.1f} 个。")
    print("判断：Little's Law 严格成立用的是平均 RT；拿 P99 算是给容量留头寸，")
    print("      两个数都要报，别把「按 P99 估的并发」说成「实测并发」。")


def main() -> int:
    demo_average_lies()
    demo_algorithm_gap()
    demo_tps_window()
    demo_little_law()
    return 0


def check() -> int:
    base = make_samples()
    tail = with_long_tail(base)
    small_p95_linear = percentile_linear(SMALL_BATCH, 95)
    small_p95_nearest = percentile_nearest_rank(SMALL_BATCH, 95)
    checks = [
        ("样本可复现", make_samples() == base),
        ("样本量 1000", len(base) == BATCH),
        ("加长尾后样本量不变", len(tail) == len(base)),
        ("均值变化小于 5%", abs(mean(tail) - mean(base)) / mean(base) < 0.05),
        ("P99 翻倍", percentile_linear(tail, 99) == 2 * percentile_linear(base, 99)),
        ("p99 恰为 360", percentile_linear(tail, 99) == LONG_TAIL_MS),
        ("线性插值 P50 在 90~110 之间", 90 <= percentile_linear(base, 50) <= 110),
        ("最近秩结果必是样本之一", percentile_nearest_rank(SMALL_BATCH, 95) in SMALL_BATCH),
        ("小样本 P95 两口径差超 10 个百分点", abs(_gap_pct(small_p95_linear, small_p95_nearest)) > 10),
        ("计划口径 TPS 偏高", tps(MEASURED_COUNT, PLANNED_WINDOW_S) > tps(MEASURED_COUNT, ACTUAL_WINDOW_S)),
        ("Little's Law 可逆算", abs(little_law(10, 0.1) - 100.0) < 1e-9),
    ]
    for name, ok in checks:
        print(f"  {'OK  ' if ok else 'FAIL'} {name}")
    failed = [name for name, ok in checks if not ok]
    print(f"CHECK {'OK' if not failed else 'FAILED'}（{len(checks) - len(failed)}/{len(checks)}）")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(check() if "--check" in sys.argv else main())
