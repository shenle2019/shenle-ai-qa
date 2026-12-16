---
title: shenle-locust-scenario
---

# shenle-locust-scenario

> 校验并解释性能压测场景（scenario.yaml），把 users/spawn_rate/duration_s/shape/think_time/accounts/thresholds/endpoints 九项对齐再交给生成器。Use when 用户说「校验压测场景」「scenario.yaml 有没有填错」「这个压测场景参数合理吗」「准备跑 Locust 前检查场景」。触发词：scenari…

正文 84 行，随包 references 1 个。

读完想直接用：[下载 zip（SKILL.md+references）](/skills/shenle-locust-scenario.zip)　·　看说明与评分：[Skills 手册 · shenle-locust-scenario](/kb/skills/shenle-locust-scenario)

---

# shenle-locust-scenario

## 触发词
- "校验一下这个 scenario.yaml"
- "压测场景参数对不对"
- "准备跑 Locust 前帮我检查场景"
- "check_scenario 跑一下"

## 它是什么

把 `perf-lab/scenario.yaml` 当契约校验：九项必填字段、`shape` 只能是 `constant` / `step` / `spike`、阈值格式、endpoints 方法与路径、账号不重复。校验通过后输出 `shape_stages`（每段时长、用户数、spawn_rate），供执行器直接使用。

## 它不负责

- 不生成 Locustfile（交给 `shenle-locust-script`）。
- 不执行压测、不改 `scenario.yaml` 文件本身（只读校验并打印结论；缺字段直接报错，不替你猜默认值）。

## 九项必填契约

| 字段 | 类型 | 校验点 | 缺失后果 |
| --- | --- | --- | --- |
| `name` | string | 非空 | 报告无名字，无法归因 |
| `users` | int | ≥1 | 集合点人数无法对齐 |
| `spawn_rate` | int/float | ≥1 | 加压阶段凭空猜 |
| `duration_s` | int/float | ≥10（与 `SMOKE_SECONDS` 一致） | 压测时长不可判定 |
| `shape` | string | constant/step/spike | 梯度无法渲染 |
| `think_time` | list[2] | 两个数且 0≤a≤b | wait_time 写不出来 |
| `accounts` | list | ≥1 且不重复 | on_start 登录失败 |
| `thresholds` | dict | `p95_ms`/`error_rate` 为正数 | 门禁没有判定标准 |
| `endpoints` | list | 每项有 name/method/path | task 数对不上 |

## 执行顺序

1. 先读 `scenario.yaml` 原文（不要只看参数页截断的 JSON）。
2. 跑校验脚本：`.venv/Scripts/python.exe .claude/skills/shenle-locust-scenario/scripts/check_scenario.py perf-lab/scenario.yaml`。
3. 看返回的 JSON：`ok` 为 false 时按 `errors` 里的字段名逐条修；**不要**边跑边改脚本默认值。
4. `ok` 为 true 时把返回的 `stages`（constant 1 段 / step 4 段 / spike 3 段，每段是「时长 / users / spawn_rate」）念给用户确认，再进入生成步骤。

## 判定与选择

- 用户没给 `thresholds`：先问要什么口径（例如 `p95_ms=300, error_rate=0.05`），不要拿仓库样例顶替真实目标。
- `shape` 选哪个：只做基线用 `constant`；要看拐点用 `step`；要验证削峰用 `spike`。三项由用户业务目标决定，不由脚本猜。
- 账号多于 1 个：`accounts` 每项必须有 `username`/`password`，登录用户按 `user_count % len(ACCOUNTS)` 轮换。

## 反模式

- **NEVER** 在校验失败时改 `scenario.yaml` 后不重跑校验 —— 改了不验等于没改，后面生成的 Locustfile 会带着同一个错继续传播。
- **NEVER** 拿样例的 10 用户、5% 错误率当生产阈值 —— 阈值要由业务可接受口径决定，套样例会在 report 阶段给假通过。
- **NEVER** 把明文账号写进脚本或日志 —— 账号只从 scenario 读取，写进仓库就是泄漏。
- **NEVER** 在校验通过前生成 Locustfile —— 缺字段时生成器会退回模板，产出看起来能跑、其实不是本次场景的脚本。
- **NEVER** 用 `split(':')` 手解析 YAML —— 引号、数组、嵌套都会错，统一走 `scripts` 里的 YAML 读取。

## 失败处理

- 报错「scenario 文件不存在」：先确认 CWD 与路径，相对路径按 `perf-lab/scenario.yaml` 解析；仍不存在就停下问用户，不要新建空文件。
- 报错「thresholds 缺 key」：列出缺的 key 和正确示例，让用户补，不自动填默认值。
- `shape_stages` 报 `step` 末段不是 `users`：说明 `users` 小于 4（分段退化），提示把 `users` 调到 ≥4 或改 `constant`。

## 示例

```bash
.venv/Scripts/python.exe .claude/skills/shenle-locust-scenario/scripts/check_scenario.py perf-lab/scenario.yaml
# {"ok": true, "errors": [], "stages": [[2.5, 2, 2], [2.5, 5, 2], [2.5, 8, 2], [2.5, 10, 2]]}
```

## 一页速查

| 要做什么 | 命令 / 判断 |
| --- | --- |
| 校验默认场景 | `check_scenario.py perf-lab/scenario.yaml` |
| 看某字段是否必填 | 九项契约表 |
| 缺字段怎么办 | 先问用户，不猜 |
| 校验通过后 | 把 `stages` 念给用户，进入生成 |
| 校验失败 | 按 `errors` 字段名修，修完重跑 |

## 参考

- MANDATORY 先读 `references/fields.md`（九字段 JSON Schema 与错误信息对照）。
- 实现：`labs/_shared/perf_scenario.py`。

