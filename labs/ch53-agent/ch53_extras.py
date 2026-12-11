"""ch53 补充实验：同一个退款目标，三种终态一次跑完。

1. 正常：write(refund) 拿到 confirm-refund，三步跑完，status=done
2. 重复计划：同一步重复 5 次，第 3 次被 repeat_limit=2 拦下，status=loop
3. 无令牌：write(refund) 进 blocked，query/verify 照跑，status=blocked
4. 令牌张冠李戴：拿 confirm-export 去退款的写操作，同样被拦

复用 labs/_shared/agent_sim.py 与 labs/_shared/mcp_sim.py，不引入第三方库。

运行：
    .venv\\Scripts\\python.exe labs/ch53-agent/ch53_extras.py
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _shared.agent_sim as agent_sim  # noqa: E402
from _shared.agent_sim import Agent, AgentRun, Memory, Plan, Step  # noqa: E402
from _shared.mcp_sim import default_registry  # noqa: E402

GOAL = "退款 300 元"


def _brief(steps: list[Step]) -> list[str]:
    return [f"{s.action}({s.target})" for s in steps]


def show(name: str, run: AgentRun, agent: Agent | None = None) -> None:
    print(f"\n--- {name} ---")
    for i, line in enumerate(run.trace, 1):
        print(f"  {i:02d} {line}")
    print(f"  status={run.status} loops={run.loops}")
    print(f"  executed={_brief(run.executed)}")
    print(f"  blocked={_brief(run.blocked)}")
    print(f"  confirmations={_brief(run.confirmations)}")
    if agent is not None:
        print(f"  working={sorted(agent.memory.working)}")


@contextmanager
def plan_of(plan: Plan):
    """临时替换 make_plan，让 Agent.run 走一份人为构造的重复计划。

    Agent.run 里是 `plan = make_plan(goal)`，查的是模块全局名，
    所以 patch 到 agent_sim.make_plan 就生效，不需要改既有文件。
    """
    with mock.patch.object(agent_sim, "make_plan", lambda goal: plan):
        yield


def case_normal() -> tuple[AgentRun, Agent]:
    registry = default_registry()
    registry.allow_scope = "write"  # refund_order 的 scope 是 write，默认 read 会先撞越权
    agent = Agent(tools=registry, memory=Memory())
    run = agent.run(GOAL, confirm_token="confirm-refund")
    return run, agent


def case_repeat() -> AgentRun:
    step = Step("query", "order", {"order_id": "A1001"})
    stuck = Plan("反复查同一个订单", [step] * 5)
    with plan_of(stuck):
        agent = Agent(tools=default_registry(), memory=Memory(), max_steps=10, repeat_limit=2)
        return agent.run("反复查同一个订单")


def case_no_token() -> tuple[AgentRun, Agent]:
    registry = default_registry()
    registry.allow_scope = "write"
    agent = Agent(tools=registry, memory=Memory())
    run = agent.run(GOAL)
    return run, agent


def case_wrong_token() -> AgentRun:
    registry = default_registry()
    registry.allow_scope = "write"
    return Agent(tools=registry, memory=Memory()).run(GOAL, confirm_token="confirm-export")


def main() -> int:
    rows: list[tuple[str, str, int, int, int]] = []

    run, agent = case_normal()
    show("1 正常：带对令牌", run, agent)
    rows.append(("带对令牌", run.status, len(run.executed), len(run.blocked), run.loops))

    run = case_repeat()
    show("2 重复计划：repeat_limit=2", run)
    rows.append(("重复计划", run.status, len(run.executed), len(run.blocked), run.loops))

    run, agent = case_no_token()
    show("3 无令牌：写操作被拦", run, agent)
    rows.append(("无令牌", run.status, len(run.executed), len(run.blocked), run.loops))

    run = case_wrong_token()
    show("4 错令牌：confirm-export 不能退 refund", run)
    rows.append(("错令牌", run.status, len(run.executed), len(run.blocked), run.loops))

    print("\n=== 汇总 ===")
    for name, status, ex, bl, loops in rows:
        print(f"{name}: status={status} executed={ex} blocked={bl} loops={loops}")

    # 同一动作只改金额，Step.key() 就会变：重复检测按 key 计数，改参数即可绕开。
    print("\n--- 附：key 把参数也算进去 ---")
    a = Step("write", "refund", {"order_id": "A1001", "amount": 199})
    b = Step("write", "refund", {"order_id": "A1001", "amount": 200})
    print("  amount=199 ->", a.key())
    print("  amount=200 ->", b.key())
    print("  同一 action/target，只微调参数，key 就变了。")

    # 同一目标、同一计划，只有令牌与重复次数不同，终态就分叉了。
    assert run.status == "blocked"
    return 0


if __name__ == "__main__":
    sys.exit(main())
