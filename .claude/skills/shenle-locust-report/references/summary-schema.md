# summary.json 结构与 gate 语义

## 顶层

| 字段 | 含义 |
| --- | --- |
| `name` | 场景名 |
| `generated_at` | ISO 时间 |
| `totals` | 请求数、失败数、错误率、最大 p95、总 rps |
| `per_endpoint` | 每接口：name/requests/failures/p50_ms/p95_ms/p99_ms/rps |
| `thresholds` | 阈值配置 |
| `gate` | `{ok: bool, failures: [str]}` |

## gate 规则（`perf_report.gate`）

- `p95_ms > thresholds["p95_ms"]` → 失败项 `p95_ms=... 超过阈值 ...`
- `error_rate > thresholds["error_rate"]` → 失败项
- `rps < thresholds["min_rps"]`（如配置了 min_rps）→ 失败项
- `requests == 0` 或缺字段 → 失败项 `没有请求样本，无法判定`
