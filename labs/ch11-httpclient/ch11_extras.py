"""第 11 章补充实操：只用标准库拆一个 HTTP 客户端。

四层各管一件事：
- 传输层（urllib_transport）：把 urllib 的「异常表示失败」归一化成 RawResponse；
- 协议层（parse_json）：只把 bytes 解成 Python 对象，坏了就抛 ProtocolError；
- 业务层（UserApi / OrderApi）：只认路径、字段与业务语义；
- 用例层（main）：组织调用顺序并打印。

本地服务由 http.server 起在随机端口，可注入 4xx/5xx、慢响应、坏 JSON；
跑完由 serve() 关闭，不依赖外网。

跑法：``.venv\\Scripts\\python.exe labs\\ch11-httpclient\\ch11_extras.py``
"""

from __future__ import annotations

import json
import re
import socket
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode
from urllib.request import Request, urlopen

IDEMPOTENT = {"GET", "HEAD", "PUT", "DELETE"}
PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+")
SECRET_RE = re.compile(r'("(?:password|passwd|token|secret)"\s*:\s*")[^"]*(")')
FORM_SECRET_RE = re.compile(r"((?:password|passwd|token|secret)=)[^&\s]+", re.IGNORECASE)


# ---------------------------------------------------------------- 统一异常


class ApiError(RuntimeError):
    """所有失败的共同父类：用例层只需要 except 这一种。"""

    kind = "unknown"
    retryable = False

    def __init__(
        self,
        method: str,
        path: str,
        status: int,
        body: str,
        *,
        attempts: int = 1,
    ):
        preview = body[:120].replace("\n", " ")
        super().__init__(f"{method} {path} -> {status} [{self.kind}]: {preview}")
        self.method = method
        self.path = path
        self.status = status
        self.body = body
        self.attempts = attempts


class ClientError(ApiError):
    """4xx：请求本身有问题，原样重发也一样。"""

    kind = "client"
    retryable = False


class ServerError(ApiError):
    """5xx：服务端暂时失败，可重试，但仍受方法幂等性约束。"""

    kind = "server"
    retryable = True


class TransportTimeout(ApiError):
    """超时：没拿到响应，status 用 0 表示「非 HTTP 状态」。"""

    kind = "timeout"
    retryable = True


class ConnectionFailure(ApiError):
    """连接失败：拒绝连接、DNS 失败、TLS 握手失败等。"""

    kind = "connection"
    retryable = True


class ProtocolError(ApiError):
    """HTTP 通了，但响应体不是可解析的 JSON。"""

    kind = "protocol"
    retryable = False


class _Timeout(Exception):
    """传输层内部信号，不暴露给用例层。"""


class _Refused(Exception):
    """传输层内部信号，不暴露给用例层。"""


# ---------------------------------------------------------------- 传输层


@dataclass
class RawResponse:
    """传输层的输出：只有状态、字节、头和耗时，没有业务含义。"""

    status: int
    body: bytes
    headers: dict[str, str]
    elapsed_ms: float
    attempts: int = 1

    def text(self) -> str:
        return self.body.decode("utf-8", "replace")


Transport = Callable[..., RawResponse]


def urllib_transport(
    method: str,
    url: str,
    *,
    timeout: float,
    headers: dict[str, str],
    body: Any = None,
) -> RawResponse:
    """把 urllib 的两套失败方式（HTTPError / URLError）压成统一返回值。"""
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json; charset=utf-8", **headers}
    request = Request(url, data=data, headers=headers, method=method)
    started = time.perf_counter()
    try:
        with urlopen(request, timeout=timeout) as raw:
            return RawResponse(
                status=raw.status,
                body=raw.read(),
                headers=dict(raw.headers),
                elapsed_ms=(time.perf_counter() - started) * 1000,
            )
    except HTTPError as exc:
        # 4xx/5xx 在 urllib 里是异常，但客户端要当普通响应处理。
        return RawResponse(
            status=exc.code,
            body=exc.read(),
            headers=dict(exc.headers or {}),
            elapsed_ms=(time.perf_counter() - started) * 1000,
        )
    except URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise _Timeout(str(exc.reason)) from exc
        raise _Refused(str(exc.reason)) from exc
    except ConnectionError as exc:
        # 对端没发响应就断开（http.client.RemoteDisconnected）走这里。
        raise _Refused(str(exc)) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise _Timeout(str(exc)) from exc


