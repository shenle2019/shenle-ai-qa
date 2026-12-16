"""阈值门禁与汇总。"""

from __future__ import annotations

from labs._shared.perf_report import gate, summarize


def _summary(**kw):
    base = {"requests": 100, "failures": 0, "error_rate": 0.0, "p95_ms": 200.0, "rps": 20.0}
    base.update(kw)
    return base


def test_gate_all_pass():
    result = gate(_summary(), {"p95_ms": 300, "error_rate": 0.05})
    assert result == {"ok": True, "failures": []}


def test_gate_p95_exceeded():
    result = gate(_summary(p95_ms=350), {"p95_ms": 300, "error_rate": 0.05})
    assert result["ok"] is False
    assert any("p95" in f for f in result["failures"])


def test_gate_error_rate_exceeded():
    result = gate(_summary(error_rate=0.2), {"p95_ms": 300, "error_rate": 0.05})
    assert result["ok"] is False
    assert any("error_rate" in f for f in result["failures"])


def test_gate_min_rps_failed():
    result = gate(_summary(rps=2), {"p95_ms": 300, "error_rate": 0.05, "min_rps": 10})
    assert result["ok"] is False
    assert any("rps" in f.lower() for f in result["failures"])


def test_gate_empty_samples():
    result = gate({"requests": 0, "failures": 0, "error_rate": 0, "p95_ms": 0, "rps": 0}, {"p95_ms": 300})
    assert result["ok"] is False
    assert any("没有请求样本" in f for f in result["failures"])


def test_gate_missing_requests_key():
    result = gate({}, {"p95_ms": 300})
    assert result["ok"] is False
    assert any("没有请求样本" in f for f in result["failures"])


def test_summarize_merges_totals():
    rows = [
        {"name": "a", "requests": 60, "failures": 3, "p95_ms": 100.0, "p50_ms": 50.0, "p99_ms": 150.0, "rps": 20.0, "elapsed_s": 3.0},
        {"name": "b", "requests": 40, "failures": 1, "p95_ms": 250.0, "p50_ms": 80.0, "p99_ms": 300.0, "rps": 13.3, "elapsed_s": 3.0},
    ]
    result = summarize(rows)
    totals = result["totals"]
    assert totals["requests"] == 100
    assert totals["failures"] == 4
    assert totals["error_rate"] == 0.04
    assert totals["p95_ms"] == 250.0
    assert round(totals["rps"], 2) == 33.3
    assert len(result["per_endpoint"]) == 2


def test_summarize_empty_rows():
    result = summarize([])
    assert result["totals"]["requests"] == 0
    assert result["totals"]["error_rate"] == 0.0
    assert result["totals"]["p95_ms"] == 0.0


def test_summarize_missing_column_raises():
    with pytest.raises(KeyError):
        summarize([{"name": "a", "requests": 1}])


import pytest  # noqa: E402
