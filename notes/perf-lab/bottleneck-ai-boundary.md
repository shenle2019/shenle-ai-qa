# 瓶颈归因与 AI 的边界

压测最容易被跳过的一步是归因。屏幕上给出 `p95=1800ms`、`error_rate=12%`、`rps=7`，这些数字只说明“客户端观测到了什么”，不直接等于“服务端哪里慢”。同样一组数字，可能来自被测服务真的排队，也可能来自脚本把登录和业务接口的顺序写错、把账号写错、把并发阶段配错，甚至来自本机端口和连接数限制。把“观测结果”当成“根因”是性能测试里最常见的越界。

本仓库的 `labs/_shared/mini_shop.py` 是一个专门用来练归因的小服务：它没有任何真实数据库或网络，却有三个确定的瓶颈开关——`slow_db`、`pool`、`rate_limit`——以及四个可读信号：`requests`、`errors`、`slow_calls`、`pool_waits`。这让你能在“知道原因”的前提下观察 p95、错误率、rps 分别怎么变，再反推真实系统里这些数字能说明什么、不能说明什么。

这一篇把三件事分开：先看被测服务暴露了什么信号；再用 p95/错误率/rps 三指标区分“阈值目标没达到”与“脚本/环境错”；最后讨论 AI 在这个链路里能做什么、不能做什么。末尾会用 `labs/perf-05-report/` 的报表测试与 `labs/perf-06-llm-stream/` 的流式延迟演示，说明“AI 既可能是压测工具，也可能是被测对象”。

需要提前立一个规矩：**凡是归因到服务端的结论，都要有服务端信号或可复现实验支撑，不能由 AI 根据客户端数字直接断言。**本文后面引用的每个判断，要么有代码行号，要么有本机实跑输出。

## 1. `mini_shop.py` 的三种瓶颈开关

模块顶部注释写明了接口和三种开关的意图（`labs/_shared/mini_shop.py:1-15`）。开关通过 `set_bottleneck(name, value)` 设置，映射关系是写死的：

```python
def set_bottleneck(name: str, value) -> None:
    """打开/关闭一种瓶颈：slow_db / pool / rate_limit。"""
    key = {"slow_db": "slow_db_ms", "pool": "pool_size", "rate_limit": "rate_limit"}[name]
    with _lock:
        state[key] = value
```

（`labs/_shared/mini_shop.py:68-72`）

| 开关名 | 写入字段 | 默认值 | 生效位置 | 直接信号 | 典型表现 |
| --- | --- | --- | --- | --- | --- |
| `slow_db` | `slow_db_ms` | 0 | `_slow()`，被 `GET /api/products` 与 `POST /api/orders` 调用 | `slow_calls` 每次加 1 | 接口耗时随设置线性抬升，错误率通常不变 |
| `pool` | `pool_size` | 4 | 仅 `POST /api/orders` 用 `_PoolSem` | `_active >= _size` 时 `pool_waits` 加 1 | 请求排队，吞吐受限；错误率不一定升高 |
| `rate_limit` | `rate_limit` | 0（关闭） | `_bump()` 在 `GET`/`POST` 入口按秒窗计数 | 无专门信号；客户端看到 429 | 429 集中出现，`errors` 不增加 |

`reset()` 会把上述字段和业务状态一起恢复默认值（`labs/_shared/mini_shop.py:41-62`）：服务端指标 `requests`、`errors`、`slow_calls`、`pool_waits` 全清零，订单、token、幂等键、慢查询毫秒数、连接池大小、限流配置也回到初始。注意：`reset()` 必须和 `serve()` 的启动顺序配合好；如果测试之间不重置，上一轮积累的 `slow_calls`/`pool_waits` 会被算进下一轮，归因就会把“历史污染”当成“这一轮的瓶颈”。

`stats()` 只返回四个数字：

```python
def stats() -> dict:
    """给测试与报告用的服务端观测。"""
    with _lock:
        return {
            "requests": state["requests"],
            "errors": state["errors"],
            "slow_calls": state["slow_calls"],
            "pool_waits": state["pool_waits"],
        }
```

（`labs/_shared/mini_shop.py:75-82`）

这四个数字的语义和边界需要逐一说清：

- `requests`：服务端收到的请求总数，统计入口在 `_bump`（`labs/_shared/mini_shop.py:85-97`）。它包含了被限流拒绝的请求（限流是在计数之后检查的），也包含 `/api/stats` 这类观测接口本身吗？`_bump` 对 `/api/stats` 和 `/api/health` 仍会 `requests += 1`，只是不套限流。所以如果客户端自己轮询观测接口，`requests` 会被抬高；做对账时要把观测请求单独算清。
- `errors`：只在 `_error` 返回 4xx/5xx（如 401 凭证错误、未授权、404 订单不存在）时增加（`labs/_shared/mini_shop.py:126-129`），以及响应写回时遇到连接重置/断管（`labs/_shared/mini_shop.py:122-124`）时增加。**429 不经过 `_error`**，因此限流不会让 `errors` 上升。
- `slow_calls`：`_slow()` 在 `slow_db_ms != 0` 时先加 1，再 sleep 指定毫秒（`labs/_shared/mini_shop.py:149-155`）。它和“变慢的观测”一一对应，是确认 slow_db 开关是否真的生效的直接证据。
- `pool_waits`：信号量在 `_active >= _size` 时记录一次等待（`labs/_shared/mini_shop.py:262-271`）。只有 `POST /api/orders` 走这个信号量（`labs/_shared/mini_shop.py:215`），所以 `pool_waits` 上升基本可以把它归因到订单写入路径的并发竞争，而不是广品查询。

