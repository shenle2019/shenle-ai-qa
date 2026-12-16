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
