# 第 44 章 · 测试计划、幂等执行与协作取消

一条用例回答「这次调用对不对」，计划回答「一批用例怎么排队、失败了要不要再来一次、同一份计划点两次算几次」。代码在 `labs/_shared/platform_kit/plans.py`（346 行），它不跑用例，只维护 `executions` 表里的一行状态，再把用例交给注入的 `run_case` 回调（平台层接的是 ch43 的 `Executor`）。

## 0. 在这台平台上的位置

平台左侧栏的「接口自动化 · 计划与执行记录」就是这一章的能力。

- **它负责**：一批用例怎么排队、失败要不要重来、同一份计划点两次算几次。
- **它不负责**：不执行用例本身（交给 ch43 的 `Executor`），也不渲染报告（ch45）。
- **在平台上看到的**：平台里「接口场景 → 执行」按下之后，`executions` 表多一行、worker 开始取任务，就是本章的 `submit + Dispatcher`。

## 1. 知识地图

按「提交 → 排队 → 执行 → 收尾」读：

- `Plan`（38-67）：计划本体——用例清单、策略、重试上限、优先级。
- `save_plan` / `load_plan`（70-95）：`plans` 表的读写。
- `submit`（118-153）：开执行号，幂等键在这里生效。
- `transition`（105-115）：唯一改状态的地方，非法迁移在这里被拒。
- `cancel`（156-164）：把未完成的执行改成 `cancelled`。
- `Dispatcher`（176-329）：worker 线程从优先队列取活，逐条跑用例。
- `progress`（332-346）：按 `executions` 的计数算百分比。

状态只有五个：`queued`、`running`、`passed`、`failed`、`cancelled`（`STATUSES`，23 行）。`TERMINAL` 只含后三个——「终态」只定义一处，`wait()` 与 `cancel()` 都读它，不各自维护一份列表。

上下游：`Dispatcher` 从 `plans` 表读回 `Plan`（277 行），遍历 `plan.case_ids`，把每条用例交给构造时注入的 `run_case` 回调（291 行）。平台层把这个回调接到 ch43 的 `Executor.run_case`，并在回调里调 `save_result` 落 `results`（`labs/_shared/platform_kit/_smoke_e2e.py:117-120`）；`plans.py` 自己只写 `executions` 的状态与计数。ch45 的报告从 `executions.status` 与 `results` 反推通过率。

## 2. 核心概念

| 概念 | 一句话定义 | 落点（文件:行号） |
| --- | --- | --- |
| `Plan` | 计划：`case_ids` + `strategy` + `max_attempts` + `priority` | `labs/_shared/platform_kit/plans.py:38-67` |
| `PlanError` | 计划层错误：校验、非法迁移、等待超时 | `labs/_shared/platform_kit/plans.py:34` |
| `TRANSITIONS` | 状态迁移白名单，五个状态、八条边 | `labs/_shared/platform_kit/plans.py:25-31` |
| `transition` | 唯一的状态写入口，先查当前态再判白名单 | `labs/_shared/platform_kit/plans.py:105-115` |
| `submit` | 建执行号并返回 `(execution_id, created)` | `labs/_shared/platform_kit/plans.py:118-153` |
| `idem_key` | 幂等键，落在唯一索引上，不是内存字典 | `labs/_shared/platform_kit/plans.py:127-151` |
| `cancel` / `request_cancel` | 前者改库，后者只往内存集合里放标记 | `labs/_shared/platform_kit/plans.py:156-164`、`labs/_shared/platform_kit/plans.py:253-259` |
| `Dispatcher` | 持有优先队列、worker 线程与取消集合 | `labs/_shared/platform_kit/plans.py:176-329` |
| `_Job` | 队列元素，`sort_key=(priority, 时间)` | `labs/_shared/platform_kit/plans.py:170-173` |
| `wait` | 轮询数据库到终态，超时抛 `PlanError` | `labs/_shared/platform_kit/plans.py:322-329` |
| `progress` | `done / total` 的四舍五入百分比 | `labs/_shared/platform_kit/plans.py:332-346` |

`_Job` 用 `@dataclass(order=True)`：`sort_key` 参与比较，`execution_id` 标 `compare=False`。这样队列里放的是对象而不是裸元组，取出来还能知道这是哪个执行；`PriorityQueue` 按 `sort_key` 排，优先级相同再比时间，时间几乎不会撞。

### 2.1 五个状态与 `TERMINAL` 的唯一来源

`STATUSES` 只写了一次（`labs/_shared/platform_kit/plans.py:23`），`TERMINAL` 只写了一次（`labs/_shared/platform_kit/plans.py:24`），`TRANSITIONS` 紧跟着把八条边列全（`labs/_shared/platform_kit/plans.py:25-31`）：

