#!/usr/bin/env python
"""第 37 章补充实验：把「标记透传 / 影子落库 / 真流量污染」跑成一条四跳链路。

不联网、不依赖第三方库，直接跑::

    .\.venv\Scripts\python.exe labs\ch37-chain\ch37_extras.py
    .\.venv\Scripts\python.exe labs\ch37-chain\ch37_extras.py --check

和同目录 chain.py 的分工：

- chain.py 给的是判定原语：``is_shadow()`` 认不认这条请求、``make_prefix()`` 造前缀、
  ``check_isolation()`` 数一批值里有几条没带前缀；
- 本文件把原语放进「网关 -> 订单 -> 库存 -> 支付」四跳里，让三条路径各丢一次标，
  看标记丢在哪一跳、影子数据写进了哪套库、前缀扫描能不能抓到、真用户的库存
  与扣款有没有被改。

样本是写死的常量，同一台机器重复跑，输出逐字相同。
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from chain import Traffic, check_isolation, is_shadow, make_prefix  # noqa: E402

RUN_ID = "20261211"
PREFIX = make_prefix(RUN_ID)          # qa_20261211_
PROD_STOCK = 100                      # 压测前真实库存
SHADOW_UNITS = 5                      # 影子单要买的件数
REAL_UNITS = 2                        # 压测后真实用户买的件数
UNIT_PRICE = 199.0                    # 单价，用来算真实扣款


@dataclass(frozen=True)
class Hop:
    """链路上的一跳。writes 为 True 表示这一跳会落库。"""

    name: str
    writes: bool


HOPS = (
    Hop("gateway", False),
    Hop("order", True),
    Hop("inventory", True),
    Hop("payment", True),
)


@dataclass(frozen=True)
class Path:
    """一条压测流量的透传路径。

    drop_at: 这一跳**读完标记后**不往后传 header（模拟中间件/异步线程丢标）。
    keep_biz_id: 丢标后下游还能不能从业务单号里拿到 ``qa_`` 前缀。
    """

    name: str
    drop_at: str | None = None
    keep_biz_id: bool = False


PATHS = (
    Path("P1 全透传"),
    Path("P2 order 丢标（单号还带前缀）", drop_at="order", keep_biz_id=True),
    Path("P3 order 丢标 + 下游改号", drop_at="order", keep_biz_id=False),
)


@dataclass(frozen=True)
class HopTrace:
    """一跳看到的东西：标记、前缀、判定、写向、写入的 ID。"""

    hop: str
    shadow: bool
    prefix: str
    store: str        # "shadow" / "prod" / ""（只读跳）
    write_id: str     # 只读跳为空串


@dataclass(frozen=True)
class RunResult:
    path: Path
    traces: tuple[HopTrace, ...]
    shadow_writes: int
    prod_rows: tuple[str, ...]

    @property
    def prod_detectable(self) -> list[str]:
        return [value for value in self.prod_rows if value.startswith(PREFIX)]

    @property
    def prod_invisible(self) -> list[str]:
        return [value for value in self.prod_rows if not value.startswith(PREFIX)]

    @property
    def blind_hop(self) -> str:
        for trace in self.traces:
            if not trace.shadow:
                return trace.hop
        return "-"


def simulate(path: Path) -> RunResult:
    """按路径跑一遍四跳，返回每一跳看到的东西。"""
    headers = Traffic(shadow=True, prefix=PREFIX).tag()
    order_id = ""
    traces: list[HopTrace] = []

    for hop in HOPS:
        shadow = is_shadow(headers)
        prefix = headers.get("X-Data-Prefix", "")
        store = ""
        write_id = ""

        if hop.writes:
            if shadow:
                store, write_id = "shadow", f"{prefix}{hop.name}_01"
            else:
                store = "prod"
                if path.keep_biz_id and order_id:
                    write_id = f"{order_id}-{hop.name}"
                else:
                    write_id = f"{hop.name.upper()}-9001"
            if hop.name == "order":
                order_id = write_id

        traces.append(HopTrace(hop.name, shadow, prefix, store, write_id))

        if hop.name == path.drop_at:
            headers = {}
            if not path.keep_biz_id:
                order_id = ""

    prod_rows = tuple(trace.write_id for trace in traces if trace.store == "prod")
    return RunResult(
        path=path,
        traces=tuple(traces),
        shadow_writes=sum(1 for trace in traces if trace.store == "shadow"),
        prod_rows=prod_rows,
    )


def stock_after(result: RunResult) -> int:
    """真库库存：库存跳写进了真库，就说明影子单真扣了库存。"""
    leaked = any(trace.hop == "inventory" and trace.store == "prod" for trace in result.traces)
    return PROD_STOCK - (SHADOW_UNITS if leaked else 0) - REAL_UNITS


def charged(result: RunResult) -> float:
    """真库扣款：支付跳写进了真库，就说明真实账户被扣了钱。"""
    return UNIT_PRICE if any(trace.hop == "payment" and trace.store == "prod" for trace in result.traces) else 0.0


def _width(text: str) -> int:
    """终端显示宽度：中文算 2 列。"""
    return sum(2 if ord(ch) > 127 else 1 for ch in text)


def _pad(text: str, width: int, align: str = "<") -> str:
    fill = " " * max(width - _width(text), 0)
    return fill + text if align == ">" else text + fill


def demo_propagation(results: list[RunResult]) -> None:
    print("== 1. 标记透传：哪一跳开始看不见 ==")
    print(_pad("路径", 34) + "  " + _pad("看到影子", 10, ">") + "  " + _pad("第一跳盲点", 12)
          + "  " + _pad("真库写", 8, ">") + "  " + _pad("可回收", 8, ">")
          + "  " + _pad("不可见", 8, ">"))
    for result in results:
        seen = sum(1 for trace in result.traces if trace.shadow)
        print(_pad(result.path.name, 34) + "  " + _pad(f"{seen}/{len(HOPS)}", 10, ">")
              + "  " + _pad(result.blind_hop, 12) + "  " + _pad(str(len(result.prod_rows)), 8, ">")
              + "  " + _pad(str(len(result.prod_detectable)), 8, ">")
              + "  " + _pad(str(len(result.prod_invisible)), 8, ">"))
    print("判断：header 在 order 那一跳被清空，后面两跳就把压测单当真实单处理；")
    print("      P2 的真库写还能靠业务单号里的 qa_ 前缀回收，P3 自己编号，前缀也一起丢了。")


def demo_traces(results: list[RunResult]) -> None:
    print("\n== 2. 每一跳看到的标记与去向 ==")
    for result in results:
        print(f"[{result.path.name}]")
        print(_pad("跳", 12) + "  " + _pad("X-Shadow", 10, ">") + "  " + _pad("看到前缀", 18)
              + "  " + _pad("判定", 8) + "  " + _pad("去向", 10) + "写入 ID")
        for trace in result.traces:
            store = {"shadow": "影子库", "prod": "真库", "": "只读"}[trace.store]
            print(_pad(trace.hop, 12)
                  + "  " + _pad("1" if trace.shadow else "0", 10, ">")
                  + "  " + _pad(trace.prefix or "-", 18)
                  + "  " + _pad("影子" if trace.shadow else "真实", 8)
                  + "  " + _pad(store, 10)
                  + (trace.write_id or "-"))
        print()


def demo_contamination(results: list[RunResult]) -> None:
    print("== 3. 真流量被污染了吗 ==")
    expected = PROD_STOCK - REAL_UNITS
    print(f"基准：压测前库存 {PROD_STOCK} 件，影子单买 {SHADOW_UNITS} 件，"
          f"压测后真实用户买 {REAL_UNITS} 件 -> 库存应为 {expected}。")
    print(_pad("路径", 34) + "  " + _pad("库存", 8, ">") + "  " + _pad("对账差", 8, ">")
          + "  " + _pad("真库带前缀行", 14, ">") + "  " + _pad("真实扣款(元)", 12, ">")
          + "  " + _pad("前缀扫描命中", 14, ">"))
    for result in results:
        stock = stock_after(result)
        hits = len(result.prod_detectable)
        print(_pad(result.path.name, 34) + "  " + _pad(str(stock), 8, ">")
              + "  " + _pad(str(expected - stock), 8, ">")
              + "  " + _pad(str(hits), 14, ">")
              + "  " + _pad(f"{charged(result):.2f}", 12, ">")
              + "  " + _pad(str(hits), 14, ">"))

    p2 = results[1]
    p3 = results[2]
    print()
    print("两套检测手段的差别：")
    print(f"- 前缀扫描（prod 表里带 {PREFIX} 的行）：P2 命中 {len(p2.prod_detectable)} 条，"
          f"P3 命中 {len(p3.prod_detectable)} 条。P3 的 2 条真库写不带前缀，扫不出来。")
    leak = check_isolation(list(p3.prod_rows), PREFIX)
    print(f"- check_isolation(P3 的真库写)：{leak}")
    print("  它数的是「这批值里有几条没带前缀」，所以 P3 报 leaked=2；但它分不清这 2 条")
    print("  是脏数据还是正常数据——拿它扫真库，只能发现「没前缀的新行」，发现不了就地 UPDATE。")
    print(f"- 库存对账：P1 差 {expected - stock_after(results[0])} 件，"
          f"P2 差 {expected - stock_after(p2)} 件，P3 差 {expected - stock_after(p3)} 件；")
    print("  影子单真扣库存时，不管有没有前缀，账都对不上。")
    print("判断：前缀能兜住「新增且带前缀」的数据，兜不住「就地改」和「自己编号」；")
    print("      影子库之外，还要有库存/金额的对账，才知道真流量有没有被改。")


def main() -> int:
    results = [simulate(path) for path in PATHS]
    demo_propagation(results)
    demo_traces(results)
    demo_contamination(results)
    return 0


def check() -> int:
    results = {path.name: simulate(path) for path in PATHS}
    p1 = results["P1 全透传"]
    p2 = results["P2 order 丢标（单号还带前缀）"]
    p3 = results["P3 order 丢标 + 下游改号"]
    expected = PROD_STOCK - REAL_UNITS
    checks = [
        ("P1 四跳都看到影子", all(trace.shadow for trace in p1.traces)),
        ("P1 没有真库写", len(p1.prod_rows) == 0),
        ("P1 库存 98", stock_after(p1) == expected),
        ("P1 无真实扣款", charged(p1) == 0.0),
        ("P2 第一跳盲点是 inventory", p2.blind_hop == "inventory"),
        ("P2 两行真库写都带前缀", len(p2.prod_detectable) == 2 and not p2.prod_invisible),
        ("P2 库存 93", stock_after(p2) == 93),
        ("P2 真实扣款 199", charged(p2) == UNIT_PRICE),
        ("P3 前缀扫描 0 命中", len(p3.prod_detectable) == 0),
        ("P3 两行真库写都不可见", len(p3.prod_invisible) == 2),
        ("P3 库存 93", stock_after(p3) == 93),
        ("check_isolation 对 P3 报 2 条 leaked", check_isolation(list(p3.prod_rows), PREFIX)["leaked"] == list(p3.prod_rows)),
        ("simulate 可复现", simulate(PATHS[2]) == p3),
    ]
    for name, ok in checks:
        print(f"  {'OK  ' if ok else 'FAIL'} {name}")
    failed = [name for name, ok in checks if not ok]
    print(f"CHECK {'OK' if not failed else 'FAILED'}（{len(checks) - len(failed)}/{len(checks)}）")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(check() if "--check" in sys.argv else main())