### 1.1 slow_db：耗时与慢调用计数同向

慢查询的实现是确定性的 sleep：

```python
def _slow() -> None:
    ms = state["slow_db_ms"]
    if ms <= 0:
        return
    with _lock:
        state["slow_calls"] += 1
    time.sleep(ms / 1000.0)
```

（`labs/_shared/mini_shop.py:149-155`）

`GET /api/products` 会在构造响应前调用它（`labs/_shared/mini_shop.py:170`）；`POST /api/orders` 在拿到连接池许可之后调用（`labs/_shared/mini_shop.py:217`）。因此：

- 把 `slow_db` 设为 100 毫秒，查商品接口的 p95 应显著高于无开关时的 3-6ms 基线；同时 `slow_calls` 会随着被处理的商品/订单请求数增加。如果 p95 抬高了但 `slow_calls` 没变，那大概率不是这个开关在起作用（可能是其他并发或环境因素）。
- 慢查询在订单路径上发生在连接池 acquire 之后，所以在这种配置下，观察到的耗时里包含“等连接池 + sleep”；看到 `pool_waits` 与 `slow_calls` 同时增长时，不能把耗时全归给 slow_db。
- 这个开关是 sleep，不消耗 CPU、不依赖磁盘，所以它能模拟“服务端处理慢”的耗时特征，却不能模拟 CPU 饱和、锁竞争、I/O 抖动等真实情况。不要把这里的结论直接等价成“数据库慢”。

### 1.2 pool：排队发生但未必体现在错误率

订单路径用 `_PoolSem` 限制同时进行的订单处理数（`labs/_shared/mini_shop.py:244-275`）。每个请求先 ensure 信号量，再 acquire；释放放在 `finally` 里（`labs/_shared/mini_shop.py:236-238`），所以异常路径也不会永久占住许可。当当前活跃数达到 `pool_size` 时，`pool_waits += 1`（`labs/_shared/mini_shop.py:266-268`）。

这个设计的观测含义：

- `pool_waits > 0` 是“至少有一个请求在订单路径排过队”的**存在性证据**，不是排队总时长。它不告诉你每个等待多久，也不告诉你排队是否导致 p95 超标。
- 它只记录“到达时活跃数已满”的请求；如果并发刚好小于 `pool_size`，信号量永远不会被记一次 wait，即使吞吐已经接近上限。想测排队严重程度，通常要同时看 p95、rps 与并发梯度。
- 订单处理中也可能调用 `_slow()`（若 slow_db 打开），所以“请求在池里等 + 处理后慢”会叠加；归因时先把两个开关单独打开分别观察，再考虑叠加。

### 1.3 rate_limit：429 是保护性拒绝，不是服务异常

限流逻辑在 `_bump` 里按秒级窗口累计：

```python
def _bump(path: str, method: str) -> None:
    with _lock:
        state["requests"] += 1
    if path in ("/api/stats", "/api/health"):
        return
    limit = state["rate_limit"]
    if limit <= 0:
        return
    now = int(time.time())
    with _lock:
        if now != state["rate_window"]:
            state["rate_window"] = now
            state["rate_count"] = 1
        else:
            state["rate_count"] += 1
        if state["rate_count"] > limit:
            raise PermissionError("rate_limited")
```

（`labs/_shared/mini_shop.py:85-97`，节选）

GET 与 POST 的入口捕获这个异常后发送 429：

```python
except PermissionError:
    _send(429, {"error": "rate limited"})
    return
```

（`labs/_shared/mini_shop.py:160-164`；POST 路径在 `labs/_shared/mini_shop.py:189-193`）

由此得到几个反直觉但重要的事实：

- 窗口是 `int(time.time())` 秒对齐，不是滑动窗口；同一秒内超过 `rate_limit` 的请求会被拒绝，下一秒计数重置。测试里看到的 200/429 比例与请求到达的秒边界强相关，不宜用精确比例反推“限流算法”。
- 429 的请求在 `requests` 里仍然被计数（`_bump` 先加），但不增加 `errors`；客户端看到的错误率与服务器 `errors` 会不一致。这种不一致不是 bug，而是“客户端 429 与服务器内部错误是两类事”。
- 429 是一种显式的流控回应，不能当成服务端“慢”或“崩溃”的证据。面对 429 的正确动作是检查 `rate_limit` 配置、客户端并发/重试策略，而不是去调 p95 阈值。

## 2. 三个客户端指标的实际含义

客户端通过 Locust 看到的原始数据是 `locust_stats.csv`（由 `labs/_shared/perf_report.py:138-161` 解析），再汇总成 `summary.json` 的 totals/per_endpoint。三个主指标：

| 指标 | 数据来源 | 它回答的问题 | 它不回答的问题 |
| --- | --- | --- | --- |
| `p95_ms` | Locust `95%` 列，totals 取各接口最大值 | 95% 的请求在多久内返回；最慢接口的耗时水平 | 为什么慢；是排队、处理还是网络；整体分布的真实分位 |
| `error_rate` | `Failure Count / Request Count` | 请求失败比例 | 失败是 4xx、5xx、超时还是脚本异常；是否集中在某个接口 |
| `rps` | Locust `Requests/s` 求和 | 当前负载下成功发出的请求速率 | 是否达到目标；目标应该是多少；服务端是否接近饱和 |

