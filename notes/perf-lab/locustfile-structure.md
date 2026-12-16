# Locustfile 结构：HttpUser、集合点与梯度形状

`perf-lab/scenario.yaml` 描述“要测什么”，`render_locustfile` 把它翻译成能跑的 `locustfile.py`。这份生成物不是随手拼的脚本：它由固定骨架加三段参数化内容组成，骨架里的每个类、每个装饰器、每个常量，都能在 `labs/_shared/perf_scenario.py` 的模板里指到具体行。

读这份脚本时，最容易混的是三件事：**一个虚拟用户的一生**（`on_start` 登录、集合点对齐、`wait_time` 间隔）、**一次请求怎么做失败判定**（`catch_response` + `_check`）、**并发怎么随时间变化**（`LoadTestShape` 读 `STAGES`）。把它们拆开看，生成物就只剩一个 `HttpUser` 子类和一个 `LoadTestShape` 子类。

本文按脚本从上到下的顺序讲：模块常量、`_Rendezvous`、`MiniShopUser` 的 `on_start` 与 `headers`、`@task(1)` 方法、`_check`、`ShopShape`；每段都对应 `render_locustfile` 里的具体行。最后用真实跑出来的 `locustfile.py` 和测试输出验证这些对应关系，并说明这份脚本在哪些地方是简化过的。

## 1. 先看完整产物

用默认场景渲染，生成物大致如下（节选，保留全部结构）：

```python
"""由 labs/_shared/perf_scenario.py 生成，不要手改。
scenario: mini-shop
"""
from __future__ import annotations

import gevent
from locust import HttpUser, LoadTestShape, between, task

SMOKE_SECONDS = 10
ACCOUNTS = [{"username": "alice", "password": "pw-alice"}, ...]
STAGES = [[2.5, 2, 2], [2.5, 5, 2], [2.5, 8, 2], [2.5, 10, 2]]


class _Rendezvous:
    ...


_rendezvous = _Rendezvous(max(1, 10))


class MiniShopUser(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self):
        ...

    def headers(self):
        ...

    def _check(self, resp, name):
        ...

    @task(1)
    def task_products(self):
        ...

    @task(1)
    def task_create_order(self):
        ...

    @task(1)
    def task_order_detail(self):
        ...


class ShopShape(LoadTestShape):
    def tick(self):
        ...
```

整份模板在 `labs/_shared/perf_scenario.py:202-275` 的 f-string 里。其中由场景决定的部分有四处：

| 位置 | 模板行 | 来自场景哪个字段 |
| --- | --- | --- |
| 顶部注释 `scenario: {name}` | `labs/_shared/perf_scenario.py:203` | `name` |
| `SMOKE_SECONDS = 10` | `labs/_shared/perf_scenario.py:210` | 常量 `SMOKE_SECONDS`（`labs/_shared/perf_scenario.py:29`），不来自场景 |
| `ACCOUNTS = [...]` | `labs/_shared/perf_scenario.py:211` | `accounts` |
| `STAGES = [...]` | `labs/_shared/perf_scenario.py:212` | `shape_stages(scenario)` |
| `_rendezvous = _Rendezvous(max(1, N))` | `labs/_shared/perf_scenario.py:230` | `users` |
| `wait_time = between(a, b)` | `labs/_shared/perf_scenario.py:234` | `think_time` |
| `@task(1)` 方法块 | `labs/_shared/perf_scenario.py:262` | `endpoints` |

类名 `MiniShopUser` 是模板里写死的（`labs/_shared/perf_scenario.py:233`），不随 `scenario.name` 变化。换一个场景名，生成的类仍然叫 `MiniShopUser`、`ShopShape`。如果你的脚本要与其他文件在同一进程里共存，这一点要知道；更名需要改渲染器，而不是改场景。

## 2. 顶部导入与模块常量

生成物的导入只有两行（`labs/_shared/perf_scenario.py:207-208`）：

```python
import gevent
from locust import HttpUser, LoadTestShape, between, task
```

`from __future__ import annotations` 在 `labs/_shared/perf_scenario.py:205`。这两行导入直接决定了输出契约里“只能用 `locust`、标准库和 `gevent`”那条：没有 `requests`、没有 `random`、没有 `json`（账号与阶段是用字面量写死的），所以生成的脚本在装了 locust 和 gevent 的环境中就能导入。

### 2.1 `SMOKE_SECONDS = 10`

```python
SMOKE_SECONDS = {SMOKE_SECONDS}
```

模板位置在 `labs/_shared/perf_scenario.py:210`，常量来源是 `labs/_shared/perf_scenario.py:29` 的 `SMOKE_SECONDS = 10`。它在生成物里的作用是**契约标记**：`validate_locust_source` 检查源码中是否出现这个字符串（`labs/_shared/perf_cli.py:73-76`），`labs/perf-04-run/test_locust_integration.py` 也断言加载后的模块 `SMOKE_SECONDS == 10`。

