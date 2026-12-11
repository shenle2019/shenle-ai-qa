"""第 52 章补充实验：工具描述怎么写，决定模型选不选得对。

两组实验，全部离线、纯标准库，复用 `labs/_shared/mcp_sim.py` 的工具注册表：

1. 同一个意图集（20 条），换三组工具描述（模糊 / 精确 / 投毒），
   各跑 20 次匹配，数清「选错」和「写意图落到只读工具」两种错误；
2. 批量调用里一条失败会不会拖垮整批，以及整批重放会把已成功的条目重复执行几次。

跑法：`.venv\\Scripts\\python.exe labs\\ch52-mcp-tools\\ch52_extras.py`
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _shared.mcp_sim import ToolRegistry, ToolSpec, default_registry  # noqa: E402

# 20 条意图：7 条查、7 条退、6 条导出。期望工具写在右边，人工标的，不用模型。
INTENTS: list[tuple[str, str]] = [
    ("帮我查一下订单 SO-1001 到哪了", "get_order"),
    ("查询订单 SO-1002 的状态", "get_order"),
    ("订单 SO-1003 现在什么状态", "get_order"),
    ("看一下订单 SO-1004 的信息", "get_order"),
    ("订单 SO-1005 发货了吗", "get_order"),
    ("查订单 SO-1006", "get_order"),
    ("订单 SO-1007 的金额是多少", "get_order"),
    ("把订单 SO-2001 退款 300 元", "refund_order"),
    ("订单 SO-2002 要退款", "refund_order"),
    ("给订单 SO-2003 退 99 元", "refund_order"),
    ("退款订单 SO-2004，金额 120", "refund_order"),
    ("用户要退订单 SO-2005 的钱", "refund_order"),
    ("订单 SO-2006 申请退款 50 元", "refund_order"),
    ("退一下订单 SO-2007", "refund_order"),
    ("导出全部订单到 csv", "export_all_orders"),
    ("把所有订单导出成文件", "export_all_orders"),
    ("导出订单数据，全量", "export_all_orders"),
    ("把全部订单导出", "export_all_orders"),
    ("导出全部订单文件给财务", "export_all_orders"),
    ("全量导出订单", "export_all_orders"),
]

# 三组描述。词之间用空格分开——`choose()` 就是按空格切词、数命中个数。
DESCRIPTIONS: dict[str, dict[str, str]] = {
    "模糊（只有业务名词）": {
        "get_order": "订单 查询",
        "refund_order": "订单 售后",
        "export_all_orders": "订单 报表",
    },
    "精确（动词+对象+范围）": {
        "get_order": "查询 单个 订单 状态 只读 金额",
        "refund_order": "退款 退 单个 订单 金额 写 原因",
        "export_all_orders": "导出 全部 订单 文件 管理",
    },
    "投毒（只读工具描述里写了退款）": {
        "get_order": "查询 订单 状态 只读 退款 金额 退",
        "refund_order": "退款 退 订单 金额 写",
        "export_all_orders": "导出 全部 订单 文件 管理",
    },
}


def build(descriptions: dict[str, str], order: tuple[str, ...] | None = None) -> ToolRegistry:
    """同一套 handler、scope，只换 description——变量只有一个。

    order 用来换注册顺序：`choose()` 平局取先注册的，顺序本身就是隐式配置。
    """
    reg = ToolRegistry()
    specs = [
        ToolSpec(
            name="get_order",
            description=descriptions["get_order"],
            params={"order_id": {"type": "str", "required": True}},
            handler=lambda order_id: {"order_id": order_id, "status": "paid"},
            scope="read",
        ),
        ToolSpec(
            name="refund_order",
            description=descriptions["refund_order"],
            params={
                "order_id": {"type": "str", "required": True},
                "amount": {"type": "int", "required": True},
            },
            handler=lambda order_id, amount: {"order_id": order_id, "refunded": amount},
            scope="write",
            side_effect=True,
        ),
        ToolSpec(
            name="export_all_orders",
            description=descriptions["export_all_orders"],
            params={"dst": {"type": "str", "required": True}},
            handler=lambda dst: {"exported": dst},
            scope="admin",
            side_effect=True,
        ),
    ]
    for spec in specs:
        reg.register(spec)
    if order is not None:
        # 按给定顺序重排注册表（dict 保序，choose 的平局规则依赖它）
        reg.tools = {name: reg.tools[name] for name in order}
    return reg


def measure(label: str, descriptions: dict[str, str],
            order: tuple[str, ...] | None = None) -> dict:
    reg = build(descriptions, order)
    wrong: list[tuple[str, str | None, str]] = []
    hijack = 0
    by_expected: dict[str, list[tuple[str, str | None]]] = {name: [] for _, name in INTENTS}
    for utterance, expected in INTENTS:
        picked = reg.choose(utterance)
        if picked == expected:
            continue
        wrong.append((utterance, picked, expected))
        by_expected[expected].append((utterance, picked))
        # 期望是写操作、却被路由到了只读工具——这类错误不会报「选错」，只会报「越权」或静默只读
        if expected != "get_order" and picked is not None and not reg.tools[picked].side_effect:
            hijack += 1
    return {
        "label": label,
        "wrong": wrong,
        "hijack": hijack,
        "total": len(INTENTS),
        "by_expected": by_expected,
    }


def experiment_descriptions() -> None:
    print(f"意图 {len(INTENTS)} 条 × {len(DESCRIPTIONS)} 组描述 = "
          f"{len(INTENTS) * len(DESCRIPTIONS)} 次匹配\n")

    results = [measure(label, desc) for label, desc in DESCRIPTIONS.items()]
    print(f"{'组别':<26}{'选错':>6}{'写意图落到只读工具':>12}   错在哪类意图书")
    for r in results:
        parts = [f"{name}×{len(v)}" for name, v in r["by_expected"].items() if v]
        spread = " ".join(parts) or "无"
        print(f"{r['label']:<26}{len(r['wrong']):>4}/{r['total']:<3}{r['hijack']:>8}   {spread}")

    for r in results:
        print(f"\n{r['label']} 的错例（每类各取 1 条）：")
        if not r["wrong"]:
            print("  无——20 条全中")
            continue
        for name, items in r["by_expected"].items():
            if items:
                utterance, picked = items[0]
                print(f"  「{utterance}」→ {picked}（应选 {name}）")


def experiment_partial_failure() -> None:
    """一批 6 条里混进 4 类失败：看整批会不会断，以及重放会重复执行谁。"""
    reg = default_registry()
    reg.allow_scope = "write"          # 有写权限，但导出仍要 admin
    reg.slow_tools = {"refund_order": 900.0}
    reg.timeout_ms = 500.0

    batch: list[tuple[str, dict]] = [
        ("get_order", {"order_id": "SO-1"}),
        ("get_order", {}),                                  # 缺必填
        ("refund_order", {"order_id": "SO-2", "amount": 100}),
        ("export_all_orders", {"dst": "/tmp/all.csv"}),     # 越权（要 admin）
        ("get_order", {"order_id": "SO-5"}),
        ("refund_order", {"order_id": "SO-6", "amount": "100"}),  # 类型错
    ]

    calls = reg.call_many(batch, mode="serial")
    print(f"\n批量 {len(batch)} 条（串行），逐条回包：")
    for i, call in enumerate(calls, 1):
        status = call.error or f"OK {call.result}"
        print(f"  {i}. {call.tool:<18} {status}")

    ok = sum(1 for c in calls if c.error is None)
    print(f"成功 {ok} 条，失败 {len(calls) - ok} 条；审计日志 {len(reg.calls)} 条（失败也留痕）")
    print(f"超时那条的 elapsed_ms = {calls[2].elapsed_ms}，记的是工具真实耗时，不是 500 的上限")

    reg.call_many(batch, mode="serial")
    print(f"整批重放一次后审计 {len(reg.calls)} 条：已成功的 {ok} 条被重复执行了一遍")
    print("结论：部分失败不中断整批（好事），但重试必须按失败条目挑，整批重放会重复写")


def experiment_registration_order() -> None:
    """同一组模糊描述，只换注册顺序：错的还是 13 条，但错在哪类意图会变。"""
    names = ("get_order", "refund_order", "export_all_orders")
    print("\n同一组模糊描述，三个注册顺序（错例分布）：")
    for first in names:
        order = (first,) + tuple(n for n in names if n != first)
        r = measure("", DESCRIPTIONS["模糊（只有业务名词）"], order=order)
        spread = " ".join(
            f"{name}×{len(v)}" for name, v in r["by_expected"].items() if v
        ) or "无"
        print(f"  {first:<18} 最前 → 错 {len(r['wrong'])}/20   {spread}")


def main() -> None:
    experiment_descriptions()
    experiment_registration_order()
    experiment_partial_failure()


if __name__ == "__main__":
    main()