报告模块 `summarize` 的 totals 计算口径（`labs/_shared/perf_report.py:8-29`）已经在《执行与汇总》里拆过：p95 取最大值而不是合并分位，error_rate 是失败请求比例，rps 是各行相加。这里要补一句和归因相关的：**这三个数都只是客户端侧测量**。Locust 的 p95 包含服务端处理时间 + 排队 + 网络 + 客户端等待；error_rate 只统计 Locust 认定的请求失败；rps 是 Locust 发出的吞吐。它们不能直接区分“服务端处理慢”和“客户端自己没把请求发出去”。

### 2.1 三瓶颈开关的实测对照

下表来自本机临时探针（2026-12-16，临时脚本跑完已删除；`mini_shop` 的 API 为 `reset`/`serve`/`set_bottleneck`/`stats`）：

| 实验 | 开关与并发 | 状态分布 | 客户端 p95 | `stats()` |
| --- | --- | --- | --- | --- |
| 慢商品查询 | `slow_db=100`，GET `/api/products` ×20，2 worker | 全部 200 | 104.8ms | `requests=20, errors=0, slow_calls=20, pool_waits=0` |
| 连接池排队 | `pool=1`，POST `/api/orders` ×12 + 2 次 login，6 worker | 全部 200 | 4.7ms | `requests=14, errors=0, slow_calls=0, pool_waits=3` |
| 限流 | `rate_limit=5`（每秒 5 个），GET `/api/products` ×20，4 worker | 200 共 5，429 共 15 | 4.1ms | `requests=20, errors=0, slow_calls=0, pool_waits=0` |

三行分别说明：

- **慢查询**：p95 从个位数抬到 104.8ms，`slow_calls=20` 与 20 个请求一一对应。这证明“slow_db 开关确实带来了可观测的延迟”，但它是人工注入的 sleep，不代表真实数据库慢在任何情况下都长这样（真实数据库慢还可能有连接不够、锁竞争、磁盘 I/O 等，CPU/内存指标会不同）。
- **连接池**：`pool_waits=3` 说明确实发生过排队，但 p95 只有 4.7ms——在小请求量、单次处理极快、请求稀疏时，等待可能只有毫秒级，甚至被 p95 的统计粒度掩盖。**只看 p95 会漏掉“排过队”这件事**，必须结合 `pool_waits` 或更高并发/更紧的池子。反过来，看到 `pool_waits>0` 也不能直接推出 p95 必须达标或不达标，它只是存在性信号。
- **限流**：客户端看到 15 个 429，但 `stats().errors=0`、`slow_calls=0`、`pool_waits=0`。如果把 `errors` 当“服务端所有异常”，会被误导；429 是服务端主动的流控响应。真实压测中，Locust 的 Failure Count 可能把 429 记为失败（取决于 `_check`/响应校验写法），所以“客户端 error_rate 高”+“服务端 errors 低”不一定矛盾。

### 2.2 三指标与信号放在一起的归因方向

把客户端三指标与 mini_shop 的服务端信号并排，可以构成一个初步的归因矩阵：

| 客户端观察 | 服务端信号 | 更可能的方向 | 下一步验证 |
| --- | --- | --- | --- |
| p95 高，error_rate 低，rps 正常 | `slow_calls` 高 | 指定的慢查询/慢处理在生效 | 关掉 slow_db 复跑，看 p95 是否回落 |
| p95 高，error_rate 低，rps 低 | `pool_waits` 高；可能 `slow_calls` 低 | 并发受限/排队或处理拖延 | 提高 `pool` 大小或降并发，做对照 |
| p95 低，error_rate 高（404/401 集中） | `errors` 高 | 路径、账号、鉴权、业务状态等脚本/数据问题 | 看 failures CSV 与具体请求顺序 |
| p95 低，error_rate 高（429 集中） | `errors` 低 | 限流/客户端过载 | 查 `rate_limit` 与并发、重试 |
| p95 低，error_rate 低，rps 低于目标 | 信号正常 | 施压不够（think_time、爬升、闭合用户数受限） | 看 Locust 用户数、阶段、集合点是否卡住 |
| requests=0 | 无请求/服务未起/集合点未过 | 环境或脚本入口错 | 查端口、登录、rendezvous、`--host` |
| p95 高，error_rate 高（5xx 集中） | `errors` 高，可能伴随排队/慢调用 | 可能是服务端在压力下劣化 | 需要服务端 CPU/连接/日志等证据，不能只凭客户端断言 |

矩阵只是“更可能”的方向，不是判决。真正的归因至少要回答三个问题：错误是不是集中、耗时是不是随负载/开关变化、服务端收到的请求数是否与客户端发出的对得上。一个数据点只能提出假设，不能证明因果。

## 3. 区分“阈值目标没达到”与“脚本/环境错”

阈值没达到（gate fail）是一个**结果**，脚本/环境错是一个**原因**。同一个 fail 可能来自完全不同的层，必须先分层：

```text
gate fail
├─ 没有请求样本（requests == 0）
│   ├─ 服务没起 / 端口错 / --host 错
│   ├─ 账号/登录接口报错，用户卡在 on_start
│   └─ 集合点未等齐，业务 task 没开始
├─ 错误率超阈值
│   ├─ 4xx 集中：路径错、账号错、业务顺序错、数据不存在
│   ├─ 429 集中：限流
│   └─ 5xx/超时集中：服务端在压力下劣化（仍需服务端证据）
├─ p95 超阈值
│   ├─ slow_db/慢处理在生效（服务端有信号）
│   ├─ 排队/连接池/线程不足（服务端有信号）
│   └─ 客户端/网络/本机资源问题
└─ rps 低于 min_rps
    ├─ p95 低：施压端没打满（think_time、爬升、用户数、集合点）
    └─ p95 高：可能进入饱和（需服务端证据）
```