| 状态 | 含义 | 谁能写进来 | 还能去哪 |
| --- | --- | --- | --- |
| `queued` | 已提交、还没被 worker 取走 | `submit()` 插入时固定写 `queued`（142 行） | `running` / `cancelled` |
| `running` | worker 已取走，至少开始跑第一条 | `_execute()` 进循环前（282 行） | `passed` / `failed` / `cancelled` |
| `passed` | 整批跑完，`failed == 0` | 收尾按计数二选一（301 行） | 无 |
| `failed` | 整批跑完，至少一条失败 | 同上 | 无 |
| `cancelled` | 排队时被取消，或 worker 看到取消标记 | `cancel()`（163 行）或收尾（303 行） | 无 |

`TERMINAL` 被三处读：`cancel()` 判断「还要不要取消」（161 行）、`_execute()` 收尾前判断「是不是已经被外面改成终态」（307 行）、`wait()` 判断「能不能返回」（326 行）。**新增代码只该读它，不该再写一遍 `("passed", "failed", "cancelled")`**——写第二份就会出现「cancel 认为是终态、wait 认为不是」这种分叉。

两个容易忽略的点：

- `STATUSES` 不参与校验。`transition()` 用的是 `TRANSITIONS.get(current, set())`（110 行），当前状态不在表里时得到空集合，任何目标都会被拒，错误信息仍是「非法状态迁移」——脏状态不会静默通过，但也看不出「这个状态根本不认识」。
- `skipped`、`retrying`、`timeout` 都不是状态。`skipped` 是结果层的概念（本章代码里没有），`timeout` 是 `wait()` 抛的 `PlanError`（329 行），`retrying` 记在 `attempts` 字段里。把它们塞进状态机，`TERMINAL` 与报告的分母都要跟着改。

### 2.2 非法迁移在哪被拒

`transition()` 的顺序是：先读当前状态（`labs/_shared/platform_kit/plans.py:106`）→ 执行号不存在直接抛（107-108 行）→ 查白名单（110-111 行）→ 只有通过才开事务写库（112-115 行）。**拒绝发生在任何 `UPDATE` 之前**，所以一次非法迁移不会留下半条写入。

拒绝时的报错原文由三部分组成：当前状态、目标状态、执行号。`ch44_extras.py` 实跑：

```text
非法迁移 1: 非法状态迁移：running → queued（run-20fc811f48）
非法迁移 2: 非法状态迁移：passed → running（run-20fc811f48）
不存在的执行: 没有这个执行：run-missing
```

`running → queued` 是「想回到排队」；`passed → running` 是「想把已完成的执行重开」。两种都被 `TRANSITIONS["running"]` / `TRANSITIONS["passed"]` 挡下。要重跑就 `submit` 一个新执行号，旧行的 `passed` 不动——报告才能回答「上一次到底过没过」。

`transition(..., **fields)` 的字段名是拼进 SQL 的（112-113 行），值走参数绑定。调用点全是内部常量（`finished_at`、`started_at`、`passed`、`failed`），所以现在是安全的；如果哪天把字段名接到用户输入上，就会变成注入点。

## 3. 设计取舍

- **幂等键靠数据库唯一索引**：选了什么——`executions` 上有 `CREATE UNIQUE INDEX idx_executions_idem ON executions (plan_id, idem_key) WHERE idem_key IS NOT NULL AND idem_key <> ''`，`submit` 先查、撞车再查一次。
  否决了什么——进程内 `dict` 记「这个键提交过」。为什么——CI 的两次命令行、重启后的重跑、两个 worker 进程都不共享内存；只有库能当唯一事实来源。
- **状态机单向**：选了什么——`TRANSITIONS` 把 `queued → running/cancelled`、`running → passed/failed/cancelled` 写死，终态集合为空。
  否决了什么——任何地方直接 `UPDATE executions SET status=?`。为什么——状态是报告与取消的唯一依据；终态能被改回去，「这次执行算不算数」就永远说不清，只能靠时间戳猜。
- **取消是协作式的**：选了什么——`request_cancel` 只往 `_cancelled` 集合加 id，`_execute` 在**每两条用例之间**检查一次（284-286），正在跑的用例不会被中断。
  否决了什么——杀线程，或者给每一步加取消检查点。为什么——Python 线程杀不干净，连接会停在半路、结果行会缺一半；「跑完当前用例再停」是唯一能保证结果完整的位置。
- **`Plan.__post_init__` 三条校验**：选了什么——空 `case_ids`、未知 `strategy`、`max_attempts` 不在 1–3，构造时就抛 `PlanError`。
  否决了什么——运行到一半才发现计划是空的，或者把 10 次重试当成「更稳」。为什么——空计划跑起来只会得到一个 0/0 的执行；重试超过 3 次基本是在拿重试掩盖不稳定，原文写的就是「再多就是掩盖问题」。
- **优先级数字小的先跑**：选了什么——`sort_key=(plan.priority, _now())` 进 `PriorityQueue`，默认 5，1 最高。
  否决了什么——FIFO，或者数字大的先跑。为什么——FIFO 下一条冒烟用例会被 200 条夜间用例堵住；「数字小 = 更急」和运维里 `nice` 值的方向一致。