# ---------------------------------------------------------------- 协议层


def parse_json(resp: RawResponse, method: str, path: str) -> Any:
    """只做 bytes -> Python 对象；坏了就抛带上下文的 ProtocolError。"""
    try:
        return json.loads(resp.body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProtocolError(method, path, resp.status, resp.text(), attempts=resp.attempts) from exc


# ---------------------------------------------------------------- 日志脱敏


def redact(text: str) -> str:
    """日志出口统一调用：token 整体抹掉，手机号留前三后四，密码只留键。"""
    text = BEARER_RE.sub(r"\1***", text)
    text = PHONE_RE.sub(lambda m: f"{m.group(1)[:3]}****{m.group(1)[-4:]}", text)
    text = SECRET_RE.sub(r"\1***\2", text)
    text = FORM_SECRET_RE.sub(r"\1***", text)
    return text


# ---------------------------------------------------------------- 本地服务

_FLAKY: dict[str, int] = {}
_FLAKY_LOCK = threading.Lock()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # 静音，避免刷屏
        return

    def _send(self, status: int, payload: Any = None) -> None:
        raw = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self) -> None:  # noqa: N802
        path, _, query = self.path.partition("?")
        query = parse_qs(query)
        if path == "/ok":
            return self._send(200, {"ok": True})
        if path == "/users":
            return self._send(200, {"total": 3, "items": [{"id": 1}, {"id": 2}, {"id": 3}]})
        if path == "/slow":
            ms = int(query.get("ms", ["0"])[0])
            tag = query.get("tag", [""])[0]
            if tag:
                started = time.perf_counter()
                with _EVENTS_LOCK:
                    _EVENTS.setdefault(tag, []).append(("start", 0.0))
                time.sleep(ms / 1000)
                with _EVENTS_LOCK:
                    _EVENTS[tag].append(("finish", time.perf_counter() - started))
            else:
                time.sleep(ms / 1000)
            return self._send(200, {"slept_ms": ms})
        if path == "/events":
            tag = query.get("tag", [""])[0]
            with _EVENTS_LOCK:
                events = list(_EVENTS.get(tag, []))
            return self._send(200, {"events": [f"{name} +{offset:.1f}s" for name, offset in events]})
        if path == "/bad-json":
            return self._send(200, b"not-json")
        if path == "/drop":
            # 不写响应直接断开，客户端会收到 RemoteDisconnected。
            self.close_connection = True
            self.connection.close()
            return
        if path == "/flaky":
            key = query.get("key", ["default"])[0]
            fail = int(query.get("fail", ["2"])[0])
            with _FLAKY_LOCK:
                seen = _FLAKY.get(key, 0)
                _FLAKY[key] = seen + 1
            if seen < fail:
                return self._send(503, {"error": "temporarily_unavailable", "fail_left": fail - seen - 1})
            return self._send(200, {"ok": True, "served": seen + 1})
        if path.startswith("/status/"):
            return self._send(int(path.rsplit("/", 1)[1]), {"error": "injected"})
        return self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        path, _, _query = self.path.partition("?")
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = {}
        if path == "/login":
            return self._send(200, {"token": f"tok_{body.get('username', 'anonymous')}"})
        if path == "/users":
            return self._send(201, {"id": 3, "name": body.get("name", ""), "role": body.get("role", "tester")})
        if path == "/orders":
            amount = sum(int(item.get("qty", 0)) * 10 for item in body.get("items", []))
            return self._send(201, {"id": 7, "amount": amount, "status": "created"})
        if path == "/fail-echo":
            return self._send(422, {"error": "validation_error", "submitted": body})
        if path.startswith("/status/"):
            return self._send(int(path.rsplit("/", 1)[1]), {"error": "injected"})
        return self._send(404, {"error": "not_found"})


class _QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        # 客户端超时断开后服务端再写会 BrokenPipe，这里不再打印堆栈。
        return


@contextmanager
def serve():
    """起一个随机端口的本地服务，退出 with 时关闭。"""
    server = _QuietServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, name="mini-http", daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


# ---------------------------------------------------------------- 业务层