判断“脚本/环境错”的实用线索：

1. **失败状态码集中在 4xx**。2 用户的 smoke 中出现 404，且 p95 只有几毫秒到十几毫秒，这几乎不会是“服务端容量不足”；404 指向“请求的目标不存在”，常见原因是业务接口的执行顺序（先查订单、后创建订单）、数据种子没准备、路径写错。本仓库真实出现过：`order_detail` 查 `/api/orders/1` 时订单还没被创建，返回 404，2/11 失败，`error_rate=0.051282`，gate fail；同样的服务在其他轮次（订单先建成）时通过。
2. **登录相关失败大量出现**。401 通常说明账号/密码/鉴权头不对，或者登录任务没有先完成；这类失败在用户刚启动的 `on_start` 阶段就出现，会让后续业务请求依赖的 token 失效。
3. **p95 不高但错误率很高**。容量问题通常表现为耗时上升后伴随超时/5xx；如果耗时与基线接近，错误率却很高，先怀疑请求本身（路径、参数、数据状态），而不是并发能力。
4. **rps 很低但 p95 也低**。这说明系统没被压起来。`run_demo` 的默认 `--users 2 --duration 10`、think_time 以及模板中的集合点（`labs/_shared/perf_scenario.py:230`、`labs/_shared/perf_scenario.py:246`）都会限制请求数；如果 `_rendezvous` 有用户没到齐，等待会拖慢发压，甚至让早期业务请求数量异常少。
5. **requests=0**。gate 在这一点上直接判“没有请求样本，无法判定”（`labs/_shared/perf_report.py:36-37`）。先别调阈值，先确认服务、端口、登录、用户数、集合点。

判断“阈值目标没达到（容量/性能问题）”要更强证据：p95 随并发或阶段上升、rps 进入平台期、服务端错误/排队/慢调用信号也在同步上升。即使如此，也要用服务端指标（CPU、内存、慢日志、连接池统计、队列深度）确认，不是看到客户端 p95 高就写“服务端慢”。

### 3.1 为什么“先脚本后服务”符合成本

在自动化与人工排查里，脚本/环境问题的修复成本通常远低于调服务端：改一行路径、补一个创建订单的前置、修账号或修端口，几秒钟就能验证；而调容量需要改配置、重启、加压、采集服务端指标，成本高得多。因此合理的顺序是：

1. 看 `requests` 是否为 0、错误集中在哪些 status；
2. 看 `p95` 是否异常（相对于无瓶颈基线）；
3. 只在第 1、2 步排除了脚本/环境问题后，才进入“服务端慢/容量不足”的假设，并且去找服务端信号。

`labs/perf-lab` 的执行 prompt 明确写了两条：失败时先检查环境（端口、`base_url`、`scenario` 参数）再怀疑脚本（`perf-lab/prompts/run-loadtest.md:38`）；没有服务端侧证据时不要做归因断言（`perf-lab/prompts/run-loadtest.md:37`）。这不是给 AI 加“谦虚措辞”，而是把可验证的因果顺序写进流程。

## 4. AI 在性能压测里能做什么、不能做什么

### 4.1 可以做的

| 能做 | 具体形态 | 本仓库里的落点 |
| --- | --- | --- |
| 生成脚本 | 把 scenario 变成 Locustfile，模板或 LLM | `labs/_shared/perf_cli.py:87-108`、`labs/perf-02-scenario` |
| 解释数字 | 读 `summary.json`，指出 p95/error_rate/rps 与最慢/高错误接口 | `labs/_shared/perf_report.py:8-54` |
| 写报告草稿 | 把结构化结果整理成叙述，引用具体字段 | `labs/_shared/perf_report.py:124-135`、`perf-lab/prompts/run-loadtest.md:25-31` |
| 提假设与下一步实验 | 例如“p95 高且 slow_calls 高，先做关掉 slow_db 的对照” | 三个开关可组合做 A/B |
| 设计测试用例 | 构造阈值边界、429/404/0 请求等分支 | `labs/perf-04-run/test_run_gate.py`、`labs/perf-01-mini-shop/test_mini_shop.py` |

但“能生成”不等于“生成物可信”。`generate` 在调用 LLM 后会做静态校验，不通过就退回模板并置 `fallback=True`（`labs/_shared/perf_cli.py:97-105`）；模板路径才是无 LLM 环境下的默认。这个设计决策本身表达了对 AI 的定位：**它是候选生成器，不是唯一真源**。

### 4.2 不能做的

| 不能做 | 原因 | 代码/流程依据 |
| --- | --- | --- |
| 把“服务端慢”断言成事实 | 客户端 p95 不区分服务端处理、排队、网络与脚本等待 | 执行 prompt 第 37 行明确禁止；需要服务端信号 |
| 保证同 prompt 输出稳定 | LLM 是采样过程，`temperature=0` 也不保证逐字相同 | `labs/_shared/perf_cli.py:46-50` 只设温度 |
| 用静态校验证明语义正确 | 校验只查 compile、5 个 marker、账号子串、`@task(` 数量 | `labs/_shared/perf_cli.py:65-84` |
| 把阈值通过当成容量达标 | gate 只在 totals 上比较三项，未覆盖逐接口、稳定性与资源 | `labs/_shared/perf_report.py:32-54`、`labs/perf-04-run/run_demo.py:81-82` |
| 编造/补齐缺失数字 | prompt 要求每个数字都能在 summary.json 找到出处 | `perf-lab/prompts/run-loadtest.md:35-37` |
| 代替真实执行 | 没有 Locust 运行就没有 CSV 与 summary；AI 只能基于已有数据或提出运行请求 | `labs/perf-04-run/run_demo.py:75-90` |
| 在失败后自己改阈值 | 阈值是场景定义，不是报告可以修改的结论 | `perf-lab/scenario.yaml` 的 `thresholds` 由场景拥有 |

