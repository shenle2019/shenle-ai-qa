"""第 62 章用例：三层审核门禁与多 Agent 交接边界。

交付不是「跑一遍看没报错」。三层审核把验收拆成三问：业务对不对、规范合不合、真能跑吗。
任一层不通过就退回，修完从第一层重审——这不是官僚，是因为改一处会连带影响上一层。
多 Agent 交接同理：谁能读、谁能写、谁能发布，必须写在边界里而不是靠自觉。
"""

from __future__ import annotations

from dataclasses import dataclass, field

LAYERS = ("业务一致性", "技术规范", "运行验证")

SCOPE_RANK = {"read": 1, "write": 2, "admin": 3}


@dataclass
class Check:
    layer: str
    ok: bool
    note: str = ""

    def __post_init__(self) -> None:
        if self.layer not in LAYERS:
            raise ValueError(f"未知层级：{self.layer}")


@dataclass
class GateResult:
    checks: list[Check] = field(default_factory=list)
    passed_layers: list[str] = field(default_factory=list)
    rejected_at: str | None = None
    round: int = 1

    def passed(self) -> bool:
        return self.rejected_at is None and len(self.passed_layers) == len(LAYERS)


def gate(checks: list[Check], start_round: int = 1) -> GateResult:
    """逐层审核：遇到第一个不通过就退回，后面的层不再看。"""
    result = GateResult(round=start_round)
    for layer in LAYERS:
        layer_checks = [c for c in checks if c.layer == layer]
        if not layer_checks:
            raise ValueError(f"缺少 {layer} 层的检查项")
        result.checks.extend(layer_checks)
        if all(c.ok for c in layer_checks):
            result.passed_layers.append(layer)
            continue
        result.rejected_at = layer
        break
    return result


def resubmit(result: GateResult, fixed_layers: list[str]) -> GateResult:
    """退回后重入：被点名的层修好，也必须从第一层重审。"""
    if result.passed():
        raise ValueError("这一轮已经通过，不需要重入")
    if not fixed_layers:
        raise ValueError("没有声明修好了哪一层")
    for layer in fixed_layers:
        if layer not in LAYERS:
            raise ValueError(f"未知层级：{layer}")
    kept = [Check(layer, True, "复审通过") for layer in LAYERS]
    return gate(kept, start_round=result.round + 1)


def reject_reason(result: GateResult) -> str:
    """退回工单里必须写清楚卡在哪一层、卡在什么。"""
    if result.passed():
        return "无（已通过）"
    failed = [c for c in result.checks if c.layer == result.rejected_at and not c.ok]
    detail = "；".join(c.note or "未说明原因" for c in failed)
    return f"{result.rejected_at} 未通过，第 {result.round} 轮退回：{detail}"


def can_handoff(from_agent: str, to_agent: str, need_scope: str, grants: dict[str, str]) -> bool:
    """A 把活交给 B：B 的授权等级必须覆盖这次要用的动作。"""
    if from_agent == to_agent:
        raise ValueError("不能交接给自己")
    if need_scope not in SCOPE_RANK:
        raise ValueError(f"未知动作等级：{need_scope}")
    allow = grants.get(to_agent)
    if allow is None:
        return False
    return SCOPE_RANK[allow] >= SCOPE_RANK[need_scope]


def handoff(from_agent: str, to_agent: str, payload: str, side_effect: bool, grants: dict[str, str]) -> dict:
    """交接记录：谁给谁、要不要写、有没有越权。"""
    need = "write" if side_effect else "read"
    allowed = can_handoff(from_agent, to_agent, need, grants)
    return {
        "from": from_agent,
        "to": to_agent,
        "payload_chars": len(payload),
        "need_scope": need,
        "allowed": allowed,
        "verdict": "可以交接" if allowed else "越权，拒绝交接",
    }


def irreversible(action: str) -> bool:
    """不可逆动作白名单：这类必须人工确认，Agent 不能自己按下去。"""
    return action in {"删除", "发布", "回滚", "改权限", "导出全量"}


def guard(action: str, token: str | None) -> bool:
    """不可逆动作要有对应确认令牌；可逆动作直接放行。"""
    if not irreversible(action):
        return True
    return token == f"confirm-{action}"


SAMPLE_OK = [
    Check("业务一致性", True),
    Check("技术规范", True),
    Check("运行验证", True),
]

SAMPLE_BAD = [
    Check("业务一致性", True),
    Check("技术规范", False, "用例缺期望结果"),
    Check("运行验证", True),
]


def demo() -> None:
    print("== 一次通过的交付 ==")
    ok = gate(SAMPLE_OK)
    print(f"通过={ok.passed()} 通过层={ok.passed_layers} 退回原因={reject_reason(ok)}")

    print("\n== 第二层被退回 ==")
    bad = gate(SAMPLE_BAD)
    print(f"通过={bad.passed()} 卡在={bad.rejected_at}")
    print(reject_reason(bad))

    print("\n== 修完重入 ==")
    again = resubmit(bad, ["技术规范"])
    print(f"第 {again.round} 轮：通过={again.passed()} 通过层={again.passed_layers}")

    print("\n== 多 Agent 交接 ==")
    grants = {"writer": "write", "reader": "read", "boss": "admin"}
    print(handoff("planner", "writer", "用例草稿", side_effect=True, grants=grants))
    print(handoff("planner", "reader", "用例草稿", side_effect=True, grants=grants))

    print("\n== 不可逆动作 ==")
    for action, token in (("删除", None), ("删除", "confirm-删除"), ("读", None)):
        print(f"{action} / token={token} → 放行={guard(action, token)}")


if __name__ == "__main__":
    demo()
