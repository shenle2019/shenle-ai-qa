---
title: shenle-locust-perf
---

# shenle-locust-perf

> 性能压测编排：先校验 scenario.yaml，再生成 locustfile.py，10 秒 smoke 后按形状放大执行，最后汇总 summary.json 与 gate。Use when 用户说「跑一次性能压测」「从场景到报告一条龙」「按 step 形状压测」「run_demo.py」「shenle-locust-perf」。触发词：性能压测编排、跑压测、一条龙压测、run_demo。

正文 94 行，随包 references 1 个。

读完想直接用：[下载 zip（SKILL.md+references）](/skills/shenle-locust-perf.zip)　·　看说明与评分：[Skills 手册 · shenle-locust-perf](/kb/skills/shenle-locust-perf)

---

# shenle-locust-perf

## 触发词
- "跑一次性能压测"
- "从 scenario.yaml 到报告一条龙"
- "按 step 形状压测 mini-shop"
- "run_demo.py 跑一下"
- "生成脚本、跑压测、出报告"

## 它是什么

把前三个技能串成一条可重复的流水线：

```
scenario.yaml → 校验 → locustfile.py → 10s smoke → 正式压测 → summary.json → gate → report.html
```

每一步都有命令与验收点，任何一步失败就停下回报，不跳过、不编结果。

## 它不负责

- 不在静态站点上跑压测：GitHub Pages 只放结果 `summary.json` 与讲解，真跑在本机/CI（见 `docs/plans/2026-12-16-perf-lab-design.md`）。
- 不自动扩大小路：`users` / `duration_s` 放大前先问用户或确认场景里的数字。
- 不承诺复现某个外部视频的具体步数；任务里提到的「四个 skill 各自可复用」由四个技能各自负责，本技能只做编排。

## 四步与验收点

| 步 | 命令 | 验收 |
| --- | --- | --- |
| 1 校验 | `check_scenario.py perf-lab/scenario.yaml` | `ok: true` |
| 2 生成 | `gen_locustfile.py perf-lab/scenario.yaml perf-lab/locustfile.py` | `locustfile.py` 存在且 `validate-only` 0 问题 |
| 3 执行 | `run_demo.py --users 2 --duration 10`（或 `run_all.py`） | `gate.ok` 可见、`summary.json` 落盘 |
| 4 汇总 | `summarize.py perf-lab/out/locust_stats.csv --out perf-lab/out --thresholds perf-lab/scenario.yaml` | `totals` 三项（p95/error_rate/rps） |

## 执行顺序

1. **先校验**场景（`shenle-locust-scenario`），失败就停——缺字段时模板会按默认值生成，能跑但测的不是本次目标。
2. **再生成**（`shenle-locust-script`），看返回 `source` / `fallback`，`fallback: true` 要在结论里写明。
3. **先 10 秒 smoke** 再放大：smoke 期间 `failures` 必须为 0 才允许进入正式压测；smoke 都失败说明环境或脚本不对，放大只会放大错误。
4. **正式执行**用 `--headless`，`--host` 只从命令行传，不写进 locustfile。
5. **汇总**（`shenle-locust-report`）：输出 `summary.json` 与 `gate`，把未通过项原样列出。
6. 要发布到站点：把 `summary.json` 复制到 `site/public/perf-lab/summary.json`，`report.html` 可选。

## 判定与选择

- 只有 `scenario.yaml` 时：默认 `constant` + 10 秒；用户要梯度就按 `shape` 字段执行，不要自己发明第四种形状。
- smoke 0 失败、正式压测有失败：先看 `gate.failures` 与 `per_endpoint`，区分「阈值目标没达到」与「脚本/环境错」。
- 用户只要报告不要执行：直接跳到第 4 步的 `summarize.py`，用已有 CSV。
- 用户要 AI 生成脚本：第 2 步加 `--llm`，其余不变。

## 反模式

- **NEVER** 跳过 smoke 直接跑正式压测 —— 错配置在大并发下 10 分钟也看不出来，先小后大是唯一能止损的顺序。
- **NEVER** 把 `--host` 写死在 locustfile 里 —— 换环境就要改代码，且容易把真实域名带进仓库。
- **NEVER** 用 `gate.ok=false` 的结论说「压测通过」 —— 门禁没过就是没过，要说清是哪一项没过。
- **NEVER** 在 smoke 失败时继续放大用户数 —— 会放大错误并把环境问题误判成性能瓶颈。
- **NEVER** 把 summary.json 手改为「好看的数字」 —— 报告要能追溯到 CSV 与本次执行。

## 失败处理

- 场景校验失败：停下修 `scenario.yaml`（九项必填）。
- 生成回退模板：保留产物，报告注明 `fallback: true`。
- `locust` 启动报端口占用：换 `--host` 或等待旧进程退出，不要重复启动多个 locust。
- 执行后 `stats.csv` 不存在：检查 `--csv` 前缀与 cwd；不要编造 summary。
- 报告缺 `p95_ms`：检查 CSV 是否来自 Locust `--csv`。

## 示例

```bash
# 一条命令跑完整条流水线（默认 mini_shop，2 用户 10 秒）
.venv/Scripts/python.exe .claude/skills/shenle-locust-perf/scripts/run_all.py --users 2 --duration 10
# gate: {"ok": true, "failures": []}
# summary: perf-lab/out/summary.json
```

## 一页速查

| 要做什么 | 命令 |
| --- | --- |
| 全流程 | `run_all.py --users 2 --duration 10` |
| 只生成 | `gen_locustfile.py scenario.yaml locustfile.py [--llm]` |
| 只汇总 | `summarize.py locust_stats.csv --out out --thresholds scenario.yaml` |
| 看结论 | `summary.json` 的 `gate.ok` / `failures` |
| 发布站点 | 复制 `summary.json` 到 `site/public/perf-lab/` |

## 参考

- MANDATORY 先读 `references/workflow.md`（四步命令、退出码、产出文件对照）。
- 实现：`labs/perf-04-run/run_demo.py`、`labs/_shared/perf_report.py`。

