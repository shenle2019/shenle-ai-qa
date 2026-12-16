# 执行与汇总：从 locust_stats.csv 到 summary.json

压测跑完之后，真正还能被拿来做判断的东西不多：Locust 在终端里刷的实时表格会滚走，退出码只告诉你“跑完没跑完”，只有落盘的 CSV 和由它汇总出来的 JSON/HTML 能留下来复查。本仓库把这条链路写成了三个纯函数——先读 CSV，再算 totals 与 per_endpoint，最后按 scenario 的 threshold 过门禁——这样一份报告里的每个数字都能回溯到具体文件。

这篇讲的是从 `locust_stats.csv` 到 `summary.json` 的全过程：`labs/_shared/perf_report.py` 的四个函数各自做什么、totals 与 per_endpoint 的字段含义、gate 的判定规则与退出码、以及本仓库里一份真实数据（`perf-lab/out/summary.json`）怎么读。读完后你要能手工核对“为什么 gate 判它通过/不通过”，也能看出当前实现里几个容易误读的地方。

有一个结论先放在前面：`perf_report.py` 曾经把 Locust 的 `Aggregated` 行也当成一个接口计入，导致 `totals.requests` 和 `totals.rps` 是实际值的两倍（43→86、40→80）。该问题已在 2026-12-16 修复，`parse_locust_stats_csv` 现在同时跳过 `Type == "Aggregated"`、`Name == "Aggregated"`、以及 `Name` 或 `Type` 为空的行（`labs/_shared/perf_report.py:147-150`），并在 `labs/perf-05-report/test_parse_csv.py` 用真实 Locust CSV 头锁住行为。下面保留当时的发现过程与数字证据，凡提到「仍会重复计入 / 80 / 86」的段落均为修复前的记录；按当前代码重新跑，`totals.requests` 等于逐接口请求数之和（本次实测 66）。

## 1. 执行层：`--headless --csv --only-summary`

`run_demo` 拼出的 Locust 命令固定在 `labs/perf-04-run/run_demo.py:55-69`，可以简化成：

```text
<sys.executable> -m locust -f <out>/locustfile.py \
  --headless --host http://127.0.0.1:<port> \
  --csv <out>/locust --only-summary --stop-timeout 1
```

四个参数的作用与取舍：

| 参数 | 作用 | 为什么在自动化里这么用 |
| --- | --- | --- |
| `--headless` | 不启动 Web UI，直接按参数开跑 | Web UI 需要人盯着点 Start；无人值守的 smoke/CI 必须 headless |
| `--csv <prefix>` | 把统计写成多个 CSV，文件名为 `<prefix>_xxx.csv` | 机器可解析；`run_demo` 传的是 `out/locust`，所以文件是 `out/locust_stats.csv` 等 |
| `--only-summary` | 结束时只打印汇总表，不刷实时响应行 | 减少输出量；`run_demo` 只截最后 12 行，刷屏会让关键错误被截掉 |
| `--stop-timeout 1` | 停止时最多给用户 1 秒收尾 | 避免退出时卡住；代价是进行中的请求可能被强制中断 |
| `-f <file>` | 指定 Locustfile 路径 | `run_demo` 传绝对路径，因为子进程的 `cwd` 被设成了输出目录 |

`--csv` 的参数是**前缀不是文件名**。传 `--csv out/stats.csv` 不会得到 `out/stats.csv`，而是得到 `stats.csv_stats.csv` 这类带后缀的文件；`run_demo` 的解析器又固定去找 `<prefix>_stats.csv`，所以两边使用的命名约定必须一致（`labs/perf-04-run/run_demo.py:55-61`、`labs/perf-04-run/run_demo.py:75`）。这也是为什么手动跑 Locust 后，脚本会说 `no stats csv produced`：不是 Locust 没跑，而是文件名对不上。

Locust 以 `<prefix>` 为共同前缀会生成的几个文件：

- `<prefix>_stats.csv`：接口级统计，`parse_locust_stats_csv` 消费的就是它。
- `<prefix>_stats_history.csv`：按时间采样的并发/吞吐历史。
- `<prefix>_failures.csv`：失败请求的 name、method、error 与出现次数。
- `<prefix>_exceptions.csv`：脚本抛出的异常（例如集合点/登录代码里的异常）。

当前 `perf_report.py` 只读 `_stats.csv`，`_failures.csv` 与 `_exceptions.csv` 不在汇总链里。这意味着 summary 里的 `failures` 只是“请求失败数”，不是“脚本异常数”；要区分“服务返回 404”和“Locust 脚本自己抛异常”，必须另外看 failures/exceptions CSV 或 Locust 控制台输出。

`run_demo` 在启动 Locust 前后还有几步固定动作（`labs/perf-04-run/run_demo.py:46-53`）：把 scenario 的 `shape` 强制设为 `constant`，`reset()` 清空被测服务状态，`serve()` 起随机端口的本地服务，再用 `generate(scenario, locustfile)` 走模板路径生成被加载的脚本。也就是说，这个“执行层”只覆盖一次 Locust 运行，不负责“先跑 10 秒 smoke 再跑正式压测”的两段编排；两段编排写在执行 prompt 里，由调用者分两次执行。

## 2. `parse_locust_stats_csv`：把一行 CSV 变成一个字典

函数签名与返回值：

```python
def parse_locust_stats_csv(path: str) -> list[dict]:
    """读 Locust --csv 输出的 stats 文件，返回逐接口行。"""
```

