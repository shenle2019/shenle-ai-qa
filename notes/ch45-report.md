# 第 45 章 · 报告、门槛与通过率对比

执行完一批用例，手里只有一堆 `results` 行。报告要回答三个问题：这批到底过没过、给谁看、和上一次比是变好还是变坏。代码在 `labs/_shared/platform_kit/report.py`（258 行），全部由纯函数组成——输入是 `list[Outcome]`，输出是字符串或字典，不碰网络也不写库。

## 0. 在这台平台上的位置

平台左侧栏的「项目报告 / 概览的通过率」就是这一章的能力。

- **它负责**：把一堆结果行变成三种出口（Markdown / JUnit / HTML），再用门槛决定「这批能不能过」。
- **它不负责**：不做失败归因、不发通知、不做趋势图——那是 ch35 与 ch38 的内容。
- **在平台上看到的**：平台首页那个「通过率 78%」和「最近 10 次执行」，就是本章 `summarize` 与 `gate` 的输出。

## 1. 知识地图

- `Outcome`（21-42）：报告的唯一输入结构，一行对应 `results` 表的一行。
- `summarize`（45-59）：总数、通过率、总耗时、p95、flaky 计数。
- `to_markdown` / `to_junit` / `to_html`（62-138）：同一份数据的三种出口。
- `GateRule` / `gate`（144-189）：把「过没过」拆成可配的规则，返回 `blocking` 与 `warnings` 两组。
- `compare`（195-211）：两次执行之间谁坏了、谁修了。
- `flaky`（214-238）：跨执行查数据库，找「既通过又失败」的用例。
- `load_outcomes`（241-258）：把库里的结果行还原成 `Outcome`。

下游是 CI：`to_junit` 的结果直接喂给流水线的测试报告解析器，`gate` 的 `ok` 决定退出码。这一步错了，后面所有报告都是装饰。

## 2. 核心概念

| 概念 | 一句话定义 | 落点（文件:行号） |
| --- | --- | --- |
| `Outcome` | 报告输入：`case_id`/`name`/`ok`/`duration_ms`/`attempts`/`error`/`steps` | `platform_kit/report.py:21-42` |
| `summarize` | 汇总成 `total`/`passed`/`failed`/`pass_rate`/`duration_ms`/`p95_ms`/`flaky` | `platform_kit/report.py:45-59` |
| `to_markdown` | 五列表格，给 PR 评论与人读 | `platform_kit/report.py:62-82` |
| `to_junit` | JUnit XML，给 CI 解析器读 | `platform_kit/report.py:85-107` |
| `to_html` | 单文件 HTML，给存档与分享 | `platform_kit/report.py:110-138` |
| `GateRule` | 一条规则：指标 + 比较符 + 阈值 + 级别（`block`/`warn`） | `platform_kit/report.py:144-165` |
| `DEFAULT_RULES` | 默认三条：通过率 ≥ 0.95、失败数 ≤ 0、p95 ≤ 2000ms | `platform_kit/report.py:168-172` |
| `gate` | 按规则算 `blocking` 与 `warnings`，`ok` 只看 blocking | `platform_kit/report.py:175-189` |
| `compare` | 两次执行对比：`broke`/`fixed`/`new`/`gone`/`delta` | `platform_kit/report.py:195-211` |
| `flaky` | SQL 找「runs ≥ 2 且 0 < ok_runs < runs」的用例 | `platform_kit/report.py:214-238` |
| `load_outcomes` | 从 `results` 表还原 `Outcome` 列表，按 rowid | `platform_kit/report.py:241-258` |

三行实测输出能把整条链路串起来：`summarize` 给数、`to_junit` 给 CI、`flaky` 给「谁在抖」。它们读的是同一批 `Outcome`，不存在「报告里的通过率和 JUnit 里的对不上」这种问题。

## 3. 设计取舍

- **三种格式，三个读者**：选了什么——`to_markdown` 给人（PR 评论、聊天窗）、`to_junit` 给 CI（解析器按 `testsuite`/`testcase` 认结果）、`to_html` 给离线存档（单文件、无外链、无脚本）。
  否决了什么——只输出一种「万能格式」。为什么——JUnit 的字段集是为机器设计的，人读不了；Markdown 的表格 CI 不认；HTML 塞进 CI 只会被当附件忽略。
- **JUnit 全部走 `quoteattr` / `escape`**：选了什么——属性值用 `quoteattr`，文本节点用 `escape`，`classname`、`name`、`message` 一处不漏。
  否决了什么——`f'<testcase name="{item.name}" ...>'` 手拼。为什么——用例名里有 `&`、`<`、`"` 是常态（`p&1` 实测就变成了 `name="p&amp;1"`）；一处不转义，整个 XML 文件对解析器就是废的，而且报错指向行号，排查半天。
