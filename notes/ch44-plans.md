# 第 44 章 · 测试计划、幂等执行与协作取消

一条用例回答「这次调用对不对」，计划回答「一批用例怎么排队、失败了要不要再来一次、同一份计划点两次算几次」。代码在 `labs/_shared/platform_kit/plans.py`（311 行），它不跑用例，只维护 `executions` 表里的一行状态，再把用例喂给 ch43 的 `Executor`。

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
- `Dispatcher`（176-294）：worker 线程从优先队列取活，逐条跑用例。
- `progress`（297-311）：按 `executions` 的计数算百分比。

状态只有五个：`queued`、`running`、`passed`、`failed`、`cancelled`（`STATUSES`，23 行）。`TERMINAL` 只含后三个——「终态」只定义一处，`wait()` 与 `cancel()` 都读它，不各自维护一份列表。

上下游：`Dispatcher` 用 ch41 的 `load_cases` 取用例、用 ch43 的 `Executor.run_case` 跑单条、用 `save_result` 落库；ch45 的报告从 `executions.status` 与 `results` 反推通过率。

## 2. 核心概念

| 概念 | 一句话定义 | 落点（文件:行号） |
| --- | --- | --- |
| `Plan` | 计划：`case_ids` + `strategy` + `max_attempts` + `priority` | `platform_kit/plans.py:38-67` |
| `PlanError` | 计划层错误：校验、非法迁移、等待超时 | `platform_kit/plans.py:34` |
| `TRANSITIONS` | 状态迁移白名单，五个状态、八条边 | `platform_kit/plans.py:25-31` |
| `transition` | 唯一的状态写入口，先查当前态再判白名单 | `platform_kit/plans.py:105-115` |
| `submit` | 建执行号并返回 `(execution_id, created)` | `platform_kit/plans.py:118-153` |
| `idem_key` | 幂等键，落在唯一索引上，不是内存字典 | `platform_kit/plans.py:127-151` |
| `cancel` / `request_cancel` | 前者改库，后者只往内存集合里放标记 | `platform_kit/plans.py:156-164`、`226-232` |
| `Dispatcher` | 持有优先队列、worker 线程与取消集合 | `platform_kit/plans.py:176-294` |
| `_Job` | 队列元素，`sort_key=(priority, 时间)` | `platform_kit/plans.py:170-173` |
| `wait` | 轮询数据库到终态，超时抛 `PlanError` | `platform_kit/plans.py:287-294` |
| `progress` | `done / total` 的四舍五入百分比 | `platform_kit/plans.py:297-311` |

`_Job` 用 `@dataclass(order=True)`：`sort_key` 参与比较，`execution_id` 标 `compare=False`。这样队列里放的是对象而不是裸元组，取出来还能知道这是哪个执行；`PriorityQueue` 按 `sort_key` 排，优先级相同再比时间，时间几乎不会撞。

## 3. 设计取舍

- **幂等键靠数据库唯一索引**：选了什么——`executions` 上有 `CREATE UNIQUE INDEX idx_executions_idem ON executions (plan_id, idem_key) WHERE idem_key IS NOT NULL AND idem_key <> ''`，`submit` 先查、撞车再查一次。
  否决了什么——进程内 `dict` 记「这个键提交过」。为什么——CI 的两次命令行、重启后的重跑、两个 worker 进程都不共享内存；只有库能当唯一事实来源。
- **状态机单向**：选了什么——`TRANSITIONS` 把 `queued → running/cancelled`、`running → passed/failed/cancelled` 写死，终态集合为空。
  否决了什么——任何地方直接 `UPDATE executions SET status=?`。为什么——状态是报告与取消的唯一依据；终态能被改回去，「这次执行算不算数」就永远说不清，只能靠时间戳猜。
- **取消是协作式的**：选了什么——`request_cancel` 只往 `_cancelled` 集合加 id，`_execute` 在**每两条用例之间**检查一次（258-259），正在跑的用例不会被中断。
  否决了什么——杀线程，或者给每一步加取消检查点。为什么——Python 线程杀不干净，连接会停在半路、结果行会缺一半；「跑完当前用例再停」是唯一能保证结果完整的位置。
- **`Plan.__post_init__` 三条校验**：选了什么——空 `case_ids`、未知 `strategy`、`max_attempts` 不在 1–3，构造时就抛 `PlanError`。
  否决了什么——运行到一半才发现计划是空的，或者把 10 次重试当成「更稳」。为什么——空计划跑起来只会得到一个 0/0 的执行；重试超过 3 次基本是在拿重试掩盖不稳定，原文写的就是「再多就是掩盖问题」。
