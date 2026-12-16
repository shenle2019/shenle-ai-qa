# 平台化：四个 skill 与静态站边界

性能压测实验室真正要解决的不是“让模型写一段压测脚本”，而是把一个会波动的东西拆成四段可验收的契约：场景先被校验，脚本再被生成，压测在本机真实执行，结果按阈值汇总。四段各有一个 skill，也各有一个能单独运行的脚本；前一段的产物就是后一段的输入。这样拆开以后，模型只出现在可选的一段里，退出码、文件和判定都能由人复核。

平台化还有一条同样重要的边界：**静态站只展示结果，不执行压测**。站点上放的是 `site/public/perf-lab/summary.json` 这份快照，页面组件读取它、画门禁和逐接口对比，不启动进程、不接受压测参数、不连接受测服务。把这条边界讲清楚，才能解释为什么“页面上点一下就能压”听起来方便，却不是这个仓库当前要提供的能力。

下面按四条契约、评分口径和站点对接三层展开。引用的行号以本轮读取为准；四个 skill 的文案在并行维护时会变，判断字段和退出码时优先看脚本与本次真实输出。文中出现的命令都在本机实跑过，输出按原样记录，临时产物放在系统临时目录，不修改仓库里的压测产物。

## 1. 四个 skill 是一段流水线，不是四个孤立的提示词

四个 skill 的分工可以先用一张表看完。注意“输入”和“输出”不是聊天记录，而是文件与退出码；只有落盘的东西才能被下一段引用，也才能在失败时定位到哪一段。

| 顺序 | skill | 输入 | 落盘输出 | 执行脚本 | 退出码 |
| --- | --- | --- | --- | --- | --- |
| 1 | `shenle-locust-scenario` | 用户目标、`perf-lab/scenario.yaml` | 校验 JSON、派生阶段 `stages` | `.claude/skills/shenle-locust-scenario/scripts/check_scenario.py:16-28` | 0 通过，2 失败 |
| 2 | `shenle-locust-script` | 已校验的 `scenario.yaml`、可选 `--llm` | `locustfile.py`、来源 JSON | `.claude/skills/shenle-locust-script/scripts/gen_locustfile.py:17-33` | 0 生成，2 校验失败 |
| 3 | `shenle-locust-perf` | `scenario.yaml`、`users`、`duration`、输出目录 | 启动真实执行并落盘 CSV、`summary.json`、`report.html` | `.claude/skills/shenle-locust-perf/scripts/run_all.py:36-87` | 0 通过，1 门禁失败，2 前段失败 |
| 4 | `shenle-locust-report` | `locust_stats.csv`、阈值、输出目录 | `summary.json`、`report.html`、控制台 JSON | `.claude/skills/shenle-locust-report/scripts/summarize.py:32-57` | 0 命令成功，1 门禁失败，2 输入缺失 |

这条链路的方向是固定的：

```text
用户目标
  └─ scenario.yaml
       ├─ [1] check_scenario.py ──> ok / errors / stages
       ├─ [2] gen_locustfile.py ──> locustfile.py + source/fallback
       ├─ [3] run_demo.py ────────> locust_stats.csv
       │                              ├─> summary.json
       │                              └─> report.html
       └─ [4] summarize.py ───────> 再读 CSV，按 thresholds 判 gate
```

这里有一个容易忽略的事实：**第 3 段的 `run_demo.py` 内部已经会调用汇总并写 `summary.json`**，第 4 段再用同一份 CSV 和阈值做一次独立汇总。这样做的好处是报告 skill 可以脱离执行器单独使用（例如用户只给了 CSV），代价是同一份结果会被算两遍。读代码时要接受这个设计，不要误以为第 3 段只负责“跑”而第 4 段是唯一产生报告的地方（`labs/perf-04-run/run_demo.py:79-92`）。

### 1.1 为什么强调“输入输出”而不是“会做什么”

skill 的文字说“我会校验场景”“我会生成脚本”，这是给模型看的动作描述；平台真正依赖的是边界：什么文件进来、什么文件出去、失败返回几。场景校验失败时返回 2 并带 `errors`，生成器看到失败就不应该继续；生成器返回 `fallback: true` 时，下游必须知道交付物来自模板，而不是模型；汇总返回 `gate.ok`，编排器才能决定是 0 还是 1。只要这些字段还在，换一个执行入口、换一个模型，链路的判断都不会变。

### 1.2 四个 skill 的共同点

- **都只读输入，不改 `scenario.yaml`。** 场景有问题返回错误，让人补，不在校验器里偷偷改参数（`.claude/skills/shenle-locust-scenario/SKILL.md:18-21`）。
- **都把规则先落在脚本里。** 九项字段、marker、阈值和退出码由 Python 脚本执行，`SKILL.md` 负责说清什么时候调用、失败怎么处理。
- **都不相信“能跑就行”。** 生成脚本要过静态校验，执行完要过阈值门禁，报告缺列要报错，而不是补默认值。
- **都把安全边界写在文档里。** 地址由 `--host` 传入，凭据从环境变量或调用方注入，不能把真实账号、真实域名写进仓库（`.claude/skills/shenle-locust-script/SKILL.md:46-54`）。

### 1.3 `shenle-locust-perf` 的定位

它不是第五个“会写脚本的模型”，而是编排器：依次调用前三个脚本，失败就停在对应阶段。它的“四步与验收点”写在 `.claude/skills/shenle-locust-perf/SKILL.md:31-38`，执行顺序写在同文件 `:40-47`。它的“不负责”也写得很明确：不在静态站点上跑压测，不自动放大用户数（`.claude/skills/shenle-locust-perf/SKILL.md:25-29`）。

“不自动放大”这一点经常被误解：编排器接受 `--users` 和 `--duration`，但不会在 smoke 通过后自己偷偷把数字调大。是否扩大、扩大到多少，要由调用者或用户决定；否则一次“一键运行”可能把本地小服务打到不可用。这个取舍与后面的“先 smoke 再放大”是一对：文档要求先小后大，脚本不负责替你做这个决定。

## 2. 场景 skill：`scenario.yaml` 是唯一事实来源

### 2.1 输入契约

`scenario.yaml` 把一次压测的目标写死，生成器、执行器和报告器都从它读数。校验入口是 `labs/_shared/perf_scenario.py` 的 `validate`，必填字段定义在 `labs/_shared/perf_scenario.py:16-26`。当前样例的关键值如下：