如果必须让 AI 参与归因，较稳的写法是让它输出“观察到什么、依据哪些字段、下一步做什么实验”，而不是输出“原因是 X”。例如：

- 不写：“这个接口慢是因为服务端线程不够。”
- 改写：“`order_detail` 的 p95 从 10ms 升到 40ms，同轮 `pool_waits=2`；假设是连接池/串行处理，下一步把 `pool` 从 1 调到 4 复跑，观察 `pool_waits` 与 p95 是否同时下降。”

后者保留了可证伪性：如果调大池子后 p95 不降，假设就被推翻。AI 的价值在快速生成可证伪的假设与实验，而不是给没有证据的结论。

### 4.3 AI 自身作为被测对象

`labs/perf-06-llm-stream/` 是一个反向练习：被测对象是 LLM 流式响应。它用 `labs/_shared/llm_stream.py` 里的确定性模型给出 TTFT、TPOT、TPS：

- `LLMStream(ttft_ms=50, tpot_ms=20, tokens=20, fail_times=0)`（`labs/_shared/llm_stream.py:21-34`）。
- `latency_ms = ttft + tpot * (tokens - 1)`（`labs/_shared/llm_stream.py:36-38`）。
- `tps = tokens / (latency / 1000)`（`labs/_shared/llm_stream.py:40-42`）。
- `stats_for` 从每次请求的延迟反算 TTFT 平均、TPOT 平均（token 数 ≤1 时为 0，`labs/_shared/llm_stream.py:104-125`）与 TPS 平均。
- `serve` 用 SSE 在 `data:` 行输出 token，前 `fail_times` 次返回 503（`labs/_shared/llm_stream.py:59-80`），测试验证了“503 后重试成功”（`labs/perf-06-llm-stream/test_llm_stream.py:60-67`）。

这个练习的意义有两层：

1. **AI 延迟是可以用确定性 mock 和公式度量的**：TTFT（首 token 时间）和 TPOT（每 token 时间）比一个笼统的“响应时间”更适合描述流式体验；TPS 是导出量，不是用户直接感受的延迟。
2. **解释 AI 输出和解释 AI 服务性能是两件事**：前者靠报表/数字证据，后者靠客户端计时、服务端指标与可控 mock；两者都要遵守“先说测了什么、再说什么”。测试只有 6 条，跑起来很快，但它展示的度量方法（分阶段、按 token、平均值从样本反算）比任何口头描述都可靠。

## 5. `perf-05-report` 与 `perf-06-llm-stream` 的演示边界

`labs/perf-05-report/test_report_html.py` 有 5 条测试，演示的是“报告层只呈现，不归因”：

- 生成的 HTML 包含请求数、P95、RPS 等数字，且使用 `<svg>`（`labs/perf-05-report/test_report_html.py:16-22`）。数字来自传入的 summary，不是页面自己算的。
- HTML 不含 `http://`/`https://`、不含 `<script>`（`labs/perf-05-report/test_report_html.py:25-30`），保证离线、无外部依赖、不执行脚本。
- 没有 per_endpoint 时回退为单行“总计”（`labs/perf-05-report/test_report_html.py:33-37`）。
- summary.json 顶层六个键与 gate 结果形状（`labs/perf-05-report/test_report_html.py:40-47`）；p95 超阈值时 gate 失败（`labs/perf-05-report/test_report_html.py:49-52`）。

这些测试证明的是“报告把数字正确搬到了页面上”，不是“报告解释了瓶颈”。归因要由人（或 AI 在证据约束下）另写，且引用 summary/服务端信号。把 `report.html` 当成“自动结论”去转发，会跳过归因这一步。

`labs/perf-06-llm-stream/test_llm_stream.py` 的 6 条测试演示的是“AI 服务性能自己怎么量”：

- latency/tps 数学（`labs/perf-06-llm-stream/test_llm_stream.py:25-29`）；
- SSE 正常输出与 `[DONE]`（`labs/perf-06-llm-stream/test_llm_stream.py:32-43`）；
- 首块等待 TTFT、后续块按 TPOT 间隔（`labs/perf-06-llm-stream/test_llm_stream.py:46-57`）；
- 503 后重试成功（`labs/perf-06-llm-stream/test_llm_stream.py:60-67`）；
- stats 平均值（`labs/perf-06-llm-stream/test_llm_stream.py:70-79`）；
- 单 token 时 TPOT 为 0（`labs/perf-06-llm-stream/test_llm_stream.py:82-84`）。

它们和 `mini_shop` 的瓶颈开关一起，构成同一个原则的两种练习：**在你知道原因（开关/公式）的系统上练习测量，再把同样的测量方法用到不知道原因的真实系统上；区别在于后者需要更多证据才能归因。**

## 本章实操

### 6.1 跑 AI 流式延迟演示

```powershell
.\.venv\Scripts\python.exe -m pytest labs\perf-06-llm-stream -q
```

真实输出（2026-12-16）：

```text
......                                                                   [100%]
6 passed in 1.66s
```

这 6 条测试跑的是 `labs/_shared/llm_stream.py` 的确定性 mock，不访问任何真实模型接口；测试名与内容对应上面第 5 节的六个点。它证明的是“度量公式与 SSE 行为符合约定”，不是“某个模型的真实延迟”。

### 6.2 三瓶颈开关的探针对照

