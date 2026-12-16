"""报告：汇总、阈值门禁、单文件 HTML 与站点 summary.json。"""

from __future__ import annotations

from datetime import datetime, timezone


def summarize(rows: list[dict]) -> dict:
    """把逐接口行合并成 totals + per_endpoint。缺列会抛 KeyError。"""
    total_requests = 0
    total_failures = 0
    max_p95 = 0.0
    total_rps = 0.0
    for row in rows:
        total_requests += int(row["requests"])
        total_failures += int(row["failures"])
        max_p95 = max(max_p95, float(row["p95_ms"]))
        total_rps += float(row["rps"])
    error_rate = (total_failures / total_requests) if total_requests else 0.0
    return {
        "totals": {
            "requests": total_requests,
            "failures": total_failures,
            "error_rate": round(error_rate, 6),
            "p95_ms": round(max_p95, 3),
            "rps": round(total_rps, 3),
        },
        "per_endpoint": list(rows),
    }


def gate(summary: dict, thresholds: dict) -> dict:
    """按阈值判定是否通过。summary 是 totals 形状。"""
    failures: list[str] = []
    requests = int(summary.get("requests") or 0)
    if requests == 0:
        return {"ok": False, "failures": ["没有请求样本，无法判定"]}

    p95 = float(summary.get("p95_ms") or 0)
    max_p95 = thresholds.get("p95_ms")
    if max_p95 is not None and p95 > float(max_p95):
        failures.append(f"p95_ms 超过阈值: {p95} > {max_p95}")

    error_rate = float(summary.get("error_rate") or 0)
    max_error = thresholds.get("error_rate")
    if max_error is not None and error_rate > float(max_error):
        failures.append(f"error_rate 超过阈值: {error_rate} > {max_error}")

    rps = float(summary.get("rps") or 0)
    min_rps = thresholds.get("min_rps")
    if min_rps is not None and rps < float(min_rps):
        failures.append(f"rps 低于阈值: {rps} < {min_rps}")

    return {"ok": not failures, "failures": failures}


def render_html(summary: dict) -> str:
    """单文件静态 HTML：内联 SVG 柱（p50/p95/p99）+ 表格，不含任何外链。"""
    rows = summary.get("per_endpoint") or []
    if not rows:
        rows = [
            {
                "name": "总计",
                "requests": summary.get("requests", 0),
                "failures": summary.get("failures", 0),
                "p50_ms": summary.get("p50_ms", 0),
                "p95_ms": summary.get("p95_ms", 0),
                "p99_ms": summary.get("p99_ms", 0),
                "rps": summary.get("rps", 0),
                "elapsed_s": 0,
            }
        ]
    first = rows[0]
    values = [
        ("p50", float(first.get("p50_ms", 0) or 0)),
        ("p95", float(first.get("p95_ms", 0) or 0)),
        ("p99", float(first.get("p99_ms", 0) or 0)),
    ]
    max_v = max([v for _, v in values] + [1.0])
    bars = []
    for i, (label, value) in enumerate(values):
        h = max(2.0, 120.0 * value / max_v)
        x = 30 + i * 60
        bars.append(
            f'<rect x="{x}" y="{150 - h:.1f}" width="36" height="{h:.1f}" fill="#4d7c0f"></rect>'
            f'<text x="{x + 18}" y="168" text-anchor="middle" font-size="12">{label}</text>'
            f'<text x="{x + 18}" y="{145 - h:.1f}" text-anchor="middle" font-size="11">{value:.0f}</text>'
        )
    svg = (
        '<svg width="220" height="180" role="img" aria-label="latency percentiles">'
        + "".join(bars)
        + "</svg>"
    )
    trs = []
    for r in rows:
        trs.append(
            "<tr>"
            f"<td>{r.get('name', '')}</td>"
            f"<td>{r.get('requests', 0)}</td>"
            f"<td>{r.get('failures', 0)}</td>"
            f"<td>{float(r.get('p95_ms', 0) or 0):.1f}</td>"
            f"<td>{float(r.get('rps', 0) or 0):.1f}</td>"
            "</tr>"
        )
    table = (
        "<table><thead><tr><th>接口</th><th>请求</th><th>失败</th><th>P95(ms)</th><th>RPS</th></tr></thead>"
        "<tbody>" + "".join(trs) + "</tbody></table>"
    )
    return (
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<title>性能压测报告</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px}"
        "table{border-collapse:collapse;width:100%}th,td{border:1px solid #ddd;padding:6px 10px;text-align:left}"
        "th{background:#f3f6ea}</style></head><body>"
        "<h1>性能压测报告</h1>"
        f"<p>总请求: {summary.get('requests', 0)}　失败: {summary.get('failures', 0)}　"
        f"P95: {float(summary.get('p95_ms', 0) or 0):.1f}ms　RPS: {float(summary.get('rps', 0) or 0):.1f}</p>"
        + svg
        + table
        + "</body></html>"
    )


def to_summary_json(summary: dict, thresholds: dict, scenario_name: str = "") -> dict:
    """给站点 `summary.json` 用的结构。"""
    totals = summary.get("totals", summary)
    verdict = gate(totals, thresholds)
    return {
        "name": scenario_name,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "totals": totals,
        "per_endpoint": summary.get("per_endpoint", []),
        "thresholds": thresholds,
        "gate": verdict,
    }


def parse_locust_stats_csv(path) -> list[dict]:
    """解析 `locust --csv` 生成的 _stats.csv（逐接口行，跳过 Aggregated）。"""
    import csv
    from pathlib import Path

    with Path(path).open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = []
        for raw in reader:
            if raw.get("Type") == "Aggregated" or raw.get("Name") == "Aggregated":
                continue
            if not raw.get("Name") or not raw.get("Type"):
                continue
            rows.append(
                {
                    "name": raw["Name"],
                    "requests": int(float(raw["Request Count"])),
                    "failures": int(float(raw["Failure Count"])),
                    "p50_ms": float(raw["50%"]),
                    "p95_ms": float(raw["95%"]),
                    "p99_ms": float(raw["99%"]),
                    "rps": float(raw["Requests/s"]),
                    "elapsed_s": 0.0,
                }
            )
    return rows