- **worker 是线程、`wait()` 轮询数据库**：选了什么——`start()` 起 `daemon` 线程 `worker-N`，`wait()` 固定每 0.02 秒查一次状态直到终态，超时抛 `PlanError`。
  否决了什么——`Thread.join()` 或 `concurrent.futures` 的 `result()`。为什么——执行状态已经落库了，等库比等线程更通用：另一个进程提交的执行也能等，线程死了也不会卡死主线程。

### 3.7 为什么取消是「标记 + 用例边界检查」

取消有三种做法，代码选了第三种：

1. **杀线程**：`Thread` 没有安全终止接口，`PyThreadState_SetAsyncExc` 之类只会在下一次字节码边界生效，HTTP 连接会停在半路，`results` 里留下一条没有 `ok` 的行。
2. **每个步骤加检查点**：`executor` 的每个关键字都要感知取消，改动面从 `plans.py` 扩散到整个执行器，而且步骤内部（一次 `urlopen`）仍然停不下来。
3. **用例之间检查**：`request_cancel()` 只往 `_cancelled` 集合加 id（253-255 行），`_execute()` 在每条用例开始前查一次（284-286 行）。正在跑的那条**必须跑完**，它的结果照常计数（296-300 行），下一条不再开始。

实测（`ch44_extras.py` 第 3 组）：3 条用例，跑到 `c2` 时调 `request_cancel`，实际调用是 `['c1', 'c2']`，`c3` 没跑；进度停在 `total=3, done=2, percent=67`，终态 `cancelled`。这说明「取消」的语义是**承诺跑完当前这条**，不是立刻停。

关键区别：`cancel()` 只改库（156-164 行），**不会**往 `_cancelled` 集合里加 id。所以 `cancel()` 一个正在跑的执行，worker 的循环检查（285 行）根本看不见它，会把剩下的用例全部跑完；收尾时 304-309 行重新读一次状态，发现已经是 `cancelled` 就只记 `history` 并返回，避免 `cancelled → passed` 抛错。实测第 4 组：3 条全跑完，`status=cancelled` 但 `done=3, percent=100`。要真正中途停，得同时 `request_cancel()`；只调 `cancel()` 得到的是「标记为取消、活照干完」。

### 3.8 为什么 `max_attempts` 必须配 `strategy="retry-failed"`

重试循环在 287-295 行：`attempts` 从 1 数到 `plan.max_attempts`，每跑一次都把 `attempt` 放进 `run_case` 的入参（291 行）。跳出条件只有两个——这次成功，或者 `strategy == "serial"`（294-295 行）。于是：

- `serial`：第一次失败就 `break`，`max_attempts=3` **不会**重试同一条。实测调用是 `[('c1',1), ('c2',1), ('c3',1)]`，`c2` 只跑一次。
- `retry-failed`：失败的 `c2` 就地重试到第 3 次，然后继续 `c3`。实测调用是 `[('c1',1), ('c2',1), ('c2',2), ('c2',3), ('c3',1)]`。

注意 `retry-failed` 不是「先跑完整批、再统一重跑失败的」，而是**当前这条失败后就地重试**；名字里的 failed 指触发条件，不指执行阶段。两种策略都不会中止整批：`failed` 的那条记一次失败，循环继续下一条。如果业务要「一条失败就停整批」，那是第三种策略，本章没有实现。

`max_attempts` 被构造器卡在 1–3（54-55 行），默认 1。想让 `max_attempts=2` 有意义，必须同时把 `strategy` 写成 `retry-failed`；只改次数不改策略，是本章最容易踩的空操作。

## 4. 契约

```python
class PlanError(RuntimeError)

@dataclass
class Plan:
    id: str; name: str; project_id: str; env: str; case_ids: list[str]
    priority: int = 5; max_attempts: int = 1; strategy: str = "serial"
    def __post_init__(self) -> None          # 三条校验，失败抛 PlanError

def save_plan(store, plan: Plan) -> str
def load_plan(store, plan_id: str) -> Plan        # 查不到抛 PlanError
def transition(store, execution_id: str, to: str, **fields: Any) -> None
def submit(store, plan: Plan, idem_key: str = "", *, actor: str = "system") -> tuple[str, bool]
def cancel(store, execution_id: str) -> bool
class Dispatcher:
    def __init__(self, store, run_case: Callable[[dict[str, Any]], bool], *, workers: int = 1, poll: float = 0.02)
    def start(self) -> "Dispatcher"; def stop(self, timeout: float = 5.0) -> None
    def enqueue(self, plan: Plan, idem_key: str = "") -> str
    def request_cancel(self, execution_id: str) -> None
    def is_cancelled(self, execution_id: str) -> bool
    def wait(self, execution_id: str, timeout: float = 30.0) -> str
def progress(store, execution_id: str) -> dict
```

