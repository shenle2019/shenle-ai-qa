# scenario.yaml：九项契约与三种形状

性能压测最容易出争议的地方，不是工具怎么跑，而是“测的到底是什么”。同一个接口，用 10 个用户跑 10 秒和用 50 个用户跑 1 分钟，p95 能差出好几倍；把阈值写在脚本里，换一次场景就得改一次代码。本仓库把这两件事分开：**场景文件只描述“这次要测什么”，脚本只负责“忠实执行这个描述”**。

这份描述就是 `perf-lab/scenario.yaml`。它固定九个字段——`name`、`users`、`spawn_rate`、`duration_s`、`shape`、`think_time`、`accounts`、`thresholds`、`endpoints`——由 `labs/_shared/perf_scenario.py` 校验、派生并发曲线、渲染 Locustfile。九个字段不是随便凑的：前七个决定流量怎么产生，`thresholds` 决定怎么判定通过，`endpoints` 决定打哪些接口。

围绕这份文件，代码承担三件事：`validate` 把“写错了”挡在生成脚本之前；`shape_stages` 把三种形状展开成一段段“时间 × 并发 × 爬升速率”；`render_locustfile` 把这些数字变成可执行的脚本。读懂这三段，你就能预测一份 YAML 会生成什么、报错会报在哪一行、为什么改 `shape` 不用重写脚本。

## 1. 九个字段各管什么

`labs/_shared/perf_scenario.py:16-26` 定义了必填集合，顺序就是 `sorted` 之前的来源：

```python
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
```

| 字段 | 类型与约束 | 作用于 | 校验位置 |
| --- | --- | --- | --- |
| `name` | 非空字符串 | 报告标题、历史对比时的场景标识（渲染不读取） | `labs/_shared/perf_scenario.py:121-122` |
| `users` | 正整数（`bool` 不算） | `STAGES` 的峰值、集合点人数 `max(1, users)` | `labs/_shared/perf_scenario.py:59-61` |
| `spawn_rate` | 正数，且不能大于 `users` | 每一段 `LoadTestShape` 的爬升速率 | `labs/_shared/perf_scenario.py:63-68` |
| `duration_s` | 数值，且 `>= SMOKE_SECONDS`（10） | 三段派生的总时长、step 每段时长 | `labs/_shared/perf_scenario.py:70-73` |
| `shape` | `constant` / `step` / `spike` 三选一 | 决定 `shape_stages` 走哪条分支 | `labs/_shared/perf_scenario.py:75-77` |
| `think_time` | 两个非负数、`[min, max]`、`min <= max` | 渲染成 `between(min, max)` | `labs/_shared/perf_scenario.py:79-89` |
| `accounts` | 非空列表，每项有非空 `username`/`password` | 渲染成 `ACCOUNTS` 并校验账号名出现在源码 | `labs/_shared/perf_scenario.py:103-110` |
| `thresholds` | 对象，`p95_ms > 0`、`error_rate ∈ [0,1]` | `perf_report.gate` 的判定输入 | `labs/_shared/perf_scenario.py:91-101` |
| `endpoints` | 非空列表，每项有 `name`/`method`/`path` | 生成 `@task(1)` 方法 | `labs/_shared/perf_scenario.py:112-119` |

默认场景文件只有四十来行，可以直接对照：

```yaml
name: mini-shop
users: 10
spawn_rate: 2
duration_s: 10
shape: step
think_time: [0.2, 0.8]
accounts:
  - {username: alice, password: pw-alice}
  - {username: bob, password: pw-bob}
  - {username: carol, password: pw-carol}
thresholds:
  p95_ms: 300
  error_rate: 0.05
endpoints:
  - {name: products, method: GET, path: /api/products}
  - {name: create_order, method: POST, path: /api/orders}
  - {name: order_detail, method: GET, path: /api/orders/1}
```

一条容易漏的边界：`validate` **不检查未知字段**。在 `name` 下面多写一个 `foo: bar`，加载不会报错，它会被静默忽略；只有经过 `render_locustfile` 时不会用到它。同样，`thresholds` 里多写 `min_rps: 30` 也不会报错，尽管 `perf_report.gate` 支持 `min_rps`（相关报错在 `labs/_shared/perf_report.py:32-54` 的 gate 逻辑里）。所以“场景里写了什么”和“代码认什么”，目前只靠人读源码对齐；新增字段时，校验器不会替你拦拼写错误。