| 字段 | 当前值 | 实际约束 | 用在哪里 |
| --- | --- | --- | --- |
| `name` | `mini-shop` | 非空字符串 | 报告和 `to_summary_json` 的名字 |
| `users` | 10 | 正整数；集合点按它对齐 | 夹具、Locust 用户数、阶段计算 |
| `spawn_rate` | 2 | 数字，且不大于 `users` | 生成启动参数 |
| `duration_s` | 10 | **不小于 10** | 执行时长；阶段切分 |
| `shape` | `step` | `constant` / `step` / `spike` | 生成 `LoadTestShape` 的阶段 |
| `think_time` | `[0.2, 0.8]` | 两个数，且 `0 <= a <= b` | 生成 `wait_time = between(...)` |
| `accounts` | 3 个演示账号 | 非空，每项含 `username`/`password` | 登录参数化 |
| `thresholds` | `p95_ms: 300`、`error_rate: 0.05` | `p95_ms` 为正、`error_rate` 在 0 到 1 | 报告门禁 |
| `endpoints` | 3 个业务接口 | 非空，每项有 `name`/`method`/`path` | 生成任务方法 |

注意两个口径差别。skill 的字段表写 `duration_s >= 1`（`.claude/skills/shenle-locust-scenario/SKILL.md:30`），而校验器在当前实现里要求 `>= 10`（`labs/_shared/perf_scenario.py:72-73`）。机器按 10 执行，文档里的 1 不能当成可用的输入。另一个是网关支持 `thresholds.min_rps`，但场景校验只检查 `p95_ms` 和 `error_rate`（`labs/_shared/perf_scenario.py:96-101`）；如果要测吞吐下限，阈值里可以手写 `min_rps`，但不能指望场景校验替你发现漏写。

### 2.2 执行顺序与真实输出

场景 skill 的顺序是：先读 YAML 原文 → 跑校验 → `ok=false` 时按 `errors` 修字段 → `ok=true` 时把阶段读给用户确认 → 才进入生成（`.claude/skills/shenle-locust-scenario/SKILL.md:37-42`）。执行器不需要猜，因为校验脚本已经把 `stages` 算出来了。

实跑命令：

```powershell
cd E:\ailearning\shenle-ai-qa
.venv\Scripts\python.exe .claude\skills\shenle-locust-scenario\scripts\check_scenario.py perf-lab\scenario.yaml
```

本次输出：

```json
{
  "ok": true,
  "errors": [],
  "stages": [
    [2.5, 2, 2],
    [2.5, 5, 2],
    [2.5, 8, 2],
    [2.5, 10, 2]
  ]
}
```

退出码 0。这里每段数组按“时长、users、spawn_rate”的顺序读：前 2.5 秒 2 用户，接着 2.5 秒 5 用户，然后 2.5 秒 8 用户，最后 2.5 秒 10 用户。`step` 形状的推导在 `labs/_shared/perf_scenario.py:127-157`，固定四段，按 `users * (i + 1) / 4` 取整，保证末段等于 `users`。

### 2.3 一个命名差异要留意

skill 的描述和示例里把这个阶段数组叫 `shape_stages`（`.claude/skills/shenle-locust-scenario/SKILL.md:16`、`:42`），脚本实际返回的键是 `stages`（见上面的真实输出）。同一条文案还写“三段”，而当前 `step` 样例实际生成四段；这不是小问题：下游如果按 `shape_stages` 取值会拿不到阶段列表，结果看起来像“场景没有阶段”，其实只是读错字段。判断以脚本输出为准，文档里的旧名字只当历史说明。

### 2.4 本段不负责的事

场景校验不联网，不生成 Locustfile，也不证明目标可访问。它只能告诉你“参数格式和派生阶段对不对”，不能告诉你“服务能不能承受 10 个用户”。这两件事分别由脚本静态校验和真实执行来回答。把“校验通过”说成“压测通过”，是把输入检查当成了结果。

## 3. 脚本 skill：把场景变成可执行文件，并做静态校验

### 3.1 六条约定

生成器参考 `perf-lab/prompts/generate-locustfile.md` 的约定。该文件写的是六条：使用 `HttpUser` 与 `wait_time`；登录参数化；每个接口一个任务；登录→查询→下单→查单的顺序；用 gevent 事件做集合点；用 `LoadTestShape` 表达阶段并保留 `SMOKE_SECONDS = 10`（`perf-lab/prompts/generate-locustfile.md:21-28`）。这六条是评审时能逐条勾选的检查点，不是“代码看起来像 Locust”的模糊印象。

| 约定 | 代码里要看的东西 | 自动校验覆盖到哪里 |
| --- | --- | --- |
| 1 | `HttpUser` 子类、`wait_time = between(...)` | 文本 marker |
| 2 | `ACCOUNTS`、每用户取一个账号 | marker + 账号名是否出现 |
| 3 | 每个业务接口一个 `@task` | `@task(` 数量不少于业务端点数 |
| 4 | 方法定义顺序 | **不自动校验**，靠模板和人工复核 |
| 5 | gevent 集合点 | marker `_rendezvous` |
| 6 | `LoadTestShape`、`SMOKE_SECONDS = 10` | marker |

这里要区分“skill 里写了什么”和“校验器真的查了什么”。例如顺序这一条，如果模型把方法定义顺序打乱，只要 marker、账号名和任务数量都满足，静态校验仍然可能通过；所以它属于约定中的语义要求，不属于自动判定。不能把静态校验通过当成六条全部正确。

### 3.2 生成器实际检查的内容

`validate_locust_source` 在 `labs/_shared/perf_cli.py:65-84`，按这个顺序做：

1. 用 `compile()` 确认语法能过；
2. 检查五个字符串 marker：`HttpUser`、`wait_time`、`_rendezvous`、`LoadTestShape`、`SMOKE_SECONDS = 10`；
3. 检查 `accounts` 里的每个用户名是否出现在源码中；
4. 统计 `@task(` 数量，要求不少于业务接口数；以 `/api/login` 结尾的登录接口不计入业务接口数。

所以这里的“校验”是静态的语法 + 文本检查，不是运行一次服务。它能挡住语法错误、漏掉集合点、接口任务被合并成一坨这类问题，但挡不住“接口路径写错”“并发下数据互相覆盖”“断言逻辑缺失”等运行期错误。报告 skill 的拒绝条件写得清楚：不猜服务端原因（`.claude/skills/shenle-locust-report/SKILL.md:22-26`）。

### 3.3 执行顺序与实跑输出

脚本 skill 的顺序是：先跑场景校验 → 生成 → 读 `source`/`fallback` → 再跑 `validate` 确认 0 问题 → 把来源和路径报给用户（`.claude/skills/shenle-locust-script/SKILL.md:35-40`）。如果不带 `--llm`，直接用确定性模板；只有用户明确要“由模型生成”时才加 `--llm`（同文件 `:42-46`）。

生成一次并校验：