它**不是**一个会自动停机的计时器。整个生成物里没有任何地方读取它来限制运行时长；真正把 smoke 限制在 10 秒的是执行侧的运行参数（例如 Locust 的 `--run-time`）与流程约束（`run-loadtest.md` 要求先跑 10 秒 smoke，其示例命令本身没有写 `--run-time`）。这一点在第二篇和第一篇里都提过，这里再强调一次，因为很多读者第一次看到这个常量会把它当成“脚本自动只跑 10 秒”。

### 2.2 `ACCOUNTS` 与账号字面量

```python
ACCOUNTS = {_accounts_repr(accounts)}
```

`_accounts_repr` 在 `labs/_shared/perf_scenario.py:160-161`，把每个账号投影成只含 `username` 和 `password` 两个键的 dict，用 `json.dumps(..., ensure_ascii=False)` 序列化后拼成列表字面量。默认场景得到：

```python
ACCOUNTS = [{"username": "alice", "password": "pw-alice"}, {"username": "bob", "password": "pw-bob"}, {"username": "carol", "password": "pw-carol"}]
```

两个细节：

- 账号**密码明文**出现在生成物里。这是教学样例；真实环境不要提交这份渲染结果，prompt 里也写明账号只用于本地样例（`perf-lab/prompts/generate-locustfile.md:19`）。
- 只保留 `username`、`password` 两个键，场景文件里账号项多写的字段不会进脚本。

### 2.3 `STAGES`：形状阶段表

```python
STAGES = {stages_repr}
```

`stages_repr` 来自 `labs/_shared/perf_scenario.py:172-173`：先调 `shape_stages(scenario)`，再把每段秒数 `round(d, 6)`，最后 `json.dumps`。默认场景是：

```python
STAGES = [[2.5, 2, 2], [2.5, 5, 2], [2.5, 8, 2], [2.5, 10, 2]]
```

每段三元组的含义是 `[持续秒数, 目标用户数, spawn_rate]`，由 `ShopShape.tick` 读取。三种形状怎么派生见第二篇；这里只需知道生成物只拿结果，不关心形状名称。

## 3. `_Rendezvous`：用 gevent 拼出的集合点

三个并发相关的 Locust 概念里，集合点最特殊：它要求“N 个用户都到齐之后再一起继续”。Locust 本身没有内置这个原语，本仓库用 `gevent.event.Event` 自己实现（`labs/_shared/perf_scenario.py:215-227`）：

```python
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
```

它的用法在模块级实例化（`labs/_shared/perf_scenario.py:230`）：

```python
_rendezvous = _Rendezvous(max(1, {int(scenario["users"])}))
```

以及 `on_start` 末尾（`labs/_shared/perf_scenario.py:246`）的 `_rendezvous.wait()`。

### 3.1 机制

- 每个用户到达时 `arrived += 1`；
- 当 `arrived >= count`，调用 `event.set()` 唤醒所有等待者；
- 尚未到齐的用户在 `event.wait(timeout=5)` 上等待，最多等 5 秒，超时返回 `False` 继续往下走。

`event` 是 `gevent.event.Event`，不是 `threading.Event`：Locust 用户是 greenlet，用 gevent 的协作式等待才不会阻塞事件循环。

### 3.2 局限

`_Rendezvous` 是“一次性屏障”，不是可重复使用的 `Barrier`：

1. **`count` 固定为场景 `users`，不考虑实际并发**。如果压测中途用户数因任务完成或 pod 关闭而没有达到 `users`，剩余用户会等满 5 秒超时。
2. **没有重置**。第一批全到、`event.set()` 之后，`arrived` 只增不减，`count` 也保持不变，但 `wait` 返回的是一个已置位的 event，因此后续同一批或新一批用户不会再真正“对齐”；集合点只对第一批有意义。
3. **`arrived` 是普通整数**，在单个 gevent hub 里访问不会交错，但跨进程的分布式 worker 场景下无效。
4. **超时 5 秒不报错**。超时只是继续执行，不会把这次等待标记为失败；所以一个用户如果没等到其他人，下一次请求会在没有对齐的情况下发出。

### 3.3 为什么用 gevent 而不是 threading

Locust 每个虚拟用户跑在 greenlet 里，`threading.Event.wait` 会阻塞 OS 线程，和 Locust 的并发模型冲突；`gevent.event.Event.wait` 会把控制权交回 hub，让其他用户继续跑。这也是导入 `gevent` 的唯一原因（`labs/_shared/perf_scenario.py:207`）。

## 4. `MiniShopUser(HttpUser)` 与 `wait_time`

```python
class MiniShopUser(HttpUser):
    wait_time = between({think[0]}, {think[1]})
```

模板位置在 `labs/_shared/perf_scenario.py:233-234`。

- `HttpUser` 是 Locust 的基类，自带 `self.client`（HTTP 客户端）与任务调度。
- `wait_time = between(0.2, 0.8)` 来自默认场景的 `think_time: [0.2, 0.8]`，含义是每个用户在**两次任务执行之间**随机等 0.2 到 0.8 秒。不是每个请求之间等，也不是登录后固定等。