class ApiClient:
    """把重试、异常归类、日志收敛在一处；传输层可注入。"""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 1.0,
        retries: int = 0,
        backoff: float = 0.05,
        headers: dict[str, str] | None = None,
        transport: Transport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.headers = {"Accept": "application/json", **(headers or {})}
        self.transport = transport or urllib_transport
        self.logs: list[str] = []
        self.calls: list[tuple[str, str, int]] = []

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: Any = None,
        headers: dict[str, str] | None = None,
    ) -> RawResponse:
        method = method.upper()
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        if params:
            url = f"{url}?{urlencode(params)}"
        # 关键：头只合并一次。放进重试循环里 pop，第二次尝试就会丢调用方头。
        merged = {**self.headers, **(headers or {})}
        attempt = 0
        while True:
            attempt += 1
            try:
                resp = self.transport(method, url, timeout=self.timeout, headers=merged, body=body)
            except _Timeout as exc:
                self.logs.append(f"{method} {path} -> timeout after {self.timeout:.1f}s (try {attempt})")
                if method in IDEMPOTENT and attempt <= self.retries:
                    time.sleep(self.backoff * attempt)
                    continue
                raise TransportTimeout(method, path, 0, str(exc), attempts=attempt) from exc
            except _Refused as exc:
                if method in IDEMPOTENT and attempt <= self.retries:
                    time.sleep(self.backoff * attempt)
                    continue
                raise ConnectionFailure(method, path, 0, str(exc), attempts=attempt) from exc

            resp.attempts = attempt
            self.calls.append((method, path, resp.status))
            self._log(method, path, resp)
            if resp.status >= 500:
                if method in IDEMPOTENT and attempt <= self.retries:
                    time.sleep(self.backoff * attempt)
                    continue
                raise ServerError(method, path, resp.status, resp.text(), attempts=attempt)
            if resp.status >= 400:
                raise ClientError(method, path, resp.status, resp.text(), attempts=attempt)
            return resp

    def json(self, method: str, path: str, **kwargs: Any) -> Any:
        return parse_json(self.request(method, path, **kwargs), method, path)

    def get(self, path: str, **kwargs: Any) -> RawResponse:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> RawResponse:
        return self.request("POST", path, **kwargs)

    def _log(self, method: str, path: str, resp: RawResponse) -> None:
        token = "yes" if self.headers.get("Authorization") else "no"
        latency = "<10ms" if resp.elapsed_ms < 10 else f"{resp.elapsed_ms:.0f}ms"
        self.logs.append(
            f"{method} {path} -> {resp.status} in {latency} (try {resp.attempts}, token={token})"
        )
        if resp.status >= 400:
            self.logs.append("  body: " + redact(resp.text()[:200]))


class UserApi:
    """业务层：用例只说「登录」「建用户」，不写 URL。"""

    def __init__(self, client: ApiClient):
        self.client = client

    def login(self, username: str = "alice", password: str = "secret") -> str:
        data = self.client.json("POST", "/login", body={"username": username, "password": password})
        return data["token"]

    def with_token(self, token: str) -> "UserApi":
        self.client.headers["Authorization"] = f"Bearer {token}"
        return self

    def list(self) -> dict:
        return self.client.json("GET", "/users")

    def create(self, name: str, role: str = "tester") -> dict:
        return self.client.json("POST", "/users", body={"name": name, "role": role})


class OrderApi:
    def __init__(self, client: ApiClient):
        self.client = client

    def create(self, items: list[dict]) -> dict:
        return self.client.json("POST", "/orders", body={"items": items})


# ---------------------------------------------------------------- 四个演示


def demo_layers(base: str) -> None:
    print("== 1. 分层：同一个请求，四层各看各的 ==")
    client = ApiClient(base, timeout=1.0)
    raw = client.transport("GET", f"{base}/ok", timeout=1.0, headers={}, body=None)
    print(f"transport 层: status={raw.status} bytes={len(raw.body)} 类型={type(raw.body).__name__}")
    print(f"protocol  层: parse_json -> {parse_json(raw, 'GET', '/ok')}")
    users = UserApi(client)
    users.with_token(users.login())
    print(f"business  层: UserApi.create -> {users.create('zoe', role='tester')}")
    print(f"case      层: 只写断言 total >= 3 -> {users.list()['total']}")

    def fake(method: str, url: str, *, timeout: float, headers: dict[str, str], body: Any = None) -> RawResponse:
        return RawResponse(201, b'{"id": 9, "amount": 30}', {}, 0.0)

    offline = OrderApi(ApiClient("http://offline", transport=fake))
    print(f"注入假 transport: {offline.create([{'sku': 'A-1', 'qty': 3}])}")


