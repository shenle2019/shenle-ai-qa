# AI + Skills + Locust 性能压测实验室 — 设计（已确认）

日期：2026-12-16　来源：`/grill-me` 三轮问答，全部按推荐锁定（Q1–Q20）。

## 定位

- 新增独立顶级栏目 `/perf-lab/`，导航名「性能压测实验室」，不占 1–64 章号。
- 不重复第五阶段（ch32–ch39 性能测试）；只在 ch32–ch39 加指路链接，新模块只写增量：Locust + AI + Skills。
- 首页加一个入口；栏目索引页给「参考来源」。

## 内容结构

| 种类 | 数量 | 落点 |
| --- | --- | --- |
| 笔记 | 8 篇（每篇 ≥400 行，六段结构） | `notes/perf-lab/*.md` |
| 实验 | 6 个（各 8–15 条测试） | `labs/perf-01-mini-shop` … `labs/perf-06-llm-stream` |
| 技能 | 4 个（≥108 分） | `.claude/skills/shenle-locust-{scenario,script,report,perf}` |
| 标准 prompt | 2 份模板 | `perf-lab/prompts/generate-locustfile.md`、`run-loadtest.md` |
| 可视化页 | 1 页 | `site/perf-lab/report.md` + `PerfReport.vue` 读 `site/public/perf-lab/summary.json` |
| 依赖 | `locust==2.48.0` | `requirements-perf.txt`（缺库自动 skip） |

## 8 篇笔记（ slugs ）

1. `prompt-contract.md` 为什么 AI 写压测脚本要先有契约（标准 prompt 字段清单、缺失必须问）
2. `scenario-yaml.md` `scenario.yaml` 唯一事实来源（users / spawn_rate / duration / shape / think_time / 阈值）
3. `locustfile-structure.md` Locustfile 标准结构（HttpUser / TaskSet / 权重 / tag / 自定义 shape）
4. `generate-validate-smoke.md` 生成 → 静态校验 → 1 并发 smoke → 小流量 → 放大
5. `execute-report.md` 执行与报告（stats/history/failures 的 CSV、HTML、summary.json、阈值门禁）
6. `bottleneck-ai-boundary.md` 瓶颈定位与 AI 归因边界（stats 实测为事实，LLM 只提假设）
7. `llm-perf.md` LLM 接口压测：TTFT / TPS（mock 流式服务）
8. `platformization.md` skill 编排与流水线

## 6 个实验

`labs/perf-01-mini-shop`（纯标准库小系统：登录/下单/查询，带慢 SQL、连接池、限流三个瓶颈开关）、
`labs/perf-02-scenario`（yaml 校验 + LoadTestShape 生成）、
`labs/perf-03-locustfile`（标准模板 + 离线静态自检）、
`labs/perf-04-run`（headless 执行 + 阈值门禁 + 落盘）、
`labs/perf-05-report`（summary.json → 静态 HTML）、
`labs/perf-06-llm-stream`（mock 流式 LLM，TTFT/TPS）。

共享模块放 `labs/_shared/`：`mini_shop.py`、`perf_scenario.py`、`perf_report.py`、`llm_stream.py`。

## 视频约定（Q19 已锁定写进标准模板与输出契约）

`HttpUser`、`wait_time`、登录参数化（3 组账号）、每接口一个 task、按流程顺序、集合点 + 梯度加压 + 10 秒 smoke。
集合点不是 Locust 内置原语，用 gevent 自实现，并在笔记里说明局限。

## 边界与纪律

- 站点静态，**不承诺在线压测**；Locust 只在仓库本地真跑，浏览器只展示静态结果。
- `--llm` CLI 走 OpenAI 兼容接口（环境变量 `PERF_LLM_API_KEY` 等）；无 key 自动降级为按 scenario.yaml 确定性渲染模板（Q18）。
- prompt 只用占位符，不重复定义默认值；参数默认值只在 scenario.yaml。
- 两批提交：先笔记 + 脚本 + skills，后执行 + 可视化 + 站点接线。
- 收尾同步平台 `ai-qa-lab` skill_docs（技能数 22→26）。
- 参考来源统一放 `/perf-lab/` 栏目索引页；笔记正文不出现机构/UP 名（Q20）。

## 参考来源

- B 站视频 BV1Aw1Ez9EV8（p2「AI 一键生成性能压测脚本和参数配置」，UP 阿里软件测试工程师，2026-11-26；ASR 转写内容见本轮侦察）。
- TesterHome《AI提效：编写性能测试的skills实战》 https://testerhome.com/articles/43844
- Locust 官方文档：https://docs.locust.io/en/stable/ （2.48），`llms.txt` https://docs.locust.io/en/stable/llms.txt