（`labs/_shared/perf_report.py:138-161`）

它用标准库 `csv.DictReader` 以 `utf-8` 打开文件，对每行先做过滤，再做字段映射：

```python
for raw in reader:
    if raw.get("Type") == "Aggregated" or raw.get("Name") == "Aggregated":
        continue  # 跳过 Aggregated 汇总行（真实 CSV 的 Type 为空、Name 为 Aggregated）
    if not raw.get("Name") or not raw.get("Type"):
        continue
    rows.append({
        "name": raw["Name"],
        "requests": int(float(raw["Request Count"])),
        "failures": int(float(raw["Failure Count"])),
        "p50_ms": float(raw["50%"]),
        "p95_ms": float(raw["95%"]),
        "p99_ms": float(raw["99%"]),
        "rps": float(raw["Requests/s"]),
        "elapsed_s": 0.0,
    })
```

（`labs/_shared/perf_report.py:146-160`）

### 2.1 字段映射与类型

Locust 的 `_stats.csv` 一行长这样（本仓库 `perf-lab/out/locust_stats.csv:2`）：

```text
POST,create_order,14,0,3,3.9402214284304398,2.523700000892859,10.639300002367236,55.0,1.4543163745972754,0.0,3,3,3,4,9,10,10,10,10,10,10
```

对应的表头（`perf-lab/out/locust_stats.csv:1`）：

```text
Type,Name,Request Count,Failure Count,Median Response Time,Average Response Time,
Min Response Time,Max Response Time,Average Content Size,Requests/s,Failures/s,
50%,66%,75%,80%,90%,95%,98%,99%,99.9%,99.99%,100%
```

映射规则：

| CSV 列 | 输出字段 | 类型 | 说明 |
| --- | --- | --- | --- |
| `Name` | `name` | str | Locust 的请求名；模板里就是 task 方法名或接口名 |
| `Request Count` | `requests` | int | 该接口在本次运行内的总请求数 |
| `Failure Count` | `failures` | int | 该接口的失败请求数 |
| `50%` | `p50_ms` | float | 中位响应时间，毫秒 |
| `95%` | `p95_ms` | float | p95 响应时间，毫秒 |
| `99%` | `p99_ms` | float | p99 响应时间，毫秒 |
| `Requests/s` | `rps` | float | Locust 统计窗口内的每秒请求数 |
| 无来源 | `elapsed_s` | float | 固定写 `0.0`，没有从 CSV 计算 |

`int(float(...))` 的写法是因为 Locust 有时把计数写成 `"14.0"` 这类带小数点的字符串；直接 `int("14.0")` 会抛 `ValueError`。代价是浮点转 int 会截断，但请求数本身是整数，没问题。

`elapsed_s` 永远是 `0.0`，这是当前实现的一个空白：CSV 的 `Requests/s` 是 Locust 按自己的统计窗口算的，报告层没有单独的运行时长来源。因此严格说，per_endpoint 的 `rps` 不能简单用 `requests / duration` 复算，也不能把 `elapsed_s` 当成真实时长引用。做容量分析时，如果要用吞吐对账，必须自己记录实际 Locust 运行时间。

### 2.2 过滤条件与 Aggregated 的真实结构

**这一节保留的是修复前的发现过程**：旧过滤写的是 `raw.get("Type") == "Aggregated" or not raw.get("Name")`，只认 `Type == Aggregated`，而 Locust 汇总行的实际结构是 `Type` 为空、`Name` 为 `Aggregated`：

```text
,Aggregated,43,0,3,3.6475837209023707,2.3818000045139343,14.109399999142624,87.86046511627907,4.466828864834489,0.0,3,3,3,3,6,9,14,14,14,14,14
```

（`perf-lab/out/locust_stats.csv:6`）

`Type` 是 `""`，`Name` 是 `"Aggregated"`，旧过滤的两个条件都不成立，所以这一行曾被追加进 rows，并直接污染 totals。现在解析器同时检查 `Name == "Aggregated"` 与空字段（`labs/_shared/perf_report.py:147-150`），`test_parse_csv.py::test_aggregated_row_is_skipped` 锁住这个行为；真实可核对的数据见该测试。

### 2.3 缺少列时的行为

映射用的是 `raw["Request Count"]` 这样的直接下标，不是 `.get(...)`。如果喂进来的文件不是 Locust 的 `stats.csv`（例如错把 `_failures.csv` 传进来，或文件被手工剪掉了某列），会抛 `KeyError`。`run_demo` 不捕获这个异常；它只会在 `stats csv` 存在性检查通过之后调用解析（`labs/perf-04-run/run_demo.py:75-80`）。所以“文件存在但内容不对”会以 traceback 结束，退出码不是 0/1/2 中的任何一个。

## 3. `summarize`：totals 与 per_endpoint

```python
def summarize(rows: list[dict]) -> dict:
    total_requests = sum(row["requests"] for row in rows)
    total_failures = sum(row["failures"] for row in rows)
    max_p95 = max((row["p95_ms"] for row in rows), default=0.0)
    total_rps = sum(row["rps"] for row in rows)
    return {
        "totals": {
            "requests": total_requests,
            "failures": total_failures,
            "error_rate": round(total_failures / total_requests, 6) if total_requests else 0.0,
            "p95_ms": round(max_p95, 3),
            "rps": round(total_rps, 3),
        },
        "per_endpoint": rows,
    }
```

