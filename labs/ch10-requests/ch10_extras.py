"""第 10 章补充实验：超时/重试、Session 复用、连接池与并发、异常分类。

脚本自带一个 http.server 本地服务，不访问外网，跑完自动关闭：

    .venv\\Scripts\\python.exe labs\\ch10-requests\\ch10_extras.py

四个演示分别回答四个问题：

1. 一次请求失败，到底是「连不上」「读超时」还是「4xx/5xx」？
2. Session 复用到底省掉了什么？服务端看到的 TCP 连接数会差多少？
3. ``pool_maxsize`` 能不能限制并发？4 个并发请求会开出几条连接？
4. 读超时是「整个响应」的总时长，还是「两次收数据之间」的间隔？
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests
from requests.adapters import HTTPAdapter

# Windows 控制台默认不是 UTF-8，统一一下，避免中文输出乱码
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

# 连接池满时 urllib3 会打 warning；这里只关心计数，不让它刷屏
logging.getLogger("urllib3.connectionpool").setLevel(logging.ERROR)

CONNECT_TIMEOUT = 1.0
READ_TIMEOUT = 1.0


class State:
    """服务端观测值：TCP 连接数、请求数、同时在处理的请求数。"""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self.lock:
            self.connections = 0
            self.requests = 0
            self.in_flight = 0
            self.max_in_flight = 0
            self.flaky: dict[str, int] = {}
            self.payments = 0
            self.idempotency: dict[str, int] = {}

    def enter(self) -> None:
        with self.lock:
            self.requests += 1
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)

    def leave(self) -> None:
        with self.lock:
            self.in_flight -= 1


STATE = State()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        super().setup()
        with STATE.lock:
            STATE.connections += 1

    def log_message(self, fmt: str, *args: object) -> None:
        return

    def finish(self) -> None:
        try:
            super().finish()
        except OSError:
            pass

    def _send_json(self, status: int, payload: dict, headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(raw)
        except OSError:
            # 客户端已经超时走人（Windows 抛 ConnectionAbortedError），不打印堆栈
            pass

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        STATE.enter()
        try:
            if parsed.path == "/slow":
                ms = int(query.get("ms", ["150"])[0])
                time.sleep(ms / 1000)
                return self._send_json(200, {"slept_ms": ms})

            if parsed.path == "/drip":
                # 分块慢慢写：总时长会超过客户端读超时，但每块间隔小于它
                chunks = int(query.get("chunks", ["5"])[0])
                gap = float(query.get("gap", ["0.05"])[0])
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(chunks))
                self.end_headers()
                for _ in range(chunks):
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(gap)
                return

            if parsed.path == "/flaky":
                key = query.get("key", ["default"])[0]
                with STATE.lock:
                    remain = STATE.flaky.get(key, 2)
                    STATE.flaky[key] = remain - 1
                if remain > 0:
                    return self._send_json(
                        503,
                        {"error": "temporarily_unavailable", "remain": remain - 1},
                        {"Retry-After": "0"},
                    )
                return self._send_json(200, {"ok": True, "key": key})

            if parsed.path == "/status":
                code = int(query.get("code", ["200"])[0])
                return self._send_json(code, {"code": code})

            if parsed.path == "/tiny":
                return self._send_json(200, {"ok": True})

            return self._send_json(404, {"error": "not_found", "path": parsed.path})
        finally:
            STATE.leave()

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/pay":
            return self._send_json(404, {"error": "not_found", "path": parsed.path})

        STATE.enter()
        try:
            key = self.headers.get("Idempotency-Key")
            with STATE.lock:
                if key and key in STATE.idempotency:
                    payment_id = STATE.idempotency[key]
                    dedup = True
                else:
                    STATE.payments += 1
                    payment_id = STATE.payments
                    if key:
                        STATE.idempotency[key] = payment_id
                    dedup = False
            time.sleep(0.03)
            # 模拟「钱已经扣了，但回包经过网关时变成 503」
            return self._send_json(
                503,
                {"error": "gateway_timeout", "payment_id": payment_id, "dedup": dedup},
            )
        finally:
            STATE.leave()


@contextmanager
def serve():
    """同进程起服务，退出 with 时关掉。"""

    class QuietServer(ThreadingHTTPServer):
        """客户端超时断开后，别把 ConnectionAbortedError 的堆栈刷到终端。"""

        def handle_error(self, request, client_address) -> None:  # noqa: ANN001
            exc = sys.exc_info()[1]
            if isinstance(exc, (ConnectionError, TimeoutError)):
                return
            super().handle_error(request, client_address)

    STATE.reset()
    httpd = QuietServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address[:2]
    try:
        yield f"http://{host}:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def get_with_retry(
    session: requests.Session,
    url: str,
    *,
    attempts: int = 4,
    backoff: float = 0.02,
    method: str = "get",
    headers: dict[str, str] | None = None,
) -> tuple[requests.Response, list[object]]:
    """只对 5xx 与连接/超时重试；4xx 原样返回，并记录每次的状态。"""
    trail: list[object] = []
    for attempt in range(1, attempts + 1):
        try:
            resp = getattr(session, method)(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), headers=headers)
        except (requests.ConnectionError, requests.Timeout):
            trail.append("EXC")
            if attempt == attempts:
                raise
            time.sleep(backoff * attempt)
            continue
        trail.append(resp.status_code)
        if resp.status_code < 500 or attempt == attempts:
            return resp, trail
        time.sleep(backoff * attempt)
    raise RuntimeError("unreachable")


def demo_timeout_and_retry(base: str) -> None:
    """① 超时落在哪一段；② 503 重试的痕迹；③ 4xx 不重试。"""
    session = requests.Session()
    print("\n[1] 超时与重试")

    start = time.perf_counter()
    try:
        session.get(f"{base}/slow?ms=350", timeout=(CONNECT_TIMEOUT, 0.10))
        print("  读超时：居然成功了（不符合预期）")
    except requests.ReadTimeout as exc:
        elapsed = (time.perf_counter() - start) * 1000
        print(f"  读超时：{type(exc).__name__}，客户端 {elapsed:.0f}ms 放弃（服务端要 350ms）")

    # 总共 5*50=250ms > 读超时 80ms，但每两次收数据只隔 50ms
    start = time.perf_counter()
    with session.get(f"{base}/drip?chunks=5&gap=0.05", timeout=(CONNECT_TIMEOUT, 0.08), stream=True) as resp:
        body = b"".join(resp.iter_content(chunk_size=1))
    elapsed = (time.perf_counter() - start) * 1000
    print(f"  慢速分块：总耗时 {elapsed:.0f}ms > 读超时 80ms，仍收完 {len(body)} 字节")

    resp, trail = get_with_retry(session, f"{base}/flaky?key=demo-retry", backoff=0.02)
    print(f"  503 重试：状态序列 {trail}，最终 {resp.status_code}，body={resp.json()}")

    resp, trail = get_with_retry(session, f"{base}/missing", attempts=4)
    print(f"  404：状态序列 {trail}，最终 {resp.status_code}（不再重试）")

    # 让上面那个 350ms 的服务端线程把话说完，免得影响后面的服务端计数
    time.sleep(0.3)


def demo_session_reuse(base: str) -> None:
    """同样 20 次请求：每次新建 Session vs 复用同一个 Session。"""
    print("\n[2] Session 复用")

    STATE.reset()
    start = time.perf_counter()
    for _ in range(20):
        requests.get(f"{base}/tiny", timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
    fresh_ms = (time.perf_counter() - start) * 1000
    fresh_conn = STATE.connections

    STATE.reset()
    session = requests.Session()
    start = time.perf_counter()
    for _ in range(20):
        session.get(f"{base}/tiny", timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
    reused_ms = (time.perf_counter() - start) * 1000
    reused_conn = STATE.connections
    session.close()

    print(f"  每次新建 Session：{fresh_conn} 条 TCP 连接，{fresh_ms:.0f}ms")
    print(f"  复用同一个 Session：{reused_conn} 条 TCP 连接，{reused_ms:.0f}ms")


def demo_pool_concurrency(base: str) -> None:
    """串行 vs 4 并发；并发时故意把 pool_maxsize 设成 2，看服务端同时在处理几个。"""
    print("\n[3] 连接池与并发")

    session = requests.Session()
    start = time.perf_counter()
    for _ in range(4):
        session.get(f"{base}/slow?ms=120", timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)).json()
    serial_ms = (time.perf_counter() - start) * 1000
    print(f"  串行 4 次（每次 120ms）：{serial_ms:.0f}ms")

    STATE.reset()
    session = requests.Session()
    adapter = HTTPAdapter(pool_connections=2, pool_maxsize=2)
    session.mount("http://", adapter)
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [
            pool.submit(
                session.get,
                f"{base}/slow?ms=120",
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            )
            for _ in range(4)
        ]
        for job in jobs:
            job.result().json()
    concurrent_ms = (time.perf_counter() - start) * 1000
    print(
        f"  4 并发（pool_maxsize=2）：{concurrent_ms:.0f}ms，"
        f"服务端连接 {STATE.connections} 条，max_in_flight={STATE.max_in_flight}"
    )
    session.close()


def classify(exc: BaseException) -> str:
    """先判更具体的子类；ConnectTimeout 同时属于 ConnectionError 和 Timeout。"""
    if isinstance(exc, requests.ConnectTimeout):
        return "ConnectTimeout"
    if isinstance(exc, requests.ReadTimeout):
        return "ReadTimeout"
    if isinstance(exc, requests.Timeout):
        return "Timeout"
    if isinstance(exc, requests.ConnectionError):
        return "ConnectionError"
    if isinstance(exc, requests.HTTPError):
        return f"HTTPError({exc.response.status_code})"
    return type(exc).__name__


def demo_exception_classes(base: str) -> None:
    """四类失败放在一起，打印异常类型与耗时。"""
    print("\n[4] 异常分类")
    session = requests.Session()

    start = time.perf_counter()
    try:
        # .invalid 是保留域名，DNS 必然解析失败，不会真的出网
        session.get("http://no-such-host.invalid/api/health", timeout=(0.5, 0.5))
    except Exception as exc:  # noqa: BLE001 - 演示要把异常收下来
        elapsed = (time.perf_counter() - start) * 1000
        print(f"  连接失败(DNS)：{classify(exc):<18} {elapsed:>6.1f}ms  <- 域名解析不了")

    start = time.perf_counter()
    try:
        # 本机 1 端口没有服务；这个环境里 SYN 被丢弃，所以表现为连接超时
        session.get("http://127.0.0.1:1/api/health", timeout=(0.2, 0.2))
    except Exception as exc:  # noqa: BLE001
        elapsed = (time.perf_counter() - start) * 1000
        print(f"  连接超时：    {classify(exc):<18} {elapsed:>6.1f}ms  <- 端口 1 没有服务")

    start = time.perf_counter()
    try:
        session.get(f"{base}/slow?ms=350", timeout=(CONNECT_TIMEOUT, 0.10))
    except Exception as exc:  # noqa: BLE001
        elapsed = (time.perf_counter() - start) * 1000
        print(f"  读超时：      {classify(exc):<18} {elapsed:>6.1f}ms  <- 服务端要 350ms")

    for code in (404, 503):
        start = time.perf_counter()
        try:
            session.get(f"{base}/status?code={code}", timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)).raise_for_status()
        except requests.HTTPError as exc:
            elapsed = (time.perf_counter() - start) * 1000
            print(f"  {code}：          {classify(exc):<18} {elapsed:>6.1f}ms  <- raise_for_status()")

    session.close()


def demo_retry_amplification(base: str) -> None:
    """1 次原始请求 + 3 次重试：服务端到底收了几次写请求。"""
    print("\n[5] 重试放大")
    time.sleep(0.3)  # 等 [4] 里那个 350ms 的服务端线程收尾，别污染计数
    session = requests.Session()

    STATE.reset()
    start = time.perf_counter()
    resp, trail = get_with_retry(
        session, f"{base}/pay", attempts=4, backoff=0.05, method="post"
    )
    no_key_ms = (time.perf_counter() - start) * 1000
    print(
        f"  不带幂等键：状态 {trail}，服务端收到 {STATE.requests} 次 POST，"
        f"payments={STATE.payments}，总耗时 {no_key_ms:.0f}ms，最终 {resp.status_code}"
    )

    STATE.reset()
    start = time.perf_counter()
    resp, trail = get_with_retry(
        session,
        f"{base}/pay",
        attempts=4,
        backoff=0.05,
        method="post",
        headers={"Idempotency-Key": "pay-demo-1"},
    )
    with_key_ms = (time.perf_counter() - start) * 1000
    print(
        f"  带幂等键：  状态 {trail}，服务端收到 {STATE.requests} 次 POST，"
        f"payments={STATE.payments}，总耗时 {with_key_ms:.0f}ms，最终 {resp.status_code}"
    )
    session.close()


def main() -> None:
    with serve() as base:
        print(f"本地服务：{base}")
        demo_timeout_and_retry(base)
        demo_session_reuse(base)
        demo_pool_concurrency(base)
        demo_exception_classes(base)
        demo_retry_amplification(base)


if __name__ == "__main__":
    main()