```powershell
.venv\Scripts\python.exe .claude\skills\shenle-locust-script\scripts\gen_locustfile.py perf-lab\scenario.yaml perf-lab\out\locustfile.py
.venv\Scripts\python.exe .claude\skills\shenle-locust-script\scripts\gen_locustfile.py perf-lab\scenario.yaml perf-lab\out\locustfile.py --validate-only
```

本次 `--validate-only` 输出：

```json
{"ok": true, "problems": [], "path": "perf-lab\\out\\locustfile.py"}
```

退出码 0。这个输出只证明“现有文件通过静态检查”，不证明它没被略过“顺序”之类的人审项，也不证明服务能承受负载。

### 3.4 `--llm` 的边界和回退

`--llm` 的实际请求在 `labs/_shared/perf_cli.py:39-62`：读取环境变量 `PERF_LLM_API_KEY`、`PERF_LLM_BASE_URL`、`PERF_LLM_MODEL`，用 JSON 调用兼容接口，温度设为 0，120 秒超时；没有 key、网络失败、返回异常都走回退。生成后还会剥掉代码围栏，再交给 `validate_locust_source`；只有校验无问题才用模型的结果，否则写模板并标 `fallback: true`（`labs/_shared/perf_cli.py:87-108`）。

需要记住三点：

- 当前一键链路 `run_all.py` 调生成器时**没有**传 `--llm`，所以即使环境里有 key，自动流水线默认仍走模板；只有手动给 `--llm` 才会尝试模型（`.claude/skills/shenle-locust-perf/scripts/run_all.py:44-48`）。
- `fallback: true` 是保护，不是失败：它说明模型不可用或不达标，实际交付的是模板，结论里必须写明。skill 的输出示例已经展示了这个字段（`.claude/skills/shenle-locust-script/SKILL.md:63-68`）。
- 观察到的输出里，`fallback: true` 与 `problems: []` 可以同时出现。看生成质量要看 `source` 和 `fallback`，不能只看 `problems` 是否为空；`problems` 为空最多说明“当前产物没有静态问题”，不能反推“一定是模型生成的”。

## 4. 报告 skill：把 CSV 变成有门禁的摘要

### 4.1 输入、输出和执行顺序

报告 skill 的输入是 Locust `--csv` 产出的 `locust_stats.csv`，以及可选的阈值和输出目录；输出是 `summary.json`、`report.html` 和控制台上的 JSON（`.claude/skills/shenle-locust-report/SKILL.md:15-20`）。执行顺序写在同文件 `:42-47`：先确认 CSV 存在且是最新一次 → 跑 `summarize.py` → 读 `gate.ok` 与 `failures` → 要发布到站点时只复制 `summary.json`。

实跑命令（用临时输出，避免改动仓库产物）：

```powershell
.venv\Scripts\python.exe .claude\skills\shenle-locust-report\scripts\summarize.py "$env:TEMP\perf-note-all\locust_stats.csv" --thresholds perf-lab\scenario.yaml --out "$env:TEMP\perf-note-report"
```

本次输出：

```json
{"ok": true, "gate": {"ok": true, "failures": []}, "totals": {"requests": 80, "failures": 0, "error_rate": 0.0, "p95_ms": 17.0, "rps": 8.153}}
```

退出码 0。这里的 `ok` 是“命令成功产生结果”，`gate.ok` 才是“是否达到阈值”。两个布尔值同名字段很像，但含义不同；`gate.ok=false` 时命令仍可能返回 `ok: true`，然后脚本以退出码 1 表示门禁未通过。

### 4.2 汇总口径

`labs/_shared/perf_report.py:8-29` 的 `summarize` 做了四件事：把各行的 `requests`、`failures` 相加；用 `failures / requests` 算错误率；取各接口 `p95_ms` 的最大值作为全局 `p95_ms`；把各接口 `rps` 相加。这个口径有两个值得记下来的后果：

- **`p95_ms` 是“最慢接口的 p95”，不是按请求数加权的全局 p95。** 某个低频接口的 p95 可能把总值抬高；它适合做保守门禁，不适合拿来和别次数据做严格的全局分位比较。
- **`rps` 是各接口相加。** 如果 CSV 里混进了被错误保留的汇总行，`requests` 和 `rps` 会一起变大，而 `p95_ms` 不一定变大。对 `min_rps` 这类吞吐下限，可能造成误通过。

`gate` 的判定在 `labs/_shared/perf_report.py:32-54`：`requests == 0` 直接失败，文案是“没有请求样本，无法判定”；之后才按 `thresholds.p95_ms`、`thresholds.error_rate`、`thresholds.min_rps` 逐条比较。阈值里缺哪个键，就跳过哪条检查；如果 `thresholds` 是空字典，只要请求数大于 0，门禁会通过。**因此“没传阈值”不等于“按默认阈值”**，而是可能得到一个没有约束的通过。场景校验只要求 `p95_ms` 和 `error_rate`，要让吞吐下限生效，必须显式传 `min_rps`。

### 4.3 `Aggregated` 行曾经重复计入（2026-12-16 已修复）

技能的反模式明确写着“NEVER 把 `Aggregated` 行当接口行重复计数”（`.claude/skills/shenle-locust-report/SKILL.md:49-55`）。修复前解析器只判断 `Type`：

```python
if not raw.get("Name") or raw.get("Type") == "Aggregated":
    continue
```

而真实 Locust CSV 的汇总行 `Type` 是空、`Name` 是 `Aggregated`，条件不成立，汇总行被当成接口行重复计入。

**修复后的代码**（`labs/_shared/perf_report.py:147-150`）同时检查 `Type` 和 `Name`：

```python
if raw.get("Type") == "Aggregated" or raw.get("Name") == "Aggregated":
    continue
if not raw.get("Name") or not raw.get("Type"):
    continue
```

并用 `labs/perf-05-report/test_parse_csv.py::test_aggregated_row_is_skipped`（真实 Locust CSV 头 + Aggregated 行）锁住行为。修复后重新跑 demo，`perf-lab/out/summary.json` 实测 `totals = {"requests": 66, "failures": 0, "error_rate": 0.0, "p95_ms": 13.0, "rps": 6.619}`，逐接口为 `create_order 15 / login 10 / order_detail 23 / products 18`；下面的 40/80 与 43/86 都是**修复前**的历史输出，保留作为发现过程的证据。

修复前那份临时结果的逐接口行与合计如下（可看到 `Aggregated` 行被多算一次）：

| 接口 | requests | p95_ms | rps |
| --- | ---: | ---: | ---: |
| `create_order` | 14 | 5.0 | 1.4268159361038064 |
| `login` | 2 | 17.0 | 0.20383084801482948 |
| `order_detail` | 14 | 4.0 | 1.4268159361038064 |
| `products` | 10 | 3.0 | 1.0191542400741473 |
| `Aggregated` | 40 | 6.0 | 4.076616960296589 |
| 总计（`summary.json` 的 `totals`，修复前） | **80** | 17.0 | 8.153 |