（`labs/_shared/perf_report.py:8-29`）

### 3.1 totals 五个字段

| 字段 | 计算 | 含义 | 读时注意 |
| --- | --- | --- | --- |
| `requests` | 所有 rows 的 `requests` 求和 | 总请求数 | 含被错误纳入的 Aggregated 行时会翻倍 |
| `failures` | 所有 rows 的 `failures` 求和 | 总失败数 | 只来自 Locust 的 Failure Count，不含脚本异常 |
| `error_rate` | `failures / requests`，保留 6 位 | 整体错误率 | 0 请求时为 0.0，但 gate 会单独判“没有样本” |
| `p95_ms` | 所有 rows 的 p95 取最大值 | 最慢接口的 p95 | 不是“全量请求合并后的 p95”，而是接口 p95 的最大值 |
| `rps` | 所有 rows 的 `rps` 求和 | 总吞吐 | Locust 每个接口的 rps 相加；同样会被 Aggregated 行翻倍 |

`p95_ms` 取最大值这件事要讲清楚：它**不是**把全部响应时间混在一起重新求分位的严格分位值，而是“任一接口的 p95 中最高的那个”。对“最慢接口”的保守估计够用，但不能拿它当整体请求分布的真实 p95。`summarize` 的注释也写的是“合并：总数求和，p95 取最大”（`labs/_shared/perf_report.py:9`）。

`error_rate` 用 `round(..., 6)`：例如实测的 `0.051282` 就是 4/78 的保留 6 位结果，与阈值 `0.05` 比较时 `0.051282 > 0.05` 成立。四舍五入到 6 位后正好卡在阈值边界的情况，理论上存在，读报告时不要把显示值当无限精度。

### 3.2 per_endpoint 八个字段

`per_endpoint` 直接返回 `rows`（`labs/_shared/perf_report.py:28`），所以它带的是 CSV 的字段，不是 totals 的浓缩字段：

| 字段 | 来源 | 说明 |
| --- | --- | --- |
| `name` | CSV `Name` | 接口名；重复名字不会被去重 |
| `requests` | CSV `Request Count` | 该接口请求数 |
| `failures` | CSV `Failure Count` | 该接口失败数 |
| `p50_ms` | CSV `50%` | 中位响应时间 |
| `p95_ms` | CSV `95%` | p95 响应时间 |
| `p99_ms` | CSV `99%` | p99 响应时间 |
| `rps` | CSV `Requests/s` | 该接口每秒请求数 |
| `elapsed_s` | 常量 0.0 | 当前未计算 |

注意 per_endpoint 里**没有**每个接口自己的 `error_rate`。要算某个接口的错误率，只能拿 `failures` 与 `requests` 自己除。`render_html` 的表格也没有错误率列，只展示请求/失败/P95/RPS（`labs/_shared/perf_report.py:105-108`）；想快速定位“哪个接口错得多”，表里能看到 failures 数，但比例要心算或二次计算。

### 3.3 用真实文件核对

`perf-lab/out/locust_stats.csv` 的 5 行数据（4 个接口 + 1 个 Aggregated）经 `parse_locust_stats_csv` 后得到 5 个字典；再 `summarize`，得到 `perf-lab/out/summary.json` 的第 4-10 行：

```json
"totals": {
  "requests": 86,
  "failures": 0,
  "error_rate": 0.0,
  "p95_ms": 14.0,
  "rps": 8.934
}
```

核对：接口行 requests 是 14+2+16+11=43，再加 Aggregated 的 43 得 86；rps 是 1.4543163745972754 + 0.20775948208532505 + 1.6620758566826004 + 1.1426771514692877 + 4.466828864834489 ≈ 8.934；p95 取所有 rows 最大值，14.0 来自 login 行（`perf-lab/out/locust_stats.csv:3`），不是接口行里的最大值 10。若跳过 Aggregated，合计应是 43 个请求、rps≈4.467。这个对账过程就是判断“报告数字可不可信”的基本功。

## 4. `gate`：阈值判定规则

```python
def gate(summary: dict, thresholds: dict) -> dict:
    failures: list[str] = []
    requests = summary.get("requests", 0)
    if requests == 0:
        return {"ok": False, "failures": ["没有请求样本，无法判定"]}
    p95 = summary.get("p95_ms", 0.0)
    error_rate = summary.get("error_rate", 0.0)
    rps = summary.get("rps", 0.0)
    if p95 > thresholds["p95_ms"]:
        failures.append(f"p95_ms 超过阈值: {p95} > {thresholds['p95_ms']}")
    if error_rate > thresholds["error_rate"]:
        failures.append(f"error_rate 超过阈值: {error_rate} > {thresholds['error_rate']}")
    min_rps = thresholds.get("min_rps")
    if min_rps is not None and rps < min_rps:
        failures.append(f"rps 低于阈值: {rps} < {min_rps}")
    return {"ok": not failures, "failures": failures}
```

（`labs/_shared/perf_report.py:32-54`）

### 4.1 四类判定