- **`gate` 的 blocking 与 warnings 分开**：选了什么——返回 `{ok, blocking, warnings, stats}`，`ok = not blocking`；默认三条里前两条 `block`、p95 那条 `warn`。
  否决了什么——一个布尔 `passed`，或者全放一起算「有问题」。为什么——通过率不达标必须让流水线红；p95 超标只是变慢，该提醒不该拦发布。混在一起，要么变慢把人拦在门外，要么真失败被当提醒放过。
- **`compare` 算 `broke` / `fixed` 而不是只给两个通过率**：选了什么——按 `case_id` 对齐，`broke` = 上次过、这次不过；`fixed` = 上次不过、这次过；另有 `new` 与 `gone`。
  否决了什么——只报 `pass_rate_before` 与 `pass_rate_now` 两个数。为什么——0.9 → 0.9 看起来没变化，可能是修好 3 条又坏了 3 条；`broke` 列表直接告诉你是哪 3 条。
- **`flaky` 走 SQL 而不是内存统计**：选了什么——`JOIN executions/plans`，按 `project_id` 过滤、`HAVING runs >= 2`、`0 < ok_runs < runs`。
  否决了什么——用 `summarize()["flaky"]`（`attempts > 1 and ok`）。为什么——抖动的定义是「历史上既通过又失败」，跨执行才看得见；重试次数只反映单次执行，而且执行器把 `attempts` 硬写成 1，这条路径恒为 0。
- **p95 用排序取位而不是平均值**：选了什么——`p95 = durations[max(0, int(len * 0.95) - 1)]`，先排序再取位。
  否决了什么——平均耗时。为什么——平均会被大量快用例拉平，一条 3 秒的慢用例几乎看不出来；p95 才能暴露「最后 5% 到底慢到什么程度」。

## 4. 契约

```python
@dataclass
class Outcome:
    case_id: str; name: str; ok: bool
    duration_ms: int = 0; attempts: int = 1; error: str = ""
    steps: list[dict] = field(default_factory=list)

def summarize(outcomes: Iterable[Outcome]) -> dict
def to_markdown(plan_name: str, outcomes: Iterable[Outcome], *, extra: str = "") -> str
def to_junit(plan_name: str, outcomes: Iterable[Outcome]) -> str
def to_html(plan_name: str, outcomes: Iterable[Outcome]) -> str

@dataclass
class GateRule:
    name: str; op: str; value: float; level: str = "block"
    def check(self, stats: Mapping[str, Any]) -> tuple[bool, str]

DEFAULT_RULES: tuple[GateRule, ...]
def gate(outcomes: Iterable[Outcome], rules: Iterable[GateRule] = DEFAULT_RULES) -> dict
def compare(current: Iterable[Outcome], previous: Iterable[Outcome]) -> dict
def flaky(store, project_id: str, *, window: int = 20) -> list[dict]
def load_outcomes(store, execution_id: str) -> list[Outcome]
```

| 调用 | 参数 | 返回 | 抛错 |
| --- | --- | --- | --- |
| `summarize` | `Outcome` 列表（空列表也合法） | 七个键的字典；空输入时 `pass_rate=0`、`p95_ms=0` | 不抛 |
| `to_junit` | 计划名 + 结果列表 | XML 字符串，含 `testsuite`/`testcase`/`failure` | 不抛；非法字符在生成前已被转义 |
| `gate` | 结果列表 + 规则 | `{ok, blocking, warnings, stats}`，说明文字形如 `pass_rate=0.5 >= 0.95` | `GateRule.check` 遇未知比较符抛 `ValueError` |
| `compare` | 这次结果 + 上次结果（`current` 在前） | `pass_rate_before`/`pass_rate_now`/`delta`/`duration_delta_ms`/`broke`/`fixed`/`new`/`gone` | 不抛 |
| `flaky` | store + 项目号 + `window`（关键字参数） | `[{case_id, name, runs, ok_runs, flaky_rate}]` | 库异常向上抛 |

`GateRule.check` 返回的说明文字无论通过与否都会生成（`pass_rate=1.0 >= 0.95` 也照写），所以 CI 日志里能看到「哪条规则、拿什么值、跟谁比」。

## 5. 常见坑

