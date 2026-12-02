"""报告与门槛（ch45）：同一份结果渲成三种形态，门槛只回答「能不能放行」。

三种读者，三种格式，别指望一份通吃：

- **人**看 Markdown：贴进 PR / 周报，一行一条失败原因。
- **CI** 看 JUnit XML：GitHub Actions、Jenkins 都能直接渲染「哪些用例挂了」。
- **同步给领导**看 HTML：单文件、不依赖外网，发出去就能打开。

门槛（gate）与报告是两件事：报告负责「说清楚」，门槛负责「拦不拦」。
把门槛写在报告里，下次换个项目就得改报告代码。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping
from xml.sax.saxutils import escape, quoteattr


@dataclass
class Outcome:
    """一条用例的结论。``error``、``steps``、``evidence`` 都是给人定位用的。"""

    case_id: str
    name: str
    ok: bool
    duration_ms: int = 0
    attempts: int = 1
    error: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "name": self.name,
            "ok": self.ok,
            "duration_ms": self.duration_ms,
            "attempts": self.attempts,
            "error": self.error,
            "steps": self.steps,
        }


def summarize(outcomes: Iterable[Outcome]) -> dict[str, Any]:
    items = list(outcomes)
    total = len(items)
    passed = sum(1 for o in items if o.ok)
    durations = sorted(o.duration_ms for o in items)
    # p95 取「第 95 百分位那个样本」，不是平均；n 小的时候要向上取整，
    # 否则 [10, 2400] 会被算成 p95=10，慢用例永远触发不了阈值。
    p95 = durations[min(len(durations) - 1, max(0, math.ceil(len(durations) * 0.95) - 1))] if durations else 0
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "duration_ms": sum(durations),
        "p95_ms": p95,
        "flaky": sum(1 for o in items if o.attempts > 1 and o.ok),
    }


def to_markdown(plan_name: str, outcomes: Iterable[Outcome], *, extra: str = "") -> str:
    items = list(outcomes)
    stats = summarize(items)
    lines = [
        f"# {plan_name} 执行报告",
        "",
        f"- 用例：{stats['total']} 条，通过 {stats['passed']}，失败 {stats['failed']}，"
        f"通过率 {stats['pass_rate'] * 100:.1f}%",
        f"- 耗时：合计 {stats['duration_ms']} ms，p95 {stats['p95_ms']} ms",
        f"- 重试后通过（可能是环境抖动）：{stats['flaky']} 条",
        "",
        "| 结果 | 用例 | 耗时 | 尝试 | 失败原因 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in items:
        mark = "✅" if item.ok else "❌"
        reason = (item.error or "").replace("|", "\\|")[:80]
        name = (item.name or "").replace("|", "\\|")
        lines.append(f"| {mark} | {name} | {item.duration_ms} ms | {item.attempts} | {reason} |")
    if extra:
        lines += ["", extra]
    return "\n".join(lines) + "\n"


def to_junit(plan_name: str, outcomes: Iterable[Outcome]) -> str:
    """最小 JUnit：``testsuite`` + 每条的 ``testcase``，失败带 ``<failure>``。

    转义必须做——用例标题里出现 ``<`` 或 ``&`` 会让 XML 解析失败，CI 直接红。
    """
    items = list(outcomes)
    stats = summarize(items)
    body = []
    for item in items:
        chunk = [f"  <testcase classname={quoteattr(plan_name)} name={quoteattr(item.name)} "
                 f"time=\"{item.duration_ms / 1000:.3f}\">"]
        if not item.ok:
            message = escape(item.error or "失败")
            chunk.append(f"    <failure message={quoteattr(item.error or '失败')}>{message}</failure>")
        chunk.append("  </testcase>")
        body.append("\n".join(chunk))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<testsuite name={quoteattr(plan_name)} tests="{stats["total"]}" '
        f'failures="{stats["failed"]}" errors="0" time="{stats["duration_ms"] / 1000:.3f}">\n'
        + "\n".join(body)
        + "\n</testsuite>\n"
    )


def to_html(plan_name: str, outcomes: Iterable[Outcome]) -> str:
    """单文件 HTML，无外链、无脚本，双击就能开。"""
    items = list(outcomes)
    stats = summarize(items)
    rows = []
    for item in items:
        color = "#1a7f37" if item.ok else "#c62828"
        mark = "通过" if item.ok else "失败"
        reason = escape((item.error or "")[:200])
        rows.append(
            f"<tr><td style='color:{color};font-weight:600'>{mark}</td>"
            f"<td>{escape(item.name)}</td><td>{item.duration_ms}</td>"
            f"<td>{item.attempts}</td><td>{reason}</td></tr>"
        )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{escape(plan_name)} 执行报告</title>
<style>
body{{font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;margin:32px;color:#1f2328}}
h1{{font-size:20px;margin:0 0 8px}} .kpi{{color:#57606a;margin-bottom:16px}}
table{{border-collapse:collapse;width:100%}} th,td{{border-bottom:1px solid #e5e7eb;padding:8px 10px;text-align:left}}
th{{background:#f6f8fa;font-weight:600}}
</style></head><body>
<h1>{escape(plan_name)} 执行报告</h1>
<p class="kpi">共 {stats['total']} 条 · 通过 {stats['passed']} · 失败 {stats['failed']} ·
通过率 {stats['pass_rate'] * 100:.1f}% · 合计 {stats['duration_ms']} ms</p>
<table><thead><tr><th>结果</th><th>用例</th><th>耗时(ms)</th><th>尝试</th><th>失败原因</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
</body></html>
"""