真实的聚合请求数是 40，但修复前 `Aggregated` 行又被加了一次，`totals.requests` 变成 80，`rps` 也从约 4.077 变成 8.153。`totals.p95_ms` 取的是逐行最大值 17，恰好来自 `login`，并不等于 `Aggregated` 行的 6。现在同样的 CSV 经修复后的解析器处理，`Aggregated` 行被跳过，`totals.requests` 等于逐接口之和。若要复核新行为，直接跑 `labs/perf-05-report/test_parse_csv.py` 或重跑 `labs/perf-04-run/run_demo.py`。

### 4.4 `to_summary_json` 的结构

摘要结构由 `labs/_shared/perf_report.py:124-135` 生成。本次真实文件的核心形状如下（这是结构说明，不是把整份文件展开）：

```json
{
  "name": "mini-shop",
  "generated_at": "2026-12-16T18:17:10+08:00",
  "totals": {
    "requests": 80,
    "failures": 0,
    "error_rate": 0.0,
    "p95_ms": 17.0,
    "rps": 8.153
  },
  "per_endpoint": [
    {
      "name": "create_order",
      "requests": 14,
      "failures": 0,
      "p50_ms": 4.0,
      "p95_ms": 5.0,
      "p99_ms": 5.0,
      "rps": 1.4268159361038064,
      "elapsed_s": 0.0
    }
  ],
  "thresholds": {"p95_ms": 300, "error_rate": 0.05},
  "gate": {"ok": true, "failures": []}
}
```

`generated_at` 用 `datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")`，带本地时区偏移；`totals` 与 `per_endpoint` 来自同一份统计；`thresholds` 是本次判断用的口径，不是默认值；`gate.failures` 是失败项的文字列表。skill 描述里列的字段是 name/totals/per_endpoint/thresholds/gate，实际还多一个 `generated_at`（`.claude/skills/shenle-locust-report/SKILL.md:19`），站点组件也用它显示生成时间。

### 4.5 `report.html` 的定位

`render_html` 在 `labs/_shared/perf_report.py:57-121`，把同一份摘要渲染成内联 SVG 和表，不加载外部资源。它适合本地打开或做离线附件，不是站点的数据源；站点组件读的是 JSON（`labs/_shared/perf_report.py:124-135`）。把 HTML 当成“执行报告”可以，但不要把“打开 HTML”当成“校验通过”，门禁结论只看 `gate`。

## 5. 编排 skill：四步串起来，但不要误读它的保证

### 5.1 `run_all.py` 的四个步骤

`run_all.py` 的入口参数是场景路径、`users`、`duration`、输出目录；第 1 步调用场景校验，第 2 步生成，第 3 步调用 `run_demo.py`，第 4 步调用报告汇总（`.claude/skills/shenle-locust-perf/scripts/run_all.py:36-87`）。失败路径按阶段返回 2：场景失败、生成失败、执行后没有 `summary.json` 都属于前段失败；只有最后一步门禁不过才返回 1。

本次完整运行（临时输出，2 用户 10 秒）：

```powershell
.venv\Scripts\python.exe .claude\skills\shenle-locust-perf\scripts\run_all.py --scenario perf-lab\scenario.yaml --users 2 --duration 10 --out "$env:TEMP\perf-note-all"
```

真实输出的关键部分如下，`[1/4]` 的 JSON 在终端里被截短，`[2/4]` 之后是完整可读结果：

```text
[2/4] gen_locustfile: {"ok": true, "source": "template", "fallback": false, "problems": [], "path": "C:\\Users\\ADMINI~1\\AppData\\Local\\Temp\\perf-note-all\\locustfile.py"}
...
gate: {"ok": true, "failures": []}
summary: C:\Users\ADMINI~1\AppData\Local\Temp\perf-note-all\summary.json
[4/4] summarize: {"ok": true, "gate": {"ok": true, "failures": []}, "totals": {"requests": 80, "failures": 0, "error_rate": 0.0, "p95_ms": 17.0, "rps": 8.153}}
{"ok": true, "gate": {"ok": true, "failures": []}, "summary": "C:\\Users\\ADMINI~1\\AppData\\Local\\Temp\\perf-note-all\\summary.json"}
```

退出码 0。这里要特别标注：`requests: 80` 仍然包含上面说的 `Aggregated` 重复计数，真实的逐接口合计是 40。`run_all` 成功表示“流程跑完、门禁判过”，不表示“这份统计口径没有问题”。

### 5.2 文档里的“先 smoke 再放大”与当前脚本的能力

`perf` skill 的执行顺序第 3 条写的是“先 10 秒 smoke 再放大”，smoke 期间失败数必须为 0 才允许进入正式压测（`.claude/skills/shenle-locust-perf/SKILL.md:40-47`，反模式在 `:58-61` 再次强调）。但当前 `run_all.py` 只调用一次 `run_demo.py`，后者在 `labs/perf-04-run/run_demo.py:46` 把场景的 `shape` 强制改成 `constant`，然后按传入的 `users`、`duration` 执行一次。也就是说：

- 编排器没有“第一阶段 10 秒 → 第二阶段放大”的自动循环（`.claude/skills/shenle-locust-perf/scripts/run_all.py:51-64` 只调用一次 `run_demo.py`）；
- `run_demo.py` 不会使用场景里的 `step` / `spike` 阶段来跑，即使场景校验时打印了四段 `stages`；
- `SMOKE_SECONDS = 10` 是生成模板里的常量和静态校验的 marker；`run_demo.py` 现在会先按场景参数跑一次 1 用户 / 10 秒 constant 的 smoke（失败即停），再按场景的 shape 正式压测，已不是「只写不跑」的标记。

如果要按约定做 smoke，当前能看见的可执行路径是人工两步：先小用户数跑短时，确认 `failures` 为 0，再按确认后的参数跑正式时长。不要把一次 `run_all --users 2 --duration 10` 既当 smoke 又当正式压测，然后声称“先小后大已完成”。这条差异属于当前实现与文档的能力缺口，不是本笔记要修改的对象；清楚它，才不会把流程口号当成真实保证。

### 5.3 执行器的内部重复

`run_demo.py` 在 `:79-92` 已经 parse、summarize、gate、写 `summary.json` 和 `report.html`；`run_all.py` 的第 4 步（`.claude/skills/shenle-locust-perf/scripts/run_all.py:72-84`）又对同一份 CSV 执行 `summarize.py`。因此一次 `run_all` 会写出两次摘要，且以第 4 步的结果覆盖/刷新输出。只要两次读的是同一份 CSV 和阈值，结果应当一致；但这也说明“第 4 步失败”不一定意味着“第 3 步没有产物”，`summary.json` 可能已经存在。排查时要看 stages 和退出码，而不是只看文件是否存在。

