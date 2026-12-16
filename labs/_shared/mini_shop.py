"""mini_shop：纯标准库小系统，给 Locust 压测当被测对象。

接口：
- GET  /api/health            健康检查
- POST /api/login             登录，返回 token
- GET  /api/products          商品列表（支持 slow_db 延迟）
- POST /api/orders            下单（需 Bearer token；支持 Idempotency-Key）
- GET  /api/orders/<id>       查订单
- GET  /api/stats             请求/错误/瓶颈计数

瓶颈开关（模块级状态，供实验用）：
- slow_db: 每次业务请求前 sleep 的毫秒数
- pool:    并发处理数上限（信号量大小；0 表示不限）
- rate_limit: 每秒最多允许的请求数（0 表示不限）
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

USERS = {"alice": "pw-alice", "bob": "pw-bob", "carol": "pw-carol"}
PRODUCTS = [
    {"id": 1, "name": "键盘", "price": 199},
    {"id": 2, "name": "鼠标", "price": 89},
    {"id": 3, "name": "显示器", "price": 1299},
    {"id": 4, "name": "耳机", "price": 329},
]

_lock = threading.Lock()
_state: dict = {}

_serve_lock = threading.Lock()
_servers: list[ThreadingHTTPServer] = []


def reset() -> None:
    """清空运行态（计数器、订单、token、瓶颈开关）。"""
    with _lock:
        _state.clear()
        _state.update(
            {
                "requests": 0,
                "errors": 0,
                "slow_calls": 0,
                "pool_waits": 0,
                "orders": {},
                "tokens": {},
                "idempotency": {},
                "next_order_id": 1,
                "next_token_id": 1,
                "slow_db_ms": 0,
                "pool_size": 0,
                "rate_limit": 0,
                "rate_window": None,
                "rate_count": 0,
            }
        )


reset()


def set_bottleneck(name: str, value) -> None:
    """设置瓶颈开关：slow_db(ms)、pool(size)、rate_limit(rps)。"""
    key = {"slow_db": "slow_db_ms", "pool": "pool_size", "rate_limit": "rate_limit"}[name]
    with _lock:
        _state[key] = value


def stats() -> dict:
    with _lock:
        return {
            "requests": _state["requests"],
            "errors": _state["errors"],
            "slow_calls": _state["slow_calls"],
            "pool_waits": _state["pool_waits"],
        }


def _bump(path: str, method: str) -> None:
    with _lock:
        _state["requests"] += 1
        if path != "/api/stats" and path != "/api/health":
            limit = _state["rate_limit"]
            if limit:
                now = int(time.time())
                if _state["rate_window"] != now:
                    _state["rate_window"] = now
                    _state["rate_count"] = 0
                _state["rate_count"] += 1
                if _state["rate_count"] > limit:
                    raise PermissionError("rate_limited")


def _rate_limited() -> bool:
    limit = _state["rate_limit"]
    if not limit:
        return False
    return _state.get("rate_count", 0) > limit


class Handler(BaseHTTPRequestHandler):
    server_version = "MiniShop/1.0"

    def log_message(self, fmt, *args):  # 压测时别刷屏
        return

    # ---- 工具 ----
    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            with _lock:
                _state["errors"] += 1

    def _error(self, status: int, message: str) -> None:
        with _lock:
            _state["errors"] += 1
        self._send(status, {"error": message})

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def _user_from_token(self) -> str | None:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return None
        token = header[len("Bearer ") :].strip()
        with _lock:
            return _state["tokens"].get(token)

    # ---- 瓶颈 ----
    def _slow(self) -> None:
        with _lock:
            ms = _state["slow_db_ms"]
            if ms:
                _state["slow_calls"] += 1
        if ms:
            time.sleep(ms / 1000.0)

    # ---- 路由 ----
    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        try:
            _bump(path, "GET")
        except PermissionError:
            self._send(429, {"error": "rate limited"})
            return
        if path == "/api/stats":
            self._send(200, stats())
        elif path == "/api/health":
            self._send(200, {"status": "ok"})
        elif path == "/api/products":
            self._slow()
            self._send(200, {"items": PRODUCTS})
        elif path.startswith("/api/orders/"):
            user = self._user_from_token()
            if not user:
                self._error(401, "unauthorized")
                return
            order_id = path.rsplit("/", 1)[-1]
            with _lock:
                order = _state["orders"].get(order_id)
            if not order:
                self._error(404, "order not found")
                return
            self._send(200, order)
        else:
            self._error(404, "not found")

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        try:
            _bump(path, "POST")
        except PermissionError:
            self._send(429, {"error": "rate limited"})
            return
        body = self._read_json()

        if path == "/api/login":
            user = body.get("username", "")
            pwd = body.get("password", "")
            if USERS.get(user) != pwd:
                self._error(401, "invalid credentials")
                return
            with _lock:
                tid = _state["next_token_id"]
                _state["next_token_id"] += 1
                token = f"tok-{user}-{tid}"
                _state["tokens"][token] = user
            self._send(200, {"token": token, "user": user})
            return

        if path == "/api/orders":
            user = self._user_from_token()
            if not user:
                self._error(401, "unauthorized")
                return
            sem = _acquire_pool()
            try:
                self._slow()
                with _lock:
                    key = self.headers.get("Idempotency-Key", "")
                    if key and key in _state["idempotency"]:
                        order_id = _state["idempotency"][key]
                        self._send(200, _state["orders"][order_id])
                        return
                    oid = str(_state["next_order_id"])
                    _state["next_order_id"] += 1
                    order = {
                        "id": oid,
                        "user": user,
                        "product_id": body.get("product_id", 1),
                        "qty": body.get("qty", 1),
                    }
                    _state["orders"][oid] = order
                    if key:
                        _state["idempotency"][key] = oid
                self._send(200, order)
            finally:
                if sem is not None:
                    _release_pool(sem)
            return

        self._error(404, "not found")


class _PoolSem:
    """按 pool_size 惰性创建信号量；pool_waits 记录「进来时已满」的次数。"""

    def __init__(self) -> None:
        self._sem: threading.BoundedSemaphore | None = None
        self._size = 0
        self._active = 0

    def _ensure(self) -> threading.BoundedSemaphore | None:
        size = _state["pool_size"]
        if not size:
            return None
        if self._sem is None or self._size != size:
            self._sem = threading.BoundedSemaphore(size)
            self._size = size
            self._active = 0
        return self._sem

    def acquire(self) -> threading.BoundedSemaphore | None:
        sem = self._ensure()
        if sem is None:
            return None
        if self._active >= self._size:
            with _lock:
                _state["pool_waits"] += 1
        sem.acquire()
        self._active += 1
        return sem

    def release(self, sem: threading.BoundedSemaphore) -> None:
        self._active = max(0, self._active - 1)
        sem.release()


_pool_sem = _PoolSem()


def _acquire_pool() -> threading.BoundedSemaphore | None:
    return _pool_sem.acquire()


def _release_pool(sem: threading.BoundedSemaphore) -> None:
    _pool_sem.release(sem)


@contextmanager
def serve(port: int = 0):
    """启动 mini_shop，yield 出 base url；退出时关闭。"""
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)
