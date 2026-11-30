"""第 61 章用例：GRR 即时质量闭环 —— 边生成边审，直到够好或该停。

GRR = Generate / Review / Revise（生成 / 审核 / 修）。本章把它写成一个能跑的循环：
每轮产出被打分，达标就停，连续没进步也停，轮次到上限也停——三条终止条件一条都不能少。
另外给出「什么时候该用哪种协作模式」的四象限决策。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

MODES = ("plan", "epav", "grr", "solo")


@dataclass
class Attempt:
    """一轮产出：第几轮、分数、还剩下的问题。"""

    round: int
    score: float
    issues: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        # 拷一份：外面那份 list 后面怎么改，都不该影响已经记录的这一轮
        self.issues = list(self.issues)


@dataclass
class LoopResult:
    attempts: list[Attempt]
    status: str  # passed / stalled / max_rounds
    best_score: float

    def reason(self) -> str:
        if self.status == "passed":
            return "分数达标"
        if self.status == "stalled":
            return "连续两轮没进步，再跑也是浪费"
        return "到达轮次上限，交人判断"


def grr(
    generate: Callable[[int], str],
    review: Callable[[str], tuple[float, list[str]]],
    revise: Callable[[str, list[str]], str],
    max_rounds: int = 3,
    threshold: float = 0.9,
) -> LoopResult:
    """主循环。

    - `generate(round)` 产出草稿；
    - `review(draft)` 返回 (分数, 问题清单)；
    - `revise(draft, issues)` 返回修订稿。
    """
    if max_rounds < 1:
        raise ValueError("max_rounds 至少 1")
    if not 0 < threshold <= 1:
        raise ValueError("threshold 应在 (0, 1] 之间")

    attempts: list[Attempt] = []
    draft = generate(0)
    for round_index in range(max_rounds):
        score, issues = review(draft)
        attempts.append(Attempt(round_index + 1, round(score, 3), list(issues)))
        if score >= threshold:
            return LoopResult(attempts, "passed", max(attempt.score for attempt in attempts))
        if len(attempts) >= 2 and attempts[-1].score <= attempts[-2].score:
            return LoopResult(attempts, "stalled", max(attempt.score for attempt in attempts))
        draft = revise(draft, issues)
    return LoopResult(attempts, "max_rounds", max(attempt.score for attempt in attempts))


def should_stop(result: LoopResult, max_rounds: int = 3) -> bool:
    """给外层调度用：任何终止条件成立都该停。"""
    return result.status in {"passed", "stalled"} or len(result.attempts) >= max_rounds


def needs_human(result: LoopResult) -> bool:
    """分数没达标又停下来的，必须交人——不能悄悄发出去。"""
    return result.status != "passed"


def quadrant(risk: str, ambiguity: str) -> str:
    """四象限决策：风险高不高 × 需求清不清楚。

    - 清楚 + 低风险 → solo（直接干）
    - 清楚 + 高风险 → plan（先出计划再执行）
    - 模糊 + 低风险 → epav（先探索，边做边定）
    - 模糊 + 高风险 → grr（小步生成 + 审核，反复收敛）
    """
    if risk not in {"high", "low"} or ambiguity not in {"high", "low"}:
        raise ValueError("risk / ambiguity 只能是 high 或 low")
    table = {
        ("low", "low"): "solo",
        ("high", "low"): "plan",
        ("low", "high"): "epav",
        ("high", "high"): "grr",
    }
    return table[(risk, ambiguity)]


def two_lines(grr_status: str) -> dict:
    """两道防线：微观 GRR 管单次产出，宏观三层审核管交付。"""
    return {
        "微观": "GRR 循环，" + grr_status,
        "宏观": "三层审核门禁（业务一致性 / 技术规范 / 运行验证）",
    }


def scripted_demo() -> LoopResult:
    """一个确定性的剧本：第 1 轮 0.6，第 2 轮 0.95 达标。"""

    def generate(_round: int) -> str:
        return "草稿"

    def review(draft: str) -> tuple[float, list[str]]:
        if "修订" in draft:
            return 0.95, []
        return 0.6, ["缺边界用例", "没有期望结果"]

    def revise(draft: str, issues: list[str]) -> str:
        return draft + "（修订：" + "；".join(issues) + "）"

    return grr(generate, review, revise, max_rounds=3, threshold=0.9)


def stalled_demo() -> LoopResult:
    """一个卡死的剧本：每轮都是 0.5，第二轮就该停。"""

    def generate(_round: int) -> str:
        return "草稿"

    def review(_draft: str) -> tuple[float, list[str]]:
        return 0.5, ["一直没改对"]

    def revise(draft: str, _issues: list[str]) -> str:
        return draft

    return grr(generate, review, revise, max_rounds=5, threshold=0.9)


def demo() -> None:
    print("== 剧本一：两轮达标 ==")
    ok = scripted_demo()
    for attempt in ok.attempts:
        print(f"第 {attempt.round} 轮：{attempt.score}，问题 {attempt.issues}")
    print(f"结论：{ok.status}（{ok.reason()}），要交人？{needs_human(ok)}")

    print("\n== 剧本二：卡死 ==")
    bad = stalled_demo()
    for attempt in bad.attempts:
        print(f"第 {attempt.round} 轮：{attempt.score}")
    print(f"结论：{bad.status}（{bad.reason()}），要交人？{needs_human(bad)}")

    print("\n== 四象限 ==")
    for risk in ("low", "high"):
        for ambiguity in ("low", "high"):
            print(f"风险 {risk} / 模糊 {ambiguity} → {quadrant(risk, ambiguity)}")

    print("\n== 两道防线 ==")
    for k, v in two_lines(ok.status).items():
        print(f"{k}：{v}")


if __name__ == "__main__":
    demo()