- **NEVER** 手拼 JUnit 字符串 —— 因为名字里一个 `&` 就让解析器整份文件报错；实测 `p&1` 必须写成 `name="p&amp;1"`，走 `quoteattr` 才有这行输出。
- **NEVER** 把 warnings 当 blocking 报给发布流程 —— 因为 `ok` 只取 `not blocking`，p95 超标只进 `warnings`；反过来把 warn 升级成 block，一次数据库抖动就能拦住整条发布。
- **NEVER** 用 `summarize()["flaky"]` 找抖动用例 —— 因为判定是 `attempts > 1 and ok`，而 `run_case` 把 `attempts` 硬写成 1（`executor.py:322`），这条路径恒为 0；要真名单得调 `flaky(store, project_id)`。
- **NEVER** 只贴通过率就说「和上次一样」 —— 因为 0.9 对 0.9 可能修好 3 条又坏了 3 条，得看 `compare()["broke"]` 与 `fixed` 两个列表。
- **NEVER** 在 `to_html` 的产物里引外链 —— 因为它的定位是「离线单文件」，实测 903 字节里 `外链: False | script: False`；引一个 CDN 进来，断网打开就是白屏。
- **NEVER** 相信 Markdown 表格的用例名 —— 因为 `to_markdown` 只转义失败原因的 `|`，不转义 `name`；实测用例名 `a|b` 会原样落成 `| ✅ | a|b | 1 ms | 1 |  |`，多出一列。

## 6. Skill 封装

技能名 `shenle-platform-kit`，本章片段的关键词是「报告 / 门槛 / 通过率 / 抖动 / JUnit」。

**本章对应的片段：**

- 触发语：「这批要不要放行」「给我一份能贴 PR 的报告」「和昨天比坏了哪些」「哪些用例在抖」。
- 硬规则：报告只从 `results` 表生成，不手抄数字；JUnit 只经 `to_junit` 产出；放行判断只由 `gate` 的 `ok` 决定，不另写 if。
- 一份对照表：Markdown 贴 PR / JUnit 进 CI / HTML 存档，三选一按场景挑，不混用。

**技能与代码的分工：**

| 归技能 | 归代码 |
| --- | --- |
| 选哪种格式、门槛阈值定多少、抖动要不要立刻修 | `quoteattr` 转义、`p95` 取位 |
| 「通过率掉了但 broke 是空的」怎么解释 | `gate` 的 blocking/warnings 分组 |
| 报告里该写结论还是只贴表 | `compare` 的 broke/fixed 计算 |

## 7. 本章实操

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe -m pytest labs/ch45-report -q
```

```text
........                                                                 [100%]
11 passed in 0.11s
```

冒烟脚本里三种格式与门槛都跑过一遍（`_smoke_e2e.py` 实际输出）：

```text
[OK] 报告汇总: {'total': 1, 'passed': 1, 'failed': 0, 'pass_rate': 1.0, 'duration_ms': 0, 'p95_ms': 0, 'flaky': 0}
[OK] 门槛: (True, [], [])
[OK] 三种格式长度: (174, 191, 757)
[OK] JUnit 结构: True
[OK] flaky 扫描: []
```

`(174, 191, 757)` 是同一份一条用例的结果在 Markdown / JUnit / HTML 三种格式下的字符数——HTML 最重，因为它自带样式。下面这段探针把失败、门槛、对比、抖动一次跑完：

```text
summarize: {'total': 2, 'passed': 1, 'failed': 1, 'pass_rate': 0.5, 'duration_ms': 2410, 'p95_ms': 10, 'flaky': 0}
gate: {'ok': False, 'blocking': ['pass_rate=0.5 >= 0.95', 'failed=1 <= 0'], 'warnings': []}
JUnit 头: <testsuite name="p&amp;1" tests="2" failures="1" errors="0" time="2.410">
md lines: 10
html len: 903 | 外链: False | script: False
compare: {'pass_rate_now': 0.6667, 'pass_rate_before': 0.6667, 'delta': 0.0, 'duration_delta_ms': 0, 'broke': ['c2'], 'fixed': ['c1'], 'new': ['c3'], 'gone': ['c4']}
flaky: [{'case_id': 'c1', 'name': '抖动', 'runs': 3, 'ok_runs': 2, 'flaky_rate': 0.33}]
load_outcomes: [('c1', True, 12, 1)]
```

`compare` 那行是本章最该看的一行：两次通过率都是 0.6667、`delta: 0.0`，但 `broke: ['c2']`、`fixed: ['c1']`——数字没变，内容全换了。只看通过率的人会以为「很稳定」。

## 8. 自测问答

**1. 三种格式分别给谁看？**
Markdown 给人（PR 评论、群里贴一行结论）；JUnit 给 CI 的测试报告解析器（它只认 `testsuite`/`testcase`/`failure` 这套字段）；HTML 给离线存档和分享（单文件、无外链、无脚本，发出去双击就能开）。
**2. 为什么 JUnit 必须转义，不转义会怎样？**
因为 XML 把 `&`、`<`、`"` 当语法字符。计划名 `p&1` 不转义就变成 `name="p&1"`，解析器直接报「实体未定义」，整份报告作废；实测正确输出是 `name="p&amp;1"`。
**3. `blocking` 和 `warnings` 为什么必须分开？**
前者决定 `ok`、决定流水线红不红；后者只是提醒。默认规则里通过率与失败数是 `block`、p95 是 `warn`：慢了不该拦发布，失败了必须拦。混成一个列表，要么误拦要么漏拦。
**4. `compare` 的 `broke` 与 `fixed` 怎么算？**
按 `case_id` 对齐：`broke` 是上次 `ok` 这次不 `ok`，`fixed` 是上次不 `ok` 这次 `ok`。实测同一批里 `broke: ['c2']`、`fixed: ['c1']`，而通过率两边都是 0.6667。
**5. `flaky` 的判定条件是什么？为什么 `summarize` 里那个永远是 0？**
SQL 侧：同一 `project_id` 下 `runs >= 2` 且 `0 < ok_runs < runs`，即「既通过过也失败过」；实测 3 次里 2 次通过 → `flaky_rate: 0.33`。`summarize` 侧的条件是 `attempts > 1 and ok`，而执行器把 `attempts` 硬写成 1，所以恒为 0。