| 判定 | 条件 | 返回值 | 等价说明 |
| --- | --- | --- | --- |
| 无样本 | `requests == 0` | `{"ok": False, "failures": ["没有请求样本，无法判定"]}` | 直接短路，不查 p95/error/rps；对应“环境或脚本根本没发出请求” |
| p95 超标 | `p95 > thresholds["p95_ms"]` | 追加 `p95_ms 超过阈值: x > y` | 等于阈值算通过（严格大于才失败） |
| 错误率超标 | `error_rate > thresholds["error_rate"]` | 追加 `error_rate 超过阈值: x > y` | 等于阈值算通过；错误率是比例不是百分数，0.05 即 5% |
| 吞吐不足 | 仅当 `thresholds` 里有 `min_rps` 且 `rps < min_rps` | 追加 `rps 低于阈值: x < y` | 等于阈值算通过；没配 `min_rps` 就不判 |

判定是**累加式**的：p95 和 error_rate 同时超标会返回两条 failures，不会在第一条就返回。`ok` 是 `not failures`，所以任何一条失败都让整次 gate fail。失败消息使用 `>`/`<` 字面符号，便于直接贴到 CI 日志或报告里说清“谁超过了谁”。

`thresholds["p95_ms"]` 与 `thresholds["error_rate"]` 是直接下标访问，不 `.get`：传入的 thresholds 缺这两个键会抛 `KeyError`。`min_rps` 用的是 `.get`，因为它是可选项（`labs/_shared/perf_report.py:51-52`）。场景校验（`labs/_shared/perf_scenario.py:65-77`）会要求 p95_ms 与 error_rate 合法，但不是 `gate` 本身做的，单独调用 `gate` 时仍要自己保证键齐全。

### 4.2 阈值的数字怎么理解

`perf-lab/scenario.yaml` 当前配置的是 `p95_ms: 300` 与 `error_rate: 0.05`，没有 `min_rps`。所以：

- p95 ≤ 300ms 与 错误率 ≤ 5% 同时满足，gate 才 pass；任何一项不满足就 fail 并带出具体哪一项。
- 吞吐（rps）不参与本次判定；不是“rps 低就是失败”，而是在这份 scenario 下只记录不门禁。
- 0 请求时，不管阈值多宽，都直接判失败，因为“没有样本”不能当“全部达标”。

`gate` 只在 `summary["totals"]` 上调用（`labs/perf-04-run/run_demo.py:81-82`）。也就是说，门禁看的是**整体**：某个接口 p95 超标但整体 p95 没超，gate 不会失败；某个接口错误率 50% 但被其他接口的请求量摊薄到 5% 以下，也可能通过。这是“整次压测的总门禁”，不是“逐接口门禁”；需要逐接口保护时，应该在外面另加检查，不要以为 `gate` 会自动逐个接口判。

### 4.3 失败消息的真实样例

两个实际运行（`--users 2 --duration 10`）：

```text
# 通过
gate: {"ok": true, "failures": []}

# 失败
gate: {"ok": false, "failures": ["error_rate 超过阈值: 0.051282 > 0.05"]}
```

失败样例的错误率来自 4 个失败请求 / 78 个汇总请求（`0.051282051...`，round 6 位为 `0.051282`）。这个值紧贴 0.05 阈值，是“差的不是 0.1%，而是 1.28 个千分点”的情况，很容易被一句“差不多 5%”带过去；门禁按严格大于判，所以它确实不通过。

## 5. 从 summary dict 到两个落盘文件

### 5.1 `to_summary_json`

```python
def to_summary_json(summary: dict, thresholds: dict, scenario_name: str = "") -> dict:
    totals = summary.get("totals", summary)
    return {
        "name": scenario_name,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "totals": totals,
        "per_endpoint": summary.get("per_endpoint", []),
        "thresholds": thresholds,
        "gate": gate(totals, thresholds),
    }
```

（`labs/_shared/perf_report.py:124-135`）

几个细节：

- 第 125 行的 `totals = summary.get("totals", summary)` 允许调用方直接传 totals 字典（例如只传 `{"requests": ...}`），此时它被当成 totals；但此时 `per_endpoint` 会是空列表。`run_demo` 传的是完整 summary，所以正常走 `summary["totals"]`。
- `gate` 在 `to_summary_json` 里**重新算一次**（第 134 行），而不是把外面已经算过的 gate 塞进来。`run_demo` 先在 `labs/perf-04-run/run_demo.py:81-82` 调 `gate`，再在第 88-91 行调 `to_summary_json`；两次调用输入相同，结果一致，但这是逻辑重复。
- `generated_at` 用本地时区，`isoformat(timespec="seconds")` 只到秒。真实文件的值为 `"2026-12-16T18:04:19+08:00"`（`perf-lab/out/summary.json:3`），带 `+08:00` 偏移，适合做“这份报告是什么时候生成的”的记录，但不包含毫秒，不适合做同秒内多次运行的唯一标识。
- `name` 来自 `scenario_name` 参数；`run_demo` 传的是 `scenario["name"]`，当前是 `mini-shop`。
- 输出没有 `duration_s`、并发数、Locust 版本这些元数据；想知道报告是在多少并发下产生的，必须回看命令行参数或输出目录。

### 5.2 `render_html`

`render_html`（`labs/_shared/perf_report.py:57-121`）生成一个自包含的静态 HTML，目的是能直接在浏览器打开看，不依赖任何外部资源。要点：

