"""mock 流式 LLM：TTFT / TPOT / TPS。"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

import pytest

from labs._shared.llm_stream import LLMStream, stats_for


def _post(base: str, body: dict):
    req = urllib.request.Request(
        f"{base}/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return urllib.request.urlopen(req, timeout=5)


def test_latency_and_tps_math():
    s = LLMStream(ttft_ms=100, tpot_ms=50, tokens=3)
    assert s.latency_ms() == pytest.approx(200.0)
    assert s.tps() == pytest.approx(3 / 0.2)
    assert s.ttft_ms == 100


def test_stream_returns_sse_chunks_and_done():
    stream = LLMStream(ttft_ms=30, tpot_ms=5, tokens=4)
    with stream.serve() as base:
        start = time.perf_counter()
        resp = _post(base, {"stream": True})
        lines = [line.decode("utf-8").strip() for line in resp.readlines()]
        elapsed_ms = (time.perf_counter() - start) * 1000
    non_empty = [ln for ln in lines if ln]
    assert non_empty[-1] == "data: [DONE]"
    data_lines = [ln for ln in non_empty if ln.startswith("data: ") and ln != "data: [DONE]"]
    assert len(data_lines) >= 2
    assert elapsed_ms >= 25  # ttft_ms=30 至少等这么久


def test_first_chunk_waits_ttft_and_tpot_spacing():
    stream = LLMStream(ttft_ms=60, tpot_ms=20, tokens=6)
    with stream.serve() as base:
        start = time.perf_counter()
        resp = _post(base, {"stream": True})
        first = resp.readline().decode("utf-8").strip()
        t_first = (time.perf_counter() - start) * 1000
        rest = resp.readlines()
    assert first.startswith("data: ")
    assert t_first >= 50
    assert t_first < 60 + 200  # 不应到最后才回
    assert any("[DONE]" in ln.decode("utf-8") for ln in rest)


def test_fail_times_returns_503_then_success():
    stream = LLMStream(ttft_ms=1, tpot_ms=1, tokens=2, fail_times=1)
    with stream.serve() as base:
        with pytest.raises(urllib.error.HTTPError) as exc:
            _post(base, {"stream": True})
        assert exc.value.code == 503
        ok = _post(base, {"stream": True})
        assert ok.status == 200


def test_stats_for_averages():
    latencies = [
        {"ttft_ms": 100, "total_ms": 300, "tokens": 5},
        {"ttft_ms": 200, "total_ms": 500, "tokens": 5},
    ]
    result = stats_for(latencies)
    assert result["count"] == 2
    assert result["ttft_avg_ms"] == pytest.approx(150)
    assert result["tpot_avg_ms"] == pytest.approx(62.5)
    assert result["tps_avg"] == pytest.approx((5 / 0.3 + 5 / 0.5) / 2, rel=1e-3)


def test_stats_for_single_token_has_zero_tpot():
    result = stats_for([{"ttft_ms": 100, "total_ms": 150, "tokens": 1}])
    assert result["tpot_avg_ms"] == 0
