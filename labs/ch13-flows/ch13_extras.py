"""第 13 章补充演示：一条链路、唯一造数、幂等重试、并发组合。

只用标准库：脚本自己用 http.server 起一个内存版被测服务，再用 urllib
发请求。直接运行：

    .\\.venv\\Scripts\\python.exe labs\\ch13-flows\\ch13_extras.py

四个演示各自打印真实请求结果；末尾统一断言，任何一条不满足都会
抛 AssertionError，退出码非 0。
"""

from __future__ import annotations

import itertools
import json
import sys
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import error, request

# Windows 控制台默认不一定是 UTF-8；先固定输出编码，避免中文报错。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- 内存版 SUT

_LOCK = threading.RLock()
_NEXT_ORDER = itertools.count(1)
_NEXT_USER = itertools.count(1001)
_ORDERS: dict[int, dict] = {}
_USERS: dict[str, dict] = {}
_TOKENS: dict[str, str] = {}
_IDEMPOTENCY: dict[str, int] = {}

BASE = ""


def _reset() -> None:
    """每次 serve() 都从干净状态开始，保证脚本可重复运行。"""
    global _NEXT_ORDER, _NEXT_USER
    with _LOCK:
        _ORDERS.clear()
        _USERS.clear()
        _TOKENS.clear()
        _IDEMPOTENCY.clear()
        _NEXT_ORDER = itertools.count(1)
        _NEXT_USER = itertools.count(1001)