# ---------------------------------------------------------------- 门槛


@dataclass
class GateRule:
    """一条门槛规则。``warn`` 只记录不拦，``block`` 拦。"""

    name: str
    op: str
    value: float
    level: str = "block"

    def check(self, stats: Mapping[str, Any]) -> tuple[bool, str]:
        actual = float(stats.get(self.name, 0) or 0)
        op = self.op
        passed = {
            ">=": actual >= self.value,
            "<=": actual <= self.value,
            ">": actual > self.value,
            "<": actual < self.value,
            "==": actual == self.value,
        }.get(op)
        if passed is None:
            raise ValueError(f"未知比较符：{op}")
        return passed, f"{self.name}={actual:g} {op} {self.value:g}"


DEFAULT_RULES = (
    GateRule("pass_rate", ">=", 0.95),
    GateRule("failed", "<=", 0),
    GateRule("p95_ms", "<=", 2000, level="warn"),
)


def gate(outcomes: Iterable[Outcome], rules: Iterable[GateRule] = DEFAULT_RULES) -> dict[str, Any]:
    """返回 ``{ok, blocking, warnings, stats}``。

    ``ok`` 只看 blocking；warnings 单独列出来——把「p95 超了」和「有失败用例」混在一起，
    最后谁都不敢改门槛。
    """
    stats = summarize(outcomes)
    blocking: list[str] = []
    warnings: list[str] = []
    for rule in rules:
        passed, detail = rule.check(stats)
        if passed:
            continue
        (blocking if rule.level == "block" else warnings).append(detail)
    return {"ok": not blocking, "blocking": blocking, "warnings": warnings, "stats": stats}


# ---------------------------------------------------------------- 历史与 flaky


def compare(current: Iterable[Outcome], previous: Iterable[Outcome]) -> dict[str, Any]:
    """与上一次比：通过率、耗时、以及「这次翻车/救回来」的用例。"""
    now = {o.case_id: o for o in current}
    before = {o.case_id: o for o in previous}
    broke = sorted(cid for cid in now.keys() & before.keys() if before[cid].ok and not now[cid].ok)
    fixed = sorted(cid for cid in now.keys() & before.keys() if not before[cid].ok and now[cid].ok)
    cur, prev = summarize(now.values()), summarize(before.values())
    return {
        "pass_rate_now": cur["pass_rate"],
        "pass_rate_before": prev["pass_rate"],
        "delta": round(cur["pass_rate"] - prev["pass_rate"], 4),
        "duration_delta_ms": cur["duration_ms"] - prev["duration_ms"],
        "broke": broke,
        "fixed": fixed,
        "new": sorted(now.keys() - before.keys()),
        "gone": sorted(before.keys() - now.keys()),
    }


def flaky(store, project_id: str, *, window: int = 20) -> list[dict[str, Any]]:
    """最近 ``window`` 次执行里「既通过又失败」的用例——它们才是报告里的噪音源。"""
    rows = store.rows(
        "SELECT r.case_id, r.name, COUNT(*) AS runs,"
        " SUM(CASE WHEN r.ok=1 THEN 1 ELSE 0 END) AS ok_runs"
        " FROM results r JOIN executions e ON e.id = r.execution_id"
        " JOIN plans p ON p.id = e.plan_id"
        " WHERE p.project_id = ? AND e.status IN ('passed','failed','cancelled')"
        " GROUP BY r.case_id, r.name HAVING runs >= 2 ORDER BY runs DESC LIMIT ?",
        (project_id, window),
    )
    out = []
    for row in rows:
        ok_runs = row["ok_runs"] or 0
        if 0 < ok_runs < row["runs"]:
            out.append(
                {
                    "case_id": row["case_id"],
                    "name": row["name"],
                    "runs": row["runs"],
                    "ok_runs": ok_runs,
                    "flaky_rate": round(1 - ok_runs / row["runs"], 2),
                }
            )
    return out


def load_outcomes(store, execution_id: str) -> list[Outcome]:
    rows = store.rows(
        "SELECT case_id,name,ok,duration_ms,attempts,error,steps_json"
        " FROM results WHERE execution_id=? ORDER BY rowid",
        (execution_id,),
    )
    return [
        Outcome(
            case_id=r["case_id"],
            name=r["name"],
            ok=bool(r["ok"]),
            duration_ms=r["duration_ms"] or 0,
            attempts=r["attempts"] or 1,
            error=r["error"] or "",
            steps=json.loads(r["steps_json"] or "[]"),
        )
        for r in rows
    ]