## 2. validate：把错误拦在生成之前

`load_scenario`（`labs/_shared/perf_scenario.py:36-47`）先读文件、解析 YAML、检查顶层类型，然后调用 `validate`：

```python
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
```

两条路径值得注意：

- YAML 解析失败会包成 `ScenarioError`，信息前缀是 `YAML 语法错误: `，而不是让 PyYAML 的原始异常直接冒出来；
- 顶层不是对象（比如写成列表、字符串、空文件）也抛 `ScenarioError`，信息是 `scenario 顶层必须是对象`。

`validate` 本身返回错误字符串列表，不抛异常（`labs/_shared/perf_scenario.py:50-124`）。这样上层可以一次展示所有问题，而不是修一个报一个。错误清单的第一部分是缺字段：

```python
errs: list[str] = []
for key in sorted(REQUIRED):
    if key not in scenario:
        errs.append(f"缺少字段: {key}")
```

（`labs/_shared/perf_scenario.py:55-57`）

按字母序输出，所以缺了 `accounts`、`duration_s` 等时会先看到 `缺少字段: accounts`，而不是按 YAML 的书写顺序。

接下来逐字段校验。比较有代表性的几条：

| 错误输入 | 报错文案 | 代码位置 |
| --- | --- | --- |
| `users: 0` | `users 必须是正整数` | `labs/_shared/perf_scenario.py:59-61` |
| `users: true` | 同上（`isinstance(True, int)` 为真，所以先排除 `bool`） | `labs/_shared/perf_scenario.py:60` |
| `spawn_rate: 0` | `spawn_rate 必须大于 0` | `labs/_shared/perf_scenario.py:63-66` |
| `spawn_rate: 99`（大于 `users`） | `spawn_rate 不能大于 users` | `labs/_shared/perf_scenario.py:67-68` |
| `duration_s: 5` | `duration_s 必须 >= 10` | `labs/_shared/perf_scenario.py:70-73` |
| `shape: bogus` | `shape 未知: bogus（可选 ['constant', 'spike', 'step']）` | `labs/_shared/perf_scenario.py:75-77` |
| `think_time: [-1, 2]` | `think_time 必须是 [min, max]，且 0 <= min <= max` | `labs/_shared/perf_scenario.py:79-89` |
| `thresholds: {p95_ms: 0, error_rate: 2}` | `thresholds.p95_ms 必须大于 0; thresholds.error_rate 必须在 [0, 1]` | `labs/_shared/perf_scenario.py:91-101` |
| `accounts: []` | `accounts 必须是非空列表` | `labs/_shared/perf_scenario.py:103-106` |
| 账号缺 password | `accounts[0] 缺 username/password` | `labs/_shared/perf_scenario.py:108-110` |
| `endpoints: []` | `endpoints 必须是非空列表` | `labs/_shared/perf_scenario.py:112-115` |
| 接口缺 path | `endpoints[1] 缺 name/method/path` | `labs/_shared/perf_scenario.py:117-119` |
| `name: ""` | `name 不能为空` | `labs/_shared/perf_scenario.py:121-122` |

`labs/_shared/perf_scenario.py:52-53` 还处理“`validate` 被直接调用、传入的本来就不是 dict”的情况，返回 `["scenario 顶层必须是对象"]`。这样 `validate([1, 2])` 不会因为 `key not in scenario` 之外的类型访问而崩溃。

### 2.1 validate 不检查什么

知道边界比记住清单更有用：

| 维度 | 是否校验 | 说明 |
| --- | --- | --- |
| 未知字段拼写 | 否 | `userss: 10` 会报缺 `users`，但同时多写的未知字段本身不报 |
| `method` 取值 | 否 | 只检查真值；`PATCH` 也会被当成非 GET，渲染成 POST |
| 账号 `username` 唯一 | 否 | 可以写三个同名账号 |
| 账号 `password` 是否真实 | 否 | 校验只看非空，实际登录失败由压测结果暴露 |
| `endpoints` 路径是否存在 | 否 | 依赖 `mini-shop` 的真实行为；`/api/orders/1` 可能 404 |
| `thresholds.min_rps` | 否 | `gate` 支持该键，但 `validate` 不检查其类型与范围 |
| `duration_s` 是整数 | 否 | 接受浮点，如 `duration_s: 10.0` |