1. **没有 per_endpoint 时补一行总计**：`rows = summary.get("per_endpoint") or [...]`，缺数据时用一个名为“总计”的字典回退，字段与接口行同构（`labs/_shared/perf_report.py:60-72`）。
2. **SVG 柱状图取第一行**：`first = rows[0]`，画 p50/p95/p99 三根柱（`labs/_shared/perf_report.py:73-93`）。所以图展示的是**当前排序下第一个接口**，不一定是 p95 最高的接口；当前数据第一行是 create_order，图上是 3/10/10，而不是 logs 里 p95 最高的 login（14）。读图时别看错对象。
3. **表格**：列是 `接口 / 请求 / 失败 / P95(ms) / RPS`，每行对应一个字典，没有错误率列（`labs/_shared/perf_report.py:101-110`）。
4. **页头**：`总请求 / 失败 / P95 / RPS` 取自 summary 的 totals，不是从 rows 重新算（`labs/_shared/perf_report.py:113-118`）。
5. **不展示 gate**：`run_demo` 把 totals 展平后连同 `per_endpoint` 与 `gate` 组成的 report 字典传给 `render_html`（`labs/perf-04-run/run_demo.py:83-92`）；虽然 report 里有 `gate` 键，但 `render_html` 函数签名只接一个参数、内部也没读它（`labs/_shared/perf_report.py:57-121`）；HTML 里看不到“通过/不通过”，只能看 summary.json 或命令行。这一点在“报告页能否当验收凭证”时要特别小心。
6. **安全与离线**：测试明确断言 HTML 里没有 `http://`/`https://`、没有 `<script>`（`labs/perf-05-report/test_report_html.py:25-30`），保证离线可看、不执行脚本。代价是不能有交互式排序或外部 CDN 图表。

真实报告 `perf-lab/out/report.html` 的页头与标题一致：总请求 86、失败 0、P95 14.0ms、RPS 8.9；表格里能看到 Aggregated 行。HTML 与 summary.json 来自同一次 `run_demo`，数字应当能互相对上；对不上时，先看是不是有人只重生成其中一个文件。

## 6. `run_demo` 的串联与退出码

按调用顺序：

| 步骤 | 代码 | 产出/副作用 |
| --- | --- | --- |
| 1 | `load_scenario(args.scenario)`（`labs/perf-04-run/run_demo.py:42`） | 读 YAML，解析失败抛异常 |
| 2 | 覆写 `users`、`duration_s`、`shape="constant"`（46） | 决定本次用几用户、几秒、什么形状 |
| 3 | `reset()` + `serve()`（48-49） | 清空被测服务状态，起本地 HTTP 服务 |
| 4 | `generate(scenario, locustfile)`（53） | 模板生成 Locustfile；场景非法在这里抛 `ScenarioError` |
| 5 | 拼命令、`subprocess.run`（55-71） | 跑 Locust，生成本次 CSV；返回码不检查 |
| 6 | 打印输出尾 12 行（72-73） | 排错时可能截掉早期错误 |
| 7 | 检查 `locust_stats.csv` 存在（75-78） | 不存在则打印并 **返回 2** |
| 8 | `parse_locust_stats_csv`（79） | 文件存在但结构不对会 `KeyError` |
| 9 | `summarize`（80） | totals + per_endpoint |
| 10 | `gate(summary["totals"], scenario["thresholds"])`（81-82） | gate 字典 |
| 11 | 写 `summary.json`、`report.html`（83-92） | 两个落盘产物 |
| 12 | 打印 `gate: {...}`，`return 0 if ok else 1`（93-95） | 进程退出码 |

退出码汇总：

| 退出码 | 触发条件 | 典型场景 | 证据 |
| --- | --- | --- | --- |
| `0` | gate `ok` 为真 | 全部阈值满足，且至少有 1 个请求 | `labs/perf-04-run/run_demo.py:95` |
| `1` | gate `ok` 为假 | p95/error_rate/min_rps 任一超限，或 0 请求 | `labs/perf-04-run/run_demo.py:95` |
| `2` | `locust_stats.csv` 不存在 | Locust 起不来、参数错、输出目录/前缀不对 | `labs/perf-04-run/run_demo.py:75-78` |

退出码之外的情况：

- scenario 非法：`load_scenario` 或 `generate` 抛 `ScenarioError`，`run_demo` 没有 try/except 包住，进程以 traceback 结束，退出码是 Python/Main 的异常码（通常 1，但**不是**由 `run_demo` 显式 `return 1` 的 gate fail）。脚本调用方如果只把非零当“门禁失败”，会把配置错误和指标不达标混为一谈。
- Locust 进程失败但旧 CSV 还在：`subprocess.run` 的返回码没被检查（`labs/perf-04-run/run_demo.py:71` 没接 `check=True`），第 75 行只看文件存在，于是会拿旧数据生成新报告并可能 `return 0`。这是最危险的一种“假通过”。
- 解析失败：CSV 缺列会抛 `KeyError`，不是 0/1/2。

所以合理的自动化消费方式不是“退出码 0 就放心”，而是：

1. 非 0 直接失败并保留 stdout/stderr；
2. 退出码 0 时再读 `summary.json`，确认 `gate.ok` 与 `generated_at` 是本次时间；
3. 想看数据来源可信度，检查 CSV 的 `Aggregated` 行与 totals 对账。

## 本章实操

以下命令都在仓库根 `E:\ailearning\shenle-ai-qa` 执行。

### 7.1 读出现有报告

```powershell
Get-Content perf-lab\out\summary.json -Raw
```

关键片段（真实文件 `perf-lab/out/summary.json`）：

```json
"generated_at": "2026-12-16T18:04:19+08:00",
"totals": {
  "requests": 86,
  "failures": 0,
  "error_rate": 0.0,
  "p95_ms": 14.0,
  "rps": 8.934
},
"gate": {
  "ok": true,
  "failures": []
}
```