| 调用 | 参数 | 返回 | 抛错 |
| --- | --- | --- | --- |
| `submit` | 计划、幂等键、操作人 | `(execution_id, created)`；重放时 `created=False` 且 id 相同 | 计划非法时由 `Plan` 构造抛出；写库异常向上抛 |
| `enqueue` | 计划、幂等键 | 执行号字符串，入队后由 worker 取走 | 同上 |
| `transition` | 执行号、目标状态、其余字段走 `**fields`（如 `finished_at`） | `None` | 目标不在 `TRANSITIONS[current]` 时抛 `PlanError`；执行号不存在也抛 |
| `wait` | 执行号、超时秒数 | 终态字符串（`passed`/`failed`/`cancelled`） | 超时抛 `PlanError(f"等待执行超时：{execution_id}")` |

实测的三条构造期报错原文：`计划 p0 没有用例`、`未知策略：parallel（可选 serial / retry-failed）`、`max_attempts 只能是 1–3，再多就是掩盖问题`。`cancel` 对终态返回 `False`，对未完成执行改状态并返回 `True`。

### 4.1 契约不是口号：10 条测试各自钉住了什么

`labs/ch44-plans/ch44_cases.py` 里 10 个 `test_*` 函数就是上面这张表的可执行版本，跑 `pytest labs/ch44-plans -q` 全绿：

| 测试 | 断言的事实 |
| --- | --- |
| `test_plan_rejects_bad_input` | 空用例 / `strategy="shuffle"` / `max_attempts=9` 三组都抛 `PlanError` |
| `test_submit_is_idempotent` | 同键两次 `created` 为 `True/False` 且执行号相等 |
| `test_transition_is_one_way` | `queued→running→passed` 走通，`passed→running` 抛 `PlanError` |
| `test_dispatcher_runs_cases_in_order` | 单 worker 下调用顺序严格 `["c1","c2","c3"]` |
| `test_failed_case_does_not_stop_the_batch` | `c2` 失败后 `c3` 照跑，`status=failed, done=3, failed=1` |
| `test_progress_is_monotonic` | 两条用例跑完 `percent=100, total=2` |
| `test_cancel_queued_execution` | 排队中的执行取消后状态是 `cancelled` |
| `test_empty_queue_wait_returns_quickly` | 空队列 `run_pending()==0`，不阻塞 |
| `test_plan_roundtrip` | `save_plan` 再 `load_plan`，`case_ids` 与 `priority` 原样回来 |
| `test_runs_are_recorded_in_executions_table` | 执行行的 `status/plan_id/total` 与提交时一致 |

注意这些测试**没有覆盖**「运行中取消」：`test_cancel_queued_execution` 只取消还没被取走的执行（`submit` 之后直接 `cancel`）。运行中取消的竞态由 `ch44_extras.py` 第 3、4 组兜——测试不覆盖不等于不会发生，只是原来的 10 条没写。

## 5. 常见坑

- **NEVER** 用 `idem_key=""` 当「不幂等」以外的意思 —— 因为部分索引带 `WHERE idem_key <> ''`，空键根本不进索引，每次 `submit` 都是一个新执行。
- **NEVER** 绕过 `transition` 直接 `UPDATE executions SET status` —— 因为白名单校验（`TRANSITIONS`）只在 `transition()` 里做，绕过去就等于允许 `passed → running` 这类非法迁移；worker 收尾只信任库里的终态（306-309 行），不会替你纠正写坏的行。
- **NEVER** 以为 `request_cancel` 能立刻停 —— 因为检查点只在两条用例之间，正在跑的 `http` 步不受影响，取消是「承诺跑完当前这条」。
- **NEVER** 用 `cancel()` 当「停线程」 —— 因为它只改库，线程还在跑，收尾时照样撞上面的非法迁移。
- **NEVER** 把 `max_attempts` 调到 3 以上 —— 因为构造器直接拒绝，报错原文就是「再多就是掩盖问题」；超过三次说明该修用例而不是加次数。
- **NEVER** 指望「先提交的先跑」 —— 因为优先级只对**积压**生效：worker 一取走第一条，后面的顺序完全由优先级决定（实测 backlog `['b', 'c', 'a']`，逐条入队则是 `['a', 'b']`）。
- **NEVER** 把 `progress()["percent"] == 100` 当「通过」—— 因为分子是 `passed + failed`，只表示「跑完了」，不表示「跑对了」；3 条里 1 条失败仍是 100%，`status` 是 `failed`（实测见 7.1）。
- **NEVER** 以为 `cancel()` 会叫停正在跑的 worker —— 因为它只改库，`_cancelled` 集合里没有这个 id；循环只查集合（284-286），剩下的用例照跑，最后得到「状态 cancelled、活干完了」的执行（实测见 7.1 第 4 组）。

### 5.1 `progress()` 的分母陷阱

公式只有三行：`total` 取 `executions.total`（332-336 行），`done = passed + failed`（337 行），`percent = round(done / total * 100)`，`total` 为 0 时返回 0（345 行）。`total` 在 `submit()` 插入时就被冻成 `len(plan.case_ids)`（142 行），之后不再改。三个直接后果：