`between(a, b)` 是 Locust 提供的等待时间工厂函数。它的参数是位置的两个值，而不是列表；所以如果场景里 `think_time` 写反了，校验会在 `labs/_shared/perf_scenario.py:79-89` 拦住，避免生成 `between(2, 0.2)` 这种无意义的等待。

`wait_time` 影响的是吞吐上限：users × (1 / 平均等待时间) 大致是每秒任务数，再乘以每个任务里的请求数。默认 10 用户、平均 0.5 秒等待，理论上限约 20 任务/秒，但这个数字会被下文的集合点和 `user_count` 轮换放大或缩小。

## 5. `on_start`：登录、账号轮换与集合点

`on_start` 是每个虚拟用户启动时执行一次的钩子，模板位于 `labs/_shared/perf_scenario.py:236-246`：

```python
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
```

逐行看：

1. **`self.token = ""`**：先给实例属性一个默认值，即使登录失败也不会在后续 `headers()` 抛 `AttributeError`。
2. **账号轮换**：`ACCOUNTS[self.environment.runner.user_count % len(ACCOUNTS)]`。`user_count` 是当前活跃用户数；对它取模后，模 3 得 0 时用 alice、得 1 时用 bob、得 2 时用 carol。`% len(ACCOUNTS)` 保证不越界。注意 `user_count` 是**当前活跃用户数**而不是用户创建序号，如果中途有用户退出，轮换结果可能与预期错位。
3. **登录请求**：`self.client.post("/api/login", json=acc, name="login", catch_response=True)`。`json=acc` 直接发送账号对象；`name="login"` 把它在 Locust 统计里归到一个名为 `login` 的聚合行；`catch_response=True` 允许手动调用 `success()` / `failure()`。
4. **取 token**：`resp.json().get("token", "")`，包在 `try/except Exception` 里。服务端返回非 JSON 或字段缺失时，`token` 保持 `""`。
5. **登录失败判定**：`if not self.token: resp.failure("login 没有拿到 token")`。注意这里只检查了 token 是否非空，没有检查 HTTP 状态码；如果服务端返回 200 但没有 token，也会失败；如果返回 401 且没有 token，同样失败，统计里记一次 login 失败。
6. **集合点**：`_rendezvous.wait()`。登录完的用户先在这里等，等满 `users` 个一起放行，避免少数用户率先开始业务请求造成起始阶段数据参差。

这一步还有一个隐含事实：**登录不在 `@task` 方法里**。用户启动时登录一次，之后在任务循环里复用 `self.token`。默认场景假设 token 在压测期间不变；如果真实服务 token 会过期，生成物没有刷新逻辑，这是需要手工扩展的地方。

## 6. `headers`：把 token 带上，并生成幂等键

```python
    def headers(self):
        return {
            "Authorization": f"Bearer {self.token}",
            "Idempotency-Key": f"k-{self.environment.runner.user_count}",
        }
```

模板位置是 `labs/_shared/perf_scenario.py:248-252`。两个头：

- `Authorization: Bearer <token>`：业务接口需要鉴权（`products` 本身可能免鉴权，但生成物对每个 task 都带这个头，保持统一）。
- `Idempotency-Key: k-<user_count>`：下单接口的幂等键。同一个用户在其所有请求中使用同一个键，`mini-shop` 里相同 key 的下单会返回同一个订单 id。这里 `user_count` 是当前活跃用户数，所以两个几乎同时启动、在一段时间内都是“第 N 个”的用户可能拿到相同的 key 吗？不会，`user_count` 是总活跃数，在单个用户启动时取到的值可能重叠（用户 A 启动时 3、用户 B 启动时 4、A 重试时还是 3）。真正的幂等键稳定性来自“取一次就写进请求头”，而`headers()` 每次调用都重新读 `user_count`，如果用户数中途变化，同一用户的 key 也会变。这是教学实现的简化：真实系统应该让每个用户有稳定的客户端 ID。

`headers()` 是普通方法，每次请求都调用；它没有在 `on_start` 里缓存成一个 dict。这样做的原因是让模板更简单：token 和 key 都从当前实例状态现算。

## 7. `@task(1)` 业务方法：每个接口一个

`labs/_shared/perf_scenario.py:176-199` 遍历 `endpoints`，为每个非登录接口生成一个方法：

```python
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
```

几个生成规则：

### 7.1 命名与过滤规则

- 方法名是 `task_` 加 `endpoint["name"]`，并把 `-` 换成 `_`（`labs/_shared/perf_scenario.py:164-165`）。所以 `create_order` 生成 `task_create_order`；如果 `name` 是 `create-order`，生成 `task_create_order`，不会非法。
- 名字为 `login` 或路径以 `/api/login` 结尾的接口被跳过（`labs/_shared/perf_scenario.py:181-182`）。过滤发生在方法体生成前，所以登录不会变成 `@task`。
- HTTP 方法只区分 `GET` 与其他：`method.upper()` 后是 `GET` 就 `self.client.get`，其余一律 `self.client.post`（`labs/_shared/perf_scenario.py:178-198`）。`PUT`、`DELETE` 都不生成对应动词。
- POST 的请求体固定为 `{"product_id": 1, "qty": 1}`，对下单这种接口够用；其他需要不同参数的 POST 接口无法仅靠场景表达。

