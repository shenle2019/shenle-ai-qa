"""mini_shop：纯标准库小系统，给 Locust 压测当被测对象。

只用标准库：http.server.ThreadingHTTPServer + urllib（测试侧）。
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from labs._shared.mini_shop import reset, serve


@pytest.fixture()
def shop():
    reset()
    with serve() as base:
        yield base
    reset()


def _get(url: str, headers: dict | None = None):
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _post(url: str, body: dict | None = None, headers: dict | None = None):
    data = json.dumps(body or {}).encode("utf-8")
    hdrs = {"Content-Type": "application/json"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _login(base: str) -> str:
    status, payload = _post(f"{base}/api/login", {"username": "alice", "password": "pw-alice"})
    assert status == 200
    return payload["token"]


def test_health_returns_ok(shop):
    status, payload = _get(f"{shop}/api/health")
    assert status == 200
    assert payload["status"] == "ok"


def test_login_success_returns_token(shop):
    status, payload = _post(f"{shop}/api/login", {"username": "alice", "password": "pw-alice"})
    assert status == 200
    assert payload["token"].startswith("tok-alice-")
    assert payload["user"] == "alice"


def test_login_wrong_password_401(shop):
    status, payload = _post(f"{shop}/api/login", {"username": "alice", "password": "nope"})
    assert status == 401
    assert "error" in payload


def test_products_requires_no_auth(shop):
    status, payload = _get(f"{shop}/api/products")
    assert status == 200
    assert len(payload["items"]) >= 3


def test_create_order_requires_token(shop):
    status, payload = _post(f"{shop}/api/orders", {"product_id": 1, "qty": 1})
    assert status == 401
    assert "error" in payload


def test_create_order_and_get_back(shop):
    token = _login(shop)
    status, created = _post(
        f"{shop}/api/orders",
        {"product_id": 1, "qty": 2},
        {"Authorization": f"Bearer {token}"},
    )
    assert status == 200
    order_id = created["id"]
    status, fetched = _get(f"{shop}/api/orders/{order_id}", {"Authorization": f"Bearer {token}"})
    assert status == 200
    assert fetched["id"] == order_id
    assert fetched["qty"] == 2


def test_idempotency_key_returns_same_order(shop):
    token = _login(shop)
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": "k-1"}
    status1, first = _post(f"{shop}/api/orders", {"product_id": 1, "qty": 1}, headers)
    status2, second = _post(f"{shop}/api/orders", {"product_id": 1, "qty": 1}, headers)
    assert status1 == 200 and status2 == 200
    assert first["id"] == second["id"]


def test_slow_db_bottleneck_delays_products(shop):
    # serve() 返回的是 base url 字符串，set_bottleneck 挂在模块级状态上
    from labs._shared.mini_shop import set_bottleneck

    set_bottleneck("slow_db", 200)
    start = time.perf_counter()
    status, _ = _get(f"{shop}/api/products")
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert status == 200
    assert elapsed_ms >= 150
    assert _get(f"{shop}/api/stats")[1]["slow_calls"] >= 1


def test_pool_size_one_serializes_orders(shop):
    from labs._shared.mini_shop import set_bottleneck

    reset()
    set_bottleneck("slow_db", 150)
    set_bottleneck("pool", 1)
    token = _login(shop)
    results = []

    def one():
        results.append(
            _post(
                f"{shop}/api/orders",
                {"product_id": 1, "qty": 1},
                {"Authorization": f"Bearer {token}"},
            )
        )

    threads = [threading.Thread(target=one) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(status == 200 for status, _ in results)
    assert _get(f"{shop}/api/stats")[1]["pool_waits"] >= 1


def test_rate_limit_returns_429(shop):
    from labs._shared.mini_shop import set_bottleneck

    reset()
    set_bottleneck("rate_limit", 2)
    statuses = [_get(f"{shop}/api/products")[0] for _ in range(4)]
    assert 429 in statuses


def test_stats_counts_requests_and_errors(shop):
    _get(f"{shop}/api/health")
    _post(f"{shop}/api/login", {"username": "alice", "password": "bad"})
    status, stats = _get(f"{shop}/api/stats")
    assert status == 200
    assert stats["requests"] >= 2
    assert stats["errors"] >= 1


def test_unknown_path_404(shop):
    status, payload = _get(f"{shop}/api/nope")
    assert status == 404
    assert "error" in payload


def test_reset_clears_state(shop):
    token = _login(shop)
    _post(f"{shop}/api/orders", {"product_id": 1, "qty": 1}, {"Authorization": f"Bearer {token}"})
    reset()
    status, payload = _get(f"{shop}/api/stats")
    assert status == 200
    # 只有这次 /api/stats 自己计了 1 次；之前的登录/下单都已清空
    assert payload["requests"] == 1
    assert payload["errors"] == 0
