---
title: shenle-locust-report
---

# shenle-locust-report

> 解析 Locust stats CSV 生成 summary.json（totals/per_endpoint/gate）与内联 HTML 报告，按 thresholds 给通过/不通过，只引用真实数字。Use when 用户说「汇总压测结果」「把 locust 结果生成本报告」「看 p95 和错误率」「生成 summary.json / report.html」。触发词：压测报告、summar…

正文 82 行，随包 references 1 个。

读完想直接用：[下载 zip（SKILL.md+references）](/skills/shenle-locust-report.zip)　·　看说明与评分：[Skills 手册 · shenle-locust-report](/kb/skills/shenle-locust-report)

---

# shenle-locust-report

## 触发词
- "汇总一下压测结果"
- "把 locust_stats.csv 变成报告"
- "看这次 p95 和错误率是多少"
- "生成 summary.json / report.html"
- "这次压测过没过"

## 它是什么

把 Locust `--csv` 产出的 `locust_stats.csv` 解析成逐接口行，`summarize` 算 totals（requests / failures / error_rate / p95_ms / rps），按 `thresholds` 跑 `gate`，产出：

- `summary.json`（`to_summary_json` 结构：name / totals / per_endpoint / thresholds / gate）
- `report.html`（内联 SVG + 表格，无外链、无 script，可直接放进静态站）

## 它不负责

- 不重新执行压测（执行交给 `shenle-locust-perf` 或 `run_demo.py`）。
- 不猜服务端原因：归因必须引用请求耗时、错误类型与并发阶段。
- 不在 `stats.csv` 缺行时造数据（缺列直接 KeyError，返回失败）。

## 输出契约

| 输出 | 必含字段 | 说明 |
| --- | --- | --- |
| `summary.json` | `totals.requests / failures / error_rate / p95_ms / rps`、`gate.ok`、`gate.failures[]` | `gate` 由 `thresholds` 评出 |
| `report.html` | 通过/失败徽章 + 逐接口表格 + SVG 柱图 | 不加载任何外部资源 |
| 控制台 | `gate` JSON + 最慢接口 | 用同一份数字 |

## 判定与选择

- `requests == 0`：直接判不通过，文案「没有请求样本，无法判定」，不要输出 0% 错误率当通过。
- 失败但有数据：先看 `gate.failures` 是哪条（p95 / error_rate / min_rps），再决定是否回生成阶段改脚本。
- 用户要对比两次：保留两次的 `summary.json`，比较 `totals.p95_ms` 与 `gate.ok`，不要用肉眼看 HTML。

## 执行顺序

1. 确认 `locust_stats.csv` 存在且是最新一次（文件 mtime、requests 数 &gt; 0）。
2. 跑汇总：`.venv/Scripts/python.exe .claude/skills/shenle-locust-report/scripts/summarize.py perf-lab/out/locust_stats.csv --out perf-lab/out`。
3. 把 `gate` 的 ok 与 failures 原文回给用户，列出最慢接口与错误率最高接口。
4. 要发布到站点时，把 `summary.json` 复制到 `site/public/perf-lab/summary.json`（见 `shenle-locust-perf`）。

## 反模式

- **NEVER** 把 `Aggregated` 行当接口行重复计数 —— 它是汇总行，解析时必须跳过。
- **NEVER** 用「大概」「左右」「差不多」描述 p95 —— 结论里的每个数都要能在 summary.json 找到。
- **NEVER** 只给通过率 —— p95、error_rate、rps 三项缺一不可。
- **NEVER** 把错误率算成「errors / requests」之外的口径 —— 口径不统一会跨次不可比。
- **NEVER** 统计文件缺失时用上次的 summary.json 充数 —— 必须按本次 CSV 生成。

## 失败处理（错误处理）

- 报错「stats csv not found」：回执行步骤，确认 `--csv` 前缀与输出目录；不猜路径。
- 报错「缺列 95%」：说明 CSV 不是 Locust `--csv` 产物（可能是旧版或手改文件），停下要正确文件。
- `gate.ok=false` 但数字合理：说明阈值未达成，是真实结论，不是脚本 bug。

## 示例

```bash
.venv/Scripts/python.exe .claude/skills/shenle-locust-report/scripts/summarize.py perf-lab/out/locust_stats.csv --out perf-lab/out --thresholds perf-lab/scenario.yaml
# {"ok": true, "gate": {"ok": false, "failures": ["p95_ms=420 超过阈值 300"]}, "totals": {...}}
```

## 一页速查

| 要做什么 | 命令 / 判断 |
| --- | --- |
| 生成报告 | `summarize.py &lt;locust_stats.csv&gt; --out &lt;dir&gt; [--thresholds scenario.yaml]` |
| 看是否通过 | `gate.ok` 与 `failures` |
| 0 请求 | 判不通过，不输出假通过 |
| 站点用 | 复制 `summary.json` 到 `site/public/perf-lab/` |

## 参考

- MANDATORY 先读 `references/summary-schema.md`（JSON 结构与 gate 语义）。
- 实现：`labs/_shared/perf_report.py`。