### 7.2 真跑一次 smoke 并看退出码

```powershell
.\.venv\Scripts\python.exe labs\perf-04-run\run_demo.py --users 2 --duration 10
$LASTEXITCODE
```

通过的一轮（2026-12-16 18:12:07，输出目录为临时目录）：

```text
         Aggregated                   40     0(0.00%) |      3       2      17      3 |    3.98        0.00

gate: {"ok": true, "failures": []}
summary: ...\summary.json
0
```

`summary.json` 中 totals 为 `{"requests": 80, "failures": 0, "error_rate": 0.0, "p95_ms": 17.0, "rps": 7.96}`。Locust 屏幕上 Aggregated 是 40，而 summary 写 80，正好是“Aggregated 行又被算进 totals 一次”的证据：实际压了 40 个请求，汇总口径把 4 个接口行（合计 40）和 Aggregated（40）加在一起。

失败的一轮（18:11:37，同样参数）：

```text
gate: {"ok": false, "failures": ["error_rate 超过阈值: 0.051282 > 0.05"]}
1
```

对应的 `totals` 为 `{"requests": 78, "failures": 4, "error_rate": 0.051282, "p95_ms": 18.0, "rps": 7.969}`。失败那一轮的 Locust 输出里记录了 2 次 `GET order_detail: order_detail status=404`，即失败请求的名称是 `order_detail`、错误文本包含 `status=404`。这次失败不是容量问题：p95 只有 18ms、rps 正常，失败集中在 order_detail 的 404——即脚本数据/顺序问题。

### 7.3 单独验证 gate 的五个分支

如果只改阈值不改场景，可以用 Python 直接调用纯函数（不改任何文件）：

```powershell
.\.venv\Scripts\python.exe -c "from labs._shared.perf_report import gate; print(gate({'requests': 100, 'failures': 5, 'error_rate': 0.05, 'p95_ms': 300, 'rps': 10}, {'p95_ms': 300, 'error_rate': 0.05}))"
```

输出应为 `{'ok': True, 'failures': []}`：恰好等于阈值不失败。把 `error_rate` 改成 `0.051282` 就会得到唯一一条 `error_rate 超过阈值`；把 `requests` 改成 0 则得到 `没有请求样本，无法判定`，且不会继续检查另外两项。这些分支与 `labs/perf-04-run/test_run_gate.py:14-46` 的断言一一对应。

## 常见坑

1. **把 summary 的请求数当成真实并发请求数**。原因：`parse_locust_stats_csv` 只按 `Type == "Aggregated"` 过滤（`labs/_shared/perf_report.py:147`），而 Locust 汇总行的 `Type` 为空、`Name` 为 `Aggregated`，于是汇总行也被累加。证据：CSV Aggregated=43、summary requests=86。结果：requests 与 rps 翻倍，p95 取最大值不受影响（但可能把 Aggregated 的 p95 也算进候选）。读报告前先对账。
2. **认为 gate 会逐个接口判**。原因：`run_demo` 只把 `summary["totals"]` 交给 `gate`（`labs/perf-04-run/run_demo.py:81-82`）。某个接口错得厉害但被其他接口摊薄，整体错误率仍可能 ≤5%。要逐接口保护，得另写检查。
3. **认为 p95_ms 是全体请求的 p95**。原因：`summarize` 的 p95 是各接口 p95 的最大值（`labs/_shared/perf_report.py:17-18`）。它是“最慢接口的 p95”，不是“聚合样本的 p95”；两者在请求量分布不均时差别很大。
4. **把 HTML 报告当合规验收页**。原因：`render_html` 只渲染 totals/rows，不显示 gate（`labs/_shared/perf_report.py:57-121`）；`run_demo` 虽然把 gate 传了，但函数没用。验收要看 `summary.json` 或进程退出码。
5. **只看退出码 0 就认为本次运行有效**。原因：`run_demo` 不检查 Locust 返回码（`labs/perf-04-run/run_demo.py:71`），也不清理旧 CSV，只检查文件是否存在（第 75 行）。旧报告会在 Locust 失败时被当作本次结果重新汇总并可能返回 0。跑前清空输出目录或换新 `--out-dir`。
6. **用 `requests / 10` 复算 rps 与报告对不上**。原因：Locust 的 `Requests/s` 是按自身统计窗口算的，且 totals.rps 又叠加了 Aggregated 行；`elapsed_s` 固定 0.0 只是占位（`labs/_shared/perf_report.py:160`）。要复算先明确时间窗口，并先解决 Aggregated 重复问题。
7. **error_rate 写成百分数放进 thresholds**。原因：gate 里 `error_rate` 是 0-1 的比例，`0.05` 表示 5%（`labs/_shared/perf_report.py:44-47`）；写成 `5` 会导致几乎所有失败都“不超过 5”而误通过。
8. **0 请求时以为“阈值 300ms 很宽所以能过”**。原因：gate 在 `requests == 0` 时立刻判失败（`labs/_shared/perf_report.py:36-37`），因为没样本不能证明任何指标。0 请求通常意味着端口/登录/集合点/参数问题。
9. **把 `failures` 当成“脚本异常数”**。原因：`failures` 来自 Locust 的 Failure Count，只统计请求层面失败；脚本异常在 `_exceptions.csv`，当前解析链不读。排查脚本问题不能只看 summary。
10. **忘记 `--csv` 是前缀**。原因：Locust 以 `<prefix>_stats.csv` 命名输出，`run_demo` 找 `<out>/locust_stats.csv`（`labs/perf-04-run/run_demo.py:55-61`、`labs/perf-04-run/run_demo.py:75`）。手动跑时若 `--csv out/stats`，文件叫 `out/stats_stats.csv`，别按 `out/stats.csv` 找。

