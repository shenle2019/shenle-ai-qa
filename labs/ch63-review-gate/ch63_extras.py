"""第 63 章补充实验：三层门禁的缝到底在哪。

跑法：``.venv\\Scripts\\python.exe labs\\ch63-review-gate\\ch63_extras.py``

只 import 同目录的 ``ch63_cases``，不联网、不装依赖、不改任何既有文件。七组实验各回答一个问题：

1. 三层合并成一层会漏什么——缺一层时 ``all()`` 仍然判通过；
2. 第二层退回时第三层跑没跑——看 ``result.checks`` 里有没有它；
3. ``passed()`` 为什么要有层数条件——手工构造一个「只审一层」的结果；
4. 退回单怎么写——空 note 与同层多条失败；
5. 重入是真修还是只声明——``resubmit`` 与「原检查项重跑」对比；
6. 交接的权限由谁决定——``need_scope`` 从 ``side_effect`` 推导，以及授权表写错等级会崩；
7. 不可逆动作的两个边界——白名单外的动作、拼得出来的令牌。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ch63_cases import (  # noqa: E402
    LAYERS,
    SCOPE_RANK,
    Check,
    GateResult,
    can_handoff,
    gate,
    guard,
    handoff,
    irreversible,
    reject_reason,
    resubmit,
    SAMPLE_BAD,
    SAMPLE_OK,
)


def flat_pass(checks: list[Check]) -> bool:
    """把三层压成一层：所有检查项都为 True 就通过。"""
    return all(c.ok for c in checks)


def section_merge() -> None:
    print("== 1. 三层合并成一层会漏什么 ==")
    missing = [Check("技术规范", True), Check("运行验证", True)]
    print(f"  输入 {len(missing)} 条检查，业务一致性一条没有，其余全 True")
    print(f"    合并成一层：通过={flat_pass(missing)}（全 True，缺口被平均掉）")
    try:
        gate(missing)
    except ValueError as exc:
        print(f"    分三层：拒绝——{exc}")

    bad = [
        Check("业务一致性", False, "验收点对不上需求 3.2"),
        Check("技术规范", True),
        Check("运行验证", True),
    ]
    print(f"  输入 3 条，业务层红一条：合并成一层只能算出 通过={flat_pass(bad)}")
    result = gate(bad)
    print(f"    分三层：通过={result.passed()} 卡在={result.rejected_at} → {reject_reason(result)}")


def section_break() -> None:
    print("\n== 2. 第二层被退回时，第三层跑了吗 ==")
    checks = [
        Check("业务一致性", True),
        Check("技术规范", False, "用例缺期望结果"),
        Check("运行验证", True, "pytest 全绿"),
    ]
    result = gate(checks)
    seen = [c.layer for c in result.checks]
    print(f"  输入 3 层各 1 条；result.checks 只收进 {len(result.checks)} 条：{seen}")
    print(f"  运行验证那条在不在结果里：{'运行验证' in seen}")
    print(f"  通过层={result.passed_layers} 卡在={result.rejected_at}")
    print("  结论：退回单只能写卡在技术规范；写运行验证没过，是编造")


def section_passed() -> None:
    print("\n== 3. passed() 的两个条件 ==")
    partial = GateResult(passed_layers=["业务一致性"])
    print(
        f"  只审第一层且全 True：rejected_at={partial.rejected_at} "
        f"层数={len(partial.passed_layers)} → passed={partial.passed()}"
    )
    full = gate(SAMPLE_OK)
    print(f"  三层都审过：层数={len(full.passed_layers)} → passed={full.passed()}")
    rejected = gate(SAMPLE_BAD)
    print(
        f"  卡在第二层：rejected_at={rejected.rejected_at} "
        f"层数={len(rejected.passed_layers)} → passed={rejected.passed()}"
    )
    print(f"  层数门槛 len(LAYERS)={len(LAYERS)}：少一层就判不过")


def section_reason() -> None:
    print("\n== 4. 退回单写什么 ==")
    blank = gate(
        [
            Check("业务一致性", False),
            Check("技术规范", True),
            Check("运行验证", True),
        ]
    )
    print(f"  note 为空：{reject_reason(blank)}")
    two = gate(
        [
            Check("业务一致性", True),
            Check("技术规范", False, "文件名不符合 snake_case"),
            Check("技术规范", False, "缺 docstring"),
            Check("运行验证", True),
        ]
    )
    print(f"  同层两条失败：{reject_reason(two)}")
    print("  两条都列出来，不是只报第一条——修的人一次改完，不用来回三轮")


def section_resubmit() -> None:
    print("\n== 5. 重入：声明修好 vs 真修好 ==")
    bad = gate(SAMPLE_BAD)
    claimed = resubmit(bad, ["技术规范"])
    print(
        f"  resubmit 只声明：第 {claimed.round} 轮 通过={claimed.passed()} "
        f"检查项备注={[c.note for c in claimed.checks]}"
    )
    still = gate(SAMPLE_BAD, start_round=bad.round + 1)
    print(
        f"  原检查项重跑（没真改）：第 {still.round} 轮 通过={still.passed()} "
        f"仍卡在={still.rejected_at}"
    )
    fixed = [
        Check("业务一致性", True),
        Check("技术规范", True),
        Check("运行验证", True),
    ]
    really = gate(fixed, start_round=bad.round + 1)
    print(f"  真把失败项改绿再重跑：第 {really.round} 轮 通过={really.passed()}")
    print("  结论：resubmit 证明流程通，不证明修复有效；生产里 kept 要换成真实重跑结果")


def section_handoff() -> None:
    print("\n== 6. 交接：权限由动作推导 ==")
    grants = {"writer": "write", "reader": "read", "boss": "admin"}
    for to, side_effect in (("writer", True), ("reader", True), ("reader", False), ("boss", True), ("ghost", True)):
        record = handoff("planner", to, "用例草稿", side_effect=side_effect, grants=grants)
        print(
            f"  planner → {to:<7} side_effect={str(side_effect):<5} "
            f"need={record['need_scope']:<5} allowed={record['allowed']} {record['verdict']}"
        )

    try:
        handoff("planner", "planner", "x", side_effect=False, grants={"planner": "admin"})
    except ValueError as exc:
        print(f"  planner → planner：抛错「{exc}」（调用方的编程错误，越早炸越好）")

    try:
        can_handoff("planner", "writer", "write", {"writer": "读写"})
    except KeyError as exc:
        print(f"  grants 里写中文等级：抛 KeyError {exc}（不是 False，是崩——授权表没校验）")

    big = handoff("planner", "writer", "x" * 5000, side_effect=True, grants=grants)
    print(
        f"  传 5000 字 payload：payload_chars={big['payload_chars']} "
        f"allowed={big['allowed']}（长度只记账，不设限）"
    )
    print(f"  等级顺序 read={SCOPE_RANK['read']} < write={SCOPE_RANK['write']} < admin={SCOPE_RANK['admin']}：高配可以接低活")


def section_guard() -> None:
    print("\n== 7. 不可逆动作：白名单 + 确认令牌 ==")
    cases = [
        ("删除", None),
        ("删除", "confirm-删除"),
        ("删除", "删除"),
        ("删除", "confirm-删除 "),
        ("发布", "confirm-发布"),
        ("清空缓存", None),
        ("读列表", None),
    ]
    for action, token in cases:
        print(
            f"  {action:<5} 名单内={str(irreversible(action)):<5} "
            f"token={token!r:<18} 放行={guard(action, token)}"
        )
    print("  两个边界：名单外一律放行（清空缓存漏登记）；令牌就是 confirm-动作名，知道规则就能拼")


def main() -> None:
    print(f"三层顺序：{LAYERS}\n")
    section_merge()
    section_break()
    section_passed()
    section_reason()
    section_resubmit()
    section_handoff()
    section_guard()
    print("\n== 结论 ==")
    print("  三层不能合并：合并后「缺一层」和「卡在哪层」两个信息同时丢失。")
    print("  失败即停是对的：没跑的层没有结论，退回单只写一个卡点。")
    print("  重入必须从第一层重审：改一层会外溢到上面那层，只审点名层会把外溢放过去。")


if __name__ == "__main__":
    main()
