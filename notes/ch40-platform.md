# 第 40 章 · 平台总览：8 个模块与最小可用

这一章换个起点：先看**整台平台长什么样**，再动手写它的第一行代码。

平台有 8 个模块（见下），左侧栏 14 个功能页。本章负责两件事：把这张全局图讲清楚，然后把地基打好——「状态存哪」。`platform_kit` 六个模块共用一套 sqlite 表结构，地基歪了，后面每一章都要打补丁。

## 0. 平台全景：8 个模块，一套验收标准

和平台里的 [模块验收](https://ai-qa-lab-production.up.railway.app/ui/#/portfolio) 同源：每个模块以同主题 star 最高的开源项目为参考，复刻核心闭环。

| # | 模块 | 参考项目 | 覆盖范围 |
| --- | --- | --- | --- |
| 01 | [AI 协作与质量工程方法论](/chapters/ch55) | [atinfo/awesome-test-automation](https://github.com/atinfo/awesome-test-automation) ★7,208 | 8 模块知识图谱、分层选型决策树、AI 协作流程、落地检查表 |
| 02 | [Python 测试开发](/chapters/ch01) | [pytest-dev/pytest](https://github.com/pytest-dev/pytest) ★14,661 | 迷你 pytest v0.1：收集、fixture、参数化、marker、断言、重试、JSON/HTML 报告；33 元测试 + 20 演示 |
| 03 | [AI 接口自动化测试](/chapters/ch08) | [hoppscotch/hoppscotch](https://github.com/hoppscotch/hoppscotch) ★80,721 | 基础接口套件 56 tests 通过；Hoppscotch 风格 API 工作台 v0.1 已上线 |
| 04 | [AI Web 自动化测试](/chapters/ch16) | [microsoft/playwright](https://github.com/microsoft/playwright) ★99,087 | miniplaywright v0.1：CDP 驱动、选择器、自动等待、断言、截图；6 元测试 + 33 个 SUT UI 用例 |
| 05 | [AI App 终端 UI 自动化](/chapters/ch24) | [appium/appium](https://github.com/appium/appium) ★22,174 | miniappium v0.1：ADB/UIAutomator、元素定位、点击、等待、截图；29 元测试 + 3 个 Settings 用例 |
| 06 | [性能测试专家 · AI 增强版](/chapters/ch32) | [grafana/k6](https://github.com/grafana/k6) ★32,102 | miniload v0.1：VU 并发、ramp-up、P95/P99、阈值判定、离线报告；5 元测试 + 1 次 SUT 压测 |
| 07 | [AI 测试平台与工具开发](/chapters/ch40) | [metersphere/metersphere](https://github.com/metersphere/metersphere) ★13,600 | 测试平台 v0.1：项目/用例/计划/执行/缺陷/报表闭环；SQLite 持久化 |
| 08 | [Agent 专项测试与大模型评估](/chapters/ch47) | [confident-ai/deepeval](https://github.com/confident-ai/deepeval) ★19,242 | minieval v0.1：数据集、Mock/DeepSeek 裁判、相关性/忠实度/上下文指标、阈值、对比报告；5 元测试 + 5 条数据 |

左侧栏的 14 个功能页，在本站是这样落地的：

| 平台功能页 | 它解决什么 | 本站对应 |
| --- | --- | --- |
| 项目概览 | 全平台聚合：项目 / 用例 / 计划 / 执行 / 缺陷 | [第 40 章](/chapters/ch40) |
| 需求管理 | 上传需求 → AI 拆功能清单、界面描述、待澄清 | [第 47 章](/chapters/ch47) |
| 功能测试 | 用例生成、审核状态机、批量流转 | [第 47 章](/chapters/ch47) |
| 知识库 | 文档分块、检索、给生成提供上下文 | [第 50 章](/chapters/ch50) |
| 环境管理 | dev/test/staging 的 base URL、变量、密钥 | [第 41 章](/chapters/ch41) |
| 接口自动化 | OpenAPI 导入、单接口/场景执行、失败归因 | [第 42 章](/chapters/ch42) |
| UI 自动化 | 用例录制、Playwright 执行、失败截图 | [第 16 章](/chapters/ch16) |
| 模块管理 | 用例/接口/UI 用例的分组单位 | [第 40 章](/chapters/ch40) |
| 成员管理 | 角色决定谁能审批、谁能执行 | [第 62 章](/chapters/ch62) |
| 用户管理 | 账号目录与状态 | [第 62 章](/chapters/ch62) |
| 系统 AI 配置 | 多套大模型/向量模型/Midscene，启用其一 | [第 54 章](/chapters/ch54) |
| AI 调用日志 | 每次模型调用的输入输出、耗时、成本 | [第 48 章](/chapters/ch48) |
| Skills 手册 | 平台内读技能全文、下 zip | [第 57 章](/chapters/ch57) |
| 工具与旧版入口 | 旧版页面归档 | [第 43 章](/chapters/ch43) |

本章的代码只覆盖模块 07 的第一层（`store.py`）；ch41–ch45 是模块 07 的其余五层，每章开头都会再标一次「在这台平台上的位置」。看板本身在 [平台验收](/platform/)。

## 1. 知识地图

- 本章的 `store.py` 是 ch41–ch45 的共同底座：配置快照写 `config_snapshots`，接口资产写 `endpoints`，执行结果写 `results`，计划与状态机写 `plans` / `executions`。
- `ch40_cases.py` 是这一章的可执行样例：建项目、改名留痕、删项目验级联。
- 上层模块不直接拼 SQL：ch41 用 `Store.tx()` 落快照，ch42 用 `save_endpoints`，ch43 用 `save_result`，ch44 用 `executions` 的唯一索引做幂等。
- 读完后应能回答：平台最先建哪张表、一次写操作的事务边界在哪、审计为什么不能省、schema 版本怎么挡回滚。

## 2. 核心概念

| 概念 | 一句话定义 | 平台里的落点（文件:行号） |
| --- | --- | --- |
| projects | 多项目隔离的最小单位，用例/接口/计划全挂它下面 | `store.py:33-38` |
| Store | 一个连接 + 事务上下文 + 三个通用查询的薄封装 | `store.py:135-231` |
| tx() | 成功 commit、异常 rollback 并原样抛出 | `store.py:158-187` |
| audit_logs / audit() | 谁在什么时候改了什么，detail 可存结构化 JSON | `store.py:115-122`、`store.py:204-217` |
| schema_version | 迁移位点；库版本比代码新就拒绝启动 | `store.py:16`、`store.py:234-251` |
| utcnow() | 统一 UTC、秒级、`Z` 后缀的时间戳 | `store.py:126-128` |
| 外键级联 | 删项目自动带走 cases / endpoints / plans | `store.py:42`、`store.py:55`、`store.py:65` |
| 幂等索引 | `idem_key` 非空时，同一 `(plan_id, idem_key)` 只允许一条 execution | `store.py:89-91` |
| ID 约定 | 计划 `plan-<n>`、执行 `run-<n>`，人可读 | `__init__.py:16` |

八张表各归一章，读表名就知道该去哪一章找实现：

| 表 | 存什么 | 主要写入方 |
| --- | --- | --- |
| `projects` | 工作区与 owner | ch40 本章 |
| `endpoints` | 接口资产，`UNIQUE(project_id, key)` | ch42 |
| `cases` | 用例与步骤 JSON | ch43 之前的准备 |
| `plans` | 计划、环境、用例列表、策略 | ch44 |
| `executions` | 一次计划执行的状态行 | ch44 |
| `results` | 每个用例的结果与证据 | ch43 产出、ch45 汇总 |
| `config_snapshots` | 脱敏后的配置快照 | ch41 |
| `audit_logs` | 操作留痕，自增 id 保序 | ch40 |

## 2.1 八张表的键与约束：六个模块共用一套结构

六个模块（配置 / 资产 / 执行 / 计划 / 报告 / 门禁）不是六个库，而是同一个 `Store` 上的六个读写面。`SCHEMA` 一次建完八张业务表（外加上下文的 `meta`），模块之间只靠外键、唯一索引和时间戳对齐（`labs/_shared/platform_kit/store.py:27-123`）。

下文 `store.py:NN` 均指 `labs/_shared/platform_kit/store.py:NN`；`config.py` / `assets.py` / `executor.py` / `plans.py` / `report.py` 同在 `labs/_shared/platform_kit/` 下。

先看每张表的「键」和「约束」。约束列里写的是数据库真的会拒绝的事，不是注释：

| 表 | 主键 | 外键（删父行时） | 唯一 / 索引 | 谁写 |
| --- | --- | --- | --- | --- |
| `projects` | `id TEXT`（`store.py:34`） | — | `name UNIQUE`（`store.py:35`） | ch40 `ch40_cases.py` |
| `endpoints` | `id TEXT`（`store.py:41`） | `project_id → projects(id)` CASCADE（`store.py:42`） | `UNIQUE(project_id, key)`（`store.py:50`） | ch42 `assets.save_endpoints` |
| `cases` | `id TEXT`（`store.py:54`） | `project_id → projects(id)` CASCADE（`store.py:55`） | 无；同名用例允许 | ch43 之前的准备 |
| `plans` | `id TEXT`（`store.py:64`） | `project_id → projects(id)` CASCADE（`store.py:65`） | 无；`case_ids_json` 不是外键（`store.py:68`） | ch44 `plans.save_plan` |
| `executions` | `id TEXT`（`store.py:76`） | `plan_id → plans(id)` CASCADE（`store.py:77`） | partial unique `(plan_id, idem_key)`（`store.py:89-91`） | ch44 `plans.submit` |
| `results` | `id TEXT`（`store.py:94`） | `execution_id → executions(id)` CASCADE（`store.py:95`） | 无；`case_id` 故意不设外键（`store.py:96`） | ch43 `executor.save_result` |
| `config_snapshots` | `id TEXT`（`store.py:107`） | 无；`project_id` 可空（`store.py:108`） | `fingerprint` 只是普通列（`store.py:110`） | ch41 `config.save_snapshot` |
| `audit_logs` | `id INTEGER AUTOINCREMENT`（`store.py:116`） | 无 | 自增 id 保序 | ch40 `Store.audit` |

四条容易看漏的约束：

- **`endpoints` / `cases` / `plans` 三张表都直接挂 `project_id`，且都是 `NOT NULL` + `REFERENCES`**（`store.py:42`、`store.py:55`、`store.py:65`；`config_snapshots` 例外）。这不是风格，是删项目时能不能一条 `DELETE` 收干净的前提。
- **`UNIQUE(project_id, key)` 是「项目内唯一」，不是「全局唯一」**（`store.py:50`）。所以 p1 和 p2 可以各有一条 `GET /orders`；如果只写 `UNIQUE(key)`，第二个项目导入同一份 OpenAPI 就会撞车。
- **`executions` 的唯一索引带 `WHERE idem_key IS NOT NULL AND idem_key <> ''`**（`store.py:89-91`）。空键被排除，所以「不传幂等键」可以提交多次；传了键才受一条约束。
- **`audit_logs` 和 `config_snapshots` 没有外键**（`store.py:106-122`）。项目删了，审计和「当时用的配置」还要在；代价是清理策略得自己写。

把六个模块摊到这张表上，读写关系是单向的：

| 模块 | 代码位置 | 写 | 读 |
| --- | --- | --- | --- |
| 配置 | `labs/_shared/platform_kit/config.py:296-309` | `config_snapshots` | 无（快照给报告与复现用） |
| 资产 | `labs/_shared/platform_kit/assets.py:272-297` | `endpoints` | `endpoints`（`load_endpoints`，`assets.py:300-326`） |
| 执行 | `labs/_shared/platform_kit/executor.py:422-443` | `results` | 用例 dict（由调用方传入，不直接读表） |
| 计划 | `labs/_shared/platform_kit/plans.py:70-79`、`plans.py:118-153` | `plans`、`executions` | `plans`、`executions` |
| 报告 | `labs/_shared/platform_kit/report.py:218-242`、`:245-262` | 不写 | `results` JOIN `executions` JOIN `plans` |
| 门禁 | `labs/_shared/platform_kit/report.py:179-193` | 不写 | `Outcome` 列表（不碰 sqlite） |

这张表解释了两件事。第一，**报告和门禁没有自己的表**：报告是 `results` 的投影，门禁是 `summarize()` 的纯函数（`report.py:46-62`、`report.py:172-176`），所以它们不可能和业务数据「对不上」。第二，**写操作只有四个入口**：`save_snapshot`、`save_endpoints`、`save_result`、`save_plan`/`submit`。要查「这个数从哪来」，反查到这四个函数就够了。

## 3. 设计取舍

1. **选 sqlite3 + 手写 SQL，否决 ORM 与纯内存对象。** 内存版「重启即丢」，讲不清状态机与幂等；ORM 会把「一条 SQL 到底做了什么」挡在 Session 后面（`store.py:1-6`、`store.py:135-141`）。
2. **选 projects 做第一张表，否决先建 cases。** 用例、接口、计划、报告都要归属，先有用例表就得让每个模块自己补 `project_id`，隔离规则会散在五处（`ch40_cases.py:1-6`）。
3. **选外键级联删除，否决应用层手删五张表。** 手删的顺序、漏表、半途失败都会留下孤儿行；`PRAGMA foreign_keys = ON` 之后一条 DELETE 就够（`ch40_cases.py:54-58`、`store.py:149`）。
4. **选一个 `meta.schema_version` 键，否决教学版引 Alembic。** 要讲的是「迁移这件事本身」而不是迁移框架；版本只增不减，库比代码新就拒绝启动（`store.py:234-251`）。

前两条决定了「数据模型长什么样」，后两条决定了「出问题时能不能回退」。四条都在为同一件事服务：让平台的错停在能定位的那一层，而不是变成一堆对不上的行。

## 3.1 地基歪了会怎样：缺 `project_id` 的五个现场

「缺 `project_id` 会怎样」不是假设。把 `store.py` 里三张带 `project_id` 的业务表逐个抽掉项目维度，每一个都会在后续章节变成补丁。下面五个现场，前三个可以直接用 `ch40_extras.py` 复现。

**现场 1：`endpoints` 去掉 `project_id`，两个项目不能有同一个接口。**

`save_endpoints` 按 `(project_id, key)` 查重（`labs/_shared/platform_kit/assets.py:280-282`），表上是 `UNIQUE(project_id, key)`（`labs/_shared/platform_kit/store.py:50`）。去掉项目维度后只剩 `key`，p1 的 `GET /orders` 和 p2 的 `GET /orders` 只能活一个；要么第二个项目导入时覆盖第一个，要么给每个 key 手工加前缀。实测跨项目重名可以共存：

```text
[2] UNIQUE(project_id, key)：同项目不许重，跨项目可以重
p1 重复 GET /orders -> IntegrityError : UNIQUE constraint failed: endpoints.project_id, endpoints.key
p1/p2 各存一条 GET /users -> ok；endpoints = 4
```

**现场 2：`cases` 去掉 `project_id`，同名用例分不清归属。**

两个项目都有一条叫「登录」的用例，没有 `project_id` 时只能数到两条，不知道哪条属于谁；删 p1 时也无法用一条 `DELETE ... WHERE project_id='p1'` 定位。实测：

```text
[5] 缺 project_id 的代价：同名用例分不清，反查要两跳
没有 project_id：按名字查到 2 条，分不清 p1/p2
有 project_id： c1->p1  c2->p2
```

**现场 3：`executions` 去掉 `plan_id`，幂等键失去作用域。**

现在的唯一索引是 `(plan_id, idem_key)`（`labs/_shared/platform_kit/store.py:89-91`）。没有 `plan_id`，键只能全局唯一：两个计划碰巧用同一个 `idem_key` 就会互相顶掉；同时「这次执行属于哪个项目、哪个环境、什么策略」全部断链，报告只能看到一串 `run-*`。

```text
[3] 幂等索引：同一 (plan_id, idem_key) 只允许一条
plan-1 + k1 再插一次 -> IntegrityError : UNIQUE constraint failed: executions.plan_id, executions.idem_key
空 idem_key 再插一条 -> ok；executions = 3
```

**现场 4：`results` 去掉 `execution_id`，报告的反查断掉。**

`report.flaky()` 的 SQL 是 `results → executions → plans` 三张表两次 JOIN（`labs/_shared/platform_kit/report.py:220-227`），`load_outcomes()` 也按 `execution_id` 取一批结果（`report.py:245-250`）。没有这列，单条结果无法回答「属于哪次执行、哪个项目」，报告就只能信内存里的一份列表。实测这条链路：

```text
results->projects 要 3 张表 2 次 JOIN：run-2-c2 -> p2
```

**现场 5：给 `audit_logs` 补一个 `project_id` 外键并 CASCADE，删项目会把「谁删的」一起删掉。**

审计的价值在事后，所以它现在没有外键（`labs/_shared/platform_kit/store.py:115-122`）；`config_snapshots.project_id` 同样故意不加外键（`store.py:106-113`）。实测删 p1 后，业务行清了，快照和审计还在：

```text
[7] 级联删除：删 p1，业务行跟着走，快照和审计留下
删 p1 后: meta=1 projects=1 endpoints=2 cases=1 plans=1 executions=2 results=1 config_snapshots=2 audit_logs=7
仍指向已删项目的快照: 1
```

判断标准只有一条：**随便挑一张业务表，问「删掉它的父项目，这行该不该没」。** 该没的，`project_id NOT NULL + REFERENCES ... CASCADE`；该留的（审计、快照、历史结果），就不要让它挂在会级联的外键上。

## 4. 契约

| 函数 / 方法 | 参数 | 返回 | 抛什么 |
| --- | --- | --- | --- |
| `Store(db_path=":memory:")` | 路径或内存 | `Store` | 路径不可写时 `sqlite3.OperationalError`；库版本更新时 `RuntimeError` |
| `Store.tx()` | 无 | 上下文，yield `sqlite3.Connection` | 块内异常原样抛出，先 rollback |
| `Store.rows(sql, params=())` | SQL、参数元组 | `list[sqlite3.Row]` | `sqlite3.Error` |
| `Store.one(sql, params=())` | 同上 | `sqlite3.Row \| None` | `sqlite3.Error` |
| `Store.scalar(sql, params=())` | 同上 | 第一列或 `None` | `sqlite3.Error` |
| `Store.audit(actor, action, target, detail="")` | detail 可为 str/dict/list | `None` | `sqlite3.Error`；外层有 `tx()` 时并入，否则自开事务 |
| `Store.close()` | 无 | `None` | 无 |
| `init_db(conn)` | 连接 | `None` | 版本更新时 `RuntimeError` |
| `open_store(db_path=":memory:")` | 同上 | `Store` | 同上 |
| `utcnow()` | 无 | 20 字符、`Z` 结尾 | 无 |
| `make_project(st, project_id, name, owner="shenle")` | — | `None` | 重名 `sqlite3.IntegrityError` |
| `rename_project(st, project_id, new_name, actor)` | — | `None` | 项目不存在 `KeyError` |
| `delete_project(st, project_id, actor="shenle")` | — | `None` | 不存在也静默，只写审计 |
| `audit_trail(st, target=None)` | 目标过滤 | `list[dict]` | 无 |
| `schema_version(st)` | — | `int` | 无 |

最常用的一段代码，事务边界就在 `with st.tx()` 这两行之间：

```python
with store.open_store("platform.db") as st:
    with st.tx() as conn:
        conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)",
                     ("p1", "电商后台", store.utcnow()))
    st.audit("shenle", "create", "project:p1", {"name": "电商后台"})
```

`detail` 的序列化规则：非字符串走 `json.dumps(..., ensure_ascii=False, sort_keys=True)`，所以中文不会变成 `\uXXXX`，同一份内容每次落库的字节序也一致（`store.py:204-217`）。

`Store` 的构造里还有两处不能忽略：`check_same_thread=False` 让 ch44 的 worker 线程能共用连接，写操作仍由 `PlanRunner` 的写锁串行化；`PRAGMA foreign_keys = ON` 必须每个连接都开，sqlite 不会记住（`store.py:143-151`）。

## 4.1 三个为什么：从 8–15 行代码看设计动机

### 为什么 1：第一张表是 `projects`，不是 `cases`

```python
# labs/_shared/platform_kit/store.py:33-38
CREATE TABLE IF NOT EXISTS projects (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    owner      TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
# :40-51（节选）
CREATE TABLE IF NOT EXISTS endpoints (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    key        TEXT NOT NULL,
    ...
    UNIQUE (project_id, key)
);
```

**动机。** 用例、接口、计划、报告都要回答「属于哪个项目」。如果先建 `cases`，后面每张表都得自己补 `project_id`、自己写过滤条件；五个模块就有五套归属规则，删项目时谁清谁不清全靠人记。

**输出。** 有了 `project_id`，跨项目重名不再撞车，删项目一条 `DELETE` 就能级联：

```text
[2] UNIQUE(project_id, key)：同项目不许重，跨项目可以重
p1 重复 GET /orders -> IntegrityError : UNIQUE constraint failed: endpoints.project_id, endpoints.key
p1/p2 各存一条 GET /users -> ok；endpoints = 4
```

**判断标准。** 新增一张业务表时，先检查三件事：`project_id` 是否 `NOT NULL`、是否有 `REFERENCES projects(id)`、删父项目后孤儿行是否为 0。三条缺一条，这张表迟早要补迁移。

### 为什么 2：`audit()` 要知道自己是不是已经在事务里

```python
# :162-170
outer = self._in_tx
savepoint = f"sp_{self._tx_depth}"
if outer:
    self._tx_depth += 1
    self.conn.execute(f"SAVEPOINT {savepoint}")
else:
    self._tx_depth = 1
    self.conn.execute("BEGIN IMMEDIATE")
self._in_tx = True
# :213-217
if self._in_tx:
    self.conn.execute(sql, params)
    return
with self.tx() as conn:
    conn.execute(sql, params)
```

**动机。** 审计是「顺手记一笔」，不该改变调用方的事务边界。如果 `audit()` 无论在哪都自己 `commit()`，`tx()` 里先写业务行、再写审计、随后抛异常时，业务行会跟着审计一起被提交，`rollback()` 只撤得掉最后一条。

**输出。** 事务内写项目再写审计，然后抛异常；两行一起回滚。同一段代码不抛异常，两行一起留下：

```text
[6] tx() 内的 audit() 跟着外层走：回滚一起回滚，提交一起提交
回滚后 projects = 0 audit = 0
提交后 projects = 1 audit = 1
```

**判断标准。** 在 `tx()` 内写一行业务数据 + 一行审计，然后主动抛异常；重新打开库，业务行和审计行必须**同时**为 0。只有一边为 0，就说明有一方偷偷提交了。

### 为什么 3：幂等键的唯一性交给数据库，不交给内存字典

```python
# :89-91
CREATE UNIQUE INDEX IF NOT EXISTS idx_executions_idem
    ON executions (plan_id, idem_key)
    WHERE idem_key IS NOT NULL AND idem_key <> '';
# :127-133
if idem_key:
    existing = store.one(
        "SELECT id FROM executions WHERE plan_id=? AND idem_key=? AND idem_key<>''",
        (plan.id, idem_key),
    )
if existing:
    return existing["id"], False
```

**动机。** 「网络抖一下，用户点了两次提交」在教学版里是两次函数调用，在生产里可能是两个进程、两台机器。内存字典只能挡住同一个进程里的重复；进程重启、多 worker 并发都会漏。唯一性必须落在库上，先查一次只是快路径，真正的兜底是索引。

**输出。** 同一个 `(plan_id, idem_key)` 第二次插入被数据库拒绝；空键不参与索引，所以可以提交多次：

```text
[3] 幂等索引：同一 (plan_id, idem_key) 只允许一条
plan-1 + k1 再插一次 -> IntegrityError : UNIQUE constraint failed: executions.plan_id, executions.idem_key
空 idem_key 再插一条 -> ok；executions = 3
```

**判断标准。** 把「查重」代码整段删掉，直接插两次同一个键：第二次仍然失败，才算把唯一性交给了数据库。再补一条：不传 `idem_key` 时能连续插入多条，说明 partial index 的 `WHERE` 条件写对了。

## 5. 常见坑

- **NEVER** 以为 `audit()` 一定自己开事务 —— 它只在 `_in_tx` 为假时开；在 `tx()` 里调用会跟着外层一起提交/回滚。实测在 `tx()` 内写完项目再 `audit()`、随后抛异常，项目行和审计行一起消失（`store.py:158-187`、`store.py:204-217`）。
- **NEVER** 省略 `PRAGMA foreign_keys = ON` 就测级联删除 —— 因为 sqlite 默认关闭外键，删项目后 `cases` 会留下孤儿行（`store.py:149`）。
- **NEVER** 把时间戳写成带微秒的本地时间 —— 因为报告排序、幂等比较、跨机器对齐都会错位；`utcnow()` 固定秒级 UTC 并带 `Z`（`store.py:126-128`）。
- **NEVER** 假设重名插入会被应用层兜住 —— 因为 `projects.name` 有 UNIQUE 约束，重复插入直接抛 `sqlite3.IntegrityError`（`store.py:35`、`ch40_cases.py:105-111`）。
- **NEVER** 用 `with open_store()` 包住不走 `tx()` 的写并指望异常回滚 —— 因为 `__exit__` 只 `close()`、不 commit（`store.py:228-231`）；`isolation_level=None` 下每条语句自动提交，实测块内 `conn.execute` 后抛异常，重新打开库那行还在。
- **NEVER** 让旧库直接跑新代码 —— 因为 `init_db` 只拒绝「库比代码新」，旧版本没有迁移分支，只有占位注释（`store.py:247-250`）。

## 5.1 常见坑（续）：两条与表结构有关

- **NEVER** 把 `config_snapshots.project_id` 当外键用 —— 它只是可空列，没有 `REFERENCES`（`labs/_shared/platform_kit/store.py:106-113`）。删项目后快照不会跟走，实测删 p1 后 `config_snapshots=2`，其中一条还指着已删的 p1。这是有意的「全局快照」：复现问题时配置比项目活得久；代价是保留期和清理任务要自己定。
- **NEVER** 给 `results.case_id` 补一个 `REFERENCES cases(id) ON DELETE CASCADE` —— 现在它只是字符串（`store.py:96`），结果只跟 `execution_id` 级联（`store.py:95`）。补上之后，删一条用例会把历史结果一起删掉，报告再也回看不了「这条用例上次为什么挂」。

## 6. Skill 封装

- 技能名：`shenle-platform-kit`。
- 触发词：「给平台加张表」「项目/用例/计划到底存哪」「写个落库脚本」「审计留痕」「建库和迁移」「多项目怎么隔离」。
- 技能片段：技能正文见 `.claude/skills/shenle-platform-kit/SKILL.md`。该文件当前不存在，正文应覆盖：先确认 `projects` 行存在再写业务表；`tx()` 内调用 `audit()` 的归属规则；`schema_version` 的升级流程；级联删除的验收命令；时间戳统一走 `utcnow()`。
- 关系：技能负责「先做什么、再做什么」的顺序与验收（先 `open_store` → 建项目 → 写业务表 → 补审计 → 跑 `pytest labs/ch40-45-e2e -q`），代码是它调用的执行面（`store.Store`、`ch40_cases.make_project`）。技能里写「建完项目立刻验证 `projects()` 能读到」，对应的就是 `ch40_cases.py:31-32` 这条查询。

## 7. 本章实操

命令：

```powershell
cd E:\ailearning\shenle-ai-qa; .\.venv\Scripts\python.exe labs\ch40-platform\ch40_cases.py
```

真实输出（Windows 终端先设 UTF-8，否则中文显示为乱码）：

```text
项目： [{"id": "p1", "name": "电商后台", "owner": "shenle"}, {"id": "p2", "name": "支付网关", "owner": "shenle"}]
审计： [{"actor": "shenle", "action": "create", "target": "project:p1", "detail": "{\"name\": \"电商后台\"}"}, {"actor": "shenle", "action": "rename", "target": "project:p1", "detail": "{\"to\": \"电商中台\"}"}]
删项目后剩余项目： 1 用例： 0
schema： 1
```

四行分别对应四件事：建了两个项目；改名写出 `create` + `rename` 两行审计；删 `p1` 后 `p2` 还在、`cases` 被级联清空；schema 版本读出 1。

整组串起来跑一遍是：

```powershell
cd E:\ailearning\shenle-ai-qa; .\.venv\Scripts\python.exe -m pytest labs/ch40-45-e2e -q
```

```text
...................                                                      [100%]
19 passed in 0.46s
```

19 条覆盖配置、资产、执行、计划、报告五段，顺序被固定死：配置先于资产、资产先于执行、执行先于报告。改坏任何一处契约，这组用例先红。

## 7.1 本章实操（续）：`ch40_extras.py` 一次跑通八张表

`ch40_cases.py` 演示「建项目 → 改名 → 删项目」；`ch40_extras.py` 把八张表放进同一个库文件，专门验证约束与级联。命令：

```powershell
$env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe labs\ch40-platform\ch40_extras.py
```

真实输出：

```text
[1] 一个文件库，八张表 + meta
表: audit_logs, cases, config_snapshots, endpoints, executions, meta, plans, projects, results
行数: meta=1 projects=2 endpoints=2 cases=2 plans=2 executions=2 results=2 config_snapshots=2 audit_logs=6
schema_version: 1

[2] UNIQUE(project_id, key)：同项目不许重，跨项目可以重
p1 重复 GET /orders -> IntegrityError : UNIQUE constraint failed: endpoints.project_id, endpoints.key
p1/p2 各存一条 GET /users -> ok；endpoints = 4

[3] 幂等索引：同一 (plan_id, idem_key) 只允许一条
plan-1 + k1 再插一次 -> IntegrityError : UNIQUE constraint failed: executions.plan_id, executions.idem_key
空 idem_key 再插一条 -> ok；executions = 3

[4] 外键只在连接上开了才算：PRAGMA 是每连接一次
裸连接 foreign_keys = 0
裸连接插 project_id=ghost 的 case -> ok（孤儿进来了）
Store 连接 foreign_keys = 1
Store 插同一条 -> IntegrityError : FOREIGN KEY constraint failed
库里已有孤儿 case: 1

[5] 缺 project_id 的代价：同名用例分不清，反查要两跳
没有 project_id：按名字查到 2 条，分不清 p1/p2
有 project_id： c1->p1  c2->p2
results->projects 要 3 张表 2 次 JOIN：run-2-c2 -> p2

[6] tx() 内的 audit() 跟着外层走：回滚一起回滚，提交一起提交
回滚后 projects = 0 audit = 0
提交后 projects = 1 audit = 1

[7] 级联删除：删 p1，业务行跟着走，快照和审计留下
删 p1 后: meta=1 projects=1 endpoints=2 cases=1 plans=1 executions=2 results=1 config_snapshots=2 audit_logs=7
仍指向已删项目的快照: 1
```

四段值得停一下：

- **[1]** 九张表（八张业务表 + `meta`）在同一个文件库里，`schema_version=1`；六个模块之后都连这个文件，不各自建库。
- **[4]** 裸 `sqlite3.connect` 的 `foreign_keys=0`，插孤儿用例成功；`Store` 的连接是 1，同一条插入被拒。可见「外键有没有生效」取决于连接，不取决于表定义。
- **[5]** 没有 `project_id` 时，两条「登录」分不清 p1/p2；有 `project_id` 才是一行归属。`results` 反查项目要走 `results → executions → plans` 三张表。
- **[7]** 删 p1 后业务行只剩 p2 的，但 `config_snapshots` 和 `audit_logs` 原样保留——这不是漏删，是无外键表的设计后果。

## 8. 自测问答

**Q1：为什么第一张表是 projects，而不是 cases？**
A：用例、接口、计划、报告都要有归属。先建 cases 就意味着后面每张表都得自己补 `project_id` 和隔离条件，规则会散落；先有 projects，外键一处声明即可（`store.py:33-61`）。反过来验证：把 `cases` 的 `project_id` 去掉，`endpoints` 和 `plans` 马上也要各加一份归属字段。

**Q2：`tx()` 里抛异常时，已经执行的 DELETE 会怎样？**
A：`tx()` 捕获异常后先 `rollback()` 再原样抛出，DELETE 不生效；调用方能拿到原始异常类型（`store.py:158-187`）。注意 `rollback()` 撤的是**当前连接**上未提交的全部语句，不只是 `with` 块里的最后一条。

**Q3：`audit()` 为什么允许 `detail` 直接收 dict？**
A：调用方十次有九次想写结构化内容，强制拼字符串会让字段名和转义各写一遍；统一 `json.dumps(..., sort_keys=True)` 后，审计可以按字段查询（`store.py:204-217`）。

**Q4：删项目会带走哪些数据？靠什么保证？**
A：`cases`、`endpoints`、`plans` 通过 `ON DELETE CASCADE` 跟随；`executions` 跟 `plans`、`results` 跟 `executions` 继续级联。前提是连接开了 `PRAGMA foreign_keys = ON`（`store.py:40-104`、`store.py:149`）。

**Q5：库里的 `schema_version` 比代码大，为什么拒绝启动而不是降级？**
A：那说明有人用新代码迁过库，旧代码不认识新增的表/列，继续写会破坏数据。`init_db` 直接抛 `StoreError`（它继承 `RuntimeError`），把回滚交给运维而不是赌运气（`store.py:131-132`、`store.py:247-249`）。

## 8.1 自测追加 5 题（含答案）

**Q6：`endpoints` / `cases` / `plans` 都直接挂 `projects`，为什么 `results` 不直接存 `project_id`？**
A：归属可以从 `results.execution_id → executions.plan_id → plans.project_id` 推出来（`store.py:65`、`store.py:77`）；多存一份 `project_id` 就多一个可能和计划对不上的副本。代价是反查要两次 JOIN（`report.py:220-227`）；换来的是删项目时 `results` 随 `executions` 一起级联（`store.py:95`），不会出现「结果还在、项目没了」。

**Q7：`executions` 的幂等索引为什么要写 `WHERE`，不直接 `UNIQUE(plan_id, idem_key)`？**
A：SQLite 的 `UNIQUE` 把 `NULL` 视为互不相等，多条 `NULL` 本来就能共存；但空串 `''` 会被当成同一个值，只允许一条。partial index 把空键排除（`store.py:89-91`），于是「不传幂等键」可以提交多次，传了键才受约束。`submit()` 把缺省值统一成 `""` 而不是 `NULL`（`plans.py:124-125`），所以这个 `WHERE` 不是装饰。

**Q8：删项目会带走 `config_snapshots` 和 `audit_logs` 吗？**
A：不会。两张表都没有外键（`store.py:106-122`）；快照和审计要能在项目删除后回看。实测删 p1 后 `config_snapshots=2`、`audit_logs=7`，其中一条快照仍指向 p1。代价是保留期、脱敏和清理任务得自己写，数据库不会帮你级联。

**Q9：只用一个 `meta.schema_version` 键，怎么挡回滚？**
A：`init_db()` 读出库里的版本，比代码的 `SCHEMA_VERSION` 大就抛 `StoreError`（`store.py:247-249`）；`StoreError` 继承 `RuntimeError`（`store.py:131-132`）。它只挡「库比代码新」，旧库升级仍是占位注释（`store.py:250`），教学版不提供向下迁移。

**Q10：六个模块里谁不写库？**
A：报告和门禁。`report.flaky()` / `load_outcomes()` 只读 `results` / `executions` / `plans`（`report.py:218-262`）；`report.gate()` 连 sqlite 都不碰，只吃 `Outcome` 列表（`report.py:179-193`）。真正写库的是配置、资产、执行、计划四层：`save_snapshot` / `save_endpoints` / `save_result` / `save_plan` + `submit`。

## 9. 延伸知识

- `store.py:89-91` 的 `idx_executions_idem` 是「同一计划 + 同一幂等键只允许一条执行」的库级保证，ch44 的 `submit()` 靠它兜住并发重复提交。
- `store.py:150-151` 只对文件库开 WAL，`:memory:` 跳过；内存库的 `journal_mode` 恒为 `memory`，设了也不生效。
- `ch40_cases.py:129-138` 的 `test_cascade_delete_takes_cases` 与 `ch40_cases.py:141-150` 的 `test_foreign_key_enforced` 是级联与外键的可执行证据，比文档描述可靠。
- `__init__.py:17-18` 定了错误分类：配置/资产错误退出码 2，执行失败退出码 1，断言失败不算异常。本章的 `StoreError`（`store.py:131-132`）是库层面的第四类，尚未并进这三类约定。

## 10. 学生常问

**Q：8 个模块是产品功能，还是你要写的代码？**
A：是产品功能。本章只交付其中最小的一层——`store.py` 的八张业务表和 `init_db()`（`store.py:27-123`、`store.py:234-251`）。其余模块要么在 ch41–ch45 各写一个模块，要么只在文档里给契约（模型中心、MCP 中心、Agent 中心），因为它们的实现是 ch47–ch54 的内容。

**Q：为什么不让每个模块自己建表？**
A：一张表被两个模块写，就会出现两套迁移。`labs/_shared/platform_kit/store.py:27-123` 把所有 CREATE TABLE 收在一个 `SCHEMA` 字符串里，`init_db()` 一次建完（`store.py:234-251`），后续章节只是往里插数据，不新增 DDL。

**Q：`platform_kit` 和 `labs/ch4x-*` 是什么关系？**
A：`platform_kit` 是被测系统的最小实现（六模块、零第三方依赖），`labs/ch4x-*` 是围绕它的实操与断言。所以笔记里的引用几乎都指向 `labs/_shared/platform_kit/`，而不是各章目录。

## 11. 面试题

**Q1：让你从零做一个测试平台，第一张表建什么？**
A：建 `projects`。项目是唯一的隔离维度：需求、用例、接口、执行、报告都挂 project_id，没有它，后面每张表都要再补一次归属关系。

**Q2：平台为什么常常死在「第二版」？**
A：第一版为了跑通，把状态散在各个模块里；第二版加功能时发现状态对不上。解法是单点状态机（见 ch44 的 `STATUSES` / `TERMINAL`），所有读写都过 `transition()`。

**Q3：8 个模块里，哪个最容易被做假？**
A：报表。因为报表只要「有数字」就能交差，没人验证数字怎么来的。判断标准：报告里的每个数能不能反查到 `executions` / `results` 的某一行。

**Q4：为什么把模型中心、MCP 中心放成「契约」而不是实现？**
A：这两块的复杂度在协议与供应商适配，不在业务。先把接口定死（谁能调、返回什么、失败怎么表现），实现可以换，平台代码不用动。

**Q5：平台的可移植性体现在哪一行？**
A：`store.py` 的建表与通用读写不依赖 JSON 函数（`store.py:27-123`、`store.py:191-200`），但「只改连接串」是过度承诺：`plans.save_plan` 用了 `ON CONFLICT ... DO UPDATE`（`plans.py:73-76`），`config.save_snapshot` 用了 `INSERT OR REPLACE`（`config.py:303-305`），换库时这两处语法要跟着改。