## 6. skill-judge 的评分口径

### 6.1 这是什么分数

仓库里的 `scripts/_score_skills.py` 是一个**启发式、可审计**的本地评分器：它读 `SKILL.md` 的 frontmatter 和正文，用正则统计触发词、执行顺序、反模式、表格、代码块、兜底词和参考文件触发词，再按八个维度加分。它不是实际运行 skill 的结果，也不调用模型判断“这个技能写得好不好”。脚本的 docstring 第一句就说明了它用的是 skill-judge 的 rubric，但实现是文本启发式（`scripts/_score_skills.py:1`）。

评分维度与本次的实际得分如下（行数是正文行数，不含 frontmatter）：

| 维度 | 名义上限 | 可达到上限 | scenario | script | report | perf |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| D1 知识增量 | 20 | 17 | 17 | 17 | 17 | 17 |
| D2 思维 + 流程 | 15 | 15 | 15 | 15 | 15 | 15 |
| D3 反模式 | 15 | 13 | 13 | 13 | 13 | 13 |
| D4 frontmatter/触发 | 15 | 15 | 15 | 15 | 15 | 15 |
| D5 渐进披露 | 15 | 14 | 14 | 14 | 14 | 14 |
| D6 代码自由度 | 15 | 12 | 12 | 12 | 12 | 12 |
| D7 工具/流程模式 | 10 | 10 | 10 | 10 | 10 | 10 |
| D8 可用性 | 15 | 15 | 15 | 15 | 12 | 15 |
| 总分 | 120 | 111 | **111** | **111** | **108** | **111** |

实跑输出中的关键行（同一次运行还会打印目录下其他技能，这里只摘四个）：

```text
skill                               tot D1 D2 D3 D4 D5 D6 D7 D8  lines
shenle-locust-report                108 17 15 13 15 14 12 10 12    79
shenle-locust-perf                  111 17 15 13 15 14 12 10 15    91
shenle-locust-scenario              111 17 15 13 15 14 12 10 15    81
shenle-locust-script                111 17 15 13 15 14 12 10 15    79
below108: 0 []
```

退出码 0。四个技能都达到 A 线，其中报告 skill 正好 108 分；脚本把 `tot` 低于 108 的行单独列在 `below108` 里。

### 6.2 对照公式看“为什么是 111 而不是 120”

读脚本会发现，名义上限和实际可得上限并不一样：

- D1：基线 14，表格最多加 3；教程词（“什么是”“简介”“基础概念”“入门”“安装步骤”）命中会扣分，因此最高 17（`scripts/_score_skills.py:82-85`）。
- D3：基线 4，反模式关键词最多 3，`NEVER` 行最多 4，带理由的 `NEVER.*?——` 最多 2；合计实际最高 13（`scripts/_score_skills.py:67-72`）。
- D5：正文小于 300 行得 6，有参考目录且命中“必须先读/不要加载/references/”等触发词得 6，小于 200 行再得 2；合计最高 14（`scripts/_score_skills.py:57-65`）。
- D6：有代码块固定得 12，否则 6；最高 12（`scripts/_score_skills.py:94-96`）。
- D2、D4、D8 最高 15，D7 最高 10；各项相加，实际可达到的最高分是 111。

因此“108 为 A”不是“120 分里扣 12 分才及格”，在当前公式下它离可达到的最高分只差 3 分。这个细节会影响你怎么读分数：报告 skill 的 111→108 差在 D8，D8 的三个条件是表格、代码、兜底词/示例；本次它的正文没有命中 `FALLBACK` 正则（有“失败处理”标题不等于命中了兜底词表），所以比另外三个少 3 分。分数只说明文本结构命中，不说明它的脚本真好用；真正的运行正确性还要看后面的测试与真实执行。

### 6.3 分数不能代替什么

这个评分器不会运行 `check_scenario.py`，不会生成 Locustfile，也不会检查 `gate`；它甚至不验证 `tests` 是否存在。D1–D8 是“技能作为 agent 说明书的可读性、规范性”评分，不是“压测平台正确性”评分。一个技能可以 111 分却有一个会重复计数的解析器；也可以 108 分但脚本正确。把两者一起看，才是平台化的评审方式。

## 7. 静态站边界：为什么页面只读 `summary.json`

### 7.1 边界从计划就定下来了

设计文档对站点能力写得很直接：站点静态，不承诺在线压测；Locust 只在仓库本地真跑，浏览器只展示静态结果（`docs/plans/2026-12-16-perf-lab-design.md:51`）。`shenle-locust-perf` 的“不负责”也重申了这一点：不在静态站点上跑压测，静态站只放 `summary.json` 与讲解（`.claude/skills/shenle-locust-perf/SKILL.md:25-29`）。

这条边界可以拆成四个原因：

1. **没有执行环境。** 静态站只有 HTML、JS、CSS 和静态文件；要跑压测，需要 Python 进程、Locust 的并发模型、被测服务或 `--host` 指向的目标，以及网络出口。页面里的浏览器脚本不能凭自己启动这些进程，也不能保证页面关闭后压测还继续。当前组件唯一的网络动作是 `fetch` 读取 JSON（`site/.vitepress/theme/components/PerfReport.vue:12-21`）。
2. **压测是有副作用的操作。** 提高并发会占用连接、CPU、数据库连接和带宽，失败重试还可能产生重复订单。把“启动压测”做成公开页面上的按钮，等于允许任何访问者触发有成本、可能破坏数据的操作；要做，至少需要身份、授权、并发配额、目标白名单和超时限制，而这些都不是静态站组件能提供的。
3. **凭据和地址不应该进浏览器。** 场景里有演示账号，真实环境账号应该由调用方注入，不应进仓库；scripts 的约定也要求不要把真实域名、凭据写进模板或 Locustfile（`.claude/skills/shenle-locust-script/SKILL.md:46-54`）。在页面上跑压测意味着浏览器要拿到目标地址甚至登录信息，泄露面会比展示一份不含凭据的摘要大得多。
4. **结果要可追溯。** 每次执行对应一份具体的 CSV、阈值、生成时间和门禁结论；摘要把这些写进 `summary.json`。站点展示快照即可对比和回看。若页面每次打开都触发一次新的压测，同一 URL 的数字会随时间变化，也就无法解释“这次通过”的依据（`site/perf-lab/report.md:7`）。

这些原因不是“懒得上后端”，而是把风险操作留在能审计的执行面里。将来若要做在线压测，需要另起一个受控服务（任务队列、鉴权、资源隔离、结果回收），而不是在 VitePress 页面里加一个按钮。当前仓库没有这层服务。

### 7.2 站点组件怎么对接