这些“不校验”通常不是漏洞而是取舍：场景校验只负责“能否据此生成一份结构完整的脚本”，语义正确性交给执行侧（`labs/perf-04-run/test_locust_integration.py` 和 `run_demo.py`）。因此 YAML 写对不等于跑对，跑对也要靠 `summary.json` 的实测数字。

## 3. 三种形状怎么派生

`shape_stages`（`labs/_shared/perf_scenario.py:127-157`）返回一个列表，每个元素是 `(该段秒数, 该段用户数, 该段 spawn_rate)`。Locust 的 `LoadTestShape` 的 `tick()` 通过累计时间找到当前段，返回 `(users, spawn_rate)`。三种形状的实现：

```python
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
    prev = 0
    for i in range(parts):
        level = users if i == parts - 1 else max(1, round(users * (i + 1) / parts))
        level = min(users, max(level, prev))
        stages.append((stage_dur, level, spawn))
        prev = level
    return stages
```

（`labs/_shared/perf_scenario.py:127-157`，完整实现。）

这里 `spawn = int(scenario["spawn_rate"])` 在函数入口就完成截断（`labs/_shared/perf_scenario.py:131`），三条分支共用这一个整数值。

### 3.1 constant：一段跑完

`constant` 只返回一段：`(duration_s, users, spawn_rate)`。语义是“从 0 按固定速率爬到 `users`，之后保持到 `duration_s` 结束”。它也是 `run_demo.py` 演示时强行采用的形状（`labs/perf-04-run/run_demo.py:46` 把 `shape` 改成 `"constant"`、`users` 改成 2、`duration_s` 改成 10），好处是结果稳定、排查简单。

默认场景 `duration_s: 10`、`users: 10`、`spawn_rate: 2` 下：

```text
[(10.0, 10, 2)]
```

### 3.2 spike：0.3 / 0.4 / 0.3 的冲峰

`spike` 分三段：前 30% 时间用一半用户预热（`max(1, users // 2)`），中间 40% 冲到全量，最后一段回落到四分之一（`max(1, users // 4)`）。三段时长分别是 `duration * 0.3`、`duration * 0.4`、`duration - warm_dur - peak_dur`（即剩下的 30%），合计恒等于 `duration_s`（`labs/_shared/perf_scenario.py:138-145`）。

默认参数下：

```text
[(3.0, 5, 2), (4.0, 10, 2), (3.0, 2, 2)]
```

边界也经过测试：`users=1` 时三段的低、高都取 `max(1, ...)`，得到：

```text
[(3.0, 1, 2), (4.0, 1, 2), (3.0, 1, 2)]
```

峰值用户数没有像 step 那样逐段递增的约束，而是直接返回 `int(users)`。这意味着同一份 `spike` 场景在 10 秒时长下，用户数会在 3 秒、7 秒两个时间点突然跳变；`spawn_rate` 不变，Locust 会在段边界一次性补齐差额。

### 3.3 step：四段阶梯

`step` 把时长均分四份（`stage_dur = duration / 4`），前 3 段用户数按 `max(1, round(users * (i + 1) / 4))` 分级，第 4 段直接取 `users`，再用 `min(users, max(level, prev))` 保证单调不减、且不超过 `users`（`labs/_shared/perf_scenario.py:148-157`）。默认参数下：

```text
[(2.5, 2, 2), (2.5, 5, 2), (2.5, 8, 2), (2.5, 10, 2)]
```

这里有两个容易误解的点：

1. **段边界按段切换，不是逐秒爬升**。每段内只有一个 `(users, spawn_rate)`，用户数段间跳变；`spawn_rate` 只决定 Locust 从当前用户数补到目标用户数的速度上限。
2. **`spawn_rate` 在 `shape_stages` 入口就被 `int()` 截断**（`labs/_shared/perf_scenario.py:131`）。如果写 `spawn_rate: 0.5`，校验会通过（`0.5 > 0` 且不大于 `users`），但阶段表里变成 `0`。Locust 拿到 `spawn_rate=0` 时不会新增用户，实际并发可能停在 1 或上一段水平。默认值 `2` 是整数，不受影响；写分数速率时要先想清楚这个截断。