- **失败批也会到 100%**：3 条用例、1 条失败，`done=3`、`percent=100`，但 `status=failed`。进度条只回答「跑完没有」。
- **取消会把进度卡住**：`request_cancel` 在第 2 条后生效，`done=2`、`total=3`、`percent=67`，执行已经是终态，这个 67 不会再动。前端如果等 100% 才收尾，会一直等下去。
- **执行前改计划会让分母对不上**：`total` 在提交时冻结，`case_ids` 却在 `_execute()` 里重新 `load_plan()`（277 行）读取。实测提交 3 条、执行前把计划改成 4 条，跑完是 `total=3, done=4, percent=133`。要避免，只能在提交后把计划当不可变，或者执行时也用提交时的快照。

**含 `skipped` 时怎么算**：本章没有 `skipped` 状态，`executions` 也没有这一列（`labs/_shared/platform_kit/store.py:75-87`）。如果结果层引入 skip，它既不在 `passed` 也不在 `failed`，`done` 就永远少一块。两种自洽的算法：

| 口径 | 分子 | 分母 | 3 条里 1 条 skip 的结果 |
| --- | --- | --- | --- |
| skip 算「已处理」 | `passed + failed + skipped` | `total` | 100% |
| skip 不算进度 | `passed + failed` | `total - skipped` | 100% |

两种都能到 100%，区别是报告里「通过率」的分母跟哪个走。**不要**只给 `STATUSES` 加一个 `skipped` 就算完：`TERMINAL`、`TRANSITIONS`、`wait()` 全要跟着改，而且「跳过」本来就不是执行的生命周期状态。实测按当前公式代入 3 条、1 过 1 败 1 跳：`done=2, percent=67`；扣掉 skip 的分母才是 100%。

### 5.2 同一个幂等键点两次：一条记录、两个队列元素

`submit()` 的幂等分两层：

1. 先查（127-131 行）：`plan_id + idem_key` 已存在就直接返回旧执行号，`created=False`（132-133 行），连 `save_plan` 都不走。
2. 查不到再插（137-143 行）；并发下两个线程可能同时查不到，唯一索引让第二个 `INSERT` 抛异常，`except` 里再查一次，查到就返回旧号（144-151 行）。所以「先查后插」不是竞态漏洞，兜底在索引上。

实测（`ch44_extras.py` 第 2 组）：

```text
同键两次: created=True/False same=True rows=1
空键两次: created=True/True same=False rows=3
换一个键: created=True new=True rows=4
```

`rows=1` 是同一份计划、同一个 `idem_key` 提交两次后 `executions` 的行数——「点两次算一次」。空键两次变成 3 行（1 + 2），是因为部分索引带 `WHERE idem_key IS NOT NULL AND idem_key <> ''`（`labs/_shared/platform_kit/store.py:89-91`），空串根本不进索引，冲突无从发生。

但「一条记录」不等于「只入队一次」。`enqueue()` 在 `created=False` 时还会看状态：如果这条执行仍是 `queued`（比如进程重启后重新投递），它会再放一个 `_Job`（227-229 行）。同一个执行号在队列里出现两次，第一次跑成 `passed`，第二次 `_execute()` 会在 282 行要求 `passed → running`，直接抛 `非法状态迁移：passed → running`。实测第 7 组：`队列长度=2`、执行记录数=1、第二次执行抛错。所以幂等键保住的是**记录唯一**，不是**队列元素唯一**；UI 层应该在 `submit` 返回 `created=False` 时就不重复投递。

## 6. Skill 封装

技能名 `shenle-platform-kit`，本章片段的关键词是「计划 / 幂等 / 取消 / 优先级 / 重试」。

**本章对应的片段：**

- 触发语：「写一个回归计划」「重复提交会不会跑两次」「取消为什么不生效」「为什么它插队了」。
- 硬规则：幂等键由调用方给（发布号、分支 + commit），不由计划内容哈希；`strategy` 只有 `serial` 和 `retry-failed`；`max_attempts` 默认 1，要写 2 必须在计划说明里写清哪条用例在抖。
- 一份排查顺序：先看 `executions.idem_key` 是否为空，再看状态是不是 `cancelled`，最后看 `history` 有没有收尾记录。

**技能与代码的分工：**

| 归技能 | 归代码 |
| --- | --- |
| 幂等键怎么取、重试几次才合理、取消要等多久 | 唯一索引、`TRANSITIONS` 白名单 |
| 计划命名、优先级怎么排 | 优先级队列与 `_Job` 比较 |
| 「执行号对不上」时的排查路径 | `wait()` 的超时与终态轮询 |