## 9. 延伸知识

- p95 的取位公式在样本少时会取到最小值：`int(2 * 0.95) - 1 = 0`，于是 `[10, 2400]` 的 `p95_ms` 是 10（实测），`p95_ms <= 2000` 的 warn 永远不会触发。要修就是 `math.ceil(len * 0.95) - 1`，但这是库的取舍，笔记只记录现象。
- `to_markdown` 只在写失败原因时对 `|` 做 `replace`（78 行），用例名不处理；`to_junit` 则对 `name`、`classname`、`message` 一律 `quoteattr`。同一个字段在两种格式里待遇不同，这正是「坑」那一节的由来。
- `to_junit` 的 `time` 是秒、三位小数：`2410ms` 写成 `time="2.410"`。CI 一般按秒解析，别把毫秒直接填进去，否则耗时会被放大一千倍。
- `load_outcomes` 按 `rowid` 排序（`ORDER BY rowid`），拿到的是插入顺序而不是计划里的用例顺序。要「按计划顺序展示」，排序责任在调用方，不在这个函数。

## 10. 学生常问

**Q：同一份结果为什么要出三种读者版（Markdown / JUnit / HTML）？**
A：Markdown 给人看、JUnit 给 CI 看、HTML 给分享看。三者的字段诉求不同：JUnit 只需要 case + 状态 + 耗时，Markdown 还要失败原因，HTML 还要配置指纹与门槛结论。

**Q：门槛要不要写在代码里？**
A：写在配置里、代码只负责执行。写死的话，换个项目就要改代码，CI 里的阈值也没法按环境调。

**Q：`gate()` 为什么返回原因列表而不是布尔？**
A：布尔只能回答「过没过」，列表能回答「哪条不满足、差多少」。后者才是人能行动的。

**Q：报告里的 p95 和平均值冲突怎么办？**
A：以 p95 为准。平均值会被少数快请求拉低，掩盖长尾；报告两个数都写，但门槛只看 p95。

## 11. 面试题

**Q1：一份测试报告最少要有哪几项？**
A：总数、通过数、通过率、失败清单（含原因）、耗时分布、配置指纹。缺任一项，报告都无法支撑一次决策。

**Q2：怎么让报告可信？**
A：每个数字能反查。通过率来自 `results` 行数，耗时要写来源（客户端计时还是服务端），配置指纹要能对上快照。

**Q3：JUnit XML 里最容易错的是什么？**
A：转义。失败信息里的 `<`、`&`、换行必须转义，否则 CI 直接解析失败——这不是「显示难看」，是「报告没了」。

**Q4：失败率突然升高，报告能帮你做什么？**
A：先分组再归因：按模块、按接口、按错误类型分组，看是全局上升还是集中在某几个用例；集中在少数用例通常是环境/数据问题，全局上升才更像被测系统退化。

**Q5：报告要不要留存历史？**
A：要，但要轻。留最近 N 次的摘要（通过率、p95、指纹）就够做趋势；全量结果落库，按需查。
