"""scenario.yaml 模型：校验、梯度、Locustfile 确定性渲染。

只做三件事：
1. load_scenario / validate：字段缺失、越界时报错并指到字段名；
2. shape_stages：把 shape 展开成 [(dur_s, users, spawn_rate), ...]；
3. render_locustfile：按 scenario 渲染一个能 compile 的 Locustfile（不调用 LLM）。
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

REQUIRED = {
    "name",
    "users",
    "spawn_rate",
    "duration_s",
    "shape",
    "think_time",
    "accounts",
    "thresholds",
    "endpoints",
}
SHAPES = {"constant", "step", "spike"}

SMOKE_SECONDS = 10


class ScenarioError(Exception):
    """scenario.yaml 不合法；message 里带字段名。"""


def load_scenario(path: str | Path) -> dict:
    raw = Path(path).read_text(encoding="utf-8")
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:  # pragma: no cover - 语法错直接触发
        raise ScenarioError(f"YAML 语法错误: {exc}") from exc
    if not isinstance(data, dict):
        raise ScenarioError("scenario 顶层必须是对象")
    errors = validate(data)
    if errors:
        raise ScenarioError("; ".join(errors))
    return data


def validate(scenario: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(scenario, dict):
        return ["scenario 顶层必须是对象"]

    for key in sorted(REQUIRED):
        if key not in scenario:
            errors.append(f"缺少字段: {key}")

    users = scenario.get("users")
    if "users" in scenario and (not isinstance(users, int) or isinstance(users, bool) or users <= 0):
        errors.append("users 必须是正整数")

    spawn = scenario.get("spawn_rate")
    if "spawn_rate" in scenario:
        if not isinstance(spawn, (int, float)) or spawn <= 0:
            errors.append("spawn_rate 必须大于 0")
        elif isinstance(users, int) and users > 0 and spawn > users:
            errors.append("spawn_rate 不能大于 users")

    duration = scenario.get("duration_s")
    if "duration_s" in scenario:
        if not isinstance(duration, (int, float)) or duration < SMOKE_SECONDS:
            errors.append(f"duration_s 必须 >= {SMOKE_SECONDS}")

    shape = scenario.get("shape")
    if "shape" in scenario and shape not in SHAPES:
        errors.append(f"shape 未知: {shape}（可选 {sorted(SHAPES)}）")

    think = scenario.get("think_time")
    if "think_time" in scenario:
        ok = (
            isinstance(think, (list, tuple))
            and len(think) == 2
            and all(isinstance(x, (int, float)) for x in think)
            and think[0] >= 0
            and think[1] >= think[0]
        )
        if not ok:
            errors.append("think_time 必须是 [min, max]，且 0 <= min <= max")

    thresholds = scenario.get("thresholds")
    if "thresholds" in scenario:
        if not isinstance(thresholds, dict):
            errors.append("thresholds 必须是对象")
        else:
            p95 = thresholds.get("p95_ms")
            if not isinstance(p95, (int, float)) or p95 <= 0:
                errors.append("thresholds.p95_ms 必须大于 0")
            err = thresholds.get("error_rate")
            if not isinstance(err, (int, float)) or not (0 <= err <= 1):
                errors.append("thresholds.error_rate 必须在 [0, 1]")

    accounts = scenario.get("accounts")
    if "accounts" in scenario:
        if not isinstance(accounts, list) or not accounts:
            errors.append("accounts 必须是非空列表")
        else:
            for i, acc in enumerate(accounts):
                if not isinstance(acc, dict) or not acc.get("username") or not acc.get("password"):
                    errors.append(f"accounts[{i}] 缺 username/password")

    endpoints = scenario.get("endpoints")
    if "endpoints" in scenario:
        if not isinstance(endpoints, list) or not endpoints:
            errors.append("endpoints 必须是非空列表")
        else:
            for i, ep in enumerate(endpoints):
                if not isinstance(ep, dict) or not ep.get("method") or not ep.get("path") or not ep.get("name"):
                    errors.append(f"endpoints[{i}] 缺 name/method/path")

    if scenario.get("name") in ("", None) and "name" in scenario:
        errors.append("name 不能为空")

    return errors


def shape_stages(scenario: dict) -> list[tuple[float, int, int]]:
    """返回 [(dur_s, users, spawn_rate)]；step 切 4 段，spike 是 3 段。"""
    duration = float(scenario["duration_s"])
    users = int(scenario["users"])
    spawn = int(scenario["spawn_rate"])
    shape = scenario["shape"]

    if shape == "constant":
        return [(duration, users, spawn)]

    if shape == "spike":
        warm_dur = duration * 0.3
        peak_dur = duration * 0.4
        cool_dur = duration - warm_dur - peak_dur
        return [
            (warm_dur, max(1, users // 2), spawn),
            (peak_dur, users, spawn),
            (cool_dur, max(1, users // 4), spawn),
        ]

    # step：4 段，人数线性抬升，最后一段 = users
    parts = 4
    stage_dur = duration / parts
    stages: list[tuple[float, int, int]] = []
    base = max(1, users // parts)
    prev = 0
    for i in range(parts):
        level = base if i < parts - 1 else users
        if i == parts - 1:
            level = users
        level = min(users, max(level, prev + 1 if prev < users else users))
        stages.append((stage_dur, level, spawn))
        prev = level
    return stages


def _accounts_repr(accounts: list[dict]) -> str:
    return "[" + ", ".join(json.dumps({"username": a["username"], "password": a["password"]}, ensure_ascii=False) for a in accounts) + "]"


def _task_name(endpoint: dict) -> str:
    return "task_" + str(endpoint["name"]).replace("-", "_")


def render_locustfile(scenario: dict) -> str:
    """确定性渲染：相同 scenario 一定得到相同 Locustfile。"""
    accounts = _accounts_repr(scenario["accounts"])
    think = scenario["think_time"]
    stages = shape_stages(scenario)
    stages_repr = json.dumps([[round(d, 6), u, s] for d, u, s in stages])
    endpoints = scenario["endpoints"]

    tasks: list[str] = []
    for ep in endpoints:
        method = str(ep["method"]).upper()
        name = _task_name(ep)
        path = ep["path"]
        if ep["name"] == "login" or path.endswith("/api/login"):
            continue
        if method == "GET":
            body = (
                f'    @task(1)\n'
                f'    def {name}(self):\n'
                f'        with self.client.get({path!r}, headers=self.headers(), '
                f'name={ep["name"]!r}, catch_response=True) as resp:\n'
                f'            self._check(resp, name={ep["name"]!r})\n'
            )
        else:
            body = (
                f'    @task(1)\n'
                f'    def {name}(self):\n'
                f'        with self.client.post({path!r}, json={{"product_id": 1, "qty": 1}}, '
                f'headers=self.headers(), name={ep["name"]!r}, catch_response=True) as resp:\n'
                f'            self._check(resp, name={ep["name"]!r})\n'
            )
        tasks.append(body)

    tasks_src = "\n".join(tasks)
    return f'''"""由 labs/_shared/perf_scenario.py 生成，不要手改。
scenario: {scenario["name"]}
"""
from __future__ import annotations

import gevent
from locust import HttpUser, LoadTestShape, between, task

SMOKE_SECONDS = {SMOKE_SECONDS}
ACCOUNTS = {accounts}
STAGES = {stages_repr}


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


_rendezvous = _Rendezvous(max(1, {int(scenario["users"])}))


class MiniShopUser(HttpUser):
    wait_time = between({think[0]}, {think[1]})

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
        return {{
            "Authorization": f"Bearer {{self.token}}",
            "Idempotency-Key": f"k-{{self.environment.runner.user_count}}",
        }}

    def _check(self, resp, name):
        if resp.status_code >= 500:
            resp.failure(f"{{name}} 5xx")
        elif resp.status_code != 200:
            resp.failure(f"{{name}} status={{resp.status_code}}")
        else:
            resp.success()

{tasks_src}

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
'''