### 7.2 默认场景生成的三个方法

```python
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
```

这三段来自 `labs/_shared/perf_scenario.py:183-198` 的两个分支。`@task(1)` 中的 `1` 是权重：Locust 在每个用户的任务集合里按权重随机挑下一个任务。三个方法权重都是 1，所以每个任务被挑中的概率都是 1/3。

这里要纠正两个常见误解：

| 误解 | 实际 |
| --- | --- |
| 三个方法会按定义顺序依次执行 | 不会。任务方法按权重随机挑选；定义顺序只影响代码可读性 |
| 权重 1 表示只执行一次 | 不是。权重是相对比例；`@task(1)` 表示在任务集合里权重 1，会反复执行，直到运行结束 |

按顺序执行的是 `on_start` 里的登录；登录之后的业务请求是随机的。如果场景确实要模拟“登录后必须先查商品再下单再查订单”的固定旅程，需要把它们放进一个 `@task` 方法里顺序调用；当前生成器没有提供这种模式。

### 7.3 方法顺序与 `endpoints` 顺序

`for ep in endpoints` 决定生成代码的书写顺序（`labs/_shared/perf_scenario.py:177`）。默认 `endpoints` 是 `products`、`create_order`、`order_detail`，所以方法按这个顺序出现。这对运行没有影响（任务随机选），但影响两件事：

- 代码审查时能一眼看出场景里有哪些接口；
- `validate_locust_source` 数 `@task(` 个数时，顺序无关。

## 8. `_check`：响应怎么算成功或失败

```python
    def _check(self, resp, name):
        if resp.status_code >= 500:
            resp.failure(f"{name} 5xx")
        elif resp.status_code != 200:
            resp.failure(f"{name} status={resp.status_code}")
        else:
            resp.success()
```

模板在 `labs/_shared/perf_scenario.py:254-260`。它有三个分支：

- `>= 500`：失败，标记 `<name> 5xx`；
- 其他不等于 200 的状态：失败，标记 `<name> status=<code>`；
- 200：成功。

为什么要手动 `resp.success()` / `resp.failure()`？因为请求用了 `catch_response=True`。Locust 默认会根据 HTTP 状态码自动判断成功/失败，但开启 `catch_response=True` 后，Locust 把判定权交给你；必须在 `with` 块里显式调用其中一个，否则请求会被记为未判定或按异常处理。生成物在 `with` 块结束前调用 `_check`，覆盖这个责任。

注意判定只看状态码，不看响应体内容。比如 `products` 返回 200 但 JSON 里是空列表，`_check` 仍然判成功。这是教学实现的取舍：状态码足够简单可预测，响应体断言要按接口分别定义，不适合写进通用模板。

`name` 参数在 `self.client.get(..., name='products')` 与 `_check(resp, name='products')` 里重复出现；前者让 Locust 在统计里使用这个逻辑名（而不是路径），后者让失败消息可读。两者独立，但刻意保持同一个值。

## 9. `ShopShape`：STAGES 怎么变成并发曲线

```python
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
```

模板在 `labs/_shared/perf_scenario.py:264-274`。`LoadTestShape` 是 Locust 的形状基类，Locust 会周期性调用 `tick()`。

- `get_run_time()` 返回本次运行的经过秒数；
- `elapsed` 逐段累加，找到第一个满足 `run_time <= elapsed` 的段，返回 `(users, spawn)`；
- 所有阶段走完（或超出总时长）返回 `None`，Locust 据此结束压测。

对应默认的 `STAGES = [[2.5, 2, 2], [2.5, 5, 2], [2.5, 8, 2], [2.5, 10, 2]]`：

| 运行时间 | 返回 `(users, spawn_rate)` | 说明 |
| --- | --- | --- |
| `0 <= t <= 2.5` | `(2, 2)` | 第 1 段，2 个用户 |
| `2.5 < t <= 5.0` | `(5, 2)` | 第 2 段，5 个用户 |
| `5.0 < t <= 7.5` | `(8, 2)` | 第 3 段，8 个用户 |
| `7.5 < t <= 10.0` | `(10, 2)` | 第 4 段，10 个用户 |
| `t > 10.0` | `None` | 结束 |

`tick` 的边界写法是 `<=`，所以正好在 2.5 秒时仍归到第 1 段；第一段从 0 开始。下一段从上一段 `elapsed` 之后开始。Locust 按固定间隔轮询 `tick`（间隔由 Locust 实现与配置决定），所以 2.5 秒的段不一定被精确命中，实际切换时间可能晚于表上的值。

`spawn` 是从 `STAGES` 原样读出的，列在第三项；`render_locustfile` 写入时没有再做换算。`shape_stages` 入口的 `spawn = int(scenario["spawn_rate"])` 截断发生在前一步（`labs/_shared/perf_scenario.py:131`），这里看到的是已经截断后的整数。