默认 `step` 段时长是 `10/4 = 2.5` 秒。`LoadTestShape.tick` 被 Locust 按固定间隔轮询（间隔由 Locust 的实现与配置决定），2.5 秒的段在轮询下可能被跨过或重复取样，导致实际切换点与段边界有偏差。这是形状精度受 tick 频率限制的普遍问题，不是本仓库独有。

## 4. render_locustfile 怎么消费这些字段

`render_locustfile`（`labs/_shared/perf_scenario.py:168-275`）是一个纯函数，文档字符串写明输入相同、输出逐字节相同。它依次读取：

- `accounts` → 通过 `_accounts_repr`（`labs/_shared/perf_scenario.py:160-161`）转成 JSON 字面量，写进 `ACCOUNTS`；
- `think_time` → 写进 `wait_time = between(min, max)`；
- `shape_stages` → 写进 `STAGES`，每段的秒数先 `round(d, 6)` 再序列化（`labs/_shared/perf_scenario.py:172-173`）；
- `endpoints` → 逐个生成 `@task(1)` 方法（`labs/_shared/perf_scenario.py:176-199`）。

筛选规则只在 `endpoints` 上：名字是 `login`、或者 `path` 以 `/api/login` 结尾的项会被跳过（`labs/_shared/perf_scenario.py:181-182`），因为登录已经在 `on_start` 里做了。其余接口按 `method == "GET"` 生成 `self.client.get`，否则一律 `self.client.post`（`labs/_shared/perf_scenario.py:183-198`），POST 固定带 `json={"product_id": 1, "qty": 1}`。

模板本身硬编码了几处东西（`labs/_shared/perf_scenario.py:202-275`）：

```python
SMOKE_SECONDS = {SMOKE_SECONDS}
ACCOUNTS = {_accounts_repr(accounts)}
STAGES = {stages}
...
_rendezvous = _Rendezvous(max(1, {users}))
...
class MiniShopUser(HttpUser):
    wait_time = between({think[0]}, {think[1]})
```

注意 `_accounts_repr` 用 `json.dumps(..., ensure_ascii=False)`（`labs/_shared/perf_scenario.py:161`），所以中文账号名会以原样出现在生成物里，不会被转义。`STAGES` 每段是 `[秒, 用户数, spawn_rate]` 的三元列表，对应 `LoadTestShape` 的 `tick` 遍历逻辑（`labs/_shared/perf_scenario.py:264-274`）。

生成物里的 `@task(1)` 数量等于 `endpoints` 中非登录接口的数量。默认场景三个接口，生成物里恰好三个 `@task(1)`（`labs/_shared/perf_scenario.py:262` 拼接 `tasks_src`）。这个方法定义顺序就是 `endpoints` 的顺序：默认是 `products` → `create_order` → `order_detail`。但每个方法权重都是 1，运行时不会按这个顺序循环——Locust 会随机挑任务；顺序只在 `on_start` 的登录里体现（`labs/_shared/perf_scenario.py:236-246`）。

## 5. 为什么阈值必须写进场景，而不是脚本

`thresholds` 是场景里的“验收标准”，不是脚本的装饰参数。它在仓库里的落点是：

- `validate` 校验类型和范围（`labs/_shared/perf_scenario.py:91-101`）；
- `render_locustfile` **不读取** `thresholds`，生成物里没有任何阈值常量；
- `run_demo.py` 和 `run-loadtest.md` 把 `scenario_json` 交给 `perf_report.gate`（`labs/_shared/perf_report.py:32-54`）做判定。

这样做有四条直接好处：

| 好处 | 机制 | 反例（阈值写在脚本里） |
| --- | --- | --- |
| 判定与生成解耦 | `gate(thresholds, totals)` 纯函数，输入是数字 | 脚本改动即改判据，历史对比失真 |
| 同一场景可复用 | 报告里能带上场景名与阈值快照 | 报告只有数字，说不清按什么标准算过 |
| 模型无法“放宽”阈值 | prompt 只把场景 JSON 给模型；模型不修改 `thresholds` | 模型可以在脚本里自写 `assert p95 < 1000` |
| 回归可测 | `test_scenario.py` 校验字段；`test_run_gate.py` 校验 gate 行为 | 判定逻辑散落在 shell 与笔记里 |

