"""第 55 章用例：把「AI 协作到底省了多少」算成一笔账。

本章回答三个问题：
1. 传统测试的痛，能不能量化到小时和缺陷数上？
2. 一个团队现在处在四层能力的哪一层？
3. 投入的工具时间，多久能回本？
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class PainPoint:
    """一条痛点：名字 + 手工耗时 + 协作后耗时（小时）。"""

    name: str
    before_hours: float
    after_hours: float

    def saved(self) -> float:
        return round(self.before_hours - self.after_hours, 2)


DEFAULT_POINTS = [
    PainPoint("写用例", 8.0, 2.5),
    PainPoint("写接口文档", 3.0, 1.0),
    PainPoint("回归执行", 6.0, 1.5),
    PainPoint("缺陷复现", 2.0, 1.2),
    PainPoint("写报告", 1.5, 0.5),
]


def hours_saved(points: list[PainPoint]) -> float:
    """一轮迭代省下的总工时。"""
    return round(sum(p.saved() for p in points), 2)


def saving_ratio(points: list[PainPoint]) -> float:
    """省下的工时占原工时的比例，0~1。"""
    before = sum(p.before_hours for p in points)
    if before == 0:
        return 0.0
    return round(hours_saved(points) / before, 3)


def roi(points: list[PainPoint], setup_hours: float, iterations: int = 1) -> float:
    """投入 setup_hours 搭工具，跑 iterations 轮后，收益 / 投入。"""
    if setup_hours <= 0:
        raise ValueError("setup_hours 必须大于 0")
    return round(hours_saved(points) * iterations / setup_hours, 2)


def breakeven_iterations(points: list[PainPoint], setup_hours: float) -> int:
    """跑多少轮迭代才回本（向上取整）。"""
    per_round = hours_saved(points)
    if per_round <= 0:
        return -1
    whole = int(setup_hours // per_round)
    return whole if setup_hours % per_round == 0 else whole + 1


def escape_rate(escaped: int, delivered: int) -> float:
    """缺陷逃逸率：漏到线上的缺陷 / 交付缺陷总数。"""
    if delivered <= 0:
        raise ValueError("delivered 必须大于 0")
    if escaped > delivered:
        raise ValueError("逃逸数不可能大于交付缺陷总数")
    return round(escaped / delivered, 3)


# 四层能力：每层看四个维度，取最短板定层
DIMENSIONS = ["工具熟练", "Skill 沉淀", "流程闭环", "度量与回归"]


def capability_level(scores: dict[str, int]) -> str:
    """0-5 打分，取最短板；>=4 是 L4 自愈，>=3 是 L3 流水线，>=2 是 L2 半自动，否则 L1 手工+AI 辅助。"""
    missing = [d for d in DIMENSIONS if d not in scores]
    if missing:
        raise KeyError(f"缺少维度：{missing}")
    worst = min(scores[d] for d in DIMENSIONS)
    if worst >= 4:
        return "L4"
    if worst >= 3:
        return "L3"
    if worst >= 2:
        return "L2"
    return "L1"


def maturity_gaps(scores: dict[str, int], target: int = 4) -> dict[str, int]:
    """离目标层还差几分，已经达标的记 0。"""
    return {d: max(0, target - scores.get(d, 0)) for d in DIMENSIONS}


def weakest(scores: dict[str, int]) -> list[str]:
    """最短板（可能有并列），它就是下一轮该补的地方。"""
    worst = min(scores[d] for d in DIMENSIONS)
    return [d for d in DIMENSIONS if scores[d] == worst]


def demo() -> None:
    points = DEFAULT_POINTS
    print("== 每轮省下的工时 ==")
    total = 0.0
    for p in points:
        total += p.saved()
        print(f"{p.name}: {p.before_hours} → {p.after_hours} 小时，省 {p.saved()}")
    print(f"合计省 {total:.2f} 小时，比例 {saving_ratio(points):.1%}")

    print("\n== 回本 ==")
    print(f"搭工具投入 20 小时，一轮 ROI = {roi(points, 20, 1)}")
    print(f"回本需要 {breakeven_iterations(points, 20)} 轮迭代")

    print("\n== 缺陷逃逸率 ==")
    print(f"交付 40 个缺陷、逃逸 3 个 → {escape_rate(3, 40):.1%}")

    print("\n== 能力分层 ==")
    team = {"工具熟练": 4, "Skill 沉淀": 2, "流程闭环": 3, "度量与回归": 1}
    print(f"当前打分 {team} → {capability_level(team)}")
    print(f"短板是 {weakest(team)}，离 L4 还差 {maturity_gaps(team)}")


if __name__ == "__main__":
    demo()