`ShopShape` 的类名是固定的；配置里的 `shape` 名称（`constant`/`step`/`spike`）只影响 `shape_stages` 生成哪个 `STAGES`，生成物里永远只有 `ShopShape` 一个类（`labs/_shared/perf_scenario.py:264`）。生成物里没有按 `shape` 分支的逻辑，`tick` 只是机械遍历 `STAGES`。

## 10. 每条约定对应哪段代码

这是本文的核心对照表。六条约定可以全部定位到 `render_locustfile` 的行：

| 约定 | `render_locustfile` 中的对应代码 | 模板行号 | 生成物中的证据 |
| --- | --- | --- | --- |
| `HttpUser` 子类 | `class MiniShopUser(HttpUser):` | `labs/_shared/perf_scenario.py:233` | `class MiniShopUser(HttpUser):` |
| `wait_time = between(...)` | `wait_time = between({think[0]}, {think[1]})` | `labs/_shared/perf_scenario.py:234` | `wait_time = between(0.2, 0.8)` |
| 每个接口一个 `@task(1)` | 生成 `@task(1)` 方法体的两个分支 | `labs/_shared/perf_scenario.py:184-190`、`labs/_shared/perf_scenario.py:192-198` | 三个 `@task(1)` |
| `on_start` 登录 | `def on_start(self):` 整段 | `labs/_shared/perf_scenario.py:236-246` | `def on_start(self):` |
| 账号轮换 | `acc = ACCOUNTS[self.environment.runner.user_count % len(ACCOUNTS)]` | `labs/_shared/perf_scenario.py:238` | 同左 |
| 集合点 | `class _Rendezvous` + `_rendezvous = _Rendezvous(max(1, N))` + `_rendezvous.wait()` | `labs/_shared/perf_scenario.py:215-227`、`:230`、`:246` | 三处都在 |
| `LoadTestShape`/`STAGES` | `class ShopShape(LoadTestShape):` + `tick()` | `labs/_shared/perf_scenario.py:264-274` | `class ShopShape(LoadTestShape):` |
| `SMOKE_SECONDS = 10` | 顶部常量行 | `labs/_shared/perf_scenario.py:210` | `SMOKE_SECONDS = 10` |

再看静态校验如何与这张表呼应。`validate_locust_source` 的五个标记（`labs/_shared/perf_cli.py:73-76`）对应上表的五项：`HttpUser`、`wait_time`、`_rendezvous`、`LoadTestShape`、`SMOKE_SECONDS = 10`。它不检查 `on_start`、`ACCOUNTS`、`@task(1)` 这几个字符串，但会用账号名和 `@task(` 计数补上：

- 每个账号的 `username` 必须出现在源码（`labs/_shared/perf_cli.py:77-79`）；
- `@task(` 次数不得少于业务接口数（`labs/_shared/perf_cli.py:80-83`）。

所以静态校验是契约的一个子集：它盯最容易被模型漏掉的标识符，其余靠 `load_locustfile` 的加载测试与真跑兜底。

## 11. 生成物的边界与简化

这份脚本是为教学演示写的，不是通用压测模板。下面这些边界在读它时需要知道：

| 领域 | 现状 | 后果 |
| --- | --- | --- |
| 业务参数 | POST 固定发送 `{"product_id": 1, "qty": 1}` | 无法用场景表达不同商品或数量 |
| HTTP 方法 | 只有 GET 与 POST | 无法生成 PUT/DELETE/PATCH |
| 响应断言 | 只看状态码，不看响应体 | 200 但业务错误也能记为成功 |
| 登录持久化 | 只在 `on_start` 登录一次 | token 过期后不会刷新 |
| 集合点 | 一次性屏障，无重置 | 第二批用户不会真正对齐 |
| 账号轮换 | 按当前 `user_count % len` | 中途用户变化时可能错位 |
| 阈值 | 不在脚本中 | 需要外部 `perf_report.gate` 判定 |
| smoke 时长 | 常量不驱动逻辑 | 需由执行侧运行参数与 10 秒 smoke 流程控制（生成物不读取它） |

这些是“能跑、够教学”的代价。真实压测脚本会把这些参数外置、加入断言与重试、处理 token 刷新，但那就超出了本仓库四篇小实验的范围——这里优先保证结构清晰、每个约定可定位、可离线复现。

## 本章实操

以下命令在仓库根目录执行，输出是 2026-12-16 本机实跑结果。先确认生成物能被加载、结构齐全：

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe -m pytest labs/perf-03-locustfile labs/perf-04-run -q
```

真实输出：

```text
..................                                                       [100%]
18 passed in 2.05s
```

这 18 条包含 `test_locust_integration.py` 的结构断言：加载生成物后，`HttpUser` 子类恰好一个、`@task` 方法三个、`wait_time` 存在、`SMOKE_SECONDS == 10`、有 `LoadTestShape` 子类（`labs/perf-04-run/test_locust_integration.py:19-40`）。

再真实跑一次 10 秒 smoke，输出到临时目录，避免污染仓库：

```powershell
$out = Join-Path $env:TEMP 'perf-note3-out'
.\.venv\Scripts\python.exe labs\perf-04-run\run_demo.py --out-dir $out
echo "EXIT=$LASTEXITCODE"
```

本次运行的真实输出（节选）：

```text
POST     login                                                                                  14     14     14     14     14     14     14     14     14     14     14      2
GET      order_detail                                                                            3      3      3      3      3      4      4      4      4      4      4     14
GET      products                                                                                3      3      3      3      4      4      4      4      4      4      4     11
--------|--------------------------------------------------------------------------------|--------|------|------|------|------|------|------|------|------|------|------|------
         Aggregated                                                                              3      3      3      3      4      5     14     14     14     14     14     39