## 7. 本章实操

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe -m pytest labs/ch44-plans -q
```

```text
..........                                                               [100%]
10 passed in 0.19s
```

平台层的冒烟脚本也覆盖了这条链路，同一份计划里能看到状态流转与进度（`_smoke_e2e.py` 实际输出的一行）：

```text
[OK] 进度: {'id': 'run-fbdc505303', 'status': 'passed', 'total': 1, 'done': 1, 'passed': 1, 'failed': 0, 'percent': 100}
```

下面是一段直接 `python -` 喂进去的探针，把状态机、三条校验、幂等与优先级一次问完：

```text
TRANSITIONS: {'queued': {'cancelled', 'running'}, 'running': {'failed', 'passed', 'cancelled'}, 'passed': set(), 'failed': set(), 'cancelled': set()}
PlanError: 计划 p0 没有用例
PlanError: 未知策略：parallel（可选 serial / retry-failed）
PlanError: max_attempts 只能是 1–3，再多就是掩盖问题
idem: True True False
index: 1
非法迁移: 非法状态迁移：running → queued（run-4fc4ce2380）
backlog order: ['b', 'c', 'a']
run order: ['a', 'b']
```

逐行读：`idem: True True False` 是两次 `submit` 的 `created`——第一次 `True`、第二次 `False`，而执行号两次相同，所以幂等真的发生在库里；`index: 1` 是 `sqlite_master` 里 `idx_executions_idem` 的条数；`非法迁移` 那行是先迁到 `running` 再要求回 `queued` 的结果。

### 7.1 `ch44_extras.py`：八组实测

`labs/ch44-plans/ch44_extras.py` 只用标准库，每组开一个独立的 `:memory:` 库，跑法：

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe labs\ch44-plans\ch44_extras.py
```

完整输出（2026-12-11 实跑；执行号每次不同，其余字段原样）：

```text
== 1. 五个状态、终态与非法迁移 ==
STATUSES: ('queued', 'running', 'passed', 'failed', 'cancelled')
TERMINAL: ('passed', 'failed', 'cancelled')
TRANSITIONS: {'queued': ['cancelled', 'running'], 'running': ['cancelled', 'failed', 'passed'], 'passed': [], 'failed': [], 'cancelled': []}
非法迁移 1: 非法状态迁移：running → queued（run-20fc811f48）
非法迁移 2: 非法状态迁移：passed → running（run-20fc811f48）
不存在的执行: 没有这个执行：run-missing
passed 的迁移集合: set()

== 2. 同一次计划点两次算几次 ==
同键两次: created=True/False same=True rows=1
空键两次: created=True/True same=False rows=3
换一个键: created=True new=True rows=4

== 3. 运行中取消：正在跑的那条怎么办 ==
跑过的用例: ['c1', 'c2']
run_pending 返回: 1 history: [('run-178de047fc', 'cancelled')]
progress: {'id': 'run-178de047fc', 'status': 'cancelled', 'total': 3, 'done': 2, 'passed': 2, 'failed': 0, 'percent': 67}
库里终态: cancelled

== 4. 运行中 cancel() 直接改库：终态守卫 ==
跑过的用例: ['c1', 'c2', 'c3']
run_pending 返回: 1 history: [('run-d036250937', 'cancelled')]
progress: {'id': 'run-d036250937', 'status': 'cancelled', 'total': 3, 'done': 3, 'passed': 3, 'failed': 0, 'percent': 100}
cancelled 的迁移集合: set()

== 5. 进度分母：total 在提交时冻结 ==
失败批: {'id': 'run-787d4cda7b', 'status': 'failed', 'total': 3, 'done': 3, 'passed': 2, 'failed': 1, 'percent': 100}
executions 列: ['id', 'plan_id', 'status', 'idem_key', 'queued_at', 'started_at', 'finished_at', 'total', 'passed', 'failed', 'error']
若 3 条中 1 条 skipped: 当前公式 done=2 percent=67 | 扣掉 skipped 后 percent=100
提交后改计划: {'id': 'run-1e57a4c453', 'status': 'passed', 'total': 3, 'done': 4, 'passed': 4, 'failed': 0, 'percent': 133}

== 6. max_attempts 在两种 strategy 下的实际行为 ==
serial: 调用=[('c1', 1), ('c2', 1), ('c3', 1)] status=failed done=3
retry-failed: 调用=[('c1', 1), ('c2', 1), ('c2', 2), ('c2', 3), ('c3', 1)] status=failed done=3

== 7. 同一个幂等键重复 enqueue：一条记录、两个队列元素 ==
执行号相同: True 队列长度: 2
第二次执行: 非法状态迁移：passed → running（run-5ec1628f0c）
执行记录数: 1

== 8. 等一条没人跑的执行 ==
wait 超时: 等待执行超时：run-572a9d53ab
```

逐组读：

- 第 1 组：`TERMINAL` 是三元组，`passed/failed/cancelled` 的迁移集合都是空集；两条非法迁移都在 `transition()` 里被拒，执行号不存在则报 `没有这个执行`。
- 第 2 组：同键 `created=True/False`、执行号相同、`rows=1`；空键 `created=True/True`、`rows=3`；换键再多一行。
- 第 3 组：`request_cancel` 在 `c2` 生效，`c3` 没跑，`done=2/3`、`percent=67`。
- 第 4 组：`cancel()` 只改库，3 条全跑完，`status=cancelled`、`done=3`、`percent=100`——终态守卫（306-309）防住了异常，但防不住多跑。
- 第 5 组：失败批 `percent=100`；执行前把计划从 3 条改成 4 条，`total=3, done=4, percent=133`。
- 第 6 组：`serial` 下 `c2` 只跑一次；`retry-failed` 下 `c2` 跑三次；两组 `done` 都按「用例条数」算，不按尝试次数算。
- 第 7 组：同一幂等键 `enqueue` 两次，队列长度 2、记录 1 条，第二次执行抛 `passed → running`。
- 第 8 组：没人跑的执行，`wait(timeout=0.05)` 抛 `等待执行超时：run-...`。