当时用 `mini_shop` 的 `reset()`、`serve()`、`set_bottleneck()`、`stats()` 在临时脚本里做了三组实验（脚本已删除，不留在仓库）。命令形如：

```powershell
.\.venv\Scripts\python.exe $env:TEMP\bottleneck_probe.py
```

真实输出摘要：

```text
slow_db 100ms GET /api/products x20 workers=2: statuses=[200] p95=104.8ms stats={'requests': 20, 'errors': 0, 'slow_calls': 20, 'pool_waits': 0}
pool=1 POST /api/orders x12 workers=6 (+2 login): statuses=[200] p95=4.7ms stats={'requests': 14, 'errors': 0, 'slow_calls': 0, 'pool_waits': 3}
rate_limit=5 GET /api/products x20 workers=4: statuses={200: 5, 429: 15} p95=4.1ms stats={'requests': 20, 'errors': 0, 'slow_calls': 0, 'pool_waits': 0}
```

读法：第一行 p95 抬升且 `slow_calls` 与请求数一致；第二行 p95 低但 `pool_waits=3` 说明排队存在，p95 不能作为唯一瓶颈指标；第三行 429 是限流拒绝，服务端 `errors` 仍是 0，不能把 429 当成“服务崩了”。

### 6.3 2 用户 smoke 的 404 案例

```powershell
.\.venv\Scripts\python.exe labs\perf-04-run\run_demo.py --users 2 --duration 10
```

失败那一轮的结尾真实输出：

```text
gate: {"ok": false, "failures": ["error_rate 超过阈值: 0.051282 > 0.05"]}
```

同一轮 summary 的 totals 是 `{"requests": 78, "failures": 4, "error_rate": 0.051282, "p95_ms": 18.0, "rps": 7.969}`，p95 只有 18ms；失败集中在 `order_detail` 的 404。用三指标判：p95 不高、rps 不低、错误集中在“请求对象不存在”，这是数据/顺序问题，不是容量问题的证据。对比通过的轮次 totals 为 80 请求、0 失败、p95 17ms，说明服务本身在低并发下可以正常响应，差异来自业务请求的时序。

### 6.4 收集全部 perf 用例

```powershell
.\.venv\Scripts\python.exe -m pytest labs\perf-01-mini-shop labs\perf-02-scenario labs\perf-03-locustfile labs\perf-03-generate labs\perf-04-run labs\perf-05-report labs\perf-06-llm-stream -q --collect-only
```

真实收集结果是 59 条（13+14+8+3+10+5+6）。收集通过只代表测试可被发现；本仓库里目前单独实跑通过的是 `perf-06-llm-stream` 的 6 条。不要把“收集 59 条”写成“59 条全过”。

## 常见坑

1. **把客户端 p95 高直接写成“服务端慢”**。原因：p95 包含服务端处理、连接池排队、网络、客户端调度和脚本等待；没有服务端信号时这是归因越界。`perf-lab/prompts/run-loadtest.md:37` 明确禁止这种断言。正确做法是给出字段与假设，并提出可证伪的下一步（如关 slow_db 复跑）。
2. **用 `errors` 判断 429**。原因：429 在 `_send` 直接返回，不经过 `_error`（`labs/_shared/mini_shop.py:160-164`、`labs/_shared/mini_shop.py:189-193`），`state["errors"]` 不增加。429 要单独看状态分布或客户端失败记录。
3. **认为 `pool_waits` 就是排队时长**。原因：它只是“请求到达时活跃数已满”的次数（`labs/_shared/mini_shop.py:266-268`），不是秒数；长等待可能只记一次。要结合 p95、并发和 rps 看。
4. **以为 `slow_db` 模拟了所有“数据库慢”**。原因：`_slow` 只是 `time.sleep(ms/1000)`（`labs/_shared/mini_shop.py:149-155`），不涉及锁竞争、连接获取、I/O、CPU。真实库慢通常还会改变 CPU/磁盘/连接统计，症状组合不同。
5. **测试之间不 reset 导致信号串轮**。原因：`requests/errors/slow_calls/pool_waits` 是模块级状态（`labs/_shared/mini_shop.py:41-62`），不 `reset()` 会累计上一轮。看到 `slow_calls` 不为 0 但本轮没开 slow_db，先查是不是没重置。
6. **把 `rate_limit` 的 429 当成错误率阈值问题去调阈值**。原因：限流是主动行为，应检查 `rate_limit` 设置、客户端并发与重试策略；调高 `error_rate` 阈值只会隐藏保护机制触发的事实。阈值是业务能接受的失败率，不是用来掩盖配置问题的开关。
7. **把 `gate` 的“没有请求样本”当成 p95=0 通过**。原因：gate 在 requests==0 时直接失败并返回“没有请求样本，无法判定”（`labs/_shared/perf_report.py:36-37`）。rps 同理不参与判定（无 min_rps 时），不要因为“rps 没超阈值”就认为吞吐达标。
8. **用临时探针的数字当正式容量结论**。原因：探针只跑 20 个请求、2-6 个 worker，p95 与 429 比例受秒边界、启动开销影响大；它适合验证信号与机制，不适合做容量验收。要下容量结论至少需要固定并发梯度、足够时长、独立输出目录，并记录服务端指标。
9. **把 LLM 生成的脚本当模板等价物**。原因：LLM 候选过静态校验后可能语义不同（例如 task 都打同一接口、请求体不对）；`generate` 的校验只做语法/标记/数量检查（`labs/_shared/perf_cli.py:65-84`）。真实 smoke 与业务断言不能省。
10. **把 AI 的“解释”当“证据”**。原因：解释可以由任意文本生成，证据必须能回到 `summary.json` 字段或服务端信号。执行 prompt 要求每个数字在 summary.json 有出处（`perf-lab/prompts/run-loadtest.md:35-36`）；报告外要另附原始 CSV/日志，才能复核。

