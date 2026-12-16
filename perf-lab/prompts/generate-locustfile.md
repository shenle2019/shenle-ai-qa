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