- **优先级数字小的先跑**：选了什么——`sort_key=(plan.priority, _now())` 进 `PriorityQueue`，默认 5，1 最高。
  否决了什么——FIFO，或者数字大的先跑。为什么——FIFO 下一条冒烟用例会被 200 条夜间用例堵住；「数字小 = 更急」和运维里 `nice` 值的方向一致。
- **worker 是线程、`wait()` 轮询数据库**：选了什么——`start()` 起 `daemon` 线程 `worker-N`，`wait()` 固定每 0.02 秒查一次状态直到终态，超时抛 `PlanError`。
  否决了什么——`Thread.join()` 或 `concurrent.futures` 的 `result()`。为什么——执行状态已经落库了，等库比等线程更通用：另一个进程提交的执行也能等，线程死了也不会卡死主线程。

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

## 5. 常见坑

- **NEVER** 用 `idem_key=""` 当「不幂等」以外的意思 —— 因为部分索引带 `WHERE idem_key <> ''`，空键根本不进索引，每次 `submit` 都是一个新执行。
- **NEVER** 绕过 `transition` 直接 `UPDATE executions SET status` —— 因为取消与收尾会撞车：`cancel()` 已把行改成 `cancelled`，worker 收尾再调 `transition(..., "passed")` 就抛 `非法状态迁移：cancelled → passed`，daemon 线程直接死掉、`history` 为空。
- **NEVER** 以为 `request_cancel` 能立刻停 —— 因为检查点只在两条用例之间，正在跑的 `http` 步不受影响，取消是「承诺跑完当前这条」。
- **NEVER** 用 `cancel()` 当「停线程」 —— 因为它只改库，线程还在跑，收尾时照样撞上面的非法迁移。
- **NEVER** 把 `max_attempts` 调到 3 以上 —— 因为构造器直接拒绝，报错原文就是「再多就是掩盖问题」；超过三次说明该修用例而不是加次数。
- **NEVER** 指望「先提交的先跑」 —— 因为优先级只对**积压**生效：worker 一取走第一条，后面的顺序完全由优先级决定（实测 backlog `['b', 'c', 'a']`，逐条入队则是 `['a', 'b']`）。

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
........                                                                 [100%]
10 passed in 0.15s
```

平台层的冒烟脚本也覆盖了这条链路，同一份计划里能看到状态流转与进度（`_smoke_e2e.py` 实际输出的一行）：

```text
[OK] 进度: {'id': 'run-95b326616d', 'status': 'passed', 'total': 1, 'done': 1, 'passed': 1, 'failed': 0, 'percent': 100}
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

## 8. 自测问答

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

## 9. 延伸知识

- 唯一索引是**部分索引**：`WHERE idem_key IS NOT NULL AND idem_key <> ''`（`platform_kit/store.py:89-91`）。这解释了为什么空键不幂等——索引里根本没有这一行，冲突无从发生。
- `_Job` 用 `order=True` 的 dataclass 而不是裸元组，是为了让 `execution_id` 跟着任务走却不参与比较（`compare=False`）。换成 `(priority, ts, id)` 元组，id 会参与排序，优先级相同的两条会按 id 字典序跑。
- `wait()` 不 `join` 线程而轮询数据库，副作用是「另一个进程的执行也能等」。代价是固定 0.02 秒的忙等：一次 `pytest` 里几十次查询，SQLite 上无感，换成网络库就得改成长轮询或事件通知。
- 取消与收尾的竞态（`cancelled → passed`）在 `plans.py:156-164` 的 docstring 里写着「运行中的只打标记」，但代码是直接 `transition`。这是已知缺口：要么 worker 收尾前重读状态再决定，要么给 `transition` 加一条 `cancelled → passed` 的例外并在报告里标注「已被取消」。

## 10. 学生常问

**Q：为什么状态只有五个？**
A：`queued / running / passed / failed / cancelled` 覆盖了一次执行的完整生命周期。加 `retrying` 之类的中间态会让「终态」定义模糊；重试次数记在字段里，不占状态。

**Q：`TERMINAL` 为什么要单独定义？**
A：因为「哪些状态不能再变」是唯一的判断依据。`wait()` 和 `cancel()` 都读同一个集合，才不会出现「已经 failed 又被改成 running」这种事。

**Q：`cancel()` 为什么不能直接把状态写成 cancelled？**
A：它要过 `transition()`：只有 queued/running 能取消，passed/failed 已经是终态，取消请求应该被拒绝而不是改写历史。

**Q：计划里的 `strategy` 有什么用？**
A：决定「失败了要不要继续」。`serial` 失败即停（保住现场），`continue` 跑完全部（拿到全貌）。两种都需要，取决于这次是排障还是回归。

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
