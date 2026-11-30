"""第 56 章用例：任务该交给谁——IDE、CLI 还是 Agent。

三个工具的差别不在「谁更强」，而在「这次任务的形状」：
一次改一两个文件、要人盯着看 → IDE；要跑命令、要串步骤 → CLI；跨多文件、要先规划 → Agent。
本章把这条判断写成可测的函数，顺手把「必须人工确认」的动作挑出来。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Task:
    """一个待办任务的特征。"""

    name: str
    files: int = 1
    needs_shell: bool = False
    needs_plan: bool = False
    one_shot: bool = False
    destructive: bool = False
    touches_secret: bool = False

    def __post_init__(self) -> None:
        if self.files <= 0:
            raise ValueError("files 必须大于 0")


def choose_tool(task: Task) -> str:
    """返回 'ide' / 'cli' / 'agent'。

    规则（顺序即优先级）：
    1. 一次成型、只碰 1-2 个文件 → ide（人看着改最快）
    2. 要跑命令，或要串多步 → cli（终端里能留痕）
    3. 要规划、跨 3 个以上文件 → agent（需要拆任务和自检）
    4. 其余默认 ide
    """
    if task.needs_plan and task.files >= 3:
        return "agent"
    if task.needs_shell or task.needs_plan:
        return "cli"
    if task.one_shot and task.files <= 2:
        return "ide"
    return "ide"


RISKY_ACTIONS = ("删除", "发布", "回滚", "改权限", "导出全量")


def requires_confirm(task: Task) -> bool:
    """破坏性、碰密钥、或名字里带高危动作的，都要人工确认。"""
    if task.destructive or task.touches_secret:
        return True
    return any(word in task.name for word in RISKY_ACTIONS)


def boundary(task: Task) -> dict:
    """交付前必须先说清楚的边界。"""
    return {
        "可回滚": not task.destructive,
        "要人工确认": requires_confirm(task),
        "可跨仓库": task.files >= 3 and task.needs_plan,
        "建议工具": choose_tool(task),
    }


def plan_three(tasks: list[Task]) -> dict:
    """把一批任务分给三个工具，并统计。"""
    buckets: dict[str, list[str]] = {"ide": [], "cli": [], "agent": []}
    for t in tasks:
        buckets[choose_tool(t)].append(t.name)
    return {
        "ide": buckets["ide"],
        "cli": buckets["cli"],
        "agent": buckets["agent"],
        "counts": {k: len(v) for k, v in buckets.items()},
        "need_confirm": [t.name for t in tasks if requires_confirm(t)],
    }


def safe_to_automate(task: Task) -> bool:
    """能全自动跑的前提：不破坏、不碰密钥、影响面可控。"""
    return not requires_confirm(task) and task.files <= 5


def demo() -> None:
    tasks = [
        Task("改一个错别字", files=1, one_shot=True),
        Task("跑一遍全量回归并收集失败", needs_shell=True),
        Task("把 14 个接口的用例补齐", files=9, needs_plan=True),
        Task("删除测试环境的脏数据", files=2, destructive=True),
        Task("整理发布说明", files=3, needs_plan=True),
    ]
    print("== 逐个判定 ==")
    for t in tasks:
        print(f"{t.name}: {choose_tool(t)} | 要确认={requires_confirm(t)} | 可全自动={safe_to_automate(t)}")

    print("\n== 批量分配 ==")
    plan = plan_three(tasks)
    for tool in ("ide", "cli", "agent"):
        print(f"{tool}: {plan[tool]}")
    print(f"需要人工确认: {plan['need_confirm']}")

    print("\n== 边界 ==")
    for b in (boundary(tasks[2]), boundary(tasks[3])):
        print(b)


if __name__ == "__main__":
    demo()
