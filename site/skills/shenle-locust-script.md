---
title: shenle-locust-script
---

# shenle-locust-script

> 把 scenario.yaml 生成可执行的 locustfile.py 并做静态校验（compile+6 条约定 marker），可选 --llm 走大模型、失败自动回退模板。Use when 用户说「生成 Locust 脚本」「把场景变成 locustfile」「AI 生成压测脚本」「gen locustfile」。触发词：locustfile、生成压测脚本、gen_locustfile、v…

正文 82 行，随包 references 1 个。

读完想直接用：[下载 zip（SKILL.md+references）](/skills/shenle-locust-script.zip)　·　看说明与评分：[Skills 手册 · shenle-locust-script](/kb/skills/shenle-locust-script)

---

# shenle-locust-script

## 触发词
- "生成 locustfile"
- "把 scenario.yaml 变成压测脚本"
- "AI 生成压测脚本"
- "检查一下生成的 locustfile 合不合格"

## 它是什么

按 `perf-lab/prompts/generate-locustfile.md` 把场景渲染成 `locustfile.py`，并且**静态校验**：能 `compile()`、含 `HttpUser` / `wait_time` / `ACCOUNTS` / `_Rendezvous` / `LoadTestShape` / `SMOKE_SECONDS = 10`，`@task(` 数量不少于业务 endpoint 数。默认走确定性模板；加 `--llm` 时调大模型生成，失败或不合契约自动回退模板并在结果里标 `fallback: true`。

## 它不负责

- 不校验场景字段（先跑 `shenle-locust-scenario` 的 `check_scenario.py`）。
- 不执行压测、不改 `scenario.yaml`。
- 不保证大模型输出 100% 符合业务语义，只保证契约 marker 与 `compile()`。

## 6 条约定（缺一条判失败）

| # | 约定 | 校验方式 |
| --- | --- | --- |
| 1 | `HttpUser` 子类 + `wait_time = between(...)` | 源码 marker |
| 2 | 登录参数化 `ACCOUNTS` | 源码 marker + 账号名 |
| 3 | 每接口一个 `@task(1)` | 计数 ≥ endpoint 数 |
| 4 | 顺序：登录→商品→下单→查订单 | 看方法定义顺序 |
| 5 | 集合点 `_Rendezvous`（gevent Event） | 源码 marker |
| 6 | `LoadTestShape` 梯度 + `SMOKE_SECONDS = 10` | 源码 marker |

## 执行顺序

1. 先跑场景校验：`check_scenario.py perf-lab/scenario.yaml`（失败就先修场景，别往下走）。
2. 生成：`.venv/Scripts/python.exe .claude/skills/shenle-locust-script/scripts/gen_locustfile.py perf-lab/scenario.yaml perf-lab/locustfile.py`。
3. 读返回 JSON：`fallback: true` 表示 LLM 不可用或不达标、已回退模板——要在结论里写明，不要假装是 AI 生成的。
4. 再跑 `validate` 子命令确认 0 问题；把 `source`（llm/template）、文件路径、是否 fallback 报给用户。

## 判定与选择

- 没有 `PERF_LLM_API_KEY`：直接用模板，不要重试 LLM 三遍浪费时间。
- 用户明确要"AI 生成"：加 `--llm`，并在输出里注明来源；它失败回退模板不算失败，算保护。
- 生成的脚本里出现真实 IP/域名：拒绝并回模板（`--host` 由执行参数传入）。

## 反模式

- **NEVER** 跳过场景校验直接生成 —— 场景缺字段时模板会按默认值渲染，脚本能跑但不是本次的目标。
- **NEVER** 把 `fallback: true` 说成"AI 已生成" —— 用户有权知道交付物来自模板还是模型。
- **NEVER** 手改生成的 `locustfile.py` 后不重跑 `validate` —— 改完不验，执行失败会把原因误判成服务端。
- **NEVER** 把真实域名/凭据写进模板或 Locustfile —— 脚本进仓库会随 PR 泄漏；凭据从环境变量注入。
- **NEVER** 用 `--llm` 生成后不看 `compile` 结果 —— LLM 输出代码块可能不完整，必须先过校验。

## 失败处理

- 输出「compile 失败」：看 `validate_locust_source` 返回的问题列表，返回模板重新生成，不手工猜。
- 输出「@task 数量不足」：检查 `endpoints` 是否被 LLM 合并成一个任务；重新生成并要求每个 endpoint 一个 task。
- 报错 LLM 超时/401：提示检查 `PERF_LLM_API_KEY`，自动回退模板并保留 `fallback: true`。
- 生成的脚本跑 `locust --headless` 报形状错误：回到场景校验检查 `shape` 与 `duration_s`。

## 示例

```bash
.venv/Scripts/python.exe .claude/skills/shenle-locust-script/scripts/gen_locustfile.py perf-lab/scenario.yaml perf-lab/locustfile.py --llm
# {"ok": true, "source": "template", "fallback": true, "problems": [], "path": "perf-lab/locustfile.py"}
```

## 一页速查

| 要做什么 | 命令 / 判断 |
| --- | --- |
| 模板生成 | `gen_locustfile.py scenario.yaml locustfile.py` |
| AI 生成 | 加 `--llm`，看 `fallback` 字段 |
| 只校验 | `gen_locustfile.py scenario.yaml locustfile.py --validate-only` |
| 失败怎么办 | 看 `problems`，回模板，不手改猜 |

## 参考

- MANDATORY 先读 `references/template-contract.md`（模板占位与校验 marker 对照）。
- 实现：`labs/_shared/perf_cli.py`、`labs/_shared/perf_scenario.py`。

