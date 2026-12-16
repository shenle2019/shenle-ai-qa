---
title: 执行报告
---

# 执行报告

本页从 `site/public/perf-lab/summary.json` 读取一份真实 Locust 执行结果，画出门禁结论与逐接口对比。

<PerfReport />

## 怎么再生成一份

```bash
cd /path/to/shenle-ai-qa
.venv/Scripts/python.exe labs/perf-04-run/run_demo.py --users 2 --duration 10
copy perf-lab\out\summary.json site\public\perf-lab\summary.json
```

## 字段说明

- `totals`：requests / failures / error_rate / p95_ms / rps
- `per_endpoint`：每个接口的 p50/p95/p99 与 RPS
- `gate`：`ok` 与 `failures`，失败项逐条列出未达到的阈值