def demo_errors(base: str) -> None:
    print("\n== 2. 统一错误分类 ==")
    cases = [
        ("4xx", ApiClient(base, retries=0), "GET", "/status/422"),
        ("5xx", ApiClient(base, retries=0), "GET", "/status/503"),
        ("坏JSON", ApiClient(base, retries=0), "GET", "/bad-json"),
        ("超时", ApiClient(base, timeout=0.15, retries=0), "GET", "/slow?ms=500"),
        ("断连", ApiClient(base, timeout=0.5, retries=0), "GET", "/drop"),
    ]
    for label, client, method, path in cases:
        try:
            client.json(method, path)
        except ApiError as exc:
            print(
                f"{label:<5} {type(exc).__name__:<17} status={exc.status:<3} "
                f"kind={exc.kind:<10} retryable={exc.retryable}"
            )


def demo_retry(base: str) -> None:
    print("\n== 3. 超时与重试：只对幂等方法 ==")
    client = ApiClient(base, timeout=1.0, retries=3, backoff=0.05)
    resp = client.get("/flaky", params={"key": "demo", "fail": 2})
    print(f"GET /flaky 前两次 503，第 {resp.attempts} 次成功: status={resp.status} body={resp.text()}")

    post_client = ApiClient(base, retries=3, backoff=0.05)
    try:
        post_client.post("/status/500", body={"sku": "A-1"})
    except ApiError as exc:
        print(f"POST /status/500 不重试: attempts={exc.attempts} kind={exc.kind}")

    slow = ApiClient(base, timeout=0.15, retries=1, backoff=0.05)
    started = time.perf_counter()
    try:
        slow.get("/slow", params={"ms": 600})
    except ApiError as exc:
        cost = time.perf_counter() - started
        print(f"GET /slow 超时后重试: attempts={exc.attempts} kind={exc.kind} 总耗时≈{cost:.1f}s")


def demo_client_timeout(base: str) -> None:
    print("\n== 5. 客户端超时为什么要比服务端长 ==")
    tag = "timeout-demo"
    client = ApiClient(base, timeout=1.0, retries=0)
    started = time.perf_counter()
    try:
        client.get("/slow", params={"ms": 2000, "tag": tag})
    except ApiError as exc:
        gave_up = time.perf_counter() - started
        print(f"客户端: {type(exc).__name__}，在 {gave_up:.1f}s 放弃（timeout=1.0s）")

    probe = ApiClient(base, timeout=2.0)
    print("放弃后立刻查服务端:", probe.json("GET", "/events", params={"tag": tag})["events"])
    time.sleep(1.2)
    final = probe.json("GET", "/events", params={"tag": tag})["events"]
    print("再等 1.2s 查服务端:", final)
    print("服务端最终完成:", any(item.startswith("finish") for item in final))


def demo_logs(base: str) -> None:
    print("\n== 4. 日志与脱敏 ==")
    samples = [
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.demo.sig",
        "phone=13812345678&password=secret",
        '{"token": "tok_live_9f3a", "phone": "13900001111", "password": "p@ss"}',
    ]
    for sample in samples:
        print("原始:", sample)
        print("脱敏:", redact(sample))

    client = ApiClient(base, retries=0, headers={"Authorization": "Bearer tok_live_9f3a"})
    try:
        client.post("/fail-echo", body={"phone": "13812345678", "password": "secret", "name": ""})
    except ApiError:
        pass
    print("客户端日志:")
    for line in client.logs:
        print("  " + line)
    joined = "\n".join(client.logs)
    leaked = [item for item in ("tok_live_9f3a", "13812345678", "secret") if item in joined]
    print("泄漏的敏感串:", leaked or "无")


# demo_client_timeout 用：记录慢请求在服务端从开始到完成的时间
_EVENTS: dict[str, list[tuple[str, float]]] = {}
_EVENTS_LOCK = threading.Lock()


def main() -> None:
    with serve() as base:
        print(f"本地服务: {base}")
        demo_layers(base)
        demo_errors(base)
        demo_retry(base)
        demo_logs(base)
        demo_client_timeout(base)
    print("\n服务已关闭")


if __name__ == "__main__":
    main()
