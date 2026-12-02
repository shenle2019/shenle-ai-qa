---
title: shenle-platform-kit
---

# shenle-platform-kit

> 用一套纯标准库的参考实现造 AI 测试平台：配置分层与脱敏、OpenAPI 资产校验、用例执行器、异步计划队列、报告与门槛。使用场景：需要把"平台怎么造"讲清楚或搭一个能跑的最小平台时用；当用户说「配置怎么分层」「接口资产怎么校验」「执行器怎么写」「计划队列怎么防重复提交」「报告门槛怎么卡」时触发。产物是 platform_kit 六个模块（store/config/assets/executo…

正文 101 行，随包 references 1 个。

读完想直接用：[下载 zip（SKILL.md+references）](/skills/shenle-platform-kit.zip)　·　看说明与评分：[Skills 手册 · shenle-platform-kit](/kb/skills/shenle-platform-kit)

---

# shenle-platform-kit

把「测试平台」拆成六个能单独替换的零件。每个零件都有一份可运行的参考实现，
在 `labs/_shared/platform_kit/`；六章正文（ch40–ch45）讲的都是它们的取舍。

## 执行顺序

先定数据形状，再写行为——顺序反了会反复返工：

1. **`store.py` 建表**：`projects / endpoints / cases / plans / executions / results / config_snapshots / audit_logs`。
   执行表必须有 `(plan_id, idem_key)` 唯一索引，否则后面「重复提交」这件事没法防。
2. **`config.py` 分层**：`common`（顶层）→ `envs.&lt;name&gt;` 覆盖 → `${VAR}` 展开 → 脱敏。
   默认环境启动时严格展开，其它环境懒展开。
3. **`assets.py` 校验**：OpenAPI 3.x → `Endpoint` 列表 → 六条规则 → `gate()` 决定能不能入库。
4. **`executor.py` 执行**：`Context`（用例 → 环境 → 全局）三级取变量，`render` 渲染 `&#123;&#123;var}}`，
   断言走 `Assertion(target, op, path, expect)`。
5. **`plans.py` 调度**：`submit()` 幂等入队 → `Dispatcher` 消费 → `transition()` 单向状态机。
6. **`report.py` 收口**：`Outcome` 汇总 → 三种格式 → `gate(rules)` 出门槛 → `compare/flaky` 做回归。

跑一遍端到端：`python labs/_shared/platform_kit/_smoke_e2e.py`。
单元测试：`pytest labs/ch40-45-e2e labs/_shared/platform_kit -q`。

## 判断与选择

| 遇到这件事 | 选哪个 | 为什么 |
| --- | --- | --- |
| 配置里有密钥 | 快照只存 `masked()` | 快照要进库、要进报告，明文一旦落盘就删不干净 |
| 多环境，本地没配 CI 的 token | 默认环境严格、其它懒展开 | 否则本地启动就因为别人的环境失败 |
| 接口文档要入库 | 先 `validate()` 再 `gate()` | 校验只诊断，门槛才是闸门；两者分开才能做「只警告」的灰度 |
| 同一份 spec 导入两次 | 主键 `ep-{project}-{key}` + fingerprint 比对 | 只按 fingerprint 做主键会让第二个项目撞键 |
| 断言写法 | 结构化 `Assertion` 优先，字符串 DSL 只做糖 | DSL 的 `&gt;=` 和 `&gt;` 边界最容易出错 |
| 计划要并发 | `Dispatcher(workers=N)`；教学/测试用 `run_pending()` | 线程 + sqlite 的可见性会污染断言 |
| 报告要不要卡失败 | `GateRule("failed", "&lt;=", 0, "block")` | 「跑完再说」等于没有门槛 |

## 反模式

- **NEVER** 把 `${VAR}` 展开放在 import 时做——因为模块一导入就要求所有环境齐备，测试没法只测一个环境。
- **NEVER** 用 `bool(返回值)` 判断用例成败——因为 `CaseResult(ok=False)` 也是真值，要读 `.ok`。
- **NEVER** 在执行线程里 `close()` 共享连接——因为别的 worker 还在用，会出现 `Cannot operate on a closed database`。
- **NEVER** 让 `audit()` 自己开事务——因为它在 `with store.tx()` 里会提前提交外层写入。
- **NEVER** 把渲染失败当成用例失败——因为「变量没绑」是配置错，退出码要分开（`2` 而不是 `1`）。

## 失败兜底

- 配置缺键：`ConfigError("envs.local 缺少必填项：base_url")`，进程退出码 `2`，不打印堆栈。
- 变量没绑：`RenderError("变量未绑定：&#123;&#123;token}}")`，带上当前作用域（用例/环境/全局）。
- 资产不合格：`gate()` 返回 `(False, blocking)`，把 `Issue.code` 原样打印，别改写成自然语言。
- 网络层失败：`urllib_transport` 抛 `RunError("网络层失败：…")`，只有这种错误会被 `retry` 重试。
- 状态机非法迁移：`PlanError("不能从 cancelled 迁移到 passed")`，worker 收尾前重读状态再决定。

## 一页速查

| 要做的事 | 代码 |
| --- | --- |
| 读配置 | `cfg = load_config("config.yaml")` → `cfg.for_env("local")` |
| 存脱敏快照 | `save_snapshot(store, cfg, project_id="p1", env_name="local")` |
| 解析接口 | `eps = parse_openapi(spec)` → `ok, blocking = gate(validate(eps))` |
| 入库 | `save_endpoints(store, "p1", eps, utcnow())` |
| 跑用例 | `Executor().run_case(case, Context(case, env))` |
| 提交计划 | `rid, created = plans.submit(store, plan, idem_key="nightly-1201")` |
| 同步跑完 | `Dispatcher(store, run_case).run_pending()` |
| 出报告 | `report.to_markdown(outcomes)`, `report.gate(outcomes)` |

## 示例

```bash
# 端到端冒烟：配置 → 资产 → 执行 → 计划 → 报告
.\.venv\Scripts\python.exe labs/_shared/platform_kit/_smoke_e2e.py

# 六章的实验与端到端测试
.\.venv\Scripts\python.exe -m pytest labs/ch40-45-e2e -q
```

```python
from labs._shared.platform_kit import config, assets, executor, plans, report, store

st = store.open_store(":memory:")
cfg = config.load_config("config.yaml").for_env("local")
eps = assets.parse_openapi(spec)
assert assets.gate(assets.validate(eps))[0] is True
assets.save_endpoints(st, "p1", eps, store.utcnow())

case = {"id": "c1", "name": "登录", "steps": [{"keyword": "http", "args": {"method": "POST", "path": "/login", "assert": ["status==200"]}}]}
ctx = executor.Context(case=case, env=cfg)
result = executor.Executor(base_url=cfg.base_url).run_case(case, ctx)
print(result.ok, result.attempts)

plan = plans.Plan(id="plan-1", name="冒烟", project_id="p1", env="local", case_ids=["c1"])
rid, created = plans.submit(st, plan, idem_key="run-once")
plans.Dispatcher(st, lambda c, ctx=None: result).run_pending()
print(plans.progress(st, rid)["percent"], report.gate([report.Outcome("c1", "登录", True, 120)])["ok"])
```

## 参考

`references/quick-reference.md` 是六模块的 API 一览（MANDATORY：动手前先读，正文只讲取舍）。