`site/perf-lab/report.md` 的正文只有一句数据来源说明和一个组件引用：页面从 `site/public/perf-lab/summary.json` 读取真实执行结果，并渲染 `<PerfReport />`（`site/perf-lab/report.md:7`、`:9`）。再生成一份的步骤就是“本机跑 → 复制 summary”：

```powershell
.venv\Scripts\python.exe labs\perf-04-run\run_demo.py --users 2 --duration 10
copy perf-lab\out\summary.json site\public\perf-lab\summary.json
```

`PerfReport.vue` 的契约有四处：

- props 只有一个 `src`，默认 `/perf-lab/summary.json`；用 `withBase` 包起来，站点部署在子路径时也能取到（`site/.vitepress/theme/components/PerfReport.vue:5-7`、`:14`）。
- 组件挂载后 `fetch(withBase(props.src), {cache: 'no-store'})`；HTTP 非 2xx 或 JSON 解析失败都落到 `state = 'empty'`，显示“还没有执行结果。”（`:12-21`、`:39`）。它没有重试、没有轮询、没有调用压测 API。
- 模板读取 `totals`、`per_endpoint`、`gate` 和 `data.name`/`data.generated_at`；门禁徽章直接由 `gate.ok` 决定，失败项逐条列在 `gate.failures`（`:23-26`、`:41-49`）。
- 逐接口表按 `per_endpoint` 渲染，p95 条形的宽度由当前行 p95 除以所有行最大 p95 得到（`:57-73`、`:31-33`）；没有数据校验层，字段缺失会在渲染时出问题，所以 JSON 形状要保持与本仓库 `to_summary_json` 一致。

组件在 `site/.vitepress/theme/index.ts:5` 导入、在第 21 行注册，侧边栏把“执行报告”挂到 `/perf-lab/report`（`site/.vitepress/config.mts:317`）。所以站点的“执行”只是“取一份已经生成的 JSON 并展示”；不是在线压测入口。

### 7.3 数据流汇总

```text
本机（可信执行面）                    静态站（只读展示面）
scenario.yaml
  -> check / gen / run_demo
  -> locust_stats.csv
  -> summarize
  -> summary.json ──copy──> site/public/perf-lab/summary.json
                                  -> fetch（浏览器）
                                  -> PerfReport 组件
                                  -> 卡片、表格、门禁徽章
```

站点不接收 `scenario.yaml`、不接收 `users`/`duration`、不传 `--host`，也不写回 `locust_stats.csv`。浏览器能把结果画出来，是因为结果已经落在静态文件里；把“读 JSON”换成“启动压测”需要新增一个完整的服务端边界，而不是组件里多写几行。

## 8. 平台边界：确定性、模型和展示面各做什么

把四个 skill、评分器和站点放在一起看，平台被分成三层责任：

| 层 | 做什么 | 不做什么 | 判断依据 |
| --- | --- | --- | --- |
| 确定性脚本 | 校验字段、派生阶段、生成模板、汇总、算门禁 | 不猜业务目标，不替代真实压测 | 退出码、JSON 字段、CSV 数据 |
| 模型的角色 | 在 `--llm` 下尝试把场景写成脚本 | 不决定门禁、不改统计口径、失败必须回退 | `source`/`fallback` + 静态校验 |
| 静态站 | 展示结果快照 | 不启动进程、不接受压测参数、不接触凭据 | 只读 `/perf-lab/summary.json` |

这三层最怕的是“看起来都通”：场景校验通过但 `run_demo` 不按 `step` 跑；生成器说 `ok` 但用了模板；报告说 `ok` 但 `requests` 重复；页面显示“门禁通过”但阈值是空的。平台化的工作不是把界面做得更漂亮，而是让每个“看起来通过”都能落到一个能复查的文件或退出码上。当前实现有几处文档承诺和脚本能力不一致，读的时候要按代码和真实输出判断；这不是本笔记改动的对象，却是使用这个平台前必须知道的现状。

## 本章实操

下面命令都在 `E:\ailearning\shenle-ai-qa` 根目录执行，Python 使用仓库的 `.venv`。站点相关结论来自组件源码；本轮没有启动站点，也没有做浏览器渲染验证。

### 实操 1：校验场景并读阶段

```powershell
cd E:\ailearning\shenle-ai-qa
.venv\Scripts\python.exe .claude\skills\shenle-locust-scenario\scripts\check_scenario.py perf-lab\scenario.yaml
```

实际输出（已省略列表换行前的空白）：

```json
{
  "ok": true,
  "errors": [],
  "stages": [
    [2.5, 2, 2],
    [2.5, 5, 2],
    [2.5, 8, 2],
    [2.5, 10, 2]
  ]
}
```

退出码 0。验收点不是“打印了 JSON”，而是 `ok` 为 true、阶段四段、每段的总人数和 `spawn_rate` 符合预期。

### 实操 2：验证生成物

```powershell
.venv\Scripts\python.exe .claude\skills\shenle-locust-script\scripts\gen_locustfile.py perf-lab\scenario.yaml perf-lab\out\locustfile.py --validate-only
```

实际输出：

```json
{"ok": true, "problems": [], "path": "perf-lab\\out\\locustfile.py"}
```

退出码 0。这个命令只检查已有文件；要重新生成，去掉 `--validate-only`。验收点仍是静态问题为 0，不代表运行语义全部正确。

### 实操 3：单独跑报告

```powershell
.venv\Scripts\python.exe .claude\skills\shenle-locust-report\scripts\summarize.py "$env:TEMP\perf-note-all\locust_stats.csv" --thresholds perf-lab\scenario.yaml --out "$env:TEMP\perf-note-report"
```

实际输出：

```json
{"ok": true, "gate": {"ok": true, "failures": []}, "totals": {"requests": 80, "failures": 0, "error_rate": 0.0, "p95_ms": 17.0, "rps": 8.153}}
```

退出码 0。报告文件写到临时目录的 `summary.json` 和 `report.html`；`requests=80` 含 `Aggregated` 重复行的已知问题，读结果时注意。

### 实操 4：完整四步

```powershell
.venv\Scripts\python.exe .claude\skills\shenle-locust-perf\scripts\run_all.py --scenario perf-lab\scenario.yaml --users 2 --duration 10 --out "$env:TEMP\perf-note-all"
```

实际输出节选：

```text
[2/4] gen_locustfile: {"ok": true, "source": "template", "fallback": false, "problems": [], "path": "C:\\Users\\ADMINI~1\\AppData\\Local\\Temp\\perf-note-all\\locustfile.py"}
...
[4/4] summarize: {"ok": true, "gate": {"ok": true, "failures": []}, "totals": {"requests": 80, "failures": 0, "error_rate": 0.0, "p95_ms": 17.0, "rps": 8.153}}
```