## 自测

1. `mini_shop` 的三种开关分别写进哪个字段？各自由哪个请求路径触发？
2. `stats()` 返回哪四个信号？429 会不会让 `errors` 增加？为什么？
3. 为什么说 `pool_waits=3` 不能推出 p95 一定超标？反过来 p95 低能否说明没排队？
4. 用 p95、error_rate、rps 三指标判断：p95 低、error_rate 高、失败集中 404，最可能是什么问题？
5. requests=0 时 gate 返回什么？这时应该先查什么？
6. AI 在性能压测里可以做的两件事和不能做的两件事分别是什么？
7. `llm_stream.py` 的 latency、tps 各怎么算？为什么单 token 时 TPOT 定义为 0？
8. 为什么 `perf-05-report` 的测试不能证明归因正确？

## 附：自测答案

1. `slow_db` 写 `slow_db_ms`，在 `_slow()` 中生效，被 `GET /api/products`（`labs/_shared/mini_shop.py:170`）与 `POST /api/orders`（`labs/_shared/mini_shop.py:217`）调用；`pool` 写 `pool_size`，仅 `POST /api/orders` 的 `_PoolSem` 使用（`labs/_shared/mini_shop.py:215`）；`rate_limit` 写 `rate_limit`，在 `_bump()` 对 GET/POST 入口做秒窗检查（`labs/_shared/mini_shop.py:85-97`）。
2. `requests`、`errors`、`slow_calls`、`pool_waits`（`labs/_shared/mini_shop.py:75-82`）。429 不会让 `errors` 增加：捕获 `PermissionError` 后直接 `_send(429, ...)` 并返回（`labs/_shared/mini_shop.py:160-164`），没有走 `_error`；`errors` 只在 `_error`（126-129）和写响应异常（122-124）处加。
3. `pool_waits` 只记录“到达时活跃数已满”的次数，不记录等待毫秒；实测里 3 次等待只带来约 4.7ms 的 p95（请求处理极快、等待很短）。因此 p95 低不能说明没排队，也不存在“等过就一定超标”的必然关系；它是存在性信号，量级要另测。
4. 最可能是脚本/数据/业务顺序问题：请求目标不存在（如查未创建的订单）会产生 404，耗时与吞吐都正常。先看 failures CSV 与请求顺序，把前置条件补上，再谈性能。
5. 直接返回 `{"ok": False, "failures": ["没有请求样本，无法判定"]}`（`labs/_shared/perf_report.py:36-37`）。先查环境：服务是否起来、`--host`/端口、登录与账号、`_rendezvous` 是否等齐、场景里的用户数与参数；不要先改阈值。
6. 能做：根据 scenario 生成 Locustfile（模板/LLM，失败降级）、读 summary 解释数字并提假设、整理报告草稿、设计边界测试。不能：把服务端慢断言成事实、保证 LLM 输出逐字稳定、用静态校验证明语义正确、凭空补数字或把阈值通过当容量达标（选任意两条答即可）。
7. `latency_ms = ttft_ms + tpot_ms * (tokens - 1)`（`labs/_shared/llm_stream.py:36-38`）；`tps = tokens / (latency_ms / 1000)`（`labs/_shared/llm_stream.py:40-42`）。单 token 时没有“后续 token 间隔”，所以 TPOT 定义为 0（`labs/_shared/llm_stream.py:116`）。
8. 它的 5 条测试只检查 HTML/SVG 数字、无外部资源/脚本、无 per_endpoint 回退、summary 顶层键与 gate 形状（`labs/perf-05-report/test_report_html.py:16-52`），不检查报告里的因果解释。把数字正确渲染不等于归因正确；归因需要 summary 字段+服务端信号+对照实验。

## 学生常问

**Q：既然 mini_shop 没有真实数据库，为什么还要用它练瓶颈？**

A：因为它把“服务端到底发生了什么”变成了可读的四个数字，而且原因已知。你可以在 `slow_db=100ms` 时观察 p95 与 `slow_calls` 同步上升，在 `pool=1` 时观察 `pool_waits` 上升而 p95 可能不动，在 `rate_limit=5` 时观察 429 与 `errors=0` 的错位。这些经验迁移到真实系统时，你会知道该找哪些信号，而不是只看客户端数字猜。它是测量练习的“标准答案”，不是真实数据库的替代品。

**Q：`pool_waits=3` 到底能说明什么？**

A：说明至少 3 次订单请求在到达时连接池是满的、需要等待。它说明并发已经触到池子容量，说明排队机制被触发了；它不告诉你每次等多久、不告诉总等待时间、也不能单独证明 p95 超标。单次探针里 p95 只有 4.7ms，但 `pool_waits=3` 依然是真实信号；在真实系统里，你要结合 p95、p99、连接池等待时间指标一起看。

**Q：AI 说“这个接口慢，建议扩容”，我怎么判断它说得对不对？**

A：先看它的证据链：有没有引用 `summary.json` 的具体字段（哪个接口、p95/error_rate/rps、并发/阶段），有没有排除 4xx/429/脚本顺序等更便宜的解释，有没有服务端慢查询/连接池/CPU 证据。只有客户端数字、没有实验对照的“扩容建议”只是假设。你可以让它给 A/B 方案（扩池、关慢查询、提高并发），并约定看哪个指标来判断假设成立；实验后结论要能随数据变化，否则只是复述。

