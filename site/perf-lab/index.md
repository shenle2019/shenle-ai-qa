---
title: 性能压测实验室
---

# 性能压测实验室

用「scenario.yaml + Locustfile + 标准 prompt + 四个 skill」把性能压测做成一条可重复的流水线：先校验场景，再生成脚本，10 秒 smoke 后放大执行，最后用同一份 `summary.json` 给出门禁结论。

## 这套东西怎么串起来

```text
perf-lab/scenario.yaml
  → shenle-locust-scenario（校验九项契约）
  → shenle-locust-script（生成 locustfile.py，可 --llm，失败回退模板）
  → shenle-locust-perf（编排：smoke → 正式压测 → summary.json）
  → shenle-locust-report（gate + report.html）
```

## 八篇笔记

| 章 | 主题 | 一句话 |
| --- | --- | --- |
| [01](/perf-lab/ch01) | 标准 Prompt 契约 | 先把输入写死，模型才知道输出什么 |
| [02](/perf-lab/ch02) | scenario.yaml | 九项必填字段与三种形状 |
| [03](/perf-lab/ch03) | Locustfile 结构 | HttpUser、集合点、LoadTestShape |
| [04](/perf-lab/ch04) | 生成、校验与 smoke | 模板 vs LLM、fallback、先小后大 |
| [05](/perf-lab/ch05) | 执行与汇总 | CSV → summary.json → gate |
| [06](/perf-lab/ch06) | 瓶颈归因与 AI 边界 | p95/错误率/rps 三指标 |
| [07](/perf-lab/ch07) | 大模型性能 | TTFT、TPOT、TPS 与并发 |
| [08](/perf-lab/ch08) | 平台化 | 四个 skill 与静态站边界 |

## 一次真实结果

下面这份结果来自本机真跑的 Locust（2 用户、10 秒、mini_shop 本地服务），详情页见 [报告](/perf-lab/report)。

<PerfReport />

## 运行全部实验

```bash
cd /path/to/shenle-ai-qa
.venv/Scripts/python.exe -m pytest labs/perf-0* labs/perf-09-skills -q
```

## 边界

- 静态站只放 **结果**（`summary.json`）与讲解，不在浏览器里跑压测。
- 实验需要 `locust`（`requirements-perf.txt`），页面上的「在线运行」是 Pyodide 纯标准库，两者不是一回事。
- 详细设计与实现计划见仓库 `docs/plans/2026-12-16-perf-lab-design.md`。
