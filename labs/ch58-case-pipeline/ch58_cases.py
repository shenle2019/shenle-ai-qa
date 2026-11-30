"""第 58 章用例：需求 → 测试点 → 用例 → 覆盖率，一条可跑的流水线。

人工做这件事的痛点不是「想不出用例」，而是「大需求拆不匀、覆盖数不上、写完不知道自己漏了哪」。
本章用四个纯函数把这条链路固定下来，任何一步都能单独测。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

NUMBERED = re.compile(r"^\s*(?:\d+[.、)]|[-*])\s*(.+)$")
PRIORITY_RANK = {"high": 3, "medium": 2, "low": 1}


def split_requirement(text: str) -> list[str]:
    """把需求按编号或项目符号拆成功能点；一句话都没拆出来时退回按句号拆。"""
    features = [m.group(1).strip() for m in (NUMBERED.match(l) for l in text.splitlines()) if m]
    if features:
        return features
    return [s.strip() for s in re.split(r"[。；;]", text) if s.strip()]


def to_testpoints(feature: str) -> list[dict]:
    """每个功能点固定产出三条：正常、边界、异常。

    这三条不是凑数：正常证明主流程通，边界证明不会越界，异常证明失败时说人话。
    """
    return [
        {"feature": feature, "kind": "normal", "title": f"{feature}-正常流程", "priority": "high"},
        {"feature": feature, "kind": "boundary", "title": f"{feature}-边界值", "priority": "medium"},
        {"feature": feature, "kind": "error", "title": f"{feature}-异常输入", "priority": "medium"},
    ]


def to_cases(points: list[dict], prefix: str = "TC") -> list[dict]:
    """测试点 → 用例，按顺序编号。"""
    cases = []
    for index, point in enumerate(points, start=1):
        cases.append(
            {
                "id": f"{prefix}-{index:03d}",
                "title": point["title"],
                "feature": point["feature"],
                "kind": point["kind"],
                "priority": point["priority"],
                "steps": f"1. 进入 {point['feature']}\n2. 按 {point['kind']} 条件操作",
                "expect": {
                    "normal": "返回成功，数据落在正确状态",
                    "boundary": "边界值被接受或明确拒绝，不出现 500",
                    "error": "返回可读错误，页面不白屏",
                }[point["kind"]],
            }
        )
    return cases


def coverage(cases: list[dict], features: list[str]) -> dict:
    """每个功能点覆盖了几条，以及完全没被覆盖的功能点。"""
    per_feature = {f: 0 for f in features}
    for case in cases:
        if case["feature"] in per_feature:
            per_feature[case["feature"]] += 1
    missing = [f for f, n in per_feature.items() if n == 0]
    return {"per_feature": per_feature, "missing": missing, "covered": len(features) - len(missing)}


def dedupe(cases: list[dict]) -> list[dict]:
    """按标题去重，保留第一次出现的那条。"""
    seen: set[str] = set()
    kept = []
    for case in cases:
        if case["title"] in seen:
            continue
        seen.add(case["title"])
        kept.append(case)
    return kept


def prioritize(cases: list[dict]) -> list[dict]:
    """高风险先跑；同风险保持原顺序。"""
    return sorted(cases, key=lambda c: -PRIORITY_RANK[c["priority"]])


def pipeline(text: str) -> dict:
    """一条命令跑完全链路，返回每一步的中间结果。"""
    features = split_requirement(text)
    points = [p for f in features for p in to_testpoints(f)]
    cases = dedupe(to_cases(points))
    return {
        "features": features,
        "points": points,
        "cases": cases,
        "coverage": coverage(cases, features),
    }


REQUIREMENT = """1. 工单列表支持按状态筛选
2. 支持导出 CSV
3. 导出超过 5000 条要转后台任务
"""


def demo() -> None:
    result = pipeline(REQUIREMENT)
    print("== 功能点 ==")
    for f in result["features"]:
        print("-", f)

    print(f"\n== 测试点 {len(result['points'])} 条，用例 {len(result['cases'])} 条 ==")
    for case in result["cases"][:4]:
        print(f"{case['id']} [{case['priority']}] {case['title']}")
    print("...")

    print("\n== 覆盖 ==")
    print(result["coverage"])

    print("\n== 优先级排序后前三条 ==")
    for case in prioritize(result["cases"])[:3]:
        print(f"{case['id']} [{case['priority']}] {case['title']}")


if __name__ == "__main__":
    demo()
