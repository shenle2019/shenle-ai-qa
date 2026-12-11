"""第 29 章补充实验：重试策略的账本。

不连真机、不装第三方库。把「固定重试 / 指数退避 / 只重试幂等操作」放进同一张表，
用逻辑时钟记账：每次调用算 0.2 秒，等待时间按策略累加，不真的 sleep。这样同一份
输出每次都能复现，表里的数字可以逐项对账。

四个场景：

- 瞬时抖动：0.2 秒内恢复，第二次调用就能成功；
- 慢恢复：1.4 秒才恢复，固定间隔的第三次调用（1.0 秒）仍然失败，退避的第三次（1.5 秒）能成功；
- 永久故障：永远不恢复，重试只增加调用次数；
- 提交订单：非幂等，第一次调用服务端已受理但客户端超时，重试会重复下单。

用法::

    .\\.venv\\Scripts\\python.exe labs\\ch29-stability\\ch29_extras.py
    .\\.venv\\Scripts\\python.exe labs\\ch29-stability\\ch29_extras.py --check
"""

from __future__ import annotations

import sys
import unicodedata
from dataclasses import dataclass

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # Windows 终端默认 GBK，统一成 UTF-8

CALL_SECONDS = 0.2  # 一次调用（点一下、查一次）的逻辑耗时
ATTEMPTS = 3  # 与 stability.retry 的默认值一致
DELAY = 0.5  # 首次重试间隔
BACKOFF = 2.0  # 退避倍数
POLICIES = ("fixed", "backoff", "idem_only")
POLICY_NAMES = {"fixed": "固定重试", "backoff": "指数退避", "idem_only": "只重试幂等"}


@dataclass(frozen=True)
class Scenario:
    """一次操作在不同失败模式下的表现。"""

    key: str
    title: str
    idempotent: bool
    recover_at: float | None = None  # 幂等场景：逻辑时刻 >= 它才恢复；None 表示永不恢复
    timeout_then_done: bool = False  # 非幂等场景：第一次已受理，但客户端只看到超时


SCENARIOS = (
    Scenario("blip", "瞬时抖动", idempotent=True, recover_at=0.2),
    Scenario("slow", "慢恢复", idempotent=True, recover_at=1.4),
    Scenario("dead", "永久故障", idempotent=True, recover_at=None),
    Scenario("submit", "提交订单", idempotent=False, timeout_then_done=True),
)


@dataclass
class World:
    """记录真实发生的调用与副作用。charges 是「服务端真扣了几次」。"""

    calls: int = 0
    charges: int = 0

    def call(self, scenario: Scenario, at: float) -> str:
        self.calls += 1
        if scenario.timeout_then_done:
            self.charges += 1
            return "timeout" if self.calls == 1 else "ok"
        if scenario.recover_at is not None and at >= scenario.recover_at:
            return "ok"
        return "fail"


@dataclass
class Result:
    scenario: Scenario
    policy: str
    ok: bool
    attempts: int
    calls: int
    waited: float
    total: float
    last_at: float
    charges: int
    note: str = ""


def simulate(scenario: Scenario, policy: str) -> Result:
    """按策略跑一遍场景，返回结果与账本。"""
    world = World()
    waited = 0.0
    now = 0.0
    limit = ATTEMPTS
    if policy == "idem_only" and not scenario.idempotent:
        limit = 1  # 非幂等操作一次都不重试
    ok = False
    note = ""
    attempt = 0
    for attempt in range(1, limit + 1):
        outcome = world.call(scenario, now)
        if outcome == "ok":
            ok = True
            break
        if outcome == "timeout":
            note = "服务端已受理"
        if attempt < limit:
            pause = DELAY * (BACKOFF ** (attempt - 1)) if policy == "backoff" else DELAY
            waited += pause
            now += pause
    total = world.calls * CALL_SECONDS + waited
    return Result(scenario, policy, ok, attempt, world.calls, waited, total, now, world.charges, note)


def display_width(text: str) -> int:
    """中文按两个字符宽计算，否则表格在终端里会歪。"""
    return sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in text)


def pad(text: str, width: int, align: str = "left") -> str:
    space = max(0, width - display_width(text))
    if align == "right":
        return " " * space + text
    return text + " " * space


def row(cells: tuple[str, ...], widths: tuple[int, ...], aligns: tuple[str, ...] = ()) -> str:
    aligns = aligns or ("left",) * len(cells)
    return "  ".join(pad(cell, width, align) for cell, width, align in zip(cells, widths, aligns))


def charge_text(result: Result) -> str:
    if result.charges == 0:
        return "-"
    if result.policy == "idem_only":
        return f"{result.charges} 单（已成，客户端不知道）"
    if result.charges > 1:
        return f"{result.charges} 单（重复）"
    return f"{result.charges} 单"


def run_all() -> list[Result]:
    return [simulate(scenario, policy) for scenario in SCENARIOS for policy in POLICIES]