退出码 0。`source=template` 说明这次没有调用模型；`fallback=false` 说明不是回退；`requests` 的重复计数问题仍存在。验收点是四步都出现、`gate` 为 JSON、`summary.json` 落盘。

### 实操 5：跑评分和测试

```powershell
.venv\Scripts\python.exe scripts\_score_skills.py
.venv\Scripts\python.exe -m pytest labs\perf-09-skills labs\perf-04-run\test_run_gate.py labs\perf-04-run\test_locust_integration.py -q
```

本次评分四个技能分别得到 111、111、108、111，均不低于 108；测试输出：

```text
14 passed in 2.45s
```

退出码都是 0。评分是静态文本口径，测试才验证脚本行为；两类证据要分开写。

## 常见坑

1. **把返回字段写成 `shape_stages`。** 脚本当前返回 `stages`；skill 文案里的旧名字可能让人取错键——取不到阶段时先看真实 JSON，不要先怀疑场景。
2. **以为 `duration_s` 可以是 1。** skill 表写 `>=1`，校验器实际要求 `>=10`（`labs/_shared/perf_scenario.py:72-73`）；按 10 写，否则校验直接失败。
3. **以为 `run_all` 自动跑两阶段 smoke。** 当前 `run_all` 只执行一次，`run_demo` 还强制 `constant`（`labs/perf-04-run/run_demo.py:46`）；要按约定先小后大，需要人工分成两次运行。
4. **以为 `step`/`spike` 会在一键链路里生效。** 场景校验会输出四段阶段，但 `run_demo` 把形状覆盖成 `constant`；自动执行看到的是一片恒定用户数，不是梯度。
5. **只看 `fallback` 之外的问题列表。** 生成器回退模板时 `fallback: true`，`problems` 可以是空数组；看 `source`/`fallback` 判断来源，不能把空 `problems` 当成“模型成功”。
6. **把静态 marker 校验当运行正确性。** `validate_locust_source` 只做 `compile()`、文本 marker、账号名和任务数；接口顺序、路径语义、并发数据隔离都不在检查范围。
7. **只检查 `gate.ok` 而忽略 `thresholds`。** `thresholds` 缺项会被跳过，空字典在请求数大于 0 时可以返回通过；阈值必须由业务目标显式传入。
8. **用 `ok: true` 说“门禁通过”。** 报告命令的外层 `ok` 表示“命令成功产生结果”，门禁在 `gate.ok`；两者不等同。
9. **把 `p95_ms` 当全局分位。** 当前 `summarize` 取的是各接口 p95 的最大值（`labs/_shared/perf_report.py:8-29`），不是加权合并；做同比时先确认口径。
10. **把 `Aggregated` 行当接口行。** 解析器当前按 `Type == "Aggregated"` 跳过（`labs/_shared/perf_report.py:147`），而真实 CSV 的汇总行是 `Name=Aggregated`、`Type` 为空；本次请求数因此从 40 被加到 80。
11. **把 108 分当成离满分 120 分还差 12 分。** 当前公式实际可达到的上限是 111（见第 6 节）；108 是 A 线，也是报告 skill 本次的得分，但评分只是文本启发式。
12. **在静态站上找压测按钮。** 页面组件只 `fetch` JSON；没有执行服务、凭据或目标地址，页面不可能启动 Locust；这条边界写进了计划（`docs/plans/2026-12-16-perf-lab-design.md:51`）。
13. **把页面显示“门禁通过”当成实时结果。** 页面读的是上一次复制的 `summary.json`，JSON 带 `generated_at`；更新文件前刷新页面只能看到旧快照。

## 自测

1. `check_scenario.py` 在当前实现中返回的成功 JSON 里，阶段数组的键名是什么？为什么不能只背 skill 文案？
2. 生成器输出 `{"ok": true, "source": "template", "fallback": true, "problems": []}` 说明什么？下一步应该看哪些字段？
3. 为什么一次 `run_all.py` 不能自动完成“先 10 秒 smoke 再放大”？请指出至少两处代码依据。
4. `gate` 检查哪三类阈值？如果用户不给 `thresholds`，会发生什么？
5. 为什么当前静态站只放 `summary.json`，不在页面里执行压测？请从执行环境、安全、结果可追溯三个角度回答。
6. `PerfReport.vue` 在数据请求失败时显示什么？它依赖 `summary.json` 的哪些主要字段？
7. 报告 skill 得 108 分为什么仍然是 A？它的 108 和另外三个的 111 差在哪个维度？
8. 本次真实统计里 `totals.requests=80`，但逐接口 `requests` 合计是 40；多出来的 40 从哪里来，对 `rps` 有什么影响？

## 附：自测答案

1. 键名是 `stages`。skill 文案曾把它写成 `shape_stages`，但实际脚本输出是 `stages`；判断以下游能取到的 JSON 为准。阶段每项是“时长、users、spawn_rate”。
2. 说明本次没有采用模型生成的脚本，已回退到确定性模板，且当前模板没有静态问题；`problems: []` 不能证明模型成功。下一步看 `source`（template 还是 llm）、`fallback`、文件路径，以及后续 `validate-only` 的结果。
3. 第一处：`run_all.py` 在第 3 步只调用一次 `run_demo.py`；第二处：`run_demo.py` 在 `:46` 强制 `shape="constant"` 后按传入参数执行一次。`SMOKE_SECONDS = 10` 在生成模板里是常量，不是编排器的两阶段循环。
4. 检查 `p95_ms`、`error_rate`、`min_rps`（前两个由场景校验约束，`min_rps` 需要在阈值里显式给）。缺键就跳过对应检查；空阈值且请求数大于 0 时会通过，所以“没传阈值”不是“使用默认阈值”。
5. 静态站没有 Python/Locust 执行环境；公开页面触发压测会带来资源和数据副作用，还要处理凭据、授权、配额和目标地址；站点只展示可追溯的快照，页面组件只读取 `summary.json`。计划里明确“只在本地真跑，浏览器展示静态结果”。
6. 请求失败（HTTP 非 2xx、解析异常）会进入 `state='empty'`，显示“还没有执行结果。”。组件用到 `totals`（requests/failures/error_rate/p95_ms/rps）、`per_endpoint`（含 name、p50_ms、p95_ms、p99_ms、rps 等）、`gate.ok`/`gate.failures`，以及 `name`、`generated_at`。
7. A 线是 108，所以 108 仍为 A。它比另外三个少 3 分，差在 D8 可用性：报告 skill 的正文没有命中评分器要求的兜底关键词；另外三个在 D8 拿满 15。这个分差是静态文本规则的结果，不是执行失败。
8. 多出的 40 来自 `Name=Aggregated` 的汇总行没有按 `Type` 被跳过，被当成接口行再次计数；`totals.requests` 和 `rps` 都随之约翻倍，`p95_ms` 取各接口最大值，未必随行数一起变化。

