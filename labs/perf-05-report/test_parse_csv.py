"""locust_stats.csv 解析：跳过 Aggregated，totals 不被重复计数。"""

from __future__ import annotations

import csv

from labs._shared.perf_report import parse_locust_stats_csv, summarize


def _write_csv(path, rows):
    headers = [
        "Type", "Name", "Request Count", "Failure Count", "Median Response Time",
        "Average Response Time", "Min Response Time", "Max Response Time",
        "Average Content Size", "Requests/s", "Failures/s", "50%", "66%", "75%",
        "80%", "90%", "95%", "98%", "99%", "99.9%", "99.99%", "100%",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        for r in rows:
            writer.writerow(r)


def test_aggregated_row_is_skipped(tmp_path):
    csv_path = tmp_path / "locust_stats.csv"
    _write_csv(
        csv_path,
        [
            ["POST", "create_order", "14", "0", "3", "3.9", "2.5", "10.6", "55", "1.45", "0", "3", "3", "3", "4", "9", "10", "10", "10", "10", "10", "10"],
            ["GET", "products", "11", "0", "3", "3.2", "2.4", "6.3", "186", "1.1", "0", "3", "3", "3", "3", "4", "6", "6", "6", "6", "6", "6"],
            # 真实 Locust 的汇总行：Type 为空，Name=Aggregated
            ["", "Aggregated", "25", "0", "3", "3.6", "2.4", "10.6", "87", "2.55", "0", "3", "3", "3", "3", "6", "9", "10", "10", "10", "10", "10"],
        ],
    )
    rows = parse_locust_stats_csv(csv_path)
    assert [r["name"] for r in rows] == ["create_order", "products"]
    summary = summarize(rows)
    assert summary["totals"]["requests"] == 25
    assert summary["totals"]["failures"] == 0
    assert summary["totals"]["p95_ms"] == 10.0
    assert round(summary["totals"]["rps"], 2) == 2.55