### 7.2 不用 worker 线程：`run_pending()` 手动挡

`ch44_extras.py` 全程用 `run_pending()`（同步、当前线程跑完队列）而不是 `start()`，因为这样每一步都可见。仓库自带的演示脚本 `labs/ch44-plans/ch44_cases.py` 也是同一套路，可以直接跑：

```powershell
.\.venv\Scripts\python.exe labs\ch44-plans\ch44_cases.py
```

实测输出：

```text
提交： run-41e63b0703 新建= True | 重复提交： run-41e63b0703 新建= False
初始状态： queued
跑完： failed | 进度 100 | 已跑 3 | 失败 1
调用顺序： ['c1', 'c2', 'c3']
第二条执行： passed
取消后： cancelled
```

这段输出把本章的五件事串成了一条线：

- `提交 -> 重复提交`：执行号相同、`新建` 从 `True` 变 `False`，幂等在库里生效。
- `初始状态：queued`：`submit` 只写库、不入队，所以刚提交时是排队态。
- `跑完：failed | 进度 100`：`c2` 失败没有拦住 `c3`，进度按「跑完」算到 100，但状态是 `failed`。
- `调用顺序：['c1','c2','c3']`：单 worker、同一队列，顺序等于 `case_ids`。
- `第二条执行：passed`：上一轮失败不影响下一轮，`enqueue` 带了新的执行号。
- `取消后：cancelled`：这一条是排队中取消（还没 `run_pending`），走的是 `cancel()` 的 `queued → cancelled` 路径。

想观察「取消把进度卡住」，把最后一步换成先 `enqueue` + `run_pending` 再 `cancel`，就会得到 `done < total` 的终态——那是 `ch44_extras.py` 第 3 组在做的事。

## 8. 自测

十道题都来自本章代码，答案紧跟在每题后面；先自己答一遍，再对照。

**1. 幂等键为什么不能放在进程内的字典里？**
因为「同一份计划提交两次」可能发生在两个进程、两次命令行、重启前后。内存字典只在同一个 `Dispatcher` 实例里有效，换进程就是全新字典；唯一索引在库里，谁提交都一样。
**2. `TRANSITIONS` 里 `passed` 对应的集合为什么是空的？**
`passed` 是终态，终态不再迁出。要重跑就 `submit` 一个新执行号，而不是把旧行改回 `running`——否则「这条执行通过过没有」会随最后一次操作变化，报告无法回溯。
**3. 取消为什么只检查「用例之间」？**
因为线程无法在任意指令处安全停下：正在跑的 `http` 请求没有中断点，硬停会留下半条结果。两条用例之间是唯一能保证「上一条结果完整、下一条还没开始」的位置。
**4. `max_attempts` 为什么卡在 1–3？**
一到三次足够覆盖一次抖动；再多，通过率就会靠重试撑起来，而失败原因永远不出现在报告里。报错原文把这句话写死了：`max_attempts 只能是 1–3，再多就是掩盖问题`。
**5. 优先级是怎么生效的？**
`enqueue` 把 `_Job(sort_key=(plan.priority, now))` 放进 `PriorityQueue`，worker `get()` 时按元组比较，数字小的先出。实测先入队三条再 `start()`，取出顺序是 `['b', 'c', 'a']`（优先级 1/5/9）；但如果 worker 已在跑，第一条一入队就被取走，优先级只剩排队意义。
**6. `skipped`、`timeout` 为什么不算状态？**
因为它们不是执行的生命周期阶段。`STATUSES` 只有五个（`labs/_shared/platform_kit/plans.py:23`），`timeout` 是 `wait()` 等不到终态时抛的 `PlanError`（`labs/_shared/platform_kit/plans.py:329`），`skipped` 属于结果层；重试次数存在 `attempts` 字段里。塞进状态机，`TERMINAL` 和 `progress()` 的分母都要跟着改，而「跳过」到底算不算跑完仍然没有答案。
**7. `transition` 拒了一次非法迁移，数据库有没有被改？**
没有。顺序是读状态（`labs/_shared/platform_kit/plans.py:106`）→ 查白名单（110-111 行）→ 才开事务 `UPDATE`（112-115 行），拒绝发生在写库之前。报错里带执行号，是为了在日志里对上到底是哪次执行被拒：`非法状态迁移：passed → running（run-...）`。
**8. `cancel()` 和 `request_cancel()` 到底该用哪个？**
两个都只做一半：`cancel()` 改库、不改 `_cancelled` 集合（`labs/_shared/platform_kit/plans.py:156-164`）；`request_cancel()` 改集合、不改库（`labs/_shared/platform_kit/plans.py:253-255`）。要「尽快停」就两个都调：先 `request_cancel` 让 worker 在下一个用例边界停，再 `cancel` 把状态落成 `cancelled`。只调 `cancel()` 会得到「状态已取消、用例全跑完」的执行。
**9. 有 `skipped` 时 `progress()` 的百分比怎么算才对？**
先承认 `progress()` 现在算不出来：`done = passed + failed`（`labs/_shared/platform_kit/plans.py:337`），`skipped` 不在其中。要么把它算进 `done`（分母仍是 `total`），要么从分母扣掉（`total - skipped`）。两种都能到 100%，但报告的「通过率」分母会不同；选一种写进文档，别让两个页面各算一套。
**10. 同一次计划点两次，到底跑几次？**
库里只有一条执行记录，`created` 第二次是 `False`，所以「算一次」。但如果调用方不看 `created`、照样 `enqueue`，队列里会有两个 `_Job`：第一条跑成 `passed`，第二条因 `passed → running` 被拒。幂等键保的是记录唯一，不是投递唯一——UI 层的按钮禁用仍然要做。