Error report
# occurrences      Error
------------------|---------------------------------------------------------------------------------------------------------------------------------------------
2                  GET order_detail: order_detail status=404
------------------|---------------------------------------------------------------------------------------------------------------------------------------------

gate: {"ok": false, "failures": ["error_rate 超阈值: 0.051282 > 0.05"]}
summary: C:\Users\ADMINI~1\AppData\Local\Temp\perf-note3-out\summary.json
EXIT=1
```

`summary.json` 里的 totals（节选）是：

```json
{
  "name": "mini-shop",
  "totals": {
    "requests": 78,
    "failures": 4,
    "error_rate": 0.051282,
    "p95_ms": 14.0,
    "rps": 7.948
  },
  "thresholds": {
    "p95_ms": 300,
    "error_rate": 0.05
  },
  "gate": {
    "ok": false,
    "failures": ["error_rate 超阈值: 0.051282 > 0.05"]
  }
}
```

这次运行 `gate` 是 `false`、退出码是 1，原因不是脚本坏了，而是 `order_detail` 在重置后的新库里查不到订单（404），失败数让 `error_rate` 略微超过 5%。这正好说明 `_check` 的工作方式：404 被记为失败，`gate` 拿这个错误率去和场景里的 `error_rate: 0.05` 比。换一次运行，失败次数可能是 2、3，gate 可能在通过与不通过之间摆动；结论必须看这一次的 `summary.json`，不能引用上一次的数字。

如果想在不启动 `run_demo` 的情况下只看生成的完整脚本，可以渲染到临时文件：

```powershell
$code = .\.venv\Scripts\python.exe -c "from labs._shared.perf_scenario import load_scenario, render_locustfile; print(render_locustfile(load_scenario('perf-lab/scenario.yaml')))"
$code | Set-Content -Path (Join-Path $env:TEMP 'generated-locustfile.py') -Encoding utf8
.\.venv\Scripts\python.exe -c "import py_compile,sys; py_compile.compile(sys.argv[1], doraise=True); print('compile OK')" (Join-Path $env:TEMP 'generated-locustfile.py')
```

真实输出：

```text
compile OK
```

## 常见坑

1. **以为 `@task(1)` 表示只执行一次。**`1` 是权重，三个任务权重相同意味着每次按 1/3 的概率挑一个，可反复执行（模板在 `labs/_shared/perf_scenario.py:184-198`）。按顺序执行的是 `on_start` 登录，不是业务任务。  
2. **以为业务方法按 `endpoints` 顺序执行。**生成顺序只影响源码书写顺序；Locust 调度是随机的。要固定旅程，得把多个请求写进同一个 `@task` 方法，而生成器目前不提供这个选项。  
3. **把 `SMOKE_SECONDS = 10` 当成运行时限制。**它就是顶部常量（`labs/_shared/perf_scenario.py:210`），生成物里没有读取它的地方；实际 10 秒由执行侧的运行参数与流程控制（`run-loadtest.md` 的示例 smoke 命令没有写 `--run-time`）。  
4. **忽略 `catch_response=True` 的责任。**用了它就必须在 `with` 块内调用 `resp.success()` 或 `resp.failure()`，否则请求判定不明确。生成物通过 `_check` 在块内完成（`labs/_shared/perf_scenario.py:254-260`）；手改脚本删掉 `_check` 就会踩这个坑。  
5. **以为集合点每次都会对齐。**`_Rendezvous` 的 `event` 一旦 `set` 就不会重置，`arrived` 也只增不减（`labs/_shared/perf_scenario.py:215-227`）。它只对第一批到达的用户起屏障作用；后续用户调用 `wait` 时 event 已置位，立即通过。  
6. **集合点人数按实际并发算。**`count` 固定为 `max(1, users)`（`labs/_shared/perf_scenario.py:230`）；如果实际活跃用户少于 `users`（例如某个用户登录失败提前结束），剩余用户会等到 5 秒超时再继续，而不是立刻放行。  
7. **以为登录失败会让用户不跑任务。**`on_start` 里登录失败只调用 `resp.failure(...)`（`labs/_shared/perf_scenario.py:244-245`），没有中止用户；用户仍会走到 `_rendezvous.wait()`，之后照常执行 `@task`，只是带着空 token。业务接口会返回 401，`_check` 会把它们记成失败。  
8. **把 `Idempotency-Key` 当成固定值。**它由 `self.environment.runner.user_count` 生成（`labs/_shared/perf_scenario.py:251`），用户数变化时同一用户的 key 也会变；教学场景的 `mini-shop` 只是演示“相同 key 返回相同订单”，不必把它当生产级幂等实现。  
9. **改场景里的 `endpoints` 里 `method` 为大写以外的值。**生成器先 `upper()` 再比较 GET（`labs/_shared/perf_scenario.py:178`），`get` 会正常变成 GET；但任何非 GET 都走 POST，包括 PUT、DELETE，所以接口语义可能对不上。  
10. **以为 `ACCOUNTS` 轮换按用户创建序号。**用的是当前活跃用户数 `user_count`，不是“第几个创建的用户”。并发稳定时二者接近，但用户退出或崩溃后编号会错位。  
11. **在生成物里找阈值判断。**模板不包含 `thresholds`，也不含 `gate`；判定发生在 `run_demo` / `run-loadtest` 之后的 `perf_report.gate`。在脚本里加 `assert` 会让“脚本”同时承担执行与判定，破坏两者分离。

## 自测

1. 生成物的类名分别是什么？它们是否随场景 `name` 变化？
2. `wait_time = between(...)` 的两个参数来自哪个场景字段？对应 `render_locustfile` 哪一行？
3. 账号轮换用的是 `user_count % len(ACCOUNTS)`，这里的 `user_count` 具体指什么？为什么可能错位？
4. `@task(1)` 的 `1` 是什么？三个方法被挑中的概率各是多少？它们按顺序执行吗？
5. 为什么登录接口不会被生成成 `@task` 方法？过滤条件在 `perf_scenario.py` 哪一处？
6. `_Rendezvous` 为什么用 `gevent.event.Event` 而不是 `threading.Event`？它有什么一次性限制？
7. `_check` 怎么判定成功/失败？为什么它必须调用 `resp.success()` 或 `resp.failure()`？
8. `ShopShape.tick` 怎么根据 `STAGES` 返回并发？默认 10 秒场景在 6 秒时返回什么？

## 附：自测答案

1. 业务用户类是 `MiniShopUser(HttpUser)`（`labs/_shared/perf_scenario.py:233`），形状类是 `ShopShape(LoadTestShape)`（`labs/_shared/perf_scenario.py:264`）。两者都是模板里写死的名字，不随 `scenario.name` 变化；`name` 只出现在顶部注释（`labs/_shared/perf_scenario.py:203`）。  
2. 来自 `think_time` 的下界和上界，模板行是 `labs/_shared/perf_scenario.py:234`：`wait_time = between({think[0]}, {think[1]})`；默认场景渲染成 `between(0.2, 0.8)`。  
3. `user_count` 是 `self.environment.runner.user_count`，即当前活跃用户数（`labs/_shared/perf_scenario.py:238`）。它不是用户创建序号；用户退出、失败或中途增减时，同一用户后续取到的模值会变化，轮换账号与幂等键都可能错位。  
4. `1` 是权重，不是执行次数。三个任务权重都是 1，每次随机挑一个，概率各 1/3，可反复执行；它们不按定义顺序执行。生成方法体的模板在 `labs/_shared/perf_scenario.py:184-198`。  
5. 登录已经在 `on_start` 里完成，业务任务里不需要再生成登录方法。过滤条件是 `ep["name"] == "login" or path.endswith("/api/login")`（`labs/_shared/perf_scenario.py:181-182`），满足就 `continue`。  
6. Locust 用户跑在 greenlet 里，`threading.Event.wait` 会阻塞 OS 线程，`gevent.event.Event.wait` 让出控制权，与 Locust 的协程模型兼容（`labs/_shared/perf_scenario.py:215-227`）。限制是 `event` 一旦置位不重置，`arrived` 只增不减，因此只对第一批用户起屏障作用；超时为 5 秒，超时后继续执行而非报错。  
7. `_check` 按状态码判定：`>=500` 失败（`5xx`）、`!=200` 失败（`status=...`）、否则成功（`labs/_shared/perf_scenario.py:254-260`）。请求用了 `catch_response=True`（`labs/_shared/perf_scenario.py:187-188`、`:195-196`），开启后 Locust 把判定交给调用方，必须显式 `success()`/`failure()`。  
8. `tick` 遍历 `STAGES` 累加秒数，找到第一个 `run_time <= elapsed` 的段返回它的 `(users, spawn)`，超出返回 `None`（`labs/_shared/perf_scenario.py:267-274`）。默认 `STAGES` 的四段边界是 2.5、5.0、7.5、10.0 秒；6 秒落在第三段（`5.0 < 6 <= 7.5`），返回 `(8, 2)`。

## 学生常问

**Q：为什么生成的类名固定叫 `MiniShopUser` 和 `ShopShape`？换个场景不就更标签化？**

A：这是教学取舍。固定的类名让测试可以稳定加载、断言“有且只有一个 `HttpUser` 子类”，也让读者在四篇实验里看到的是同一份骨架。场景名只写入顶部注释便于辨认。如果要做通用压测工具，类名应按 `name` 派生或由参数指定；那会引入命名规范化、冲突检测等问题，超出当前实验范围。

**Q：为什么每个接口都生成 `@task(1)`，而不是按业务配比？**

A：场景文件目前没有“权重”字段，九个必填字段里没有接口权重。每个方法权重 1 意味着请求比例均匀——这是最简模型。真实业务里下单和查询的比例差异很大，要配比就需在 `endpoints` 里增加权重字段并让 `render_locustfile` 读它，同时改文档和测试；当前版本没做。

**Q：登录失败后为什么用户还在发请求？这不是制造 401 噪声吗？**

A：生成物没有在 `on_start` 里 `raise` 或停掉用户，登录失败只记 `resp.failure`，用户继续走到集合点并执行任务。从“完整压测流程”看这是简化；从教学看，它让失败统计里同时出现 login 失败和业务 401，更容易看到“登录没成功会导致下游全部失败”的连锁。要模拟真实客户端，可以在 `on_start` 里检测到 token 为空时 `raise RescheduleTask` 之类的处理，但那要按 Locust 版本确认 API，当前没有做。

**Q：`_Rendezvous` 等不到人会不会一直卡住？**

A：不会无限卡。`event.wait(timeout=5)` 最多等 5 秒，超时返回 `False`，用户继续执行。代价是超时后“对齐”已经失效，而统计里不会显式记录这次超时；如果某次运行异常多，可以看请求的时间分布是否在起始 5 秒内出现明显空档。

**Q：为什么用 `name='products'` 而不是让 Locust 自动按路径统计？**

A：路径里可能带 id（如 `/api/orders/1`），自动统计会把不同 id 拆成不同行；用逻辑名归一到一行更稳定。生成物的 `name` 直接取 `endpoint["name"]`（`labs/_shared/perf_scenario.py:188`、`:196`），与登录的 `name="login"` 保持一致。

## 面试题

**Q：Locust 的 `catch_response=True` 是什么机制？用错会怎样？**

A：它把响应的成功/失败判定权从 Locust 默认的状态码规则交给测试代码，测试代码需要在 `with` 块内调用 `resp.success()` 或 `resp.failure()`。不调用的话，响应状态可能停留在“未判定”，统计里会缺失或按异常计数。它适合“200 但业务失败”这类状态码无法表达的场景；本仓库的 `_check` 仍按状态码判定，只是用这个机制把逻辑集中，并顺便在失败时带上接口名。

**Q：Locust 里实现集合点有几种思路？各有什么限制？**

A：本仓库用 gevent `Event`：先到者等，计数到齐后 `set`。限制是一次性、无重置、跨进程无效。其他思路包括用 `threading.Barrier`（不兼容 gevent 调度）、用共享外部存储做分布式屏障（需要额外协调）、或用等待时间近似对齐（不可靠）。选择 gevent 方案是因为它零额外依赖、与 Locust 用户模型兼容，适合单进程教学；生产多 worker 场景需要专门的协调服务。

**Q：为什么把“阈值判定”排除在 Locustfile 之外？**

A：Locustfile 的职责是生成流量和记录响应，判定是对一次运行结果的后处理。把判定放在 `perf_report.gate`，可以独立单测（`test_run_gate.py`），可以让 `summary.json` 携带阈值快照，也避免生成脚本被模型或手工修改后“改判据”。这是“执行”和“验收”分离，不是重复造轮子。

**Q：如果让你修改生成器支持 `endpoints` 权重，要动哪些地方？**

A：先给场景 schema 加字段并更新 `validate`；再改 `render_locustfile` 里生成 `@task(1)` 的部分，用 `@task(weight)`；更新生成物断言与 `test_scenario.py`；最后同步 prompt 的六条约定。只改模板会让场景层的权重字段被静默忽略，只改场景则模板不消费它。还有一个隐含问题：权重会影响请求比例，报告解读方式也要跟着变。

## 延伸知识

- 局部函数 `_task_name` 把 `name` 里的 `-` 换成 `_`（`labs/_shared/perf_scenario.py:164-165`），所以场景里的接口名可以是 `create-order`，方法名仍然是合法标识符；但 Locust 统计里的 `name` 还是原始字符串。  
- 模板顶部有 `from __future__ import annotations`（`labs/_shared/perf_scenario.py:205`），让类型注解不会在导入时求值；对这份没有类型注解的生成物来说它是冗余但无害的。  
- `_check` 对 `>=500` 的文案是 `<name> 5xx`，对其他非 200 是 `<name> status=<code>`（`labs/_shared/perf_scenario.py:255-258`）；`run_demo` 输出里看到的 `order_detail status=404` 就是第二个分支产生的。  
- Locust 的 `LoadTestShape.tick` 返回 `None` 会结束运行（`labs/_shared/perf_scenario.py:274`），所以 `STAGES` 总时长决定形状这一侧的最长运行时间；但 `--run-time` 也能提前结束，两者取更早者。  
- 生成物的请求都用相对路径（`labs/_shared/perf_scenario.py:187`、`:195`），没有写死 host；`run_demo.py` 里把本地服务的 `base` 通过 `--host` 传入（`labs/perf-04-run/run_demo.py:61-63`）。这正是“脚本不绑定环境”的具体落点。
