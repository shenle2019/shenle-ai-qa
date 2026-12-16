"""把 /perf-lab/ 接进站点：生成 8 个章节页 + index/report/prompts，改 nav/sidebar，复制 summary.json。"""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
PERF = SITE / "perf-lab"
PERF.mkdir(parents=True, exist_ok=True)

CHAPTERS = [
    ("ch01", "01 标准 Prompt 契约", "prompt-contract", "先说清输入，再让模型写压测脚本"),
    ("ch02", "02 scenario.yaml 九项契约", "scenario-yaml", "九项必填字段与 constant/step/spike 三种形状"),
    ("ch03", "03 Locustfile 结构", "locustfile-structure", "HttpUser、集合点与梯度形状"),
    ("ch04", "04 生成、静态校验与 10 秒 smoke", "generate-validate-smoke", "模板确定性、LLM 回退与先小后大"),
    ("ch05", "05 执行与汇总", "execute-report", "从 locust_stats.csv 到 summary.json"),
    ("ch06", "06 瓶颈归因与 AI 的边界", "bottleneck-ai-boundary", "三指标定位与 AI 能/不能做的事"),
    ("ch07", "07 大模型性能：TTFT、TPOT、TPS 与并发", "llm-perf", "流式响应的三个指标与并发"),
    ("ch08", "08 平台化：四个 skill 与静态站边界", "platformization", "技能编排与页面边界"),
]

for page, title, slug, summary in CHAPTERS:
    text = (
        f"---\ntitle: {title}\n---\n\n"
        f"> {summary}\n\n"
        f"<!--@include: ../../notes/perf-lab/{slug}.md-->\n"
    )
    (PERF / f"{page}.md").write_text(text, encoding="utf-8")

index = """---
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
"""
(PERF / "index.md").write_text(index, encoding="utf-8")

report = """---
title: 执行报告
---

# 执行报告

本页从 `site/public/perf-lab/summary.json` 读取一份真实 Locust 执行结果，画出门禁结论与逐接口对比。

<PerfReport />

## 怎么再生成一份

```bash
cd /path/to/shenle-ai-qa
.venv/Scripts/python.exe labs/perf-04-run/run_demo.py --users 2 --duration 10
copy perf-lab\\out\\summary.json site\\public\\perf-lab\\summary.json
```

## 字段说明

- `totals`：requests / failures / error_rate / p95_ms / rps
- `per_endpoint`：每个接口的 p50/p95/p99 与 RPS
- `gate`：`ok` 与 `failures`，失败项逐条列出未达到的阈值
"""
(PERF / "report.md").write_text(report, encoding="utf-8")

prompts_parts = ["---\ntitle: 标准 Prompt 预览\n---\n\n# 标准 Prompt 预览\n\n下面是两份可直接复制的标准 prompt 模板的当前内容（源码在 `perf-lab/prompts/`）。\n"]
for p in ["generate-locustfile.md", "run-loadtest.md"]:
    body = (ROOT / "perf-lab" / "prompts" / p).read_text(encoding="utf-8")
    prompts_parts.append(f"\n## {p}\n\n```markdown\n{body}\n```\n")
(PERF / "prompts.md").write_text("".join(prompts_parts), encoding="utf-8")

# 复制 summary.json
out = ROOT / "perf-lab" / "out" / "summary.json"
if out.exists():
    dest = SITE / "public" / "perf-lab"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(out, dest / "summary.json")
    print("copied summary.json")

# 改 config：nav + sidebar
cfg_path = SITE / ".vitepress" / "config.mts"
cfg = cfg_path.read_text(encoding="utf-8")
if "'/perf-lab/'" not in cfg:
    nav_old = "      { text: 'MySQL 45 讲', link: '/mysql/' },\n"
    nav_new = nav_old + "      { text: '性能压测实验室', link: '/perf-lab/' },\n"
    assert nav_old in cfg
    cfg = cfg.replace(nav_old, nav_new, 1)

    sidebar_block = """      '/perf-lab/': [
        {
          text: '性能压测实验室',
          items: [
            { text: '索引与导览', link: '/perf-lab/' },
            { text: '01 标准 Prompt 契约', link: '/perf-lab/ch01' },
            { text: '02 scenario.yaml', link: '/perf-lab/ch02' },
            { text: '03 Locustfile 结构', link: '/perf-lab/ch03' },
            { text: '04 生成、校验与 smoke', link: '/perf-lab/ch04' },
            { text: '05 执行与汇总', link: '/perf-lab/ch05' },
            { text: '06 瓶颈归因与 AI 边界', link: '/perf-lab/ch06' },
            { text: '07 大模型性能', link: '/perf-lab/ch07' },
            { text: '08 平台化', link: '/perf-lab/ch08' },
            { text: '执行报告', link: '/perf-lab/report' },
            { text: 'Prompt 预览', link: '/perf-lab/prompts' },
          ]
        },
        {
          text: '延伸阅读',
          items: [
            { text: '性能测试（ch32-ch39）', link: '/chapters/ch32' },
            { text: '实操总览', link: '/labs/' },
          ]
        }
      ],
"""
    anchor = "      '/mysql/': ["
    assert anchor in cfg
    cfg = cfg.replace(anchor, sidebar_block + anchor, 1)
    cfg_path.write_text(cfg, encoding="utf-8")
    print("config updated")
else:
    print("config already has /perf-lab/")

print("site pages:", sorted(p.name for p in PERF.glob("*.md")))