## 自测

1. `parse_locust_stats_csv` 返回的每行有哪些字段？哪个字段是代码里固定写死的？
2. Locust Aggregated 行的 Type 与 Name 各是什么？当前过滤条件为什么没拦住它？
3. `summarize` 的 `p95_ms` 是“全量合并分位”还是“接口 p95 最大值”？对报告有什么影响？
4. `gate` 的四个判定分支分别是什么？等于阈值时算通过还是失败？
5. `gate` 在什么情况下直接返回“没有请求样本，无法判定”？此时还会检查 p95 吗？
6. `run_demo` 的退出码 0、1、2 各在什么条件下出现？场景非法时返回 2 吗？
7. `to_summary_json` 生成哪些顶层键？`generated_at` 的格式是什么？
8. 真实文件里 Locust 的 Aggregated 请求数是 43，summary 的 totals.requests 是 86，差值从哪来？

## 附：自测答案

1. 八个字段：`name`、`requests`、`failures`、`p50_ms`、`p95_ms`、`p99_ms`、`rps`、`elapsed_s`（`labs/_shared/perf_report.py:149-160`）。`elapsed_s` 固定为 `0.0`，没有从 CSV 或运行时间推算（`labs/_shared/perf_report.py:160`）。
2. Type 是空字符串，Name 是 `Aggregated`（`perf-lab/out/locust_stats.csv:6`）。旧过滤 `raw.get("Type") == "Aggregated" or not raw.get("Name")` 两个条件都不满足，所以曾保留；现在改为同时判断 `Name == "Aggregated"` 与空字段（`labs/_shared/perf_report.py:147-150`）即可跳过它。
3. 是接口 p95 的最大值（`labs/_shared/perf_report.py:17-18`），不是把全部请求样本合并后重算分位。它适合当“最慢接口”的保守指标，但不等于整体分布 p95；分析时不要拿它跟“全量 p95”口径对比。
4. 四个分支：requests==0 直接失败；p95 > 阈值；error_rate > 阈值；可选的 min_rps 存在且 rps < 阈值（`labs/_shared/perf_report.py:36-54`）。等于阈值都算通过（只用严格 `>`/`<`）。
5. 当传入 summary 的 `requests` 为 0（或缺键，`.get("requests", 0)` 得 0）时立即返回（`labs/_shared/perf_report.py:36-37`），不会检查 p95/error_rate/rps。
6. 0：gate ok；1：gate 不 ok；2：`locust_stats.csv` 不存在（`labs/perf-04-run/run_demo.py:75-78`、`labs/perf-04-run/run_demo.py:95`）。场景非法不是返回 2：`load_scenario`/`generate` 抛 `ScenarioError` 且未被捕获，进程以异常结束。
7. 顶层六个键：`name`、`generated_at`、`totals`、`per_endpoint`、`thresholds`、`gate`（`labs/_shared/perf_report.py:126-135`）。`generated_at` 是本地时区 ISO 时间、精确到秒，如 `2026-12-16T18:04:19+08:00`。
8. 旧解析器把 4 个接口行（合计 43）和一个 Aggregated 行（43）都放进了 rows，`summarize` 对 rows 求和得到 86，requests 与 rps 翻倍；现在解析器会跳过 `Name == "Aggregated"`（`labs/_shared/perf_report.py:147-150`），`totals.requests` 等于逐接口之和不重复计入，回归见 `labs/perf-05-report/test_parse_csv.py`。

## 学生常问

**Q：为什么不用 Locust 的 Web UI 看结果，非要落 CSV？**

A：Web UI 适合交互式观察，但结果是“当时屏幕上的”，没法进版本库、没法在 CI 里比较两次运行、也没法让下游脚本消费。CSV 是稳定性边界：Locust 的输出契约明确（`_stats.csv`），`perf_report.py` 只解析这一个文件，所以报告生成可以离线、可复现。代价是 Web UI 里的实时曲线、并发阶段视图看不到；需要阶段数据时读 `_stats_history.csv`。

**Q：gate 通过就代表服务达到容量目标了吗？**

A：只代表这一次运行下，整体 p95、error_rate（以及可选的 min_rps）满足 scenario 里的阈值。它不证明并发下没有排队、不证明服务端资源够用、不证明长时间运行稳定。容量结论还需要多轮、不同并发梯度、以及服务端指标；gate 是最低门槛，不是性能证书。

**Q：`error_rate` 为什么用 0.05 而不是 5？**

A：代码里 `failures / requests` 算出来是比例（`labs/_shared/perf_report.py:21`），所以阈值也用比例；0.05 即 5%。写成 5 会让判定变成“错误率不超过 500%”，基本永远通过。报告里如果要显示百分数，展示层乘 100 即可，但 scenario 的 thresholds 和 gate 都用 0-1。

**Q：我手动跑 Locust 生成了 CSV，怎么让 `parse_locust_stats_csv` 读它？**