## 学生常问

**Q1：没有模型 API key，这四个 skill 还能用吗？**

能。除了脚本 skill 的 `--llm` 是可选分支，其他步骤都是确定性脚本；生成器在没有 key 时直接走模板，返回 `source: template`。一键链路 `run_all` 本身就不传 `--llm`，所以本地没有 key 也能完成校验、生成、执行和汇总的全部流程。模型只影响“尝试生成脚本”这一步，不影响门禁和报告。

**Q2：报告 skill 得了 108，是不是说明它比另外三个差很多？**

不是“差很多”：三个技能的得分是 111，差距只有 3 分，且四个都在 A 线（108）之上。报告 skill 的 3 分差在 D8，即评分器要求的兜底词/示例组合没有全部命中；这不代表汇总脚本逻辑错误，具体正确性还要看 `summarize` 的测试和实际 CSV。另一个读法是：当前评分器的实际上限是 111，108 已经接近它自己能给的上限；所以不要用这个分来证明执行质量。

**Q3：为什么报告里会出现 80 个请求，而不是实际跑出来的 40 个？**

因为当前 CSV 解析器把 `Aggregated` 行留下了，而 `totals.requests` 是对 `per_endpoint` 求和。真实接口行合计是 40，汇总行本身也写 40，两者相加成 80。技能的反模式明确要求跳过汇总行，但实现的过滤条件是 `Type == "Aggregated"`，与本 CSV 的空 `Type` 不匹配。这是当前实现与约定不一致，使用报告数字时要以逐接口行或未来修复后的输出为准。

**Q4：既然站点不能跑压测，客户为什么还要看这个页面？**

页面解决的是“看同一份执行结果、看门禁和逐接口差异”，不是“远程操作压测”。从结果到页面只差复制 `summary.json`，过程中没有新的执行，因此任何人在页面上看到的数字都能追溯到某一次本机执行和 CSV。在线触发压测需要另一套受控服务，涉及鉴权、配额、隔离和执行队列；那是另一个项目边界，不在当前的静态站组件里。

**Q5：`gate.ok` 为 false，但我会不会误以为脚本执行失败？**

会，如果只看外层 `ok` 或退出码就会混淆。`gate.ok` 是阈值判断：数字没达到 `p95_ms`、`error_rate` 或 `min_rps` 时它会是 false；外层 `ok` 表示汇总命令成功产出了 JSON，通常仍是 true。`summarize.py` 在门禁失败时用退出码 1，命令执行失败（比如 CSV 不存在）则用 2；脚本调用者和 CI 可以用退出码区分两者。

## 面试题

**Q1：如何把一个“AI 压测工具”拆成可验收的工程链路？**

先定义边界：场景校验、脚本生成、真实执行、报告分别产出一份文件或 JSON；每一段有明确输入、输出和退出码，前一段失败就不进入下一段。模型只放在可选生成段，不通过就回退确定性模板，并在产物里标明来源。这样替换模型、替换执行环境或单独重跑报告时，都不需要重新解释整条业务逻辑。

**Q2：为什么“静态展示页面”不能承担压测执行？如果要做成在线平台，你还缺什么？**

静态站点只有静态文件和浏览器环境，无法启动并控制本机或服务端的 Locust 进程；公开触发压测还会带来授权、滥用、资源和数据副作用。要做在线平台，至少要补执行服务、任务队列和并发配额、身份与授权、目标地址白名单、隔离沙箱、凭据注入、结果回收与审计；页面只负责提交任务和查看状态。相反，只展示摘要只需要一个 JSON 读取组件，风险和复杂度都低得多。

**Q3：你会怎么检查一份压测摘要是否可信？**

先看样本和口径：请求数是否等于逐接口行之和，汇总行是否被误保留，`p95_ms` 是加权全局值还是各接口最大值，错误率分母是什么。再看门禁：阈值是否来自业务目标、有没有缺键、`requests` 是否为 0、退出码与 `gate.ok` 是否一致。最后看来源：`generated_at`、CSV 文件、执行命令和 `source`（模板还是模型）是否能对上；必要时重跑汇总命令核对。单看“通过”二字不算证据。

**Q4：怎么衡量一个 agent skill 的质量？静态评分和真实运行各看什么？**

静态评分可以检查说明书是否具备触发词、执行顺序、反模式、参考文件、示例和兜底词，能让同一条规约在不同会话里更容易被正确读取；但它只说明文本结构，不能证明脚本能运行。真实运行要看：命令是否可复制、退出码是否正确、失败路径是否可区分、测试是否覆盖边界（例如 0 请求、阈值失败、缺 CSV）、产物能否追溯。两者都成立才算可用；只追分数会得到“好读但跑不通”的技能。

## 延伸知识

1. **`withBase` 解决的是部署子路径。** 组件通过 `withBase(props.src)` 取 JSON（`site/.vitepress/theme/components/PerfReport.vue:14`），而不是写死根路径；静态站如果部署在 `/some-prefix/` 下，硬编码 `/perf-lab/summary.json` 会 404，`withBase` 会按站点基路径拼接。这属于前端部署细节，和压测执行无关，但会让报告页在子路径下可用。
2. **同一份 `summary.json` 是跨次比较的最小单位。** `to_summary_json` 把 `thresholds` 和 `gate` 一起写进去（`labs/_shared/perf_report.py:124-135`），所以看历史结果时能知道当时按什么标准通过，而不是只看到一串数字。比较两次最好比较同一套阈值下的 `totals` 与 `per_endpoint`，不要只比较页面颜色。
3. **“先 smoke 再放大”的价值在于先排除环境错误。** 压测失败可能来自脚本参数、登录、目标服务或数据污染；小流量先跑能先排除这些错误，避免在大并发下把环境问题放大成“性能结论”。当前脚本没有自动两阶段，这个原则仍要靠人工流程或后续编排补充（`.claude/skills/shenle-locust-perf/SKILL.md:44`）。
4. **生成器的静态检查与报告的门禁是两个层次的断言。** 前者防止“脚本不像这个场景”，后者防止“数字没达到目标”；静态检查通过不代表服务正常，门禁通过也不代表口径正确。平台审查时要把“输入校验、生成物检查、执行结果检查”分开列出，不要把一次 `ok` 当成三层都通过。
5. **评分器本身也需要被审计。** `scripts/_score_skills.py` 用正则统计文本，不运行脚本；它会把“有 `## 执行顺序`”与“流程真的可执行”分开。给技能打分时最好同时列测试结果、真实命令输出和评分，三者不互相替代；这也是本笔记把“评分 108/111”和“14 个测试通过”并列写出的原因。
