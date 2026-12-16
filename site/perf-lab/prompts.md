---
title: 标准 Prompt 预览
---

# 标准 Prompt 预览

下面是两份可直接复制的标准 prompt 模板的当前内容（源码在 `perf-lab/prompts/`）。

## generate-locustfile.md

```markdown
---
variables: [scenario_json]
---
# 标准 Prompt：从 scenario.yaml 生成 Locustfile

你在为「性能压测实验室」生成一份可执行的 Locustfile。

## 你拿到的输入

下面是本次唯一事实来源（`scenario.yaml` 解析后的 JSON）。参数默认值只在这里，不要自己发明第二套：

```json
{{scenario_json}}
```

## 先核对，再生成

- 如果上面缺 `users` / `spawn_rate` / `duration_s` / `shape` / `think_time` / `accounts` / `thresholds` / `endpoints` 任一字段，**先问**，不要猜默认值。
- 账号明文只用于本地压测样例，生成代码里直接写 `ACCOUNTS` 列表；真实环境账号由调用方注入，不要写进仓库。

## 必须满足的 6 条

1. 用 `HttpUser` 子类（`from locust import HttpUser, between, task`），`wait_time = between(think_time[0], think_time[1])`。
2. 登录参数化：把 `accounts` 全部渲染成 `ACCOUNTS = [{...}, {...}, {...}]`，`on_start` 按 `user_count % len(ACCOUNTS)` 取一个账号登录，把 token 存到 `self.token`。
3. 每个 `endpoints` 项渲染一个 `@task(1)` 方法（`endpoints` 里含 `name` / `method` / `path`），不要合并成一个万能 task。
4. 流程顺序：`on_start` 登录 → 商品查询 → 下单 → 查订单，方法在类里的定义顺序保持这个顺序。
5. 集合点：Locust 没有内置集合点，用 `gevent.event.Event` 自实现 `_Rendezvous`，在 `on_start` 末尾等齐 `users` 个用户再发业务请求。
6. 梯度加压与 smoke：`class LoadTestShape(LoadTestShape)` 用阶段列表 `STAGES`（由 `shape` 派生）；模块顶部写 `SMOKE_SECONDS = 10`，执行流程先 10 秒 smoke 再放大。

## 输出契约（必须遵守）

- 输出文件名固定为 `locustfile.py`，只输出一个 ```python 代码块，内容就是完整 Locustfile（含 import），不要输出解释。
- 代码必须能 `compile()` 通过；只能用 `locust` 与标准库 + `gevent`。
- 不写真实域名/IP，默认走 `self.client` 的相对路径；Base URL 由执行参数 `--host` 传入。
- 如果 `endpoints` 里有 POST/PUT/DELETE，不要加幂等键以外的业务校验逻辑；压测数据在 `on_data` 或请求体里由 `product_id`/`qty` 表达即可。
- 输出之后由 `labs/_shared/perf_cli.py` 做静态校验（`compile` + 6 条约定 marker 检查）；校验不通过会退回模板渲染并标记 `fallback: true`。

```

## run-loadtest.md

```markdown
---
variables: [scenario_json, locustfile, summary_path]
---
# 标准 Prompt：执行一次性能压测并给出结论

你在为「性能压测实验室」执行一次压测。你拿到三样输入：场景、Locustfile、结果路径。

## 你拿到的输入

- 场景（`scenario.yaml` 解析后的 JSON）：

```json
{{scenario_json}}
```

- Locustfile 路径：`{{locustfile}}`
- 汇总结果将写到：`{{summary_path}}`

## 先核对，再执行

- 如果场景里缺 `users` / `spawn_rate` / `duration_s` / `shape` / `thresholds` 任一字段，**先问**，不要猜。
- 如果 Locustfile 不存在或 `compile()` 不通过，**停下报错**，不要自动换一个脚本假装跑过。
- 你只负责执行和解读，不改 Locustfile 里的业务断言；要改脚本，回到「生成」那一步。

## 执行顺序（先小后大，不可跳过）

1. **10 秒 smoke**：`python -m locust -f <locustfile> --headless --host <base_url> --csv <out>/smoke --only-summary`，确认 0 失败、能拿到 stats。
2. **正式压测**：按 `scenario.yaml` 的 `users` / `spawn_rate` / `duration_s` / `shape` 运行，输出 `--csv <out>/load`。
3. **汇总**：用 `labs/_shared/perf_report.py` 的 `parse_locust_stats_csv` → `summarize` → `gate` 生成 `summary.json`（结构见 `to_summary_json`）。
4. **结论**：只引用 `summary.json` 里的数字，逐条对照 `thresholds` 给通过/不通过，并指出最慢接口与错误率最高接口。

## 输出契约（必须遵守）

- 必须产出 `summary.json`（含 `totals` / `per_endpoint` / `gate`）；`gate.ok` 为 false 时列出未通过项。
- 结论里每个数字都要能在 `summary.json` 找到出处，不许估算或用「大概」「左右」。
- 不能只给一个通过率：必须给出 `p95_ms`、`error_rate`、`rps` 三项。
- 不要写「服务端一定慢」这类归因；归因要引用请求耗时、错误类型与并发阶段数据。
- 失败时先检查环境（端口、base_url、scenario 参数），确认环境没问题再怀疑脚本。

```