A：只要路径指向 `*_stats.csv`（Locust `--csv` 前缀加 `_stats.csv` 的那个文件）即可。函数本身不关心它从哪来，只要求表头含 Locust 的列名。如果你只有一个自己造的 CSV，只要包含 `Name`、`Request Count`、`Failure Count`、`50%`、`95%`、`99%`、`Requests/s`、`Type` 这些列，也能被解析；注意 `Type` 列用来过滤，缺失会让 `.get` 返回 None，Aggregated 行可能因此被保留。

**Q：为什么 `report.html` 里没有 gate 结果，是不是实现漏了？**

A：从调用看，`run_demo` 在传给 `render_html` 的 report 字典里带上了 `gate`（`labs/perf-04-run/run_demo.py:83-92`），但 `render_html` 只读 `requests`/`p95_ms`/`rps`/`per_endpoint` 等键（`labs/_shared/perf_report.py:57-121`），没有读 `gate`，所以判定结果在页面上被忽略了。可以理解为“报告只展示数字，判定在 summary.json 和退出码里”。要页面上展示通过与否，需要改 `render_html` 的读取逻辑与模板；本仓库当前没有做。

## 面试题

**Q：压测报告里 totals 的 p95 应该怎么算？取各接口 p95 最大值和合并原始样本再算分位有什么区别？**

A：严格做法是拿原始响应时间样本合并后重新求分位，或者至少按请求量做加权近似。当前实现是 `max(接口 p95)`（`labs/_shared/perf_report.py:17-18`），它衡量“最慢接口的 p95”，适合快速定位瓶颈接口，不适合描述“全部请求的 p95”。如果请求量集中在快接口、慢接口只有 2 个请求，那么 max 会显著高估整体 p95；反之如果每个接口都慢，max 会低估“整体分布的分位值”。报告要说明口径，不能混用。

**Q：`run_demo` 用退出码表达结果，这个设计有什么风险？怎么改进？**

A：风险有三类：配置错误（`ScenarioError`）没有映射到明确退出码，会和“指标不达标”混淆；Locust 进程失败但旧 CSV 存在时可能误报 0；解析异常不在退出码约定里。改进方向是：运行前清空/隔离输出目录；检查 Locust 返回码；把“无稳定样本/解析失败/配置错误”分别映射到不同非零码（例如 2 保留给无 CSV，3 给配置错误，4 给解析失败）；退出码 0 再配一份机器可读的 `gate` 结果，避免只看数字。当前代码没有做这些，所以消费方需要自行补检查。

**Q：`parse_locust_stats_csv` 为什么用 `int(float(...))`？有什么副作用？**

A：Locust 的 CSV 有些版本会把计数写成带小数点的浮点字符串（如 `14.0`），`int("14.0")` 会失败，所以先 `float` 再 `int`。副作用是极端大的计数可能超出 Python float 精确整数范围（超过 2^53），以及会静默截断非整数输入。压测计数在合理范围内时问题不大，但“接受任意输入”的函数最好用 `int(raw)` 失败后再走 `int(float())`，或者直接按 Locust 版本固定格式解析。

**Q：如果 gate 只在 totals 上做，你怎么发现“总错误率通过但某接口全挂”？**

A：必须看 `per_endpoint`（`labs/_shared/perf_report.py:28`）或 failures CSV。比如某个接口 requests=2、failures=2，而别的接口压了 1000 次，总错误率只有 0.2%，gate 仍可能通过。做法是增加逐接口门禁（例如任一接口 error_rate > 0.1 或失败数 > 0 就失败），或者在报告层加“错误率最高接口”的 Top N。面试时要能指出：整体指标会掩盖局部故障，容量达标不能只看 totals。

## 延伸知识

- `labs/perf-05-report/test_report_html.py:16-22` 用的是“生成 HTML 里包含请求数/90%/95%/labels”的断言，而不是截图比对。这类测试成本低、对样式改动不敏感，但也没验证视觉布局；如果要保证页面可用性，还需要手工打开或浏览器测试。
- `perf_report.py` 的四个函数都没有 I/O 依赖（除了 `parse_locust_stats_csv` 读文件），所以单元测试可以直接构造 dict 来测 gate 和 summarize（`labs/perf-04-run/test_run_gate.py:14-74`）。这是“把计算与运行分离”的好处：不用起 Locust 就能验证阈值逻辑。
- 当前仓库里没有 `sanitize_log_line` / `write_log` 这类日志脱敏或落盘函数（全局搜索不到），`labs/_shared/perf_runner.py` 只有 `load_locustfile`，`run_demo.py` 只负责编排流程并读 `locust_stats.csv`。所以 summary.json / report.html 里没有原始请求日志证据；要追错请求，得自己保存 `failures.csv` 或自行加日志，别假设报告带日志。
- `to_summary_json` 生成时重新调用 `gate`（`labs/_shared/perf_report.py:134`），如果调用方传入的 summary totals 与外面 gate 使用的 dict 不同（例如手工构造两个对象），两处结果会不一致。更稳的写法是传 gate 结果进去，或者统一只在一个地方算；当前实现依赖“同一份 totals 被调用两次”这一事实。
- Locust 的 `Requests/s` 在低样本、短时长下波动很大；10 秒 smoke 的 rps 只适合看数量级，不适合当容量结论。要做吞吐对比，至少固定时长、固定并发/阶段、清空被测服务状态，并保证输出目录每次独立。`run_demo` 只保证清空服务状态（`reset()`），不保证输出目录独立。