## 9. 延伸知识

- 唯一索引是**部分索引**：`WHERE idem_key IS NOT NULL AND idem_key <> ''`（`labs/_shared/platform_kit/store.py:89-91`）。这解释了为什么空键不幂等——索引里根本没有这一行，冲突无从发生。
- `_Job` 用 `order=True` 的 dataclass 而不是裸元组，是为了让 `execution_id` 跟着任务走却不参与比较（`compare=False`，`labs/_shared/platform_kit/plans.py:170-173`）。换成 `(priority, ts, id)` 元组，id 会参与排序，优先级相同的两条会按 id 字典序跑。
- `wait()` 不 `join` 线程而轮询数据库，副作用是「另一个进程的执行也能等」。代价是固定 0.02 秒的忙等：一次 `pytest` 里几十次查询，SQLite 上无感，换成网络库就得改成长轮询或事件通知（`labs/_shared/platform_kit/plans.py:322-329`）。
- 取消与收尾的竞态（`cancelled → passed`）已经用「收尾重读」挡住：`_execute()` 写完 `final` 后重新读一次状态，发现已是终态就记 `history` 并返回（`labs/_shared/platform_kit/plans.py:306-309`）。但这个守卫只保证不抛异常，不保证真的停下——`cancel()` 不写 `_cancelled`，worker 会跑完剩下的用例。所以「停得下来」靠 `request_cancel()`（253-255 行），「状态落库」靠 `cancel()`（156-164 行），两个入口只调一个都是半成品。

## 10. 学生常问

**Q：为什么状态只有五个？**
A：`queued / running / passed / failed / cancelled` 覆盖了一次执行的完整生命周期。加 `retrying` 之类的中间态会让「终态」定义模糊；重试次数记在字段里，不占状态。

**Q：`TERMINAL` 为什么要单独定义？**
A：因为「哪些状态不能再变」是唯一的判断依据。`wait()` 和 `cancel()` 都读同一个集合，才不会出现「已经 failed 又被改成 running」这种事。

**Q：`cancel()` 为什么不能直接把状态写成 cancelled？**
A：它要过 `transition()`：只有 queued/running 能取消，passed/failed 已经是终态，取消请求应该被拒绝而不是改写历史。

**Q：计划里的 `strategy` 有什么用？**
A：决定「失败的那条要不要就地重试」。`serial` 不重试（`max_attempts` 会被忽略），`retry-failed` 在当前用例上重试到 `max_attempts` 次再继续下一条（`labs/_shared/platform_kit/plans.py:287-295`）。两种都不会中止整批；控制见 `labs/ch44-plans/ch44_extras.py`。

## 11. 面试题

**Q1：为什么用线程池 + 队列，而不是 asyncio？**
A：执行器是同步阻塞的 HTTP 调用，线程池改动最小；asyncio 要重写执行器。选型标准是「谁的代码改动少」，不是「谁更时髦」。

**Q2：队列满了怎么办？**
A：拒绝新计划并返回明确错误，而不是无限堆积。堆积会让「排队时间」变成不可解释的延迟，最终表现为「平台很慢」。

**Q3：`progress()` 怎么算才不会跳变？**
A：用终态计数当分子、总数当分母，且分子只增不减。用「已完成/总数」而不是「已开始/总数」，进度条才不会回退。

**Q4：worker 挂了，running 的执行怎么办？**
A：启动时做一次对账：把 `running` 但没有心跳的记录改回 `failed`（或 `queued` 重排），并写一条原因。不做对账，这些记录会永远卡在 running。

**Q5：异步执行对测试用例有什么新要求？**
A：用例必须可重入，且不能依赖执行顺序；数据准备要幂等，否则重试就会撞唯一键。