`gate` 的判定顺序是固定的：先看 `requests == 0`，报“没有请求样本，无法判定”；再看 `p95_ms > thresholds.p95_ms`；再看 `error_rate > thresholds.error_rate`；如果 `thresholds` 里有 `min_rps` 且 `rps < min_rps` 也判失败。失败项拼成 `failures` 列表，`ok` 就是“没有失败项”（`labs/_shared/perf_report.py:32-54`）。所以阈值不是“参考线”，而是“通过/不通过的分界”。

还有一层原因和上一节有关：如果阈值写在脚本里，`validate` 就管不到它了。场景里的阈值至少能保证“数值是正数、错误率在 0 到 1 之间”这种基本约束；脚本里的阈值既不会进 JSON，也不会被 gate 的单元测试覆盖。

## 6. 报错怎么处置

`validate` 的错误列表会在 `load_scenario` 里拼成一条 `ScenarioError`（`labs/_shared/perf_scenario.py:44-46`）。CLI 捕获后按下面格式打印并退出：

| 入口 | 输出 | 退出码 | 代码 |
| --- | --- | --- | --- |
| `perf_cli validate` | `scenario 不合法: <错误；用分号连接>` | 2 | `labs/_shared/perf_cli.py:124-128` |
| `perf_cli gen` | 同上，不写文件、不调模型 | 2 | `labs/_shared/perf_cli.py:124-128`（两条命令共用 `main` 的错误分支） |
| `perf_cli validate`（合法） | `scenario OK` | 0 | `labs/_shared/perf_cli.py:130-132` |

处置的原则是：**先修场景，再生成**。不要为了绕过报错去改渲染器或删 `validate` 的检查，那会让“场景合法”这个前提失效，后续所有对数字的讨论都失去基准。

修复时容易忽略的两点：

1. `duration_s` 的下限不是 0 而是 `SMOKE_SECONDS = 10`（`labs/_shared/perf_scenario.py:29`、`labs/_shared/perf_scenario.py:70-73`）。写 5 秒会被直接拒绝，即使你只是想快速试一下。
2. 一组错误是“全部报完再退出”的。只修了 `users` 的 0，下一次跑可能继续报 `accounts` 为空；读完整条错误清单再逐个改，比改一条跑一次快。

## 本章实操

以下命令在仓库根目录执行，输出为 2026-12-16 本机实际运行结果。

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe -m labs._shared.perf_cli validate --scenario perf-lab/scenario.yaml
.\.venv\Scripts\python.exe -m labs._shared.perf_cli gen --scenario perf-lab/scenario.yaml --out perf-lab/out/locustfile.py
.\.venv\Scripts\python.exe -m pytest labs/perf-02-scenario -q
```

真实输出：

```text
scenario OK
wrote perf-lab\out\locustfile.py source=template fallback=False
14 passed in 0.18s
```

再看三种形状的派生结果：

```powershell
.\.venv\Scripts\python.exe -c "from labs._shared.perf_scenario import shape_stages; base=dict(users=10,spawn_rate=2,duration_s=10); print('constant', shape_stages(dict(base, shape='constant'))); print('spike', shape_stages(dict(base, shape='spike'))); print('step', shape_stages(dict(base, shape='step')))"
```

真实输出：

```text
constant [(10.0, 10, 2)]
spike [(3.0, 5, 2), (4.0, 10, 2), (3.0, 2, 2)]
step [(2.5, 2, 2), (2.5, 5, 2), (2.5, 8, 2), (2.5, 10, 2)]
```

验证一条报错文案：

```powershell
$bad = "$env:TEMP\bad-scenario.yaml"
@"
name: x
users: 0
"@ | Out-File -FilePath $bad -Encoding utf8
.\.venv\Scripts\python.exe -m labs._shared.perf_cli validate --scenario $bad
```

真实输出：

```text
scenario 不合法: 缺少字段: accounts; 缺少字段: duration_s; 缺少字段: endpoints; 缺少字段: shape; 缺少字段: spawn_rate; 缺少字段: think_time; 缺少字段: thresholds; users 必须是正整数
```

退出码为 `2`。`users: 0` 与缺字段同时存在，正好演示“一次报全”。

看渲染结果的头部，确认九个字段确实落进了脚本：

```powershell
Get-Content perf-lab/out/locustfile.py -TotalCount 24
```

真实输出（节选）：

```text
SMOKE_SECONDS = 10
ACCOUNTS = [{"username": "alice", "password": "pw-alice"}, ...]
STAGES = [[2.5, 2, 2], [2.5, 5, 2], [2.5, 8, 2], [2.5, 10, 2]]
...
_rendezvous = _Rendezvous(max(1, 10))
class MiniShopUser(HttpUser):
    wait_time = between(0.2, 0.8)
