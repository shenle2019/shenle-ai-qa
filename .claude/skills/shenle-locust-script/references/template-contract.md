# 模板占位与校验 marker 对照

## 占位符

`perf-lab/prompts/generate-locustfile.md` 只用 `{{scenario_json}}` 一个占位符，由 `build_llm_prompt()` 用 `json.dumps(scenario)` 替换。

## 静态校验 marker

| marker | 为什么必要 |
| --- | --- |
| `HttpUser` | 必须继承 Locust 用户类 |
| `wait_time` | 没有思考时间会把服务端打满，压的不是业务 |
| `ACCOUNTS` | 登录参数化，与场景账号表一致 |
| `_Rendezvous` | 集合点，保证同时到达 |
| `LoadTestShape` | 梯度加压由形状控制 |
| `SMOKE_SECONDS = 10` | 先小后大，执行阶段读它 |
| `@task(` 计数 | ≥ 业务 endpoint 数，防止合并成万能 task |

## 回退规则

- LLM 不可用（无 key / 超时 / 401 / 返回非代码） → `source: template`, `fallback: true`。
- LLM 输出 `compile()` 失败或 marker 缺失 → 同上，并在 `problems` 里列缺失项。
- 模板渲染本身不会失败；若失败说明场景字段不合法（先修场景）。
