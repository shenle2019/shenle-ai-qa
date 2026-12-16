"""mock 流式 LLM 服务：用于测 TTFT / TPOT / TPS。

真实 LLM 接口的压测指标：
- TTFT（Time To First Token）：请求发出到第一个 token 到达；
- TPOT（Time Per Output Token）：首 token 之后每个 token 的平均间隔；
- TPS：总 token 数 / 总耗时。
"""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class LLMStream:
    """可调的流式服务：ttft_ms 首块延迟，tpot_ms 块间隔，tokens 块数，fail_times 前 N 次 503。"""

    def __init__(
        self,
        ttft_ms: float = 50,
        tpot_ms: float = 20,
        tokens: int = 20,
        fail_times: int = 0,
    ) -> None:
        self.ttft_ms = float(ttft_ms)
        self.tpot_ms = float(tpot_ms)
        self.tokens = max(1, int(tokens))
        self.fail_times = int(fail_times)
        self.ttft_ms_first = self.ttft_ms
        self._lock = threading.Lock()
        self._failed = 0

    def latency_ms(self) -> float:
        """一次完整生成的端到端耗时（ms）。"""
        return self.ttft_ms + self.tpot_ms * max(0, self.tokens - 1)

    def tps(self) -> float:
        total_s = self.latency_ms() / 1000.0
        return (self.tokens / total_s) if total_s > 0 else 0.0

    def consume_failure(self) -> bool:
        with self._lock:
            if self._failed < self.fail_times:
                self._failed += 1
                return True
            return False

    @contextmanager
    def serve(self, port: int = 0):
        stream = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                if stream.consume_failure():
                    body = json.dumps({"error": "overloaded"}).encode("utf-8")
                    self.send_response(503)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    time.sleep(stream.ttft_ms / 1000.0)
                    for i in range(stream.tokens):
                        if i > 0:
                            time.sleep(stream.tpot_ms / 1000.0)
                        payload = {
                            "choices": [{"delta": {"content": "x"}, "index": 0}],
                            "usage": {"completion_tokens": i + 1},
                        }
                        chunk = f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                        self.wfile.write(chunk)
                        self.wfile.flush()
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    return

        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_address[1]}"
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=2)


def stats_for(latencies: list[dict]) -> dict:
    """latencies: [{ttft_ms, total_ms, tokens}] -> 平均值。"""
    if not latencies:
        return {"ttft_avg_ms": 0.0, "tpot_avg_ms": 0.0, "tps_avg": 0.0, "count": 0}
    ttfts = []
    tpots = []
    tpss = []
    for row in latencies:
        ttft = float(row.get("ttft_ms", 0))
        total = float(row.get("total_ms", 0))
        tokens = int(row.get("tokens", 0))
        ttfts.append(ttft)
        tpot = (total - ttft) / (tokens - 1) if tokens > 1 else 0.0
        tpots.append(tpot)
        tpss.append(tokens / (total / 1000.0) if total > 0 else 0.0)
    n = len(latencies)
    return {
        "ttft_avg_ms": sum(ttfts) / n,
        "tpot_avg_ms": sum(tpots) / n,
        "tps_avg": sum(tpss) / n,
        "count": n,
    }