```

`perf-lab/out/locustfile.py` 是演示产物，跑完后请删掉或不要提交；仓库里应长期保留的只有场景文件与源码。

## 常见坑

1. **把 `users` 写成 `0` 或 `true`。**两者都会被 `labs/_shared/perf_scenario.py:59-61` 拦住：`bool` 是 `int` 子类所以先排除；`0` 不满足 `> 0`。原因是校验明确要求正整数，0 并发没有压测意义。  
2. **`spawn_rate` 大于 `users`。**报 `spawn_rate 不能大于 users`（`labs/_shared/perf_scenario.py:63-68`）。含义是按这个速率一秒就能把全部用户拉起来，`spawn_rate` 在配置上失去“分几秒爬完”的意义。  
3. **`duration_s` 写成 5。**低于 `SMOKE_SECONDS=10`，报 `duration_s 必须 >= 10`。原因是 smoke 本身就要跑 10 秒，形状派生也要有足够时长；想快测只能用 `--headless --run-time` 这类执行参数，而不是改场景下限。  
4. **`shape` 拼成 `_step_` 以外的值。**错误信息会列出可选值 `['constant', 'spike', 'step']`，按提示改即可。注意 `shape` 是字符串比较（`labs/_shared/perf_scenario.py:132-133`），大小写敏感。  
5. **`think_time` 写成 `[2, 0.2]`。**报 `think_time 必须是 [min, max]，且 min <= max`。原因是 `random.uniform(2, 0.2)` 在定义上就把上下界反了；校验在 `labs/_shared/perf_scenario.py:79-89`。  
6. **用浮点 `spawn_rate`（如 `0.5`）。**校验通过但 `shape_stages` 入口被 `int()` 截断成 `0`（`labs/_shared/perf_scenario.py:131`）。`LoadTestShape` 拿到 0 不会新增用户，实际并发可能卡住。写小数前先看生成物里的 `STAGES`。  
7. **场景里加了阈值，却指望生成物里也有。**`render_locustfile` 不读 `thresholds`；阈值只用于 `perf_report.gate`。生成物里没有阈值常量是设计结果，不是漏生成。  
8. **在场景里写 `min_rps`，以为会被校验。**`validate` 只检查 `p95_ms` 与 `error_rate`（`labs/_shared/perf_scenario.py:91-101`），`min_rps` 只在 `gate` 里被读取。写错类型（如字符串）可能直到 `gate` 比较时才报错。  
9. **不看报错清单只修一条。**`validate` 按 `sorted(REQUIRED)` 把所有缺字段一次列完，并在后面追加逐字段错误。只修第一条会让下次再报一批；一次读完整条再改。  
10. **把 `endpoints` 里的登录项也写进去，期待它生成 task。**登录接口（`name == "login"` 或 `path` 以 `/api/login` 结尾）在生成时会被跳过（`labs/_shared/perf_scenario.py:181-182`）。登录只发生在 `on_start`；把它放进 `endpoints` 不会生成额外的 `@task`，但也不报错。  
11. **默认 `step` 的用户数不是严格按公式等差。**默认 `users=10` 时 `round(2.5)=2`、`round(5)=5`、`round(7.5)=8`，最后一段直接取 `10`，得到 2、5、8、10；换成 `users=6` 得到 2、3、4、6（`round(4.5)=4`，Python 的 `round` 对 .5 取偶）。最后一段永远等于 `users`（`labs/_shared/perf_scenario.py:153`），不要假设前几段也严格递增。

## 自测

1. 九个必填字段分别是哪些？`validate` 按什么顺序列出缺字段？
2. `validate` 对 `users` 的类型检查为什么先排除 `bool`？
3. `duration_s` 的校验下限是多少？定义在 `labs/_shared/perf_scenario.py` 哪一行？
4. `shape_stages` 的三种形状分别返回几段？默认 `step` 的四段是什么？
5. `spike` 的三段时长怎么算？`users=1` 时为什么三段都至少是 1？
6. `render_locustfile` 会读取 `thresholds` 吗？阈值在哪里进入判定？
7. `thresholds.min_rps` 会被 `validate` 校验吗？会在哪里被读取？
8. 如果想让 `spawn_rate` 取 0.5，实际生成物里会发生什么？原因在哪些行？

## 附：自测答案

1. `name`、`users`、`spawn_rate`、`duration_s`、`shape`、`think_time`、`accounts`、`thresholds`、`endpoints`（`labs/_shared/perf_scenario.py:16-26`）。缺字段按 `sorted(REQUIRED)` 遍历输出（`labs/_shared/perf_scenario.py:55-57`），所以是字母序。  
2. `bool` 是 `int` 的子类，`isinstance(True, int)` 为真；若不先排除，`users: true` 会被当成 1 通过。校验条件写在 `labs/_shared/perf_scenario.py:59-61`。  
3. 下限是 `SMOKE_SECONDS = 10`，定义在 `labs/_shared/perf_scenario.py:29`；比较逻辑在 `labs/_shared/perf_scenario.py:70-73`，报错文案为 `duration_s 必须 >= 10`。  
4. `constant` 1 段；`spike` 3 段；`step` 4 段（`labs/_shared/perf_scenario.py:132-157`）。默认 `step` 返回 `[(2.5, 2, 2), (2.5, 5, 2), (2.5, 8, 2), (2.5, 10, 2)]`。  
5. `stage = duration * 0.3`、`peak = duration * 0.4`、`cool = max(1.0, duration - stage - peak)`（`labs/_shared/perf_scenario.py:137-146`）。`users=1` 时 `low = max(1, int(1*0.5))`、`high = max(1, int(1*0.25))` 都为 1，峰值段取 `int(users)` 也是 1。  
6. 不读。`thresholds` 只被 `validate` 校验（`labs/_shared/perf_scenario.py:91-101`），并由 `perf_report.gate` 消费（`labs/_shared/perf_report.py:32-54`）；`render_locustfile` 只看 `accounts`、`think_time`、`shape_stages`、`endpoints`、`users`。  
7. 不校验。`validate` 只处理 `p95_ms > 0` 与 `error_rate ∈ [0,1]`；`min_rps` 在 `gate` 里被读取（`labs/_shared/perf_report.py:47-51`），`validate` 不检查它的类型与范围。  
8. `shape_stages` 入口执行 `spawn = int(scenario["spawn_rate"])`（`labs/_shared/perf_scenario.py:131`），0.5 被截断为 0；`STAGES` 里每段速率是 0，`LoadTestShape` 不会按预期补充用户。修改办法是把 `spawn_rate` 设为不小于 1 的整数，或改成足够大的 `users` 让速率有意义。

## 学生常问

**Q：九个字段都是必填，能不能给一些默认值，少写点？**

A：本仓库明确把“参数默认值只放 `scenario.yaml`”作为约束（`docs/plans/2026-12-16-perf-lab-design.md:53`），不设隐式默认。压测参数决定结论，少写一个字段就少一个“这次到底测什么”的事实。文件本身很短，九行就写完了，真正的成本是思考每个值，而不是敲键盘。

**Q：为什么不直接让 Locust 读 `scenario.yaml`，还要生成一个 `locustfile.py`？**

A：Locust 的入口是 Python 脚本，没有原生 YAML 加载配置。生成脚本把“参数化”和“执行”分开：改场景可以重新生成，生成的脚本可以被静态校验、被 `load_locustfile` 加载测试。代价是多一步生成，收益是脚本形态可测试、可降级。

**Q：`shape: step` 是不是模拟“逐渐加压”？**

A：用户数在四段上是跳变的（2 → 5 → 8 → 10），`spawn_rate` 只控制每段内补用户的速度。所以更准确的说法是“分段保持”，不是平滑递增。要更平滑只能增加段数，但当前实现固定四段（`labs/_shared/perf_scenario.py:147-157`），并且 `tick` 的轮询频率本身也会让切换点有延迟。

**Q：默认场景的 `endpoints` 里含 `/api/orders/1`，刚重置后可能还没有这个订单，怎么处理？**

A：实际运行 `run_demo.py` 时确实观察到 `order_detail` 返回 404，`summary.json` 里 `error_rate` 约 2.27%，但因为 `thresholds.error_rate = 0.05`，gate 仍判通过。这是刻意保留的教学点：**阈值判的是比例，不是“零错误”**；想更稳定就看 `mini-shop` 里创建订单的实现，先下单再查单，或者把查单接口换成更稳定的路径。场景层不校验接口语义，这一步要自己看报告。

**Q：多写了一个未知字段会不会影响生成？**

A：不会。`validate` 不检查未知字段，`render_locustfile` 只按键读取它认识的字段。所以未知字段是“静默忽略”。这个行为有两面：好处是场景可以带额外元信息；坏处是 `userss` 拼错时你只会看到缺 `users` 的报错，两个问题要同时修。

## 面试题

**Q：如果让你设计一个压测场景的 schema，为什么要把阈值放进场景而不是脚本？**

A：判据属于“这次要测什么”，不是“怎么生成请求”。放进场景可以让 `validate` 先校验范围，让 `gate` 用同一份数值判定，报告也能带上阈值快照做历史对比；放进脚本则改脚本就改了判据，模型生成或被手工改过的脚本都可能悄悄放宽阈值。更一般地说，配置的可观测性和可验证性靠的是单一事实来源。

**Q：三种形状的派生函数是纯函数，这有什么工程价值？**

A：输入是场景字段、输出是纯数据的阶段表，没有时间、随机数或 I/O。这样可以直接在单元测试里断言输出（`labs/perf-02-scenario/test_scenario.py:107-120`），也能保证同一场景生成同一份 `STAGES`。模型的参与只会出现在 Locustfile 生成阶段，而形状派生永远可复现。

**Q：`validate` 为什么返回错误列表而不是遇到第一个错误就抛？**

A：一次告诉用户所有不合法的字段，减少“修一条跑一次”的循环；错误信息按字段名稳定排序，测试可以直接断言列表内容。返回列表还让上层选择如何呈现：`load_scenario` 用分号拼接，调用方也可以自己格式化。只有 `load_scenario` 和 CLI 才把列表转成异常和退出码。

**Q：你发现 `spawn_rate: 0.5` 会通过校验但被截断成 0，怎么修更合理？**

A：先判断意图：如果允许分数速率，`shape_stages` 里不该用 `int()`；如果只允许整数，`validate` 就应该拒绝非整数，让错误在场景层暴露。当前实现两边不一致（校验接受正数、派生截断），属于需要显式决策的边界；教学笔记里应当指出，而不是把它当成可用特性。

## 延伸知识

- `SMOKE_SECONDS = 10` 定义在 `labs/_shared/perf_scenario.py:29`，同时出现在生成物顶部（`labs/_shared/perf_scenario.py:210`）；它是契约标记，不是计时器。真正 10 秒 smoke 是 `run-loadtest.md` 的执行步骤。  
- `_accounts_repr` 用 `json.dumps(..., ensure_ascii=False)`（`labs/_shared/perf_scenario.py:160-161`），所以中文账号在生成物里不会变成 `\uXXXX`，排查账号问题时直接可读。  
- `render_locustfile` 的文档字符串声称确定性（`labs/_shared/perf_scenario.py:169`），测试里也确实用同一份场景渲染两次比较结果，这只是约定，如果以后模板里加入时间戳，这个测试会先发现。  
- `perf_report.gate` 接受四类失败：没有请求样本、p95 超阈值、错误率超阈值、rps 低于 `min_rps`（`labs/_shared/perf_report.py:32-54`）；`min_rps` 目前只由 gate 支持，场景校验不覆盖。  
- `endpoints` 中的 `method` 只用 `== "GET"` 与“其他”二分（`labs/_shared/perf_scenario.py:183`、`:191`），没有校验 HTTP 方法是否合法；这是“轻量校验 + 真实运行兜底”的典型取舍。