**Q：为什么仓库里没有真的去跑 59 条测试？**

A：这个话题的验证目标是给三篇笔记准备可复核的代码事实与真实输出，而不是修改实现或做全量回归。实际收集到了 59 条用例，并实跑通过了 `perf-06-llm-stream` 的 6 条；其他目录的断言内容通过读代码引用。测试是否全绿需要在专门的环境里跑并处理挂起/依赖问题（本机此前合并运行在 54 条左右出现挂起，未定位），这属于单独的工作项，不能因为“收集成功”就写成“全过”。

**Q：如果报告里的 gate 失败了，是服务不行吗？**

A：不一定。gate 失败至少有四种原因：没有样本、错误率超阈值、p95 超阈值、或配置了 `min_rps` 时吞吐不足。对 404 这类 4xx 集中失败，先查脚本/数据；对 429，查限流与客户端负载；对 5xx/高 p95，才进入服务端容量假设，而且还要服务端证据。把 gate 失败等同于“服务不行”是最常见的归因错误。

## 面试题

**Q：客户端压测指标里，p95、error_rate、rps 分别最容易误读成什么？你会怎么用它们定位问题？**

A：p95 容易被误读成“服务端处理耗时”或“整体 p95”；它实际是客户端观测的耗时，且本仓库 totals 用的是各接口 p95 最大值。error_rate 容易被误读成“服务端错误率”；它只统计 Locust 认定的请求失败，429 可能被计入客户端失败而服务端 `errors` 不增加。rps 容易被误读成“服务容量”；它是本次负载下的发出速率，受用户数、think_time、爬升和集合点影响。定位时先把三者与状态码分布、服务端信号（slow_calls/pool_waits/errors）、并发阶段放在一起，先用低成本的脚本/环境解释排除，再谈容量。

**Q：为什么说“服务端慢”必须由服务端信号或对照实验支撑？客户端数据不够吗？**

A：客户端 p95 是整条链路的端到端时间，包含服务处理、排队、网络、客户端调度。它无法区分“服务处理 10ms + 排队 500ms”与“服务处理 510ms”。这不是哲学问题：同样的 p95 升高，可能是连接池不够、可能是慢查询、可能是客户端 GC/线程阻塞、也可能是服务本身。要确认服务端慢，至少要看到服务端耗时/队列/资源指标与负载同步变化，或者做开关对照（关掉 slow_db 后 p95 回落）。没有这些证据，正确结论是“客户端观测到延迟上升，假设为 X，待验证”。

**Q：`mini_shop` 三个开关的 `stats()` 设计对你做真实系统观测有什么启发？**

A：它把“原因相关的计数”暴露成廉价、确定性的信号：slow 调用次数、池等待次数、错误计数。这比只看响应时间更接近根因。真实系统里对应的是慢查询日志计数、连接池等待计数、限流命中计数、错误分类计数。观测不应该是“只有 p95 一条曲线”；至少要给每个假设配一个可读信号，否则调参只能试错。另一方面，信号本身也有边界（存在性 vs 时长、429 不计 errors），要在设计时就明确语义，避免报告误读。

**Q：AI 生成的压测脚本从“能跑”到“可信”需要哪些环节？**

A：至少四层：输入场景校验（字段与范围）、产物静态校验（compile、关键类/标记、账号、task 数量）、运行时加载/最小 smoke（能 import、能登录、能发业务请求）、以及业务与统计断言（状态码、关键接口、gate）。本仓库分别落在这四层里：`labs/_shared/perf_scenario.py`、`labs/_shared/perf_cli.py:65-84`、`labs/perf-04-run/run_demo.py`、`labs/_shared/perf_report.py:32-54`。模型只负责其中第一层的候选生成，后面任何一层失败都应降级或停止；可信度来自这些确定性检查，不是来自模型自述“已生成正确脚本”。

## 延伸知识

- `mini_shop` 里有一个 `_rate_limited()` 帮助函数（`labs/_shared/mini_shop.py:100-104`），但全文件没有调用点；限流实际是在 `_bump` 中内联实现的（`labs/_shared/mini_shop.py:85-97`）。阅读代码时不要因为它定义了帮助函数就以为限流走的是那条路径。
- `serve()` 起的是随机端口（`labs/_shared/mini_shop.py:289-300`），所以同一个测试并行跑多组实验不会撞端口；但如果测试把 `base_url` 硬编码，就会打到旧端口或别的服务。用 `serve()` 返回的地址构造请求才安全。
- `_PoolSem` 的连接池大小是通过 `ensure()` 惰性创建的（`labs/_shared/mini_shop.py:252-260`）。如果在服务运行中改 `pool_size`，需要确认信号量是否按新大小重建；`set_bottleneck("pool", n)` 只写状态，重建逻辑取决于 `ensure` 的比较条件，做对照实验时最好用新的 `serve()` 生命周期或重置。
- `labs/_shared/llm_stream.py:59-70` 的 503 重试测试说明“失败响应”和“正常响应”要在同一服务里可切换，这比随机失败更适合做可复现的压测；真实系统里，故障注入也应该带确定性开关（与 mini_shop 三开关同理），否则归因会被随机性掩盖。
- 性能测试里的 AI 输出评估可以复用本仓库的 gate 思路：先定义可检查的指标与阈值（p95/error_rate/min_rps），再让模型写解释；解释只允许引用指标与证据，失败时输出“待验证假设 + 下一步实验”，这样 AI 的建议是可证伪的，而不是不可检查的自然语言结论。