def print_table(results: list[Result]) -> None:
    widths = (14, 14, 12, 12, 6, 8, 8, 8, 24)
    aligns = ("left", "left", "left", "left", "right", "right", "right", "right", "left")
    print(row(("场景", "操作性质", "策略", "结果", "尝试", "调用秒", "等待秒", "合计秒", "服务端副作用"), widths, aligns))
    print("-" * 112)
    for result in results:
        status = "成功" if result.ok else "失败"
        if result.note and not result.ok:
            status = "超时"
        print(
            row(
                (
                    result.scenario.title,
                    "幂等查询" if result.scenario.idempotent else "非幂等提交",
                    POLICY_NAMES[result.policy],
                    status,
                    str(result.attempts),
                    f"{result.calls * CALL_SECONDS:.2f}",
                    f"{result.waited:.2f}",
                    f"{result.total:.2f}",
                    charge_text(result),
                ),
                widths,
                aligns,
            )
        )


def print_amplification(results: list[Result]) -> None:
    index = {(r.scenario.key, r.policy): r for r in results}
    dead_fixed = index[("dead", "fixed")]
    dead_back = index[("dead", "backoff")]
    slow_fixed = index[("slow", "fixed")]
    slow_back = index[("slow", "backoff")]
    submit_fixed = index[("submit", "fixed")]
    submit_idem = index[("submit", "idem_only")]
    print("\n=== 2. 重试放大：三条边界 ===")
    print(
        f"[尝试放大] 永久故障：1 次操作变成固定 {dead_fixed.calls} 次 / 退避 {dead_back.calls} 次调用，"
        f"成功率 0 → 0，收益为零"
    )
    print(
        f"[时间放大] 永久故障：固定 {dead_fixed.total:.2f}s，退避 {dead_back.total:.2f}s，"
        f"退避多花 {dead_back.total - dead_fixed.total:.2f}s 仍然失败"
    )
    print(
        f"[副作用放大] 提交订单：固定重试扣 {submit_fixed.charges} 单（重复），"
        f"只重试幂等扣 {submit_idem.charges} 单但客户端只能报超时"
    )
    print(
        f"[收益边界] 慢恢复：固定间隔第 {slow_fixed.attempts} 次在 {slow_fixed.last_at:.2f}s 仍失败，"
        f"退避第 {slow_back.attempts} 次在 {slow_back.last_at:.2f}s 成功；"
        f"抖动场景两者都在第 2 次成功，退避没有额外收益"
    )


def expected_calls(fail_rate: float, attempts: int = ATTEMPTS) -> float:
    """独立失败假设下，截至第 attempts 次的期望调用次数：1 + q + q^2 + ..."""
    return sum(fail_rate**i for i in range(attempts))


def print_math() -> None:
    print("\n=== 3. 独立失败假设下的期望账（attempts=3） ===")
    widths = (10, 10, 12, 14)
    aligns = ("right", "right", "right", "right")
    print(row(("单次失败率", "最终成功率", "期望调用", "相对单次放大"), widths, aligns))
    print("-" * 52)
    for fail_rate in (0.1, 0.3, 0.5):
        calls = expected_calls(fail_rate)
        success = 1 - fail_rate**ATTEMPTS
        print(
            row(
                (f"{fail_rate:.0%}", f"{success:.1%}", f"{calls:.2f}", f"{calls:.2f}x"),
                widths,
                aligns,
            )
        )
    print("说明：q 越小，重试越划算；q=0.5 时仍有 12.5% 最终失败，且平均多打 75% 的调用。")


def check() -> int:
    results = {(r.scenario.key, r.policy): r for r in run_all()}
    cases = [
        ("瞬时抖动/固定重试在第 2 次成功", results[("blip", "fixed")].ok and results[("blip", "fixed")].attempts == 2),
        ("慢恢复/固定重试 3 次全失败", not results[("slow", "fixed")].ok and results[("slow", "fixed")].attempts == 3),
        ("慢恢复/退避第 3 次成功", results[("slow", "backoff")].ok and results[("slow", "backoff")].attempts == 3),
        ("永久故障/固定重试打满 3 次", not results[("dead", "fixed")].ok and results[("dead", "fixed")].calls == 3),
        ("提交订单/只重试幂等只扣 1 单", results[("submit", "idem_only")].charges == 1),
        ("提交订单/固定重试扣 2 单", results[("submit", "fixed")].charges == 2),
        ("提交订单/只重试幂等报失败", not results[("submit", "idem_only")].ok),
        ("期望调用公式 q=0.1 时为 1.11", abs(expected_calls(0.1) - 1.11) < 1e-9),
    ]
    failed = [name for name, passed in cases if not passed]
    for name in failed:
        print(f"[check] 失败：{name}")
    print(f"[check] {len(cases) - len(failed)}/{len(cases)} 通过")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    if "--check" in argv:
        return check()
    print("=== 1. 四种失败模式 × 三种策略（逻辑时钟，每次调用 0.2s） ===")
    results = run_all()
    print_table(results)
    print_amplification(results)
    print_math()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
