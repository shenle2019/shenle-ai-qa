"""由 labs/_shared/perf_scenario.py 生成，不要手改。
scenario: mini-shop
"""
from __future__ import annotations

import gevent
from locust import HttpUser, LoadTestShape, between, task

SMOKE_SECONDS = 10
ACCOUNTS = [{"username": "alice", "password": "pw-alice"}, {"username": "bob", "password": "pw-bob"}, {"username": "carol", "password": "pw-carol"}]
STAGES = [[2.5, 2, 2], [2.5, 5, 2], [2.5, 8, 2], [2.5, 10, 2]]


class _Rendezvous:
    """集合点：先到的等，count 个全到后一起走。Locust 没内置，用 gevent Event 实现。"""

    def __init__(self, count):
        self.count = count
        self.arrived = 0
        self.event = gevent.event.Event()

    def wait(self, timeout=5):
        self.arrived += 1
        if self.arrived >= self.count:
            self.event.set()
        return self.event.wait(timeout=timeout)


_rendezvous = _Rendezvous(max(1, 10))


class MiniShopUser(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self):
        self.token = ""
        acc = ACCOUNTS[self.environment.runner.user_count % len(ACCOUNTS)]
        with self.client.post("/api/login", json=acc, name="login", catch_response=True) as resp:
            try:
                self.token = resp.json().get("token", "")
            except Exception:
                self.token = ""
            if not self.token:
                resp.failure("login 没有拿到 token")
        _rendezvous.wait()  # 登录完在集合点对齐，再一起发业务请求

    def headers(self):
        return {
            "Authorization": f"Bearer {self.token}",
            "Idempotency-Key": f"k-{self.environment.runner.user_count}",
        }

    def _check(self, resp, name):
        if resp.status_code >= 500:
            resp.failure(f"{name} 5xx")
        elif resp.status_code != 200:
            resp.failure(f"{name} status={resp.status_code}")
        else:
            resp.success()

    @task(1)
    def task_products(self):
        with self.client.get('/api/products', headers=self.headers(), name='products', catch_response=True) as resp:
            self._check(resp, name='products')

    @task(1)
    def task_create_order(self):
        with self.client.post('/api/orders', json={"product_id": 1, "qty": 1}, headers=self.headers(), name='create_order', catch_response=True) as resp:
            self._check(resp, name='create_order')

    @task(1)
    def task_order_detail(self):
        with self.client.get('/api/orders/1', headers=self.headers(), name='order_detail', catch_response=True) as resp:
            self._check(resp, name='order_detail')


class ShopShape(LoadTestShape):
    """梯度加压：STAGES 里每段 (时长秒, 用户数, 每秒启动数)。"""

    def tick(self):
        run_time = self.get_run_time()
        elapsed = 0.0
        for dur, users, spawn in STAGES:
            elapsed += dur
            if run_time <= elapsed:
                return (users, spawn)
        return None
