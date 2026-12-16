"""静态 HTML 报告与 summary.json 结构。"""

from __future__ import annotations

from labs._shared.perf_report import render_html, summarize, to_summary_json


def _summary():
    rows = [
        {"name": "products", "requests": 60, "failures": 0, "p50_ms": 40.0, "p95_ms": 120.0, "p99_ms": 180.0, "rps": 20.0, "elapsed_s": 3.0},
        {"name": "create_order", "requests": 40, "failures": 1, "p50_ms": 60.0, "p95_ms": 200.0, "p99_ms": 260.0, "rps": 13.0, "elapsed_s": 3.0},
    ]
    return summarize(rows)


def test_render_html_contains_svg_and_numbers():
    totals = _summary()["totals"]
    html = render_html({**totals, "per_endpoint": _summary()["per_endpoint"]})
    assert "<svg" in html
    assert "products" in html
    assert "200.0" in html
    assert "p95" in html


def test_render_html_has_no_external_links_or_scripts():
    totals = _summary()["totals"]
    html = render_html({**totals, "per_endpoint": _summary()["per_endpoint"]})
    assert "https://" not in html
    assert "http://" not in html
    assert "<script" not in html


def test_render_html_without_per_endpoint_falls_back_to_total_row():
    totals = _summary()["totals"]
    html = render_html(totals)
    assert "总计" in html
    assert "<svg" in html


def test_to_summary_json_shape_and_gate_pass():
    data = to_summary_json(_summary(), {"p95_ms": 300, "error_rate": 0.05}, "mini-shop")
    for key in ("name", "generated_at", "totals", "per_endpoint", "thresholds", "gate"):
        assert key in data
    assert data["name"] == "mini-shop"
    assert data["gate"]["ok"] is True
    assert data["totals"]["requests"] == 100


def test_to_summary_json_gate_fail_on_p95():
    data = to_summary_json(_summary(), {"p95_ms": 50, "error_rate": 0.05}, "mini-shop")
    assert data["gate"]["ok"] is False
    assert any("p95" in f for f in data["gate"]["failures"])