def _seed() -> None:
    """模拟「上一轮跑完、数据还在」：预置一个固定名用户。

    真实环境里这是数据库里的历史数据；这里放内存里，效果一样：
    这一轮再拿同一个固定名去建，就会撞 409。
    """
    _USERS["qa_buyer"] = {"id": 9001, "name": "qa_buyer"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:  # 静音，输出只留演示要看的行
        return

    # ---------- 基础工具 ----------

    def _send(self, status: int, body: dict | None = None) -> None:
        raw = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if raw:
            self.wfile.write(raw)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length) or b"{}")

    def _auth(self) -> str | None:
        head = self.headers.get("Authorization") or ""
        if not head.startswith("Bearer "):
            return None
        return _TOKENS.get(head[7:])

    def _route(self, method: str) -> None:
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        parts = [p for p in path.split("/") if p]
        try:
            if method == "POST" and path == "/api/login":
                body = self._body()
                if body.get("password") != "secret":
                    return self._send(401, {"error": "bad_credentials"})
                token = uuid.uuid4().hex
                _TOKENS[token] = str(body.get("username") or "")
                return self._send(200, {"token": token})

            if parts[:2] not in (["api", "users"], ["api", "orders"]):
                return self._send(404, {"error": "not_found", "path": path})
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})

            if parts[:2] == ["api", "users"]:
                return self._users(method, parts[2:])
            return self._orders(method, parts[2:])
        except (ValueError, KeyError, TypeError) as exc:
            return self._send(422, {"error": "validation_error", "message": str(exc)})

    # ---------- 用户：固定名会撞 409 ----------

    def _users(self, method: str, rest: list[str]) -> None:
        if method == "POST" and not rest:
            name = str(self._body().get("name") or "").strip()
            if not name:
                raise ValueError("name 必填")
            with _LOCK:
                if name in _USERS:
                    return self._send(409, {"error": "duplicate_name", "name": name})
                uid = next(_NEXT_USER)
                _USERS[name] = {"id": uid, "name": name}
            return self._send(201, _USERS[name])

        if method == "DELETE" and rest and rest[0].isdigit():
            uid = int(rest[0])
            with _LOCK:
                for name, user in list(_USERS.items()):
                    if user["id"] == uid:
                        del _USERS[name]
                        return self._send(204)
            return self._send(404, {"error": "user_not_found", "id": uid})

        return self._send(405, {"error": "method_not_allowed"})

    # ---------- 订单：建单 / 查单 / 支付 / 删除 ----------

    def _orders(self, method: str, rest: list[str]) -> None:
        if method == "POST" and not rest:
            items = self._body().get("items")
            if not isinstance(items, list) or not items:
                raise ValueError("items 不能为空")
            key = self.headers.get("Idempotency-Key")
            with _LOCK:
                # 「查键 + 建单」必须在同一个临界区里；分开就会并发落两张单。
                if key and key in _IDEMPOTENCY:
                    return self._send(200, _ORDERS[_IDEMPOTENCY[key]])
                oid = next(_NEXT_ORDER)
                order = {
                    "id": oid,
                    "items": items,
                    "amount": sum(int(i["qty"]) * 10 for i in items),
                    "status": "created",
                }
                _ORDERS[oid] = order
                if key:
                    _IDEMPOTENCY[key] = oid
            return self._send(201, order)

        if method == "GET" and not rest:
            with _LOCK:
                return self._send(200, {"total": len(_ORDERS), "items": list(_ORDERS.values())})

        if not rest or not rest[0].isdigit():
            return self._send(404, {"error": "not_found"})
        oid = int(rest[0])

        if method == "GET" and len(rest) == 1:
            with _LOCK:
                order = _ORDERS.get(oid)
            if order is None:
                return self._send(404, {"error": "order_not_found", "id": oid})
            return self._send(200, order)

        if method == "POST" and len(rest) == 2 and rest[1] == "pay":
            with _LOCK:
                order = _ORDERS.get(oid)
                if order is None:
                    return self._send(404, {"error": "order_not_found", "id": oid})
                if order["status"] == "paid":
                    return self._send(409, {"error": "already_paid"})
                order["status"] = "paid"
            return self._send(200, order)

        if method == "DELETE" and len(rest) == 1:
            with _LOCK:
                existed = _ORDERS.pop(oid, None) is not None
            return self._send(204 if existed else 404)

        return self._send(405, {"error": "method_not_allowed"})

    # HTTP 方法入口

    def do_GET(self) -> None:  # noqa: N802
        self._route("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._route("POST")

    def do_DELETE(self) -> None:  # noqa: N802
        self._route("DELETE")


@contextmanager
def serve():
    """后台线程起服务，退出 with 时关闭；端口用 0，避免和本机服务撞。"""
    _reset()
    _seed()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address[:2]
    try:
        yield f"http://{host}:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


# ---------------------------------------------------------------- 客户端

def call(
    method: str,
    path: str,
    body: dict | None = None,
    token: str | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    """发一个请求，返回 (状态码, JSON)；4xx/5xx 也正常返回，不抛异常。"""
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with request.urlopen(req, timeout=5) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except error.HTTPError as exc:
        raw = exc.read()
        return exc.code, (json.loads(raw) if raw else {})


# ---------------------------------------------------------------- 演示

def demo_chain() -> str:
    """演示 1：登录 → 下单 → 支付 → 查状态 → 清理，一条用例走完。"""
    print("== 1. 单条链路：登录 -> 下单 -> 支付 -> 查状态 -> 清理 ==")

    status, body = call("POST", "/api/login", {"username": "alice", "password": "secret"})
    assert status == 200 and body.get("token")
    token = body["token"]
    print(f"  登录                -> {status}  token 长度={len(token)}")

    oid = None
    try:
        status, order = call(
            "POST", "/api/orders", {"items": [{"sku": "A-1", "qty": 2}]}, token
        )
        assert status == 201 and order["status"] == "created" and order["amount"] == 20
        oid = order["id"]
        print(f"  下单                -> {status}  id={oid}  amount={order['amount']}  status={order['status']}")

        status, paid = call("POST", f"/api/orders/{oid}/pay", token=token)
        assert status == 200 and paid["status"] == "paid"
        print(f"  支付                -> {status}  status={paid['status']}")

        status, got = call("GET", f"/api/orders/{oid}", token=token)
        assert status == 200 and got["status"] == "paid" and got["amount"] == 20
        print(f"  查状态              -> {status}  status={got['status']}  amount={got['amount']}")
    finally:
        # 清理放在 finally：上面的 assert 失败也会执行。
        if oid is not None:
            status, _ = call("DELETE", f"/api/orders/{oid}", token=token)
            print(f"  清理（finally）     -> {status}")

    status, _ = call("GET", f"/api/orders/{oid}", token=token)
    assert status == 404
    print(f"  清理后再查          -> {status}（确认真的删掉了）")
    return token


def demo_unique_data(token: str) -> None:
    """演示 2：固定数据会撞上一轮残留；唯一后缀才不撞 409。"""
    print("== 2. 造数唯一化：固定名第二轮必撞 409 ==")
    print("  （服务启动时预置 qa_buyer，模拟上一轮没清理留下的数据）")

    status, body = call("POST", "/api/users", {"name": "qa_buyer"}, token)
    assert status == 409 and body["error"] == "duplicate_name"
    print(f"  固定名 qa_buyer     -> {status}  {body['error']}")

    created: list[tuple[str, int]] = []
    try:
        for n in (1, 2):
            name = f"qa_buyer_{n:04d}"
            status, body = call("POST", "/api/users", {"name": name}, token)
            assert status == 201
            created.append((name, body["id"]))
            print(f"  唯一名 {name:<14}-> {status}  id={body['id']}")
        assert created[0][1] != created[1][1]
    finally:
        for name, uid in created:
            status, _ = call("DELETE", f"/api/users/{uid}", token=token)
            print(f"  清理 {name:<14}-> {status}")


def demo_idempotency(token: str) -> None:
    """演示 3：同一个幂等键只落一张单；无键盲重试会落两张。"""
    print("== 3. 幂等与重试：同键同单，盲重试双单 ==")
    payload = {"items": [{"sku": "A-1", "qty": 1}]}

    s1, first = call("POST", "/api/orders", payload, token, {"Idempotency-Key": "k-demo-001"})
    s2, again = call("POST", "/api/orders", payload, token, {"Idempotency-Key": "k-demo-001"})
    assert (s1, s2) == (201, 200) and first["id"] == again["id"]
    print(f"  首次（k-demo-001）   -> {s1}  id={first['id']}")
    print(f"  重试（同一个 key）   -> {s2}  id={again['id']}（同单）")

    s3, other = call("POST", "/api/orders", payload, token, {"Idempotency-Key": "k-demo-002"})
    assert s3 == 201 and other["id"] != first["id"]
    print(f"  换一个 key           -> {s3}  id={other['id']}（新单）")

    sa, a = call("POST", "/api/orders", payload, token)
    sb, b = call("POST", "/api/orders", payload, token)
    assert (sa, sb) == (201, 201) and a["id"] != b["id"]
    print(f"  无 key 连发两次      -> {sa}/{sb}  id={a['id']}/{b['id']}（两张单）")

    for oid in (first["id"], other["id"], a["id"], b["id"]):
        status, _ = call("DELETE", f"/api/orders/{oid}", token=token)
        assert status == 204
    print("  清理 4 张单          -> 204/204/204/204")


def demo_concurrent(token: str) -> None:
    """演示 4：两个线程同时下单/支付，只断言状态组合，不猜谁赢。"""
    print("== 4. 并发：断言状态组合，不断言谁赢 ==")
    payload = {"items": [{"sku": "B-2", "qty": 1}]}
    lock = threading.Lock()

    # 4.1 两个线程拿同一个幂等键同时下单：只能有一张单。
    barrier = threading.Barrier(2)
    created: list[tuple[int, int]] = []

    def create() -> None:
        barrier.wait(timeout=5)
        status, body = call(
            "POST", "/api/orders", payload, token, {"Idempotency-Key": "k-concurrent-001"}
        )
        with lock:
            created.append((status, body.get("id", -1)))

    threads = [threading.Thread(target=create) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    statuses = sorted(s for s, _ in created)
    ids = {oid for _, oid in created}
    print(f"  同时下单返回         -> {statuses}（201=新建，200=复用已有）")
    print(f"  订单 id 集合         -> {ids}（只有一个 id 才算幂等生效）")
    assert statuses == [200, 201], statuses
    assert len(ids) == 1, ids
    oid = ids.pop()
    call("DELETE", f"/api/orders/{oid}", token=token)

    # 4.2 两个线程同时支付同一张单：只能成功一次。
    _, order = call("POST", "/api/orders", payload, token)
    oid = order["id"]
    barrier2 = threading.Barrier(2)
    paid: list[int] = []

    def pay() -> None:
        barrier2.wait(timeout=5)
        status, _ = call("POST", f"/api/orders/{oid}/pay", token=token)
        with lock:
            paid.append(status)

    threads = [threading.Thread(target=pay) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    paid.sort()
    print(f"  同时支付返回         -> {paid}（200=成功，409=已支付）")
    assert paid == [200, 409], paid
    _, got = call("GET", f"/api/orders/{oid}", token=token)
    print(f"  最终状态             -> {got['status']}")
    assert got["status"] == "paid"
    call("DELETE", f"/api/orders/{oid}", token=token)


def main() -> None:
    global BASE
    with serve() as base:
        BASE = base
        token = demo_chain()
        print()
        demo_unique_data(token)
        print()
        demo_idempotency(token)
        print()
        demo_concurrent(token)
    print()
    print("== 汇总：4 个演示全部通过（链路 / 唯一化 / 幂等 / 并发） ==")


if __name__ == "__main__":
    main()
