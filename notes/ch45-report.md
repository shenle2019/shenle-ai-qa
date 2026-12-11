# 第 45 章 · 报告、门槛与通过率对比

执行完一批用例，手里只有一堆 `results` 行。报告要回答三个问题：这批到底过没过、给谁看、和上一次比是变好还是变坏。代码在 `labs/_shared/platform_kit/report.py`（262 行）。除了 `flaky` 与 `load_outcomes` 收一个 `store` 跑只读 SQL，其余都是纯函数——输入 `list[Outcome]`，输出字符串或字典，不碰网络、不写库。

## 0. 在这台平台上的位置

平台左侧栏的「项目报告 / 概览的通过率」就是这一章的能力。

- **它负责**：把一堆结果行变成三种出口（Markdown / JUnit / HTML），再用门槛决定「这批能不能过」。
- **它不负责**：不做失败归因、不发通知、不做趋势图——那是 ch35 与 ch38 的内容。
- **在平台上看到的**：平台首页那个「通过率 78%」和「最近 10 次执行」，就是本章 `summarize` 与 `gate` 的输出。

### 0.1 三种读法，三种字段诉求

同一批 `Outcome`，三个出口真正读到的字段并不一样：

| 出口 | 谁读 | 真正读的字段 | 完全不读的 |
| --- | --- | --- | --- |
| `to_markdown` | 人（PR 评论、群聊） | `name`、`ok`、`duration_ms`、`attempts`、`error`（截 80 字符），外加汇总里的 `total`/`passed`/`failed`/`pass_rate`/`duration_ms`/`p95_ms`/`flaky` | `case_id`、`steps` |
| `to_junit` | CI 的测试报告解析器 | `plan_name`（写成 `classname`）、`name`、`duration_ms`（换成秒、三位小数）、`ok`、`error` | `attempts`、`steps`、`case_id`、`pass_rate`、`p95_ms` |
| `gate` | 流水线退出码（`ok`） | 只按名字从 `stats` 里取三个键：`pass_rate`、`failed`、`p95_ms` | 任何一条用例的 `name` 与 `error` |

为什么不能一份通吃：三种读者对「多一个字段」的容忍度完全不同。人要知道「哪条、为什么」，所以 Markdown 必须带 `error` 原文；CI 解析器只认 `testsuite`/`testcase`/`failure` 这套结构，多塞自定义属性不会更聪明，只会更容易解析失败；门禁更极端——它连失败原因都不该看，只看聚合数，否则同一批结果会因为文案改动而换一个结论。

这条分工在代码里是硬的：`to_junit` 的函数体里根本没有 `attempts`（`labs/_shared/platform_kit/report.py:89-111`），`gate` 也从不下钻到单条 `Outcome`，只把 `summarize` 的结果递给规则（`labs/_shared/platform_kit/report.py:185-193`）。

## 1. 知识地图

- `Outcome`（22-43）：报告的唯一输入结构，一行对应 `results` 表的一行。
- `summarize`（46-62）：总数、通过率、总耗时、p95、flaky 计数。
- `to_markdown` / `to_junit` / `to_html`（65-142）：同一份数据的三种出口。
- `GateRule` / `gate`（148-193）：把「过没过」拆成可配的规则，返回 `blocking` 与 `warnings` 两组。
- `compare`（199-215）：两次执行之间谁坏了、谁修了。
- `flaky`（218-242）：跨执行查数据库，找「既通过又失败」的用例。
- `load_outcomes`（245-262）：把库里的结果行还原成 `Outcome`。

下游是 CI：`to_junit` 的结果直接喂给流水线的测试报告解析器，`gate` 的 `ok` 决定退出码。这一步错了，后面所有报告都是装饰。

## 2. 核心概念

| 概念 | 一句话定义 | 落点（文件:行号） |
| --- | --- | --- |
| `Outcome` | 报告输入：`case_id`/`name`/`ok`/`duration_ms`/`attempts`/`error`/`steps` | `platform_kit/report.py:22-43` |
| `summarize` | 汇总成 `total`/`passed`/`failed`/`pass_rate`/`duration_ms`/`p95_ms`/`flaky` | `platform_kit/report.py:46-62` |
| `to_markdown` | 五列表格，给 PR 评论与人读 | `platform_kit/report.py:65-86` |
| `to_junit` | JUnit XML，给 CI 解析器读 | `platform_kit/report.py:89-111` |
| `to_html` | 单文件 HTML，给存档与分享 | `platform_kit/report.py:114-142` |
| `GateRule` | 一条规则：指标 + 比较符 + 阈值 + 级别（`block`/`warn`） | `platform_kit/report.py:148-169` |
| `DEFAULT_RULES` | 默认三条：通过率 ≥ 0.95、失败数 ≤ 0、p95 ≤ 2000ms | `platform_kit/report.py:172-176` |
| `gate` | 按规则算 `blocking` 与 `warnings`，`ok` 只看 blocking | `platform_kit/report.py:179-193` |
| `compare` | 两次执行对比：`broke`/`fixed`/`new`/`gone`/`delta` | `platform_kit/report.py:199-215` |
| `flaky` | SQL 找「runs ≥ 2 且 0 < ok_runs < runs」的用例 | `platform_kit/report.py:218-242` |
| `load_outcomes` | 从 `results` 表还原 `Outcome` 列表，按 rowid | `platform_kit/report.py:245-262` |

三行实测输出能把整条链路串起来：`summarize` 给数、`to_junit` 给 CI、`flaky` 给「谁在抖」。它们读的是同一批 `Outcome`，不存在「报告里的通过率和 JUnit 里的对不上」这种问题。

### 2.1 `steps` 与 `case_id`：报告里没人读，但别删

`Outcome.steps` 一路被存进来（`labs/_shared/platform_kit/report.py:32`）、被 `as_dict` 原样吐出（`labs/_shared/platform_kit/report.py:42`），但把 `report.py` 从头到尾 grep 一遍会发现：没有任何一个渲染函数读过 `.steps`。它在这里只是「跟着结果走」的负载，给报告之外的调试与回放用。

`case_id` 则是另一种情况——三种出口都不打印它，但它是 `compare` 的对齐键（`labs/_shared/platform_kit/report.py:201-204`）。名字可以改、顺序可以变，`case_id` 变了就是另一条用例，`broke`/`fixed` 会算错。

顺带一个文档与代码不一致的地方：`Outcome` 的 docstring 说 `error`、`steps`、`evidence` 都是给人定位用的（`labs/_shared/platform_kit/report.py:24`），但 dataclass 里并没有 `evidence` 字段（`labs/_shared/platform_kit/report.py:26-32`）。真正的 evidence 在 executor 的 `CaseResult` 与 `results.evidence_json` 列里，报告层拿不到，也没打算拿。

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
  否决了什么——用 `summarize()["flaky"]`（`attempts > 1 and ok`）。为什么——那个数的定义是「重试后通过」，只反映单次执行里的重试；抖动的定义是「历史上既通过又失败」，跨执行才看得见。两者会同时非零也会各自为零，不能互相替代。
- **p95 用排序取位而不是平均值**：选了什么——`p95 = durations[min(len - 1, max(0, math.ceil(len * 0.95) - 1))]`，先排序再取位（`labs/_shared/platform_kit/report.py:53`）。
  否决了什么——平均耗时。为什么——平均会被大量快用例拉平，一条 3 秒的慢用例几乎看不出来；p95 才能暴露「最后 5% 到底慢到什么程度」。取位用 `ceil` 而不是 `int`：两个样本 `[10, 2400]` 时 `ceil(1.9)-1 = 1`，拿到 2400；用 `int` 会拿到第 0 个 10，慢用例永远触发不了阈值。

### 3.1 为什么 `gate()` 返回原因列表而不是布尔

一次真实调用（`labs/ch45-report/ch45_extras.py` 第 2 组）长这样：

```text
默认三条 -> ['pass_rate=0.75 >= 0.95', 'failed=1 <= 0'] + ['p95_ms=3100 <= 2000']
ok = False （只看 blocking，warnings 不参与）
把阈值提到 1.0 -> ['pass_rate=0.75 >= 1']
指标名拼错 -> ['passrate=0 >= 0.95']
未知比较符 -> ValueError: 未知比较符：!=
空列表 -> ['pass_rate=0 >= 0.95']
```

布尔 `False` 只回答「没过」，列表回答「哪几条不满足、实际值多少、阈值多少」。差别在四个具体场景里：

1. **一次给全**。通过率和失败数同时不达标时，列表一次列出两条，改完一起验；布尔只能逼你「改一条、重跑一次」，而重跑一次要几分钟。
2. **日志可 grep**。`blocking` 的每一项都是 `名字=实际值 符号 阈值` 的定长串，CI 日志里直接搜 `pass_rate=` 就能定位；布尔没有可搜的东西。
3. **三态可分**。`warnings` 与 `blocking` 分开，`ok` 只取 `not blocking`（`labs/_shared/platform_kit/report.py:193`）。布尔无法表达「过了但有警告」，硬塞就只能把警告升级成失败或直接丢掉。
4. **拼错规则名时能自证**。`GateRule.check` 用 `stats.get(self.name, 0) or 0` 取值（`labs/_shared/platform_kit/report.py:158`），规则名写成 `passrate` 时读到 0，原因串是 `passrate=0 >= 0.95`——你一眼能看出「这个指标根本不存在」，因为真是 0 的通过率会写成 `pass_rate=0`。返回布尔时，你只会看到一个没有解释的 `False`。

有一个真实的读法陷阱：守卫串里没有「期望/实际」字样，`pass_rate=0.75 >= 0.95` 出现在 `blocking` 里，意思是「0.75 不满足 >= 0.95」。`check` 对通过与否都会拼同一个格式（`labs/_shared/platform_kit/report.py:169`），`gate` 只把没通过的留下（`labs/_shared/platform_kit/report.py:190-192`）。所以读法是固定的：**左边实际、右边阈值，符号是要求**。

`GateRule.check` 对未知比较符直接抛 `ValueError`（`labs/_shared/platform_kit/report.py:167-168`），也是同一个理由：一个拼错的 `!=` 如果静默返回 `False`，你会以为「这批真没过」，实际是规则写错了。

### 3.2 通过率的分母里，该不该有 skipped

先看这个 kit 的事实：`Outcome` 只有 `ok: bool`（`labs/_shared/platform_kit/report.py:28`），没有第三态；`results.ok` 是 `INTEGER NOT NULL` 的 0/1（`labs/_shared/platform_kit/store.py:98`）；`summarize` 的分母就是 `len(items)`，分子是 `sum(1 for o in items if o.ok)`（`labs/_shared/platform_kit/report.py:47-49,58`），中间没有任何跳过分支。

所以「跳过」只能由调用方编码，实测三种编码给出三个不同结论：

```text
记成通过 -> pass_rate = 1.0    | gate.ok = True
记成失败 -> pass_rate = 0.6667 | gate.ok = False
不入 results -> 分母 = 2 | pass_rate = 1.0 | gate.ok = True
```

（三条用例里两条真通过、一条跳过；脚本第 5 组，函数在 `labs/ch45-report/ch45_extras.py:165-186`。）

该选哪个，取决于报告里的通过率想表达什么：

- **「已执行用例的通过率」**：跳过不该进分母，否则分母被稀释。但本 kit 做不到「剔除并单独报数」——`Outcome` 没有 `skipped` 字段，`to_markdown` 也没有这一列，你只能在传参前把它从列表里拿掉，然后自己在 `extra` 里补一句「另有 1 条跳过」。
- **「计划覆盖率/放行判断」**：跳过必须被看见，不能悄悄消失。记成 `ok=True` 最危险——它同时骗过 `pass_rate` 和 `gate`，一条「灰度没开」能把整批送上线。
- **记成 `ok=False`** 是最差的一种：`DEFAULT_RULES` 里 `failed <= 0` 是 block 级（`labs/_shared/platform_kit/report.py:174`），一条环境未就绪就能把整批拦下，而它根本不是被测系统的问题。

结论：分母不该含 skipped，但「不含」的前提是报告里另有一列把 skipped 数说清楚。当前 kit 没有这个字段，属于报告层修不了的事——要给 `Outcome` 加 `status` 三态并改 `summarize`，那是 kit 变更。在改之前，团队必须统一一种编码并写进规范，不能三个人三种记法。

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
| `to_junit` | 计划名 + 结果列表 | XML 字符串，含 `testsuite`/`testcase`/`failure` | 不抛；`&`/`<`/`>`/`"` 由 `quoteattr`/`escape` 处理，XML 1.0 非法控制字符不处理（见 §5） |
| `gate` | 结果列表 + 规则 | `{ok, blocking, warnings, stats}`，说明文字形如 `pass_rate=0.5 >= 0.95` | `GateRule.check` 遇未知比较符抛 `ValueError` |
| `compare` | 这次结果 + 上次结果（`current` 在前） | `pass_rate_before`/`pass_rate_now`/`delta`/`duration_delta_ms`/`broke`/`fixed`/`new`/`gone` | 不抛 |
| `flaky` | store + 项目号 + `window`（关键字参数） | `[{case_id, name, runs, ok_runs, flaky_rate}]` | 库异常向上抛 |

`GateRule.check` 返回的说明文字无论通过与否都会生成（`pass_rate=1.0 >= 0.95` 也照写），所以 CI 日志里能看到「哪条规则、拿什么值、跟谁比」。

## 5. 常见坑

- **NEVER** 手拼 JUnit 字符串 —— 因为名字里一个 `&` 就让解析器整份文件报错；实测计划名 `p&1` 必须写成 `name="p&amp;1"`，走 `quoteattr` 才有这行输出。`quoteattr` 还会把换行写成 `&#10;`、把含 `"` 的值改用单引号包起来（实测输出 `name='&lt;html&gt; "错误" &amp; 页'`）。
- **NEVER** 把 warnings 当 blocking 报给发布流程 —— 因为 `ok` 只取 `not blocking`，p95 超标只进 `warnings`；反过来把 warn 升级成 block，一次数据库抖动就能拦住整条发布。
- **NEVER** 用 `summarize()["flaky"]` 找抖动用例 —— 因为它的条件是 `attempts > 1 and ok`（`labs/_shared/platform_kit/report.py:61`），数的是「重试后通过」；执行器把用例的 `attempts` 取成所有步骤里最大的那个（`labs/_shared/platform_kit/executor.py:343`），所以它可能非零，但它看不见「昨天过、今天挂」。要真名单得调 `flaky(store, project_id)`。
- **NEVER** 只贴通过率就说「和上次一样」 —— 因为 0.9 对 0.9 可能修好 3 条又坏了 3 条，得看 `compare()["broke"]` 与 `fixed` 两个列表。
- **NEVER** 把原始日志直接塞进 `error` —— 因为 `escape`/`quoteattr` 只处理 `&`、`<`、`>`、`"`、`'`，XML 1.0 的非法控制字符会原样留在文档里；实测 `\x00`、`\x0B`、`\x1F` 三种都让 `ET.fromstring` 报 `not well-formed (invalid token): line 4, column 25`，生成的 XML 长 239 字符，人眼看着完好。清洗要在入库前做，`to_junit` 没有这层兜底。
- **NEVER** 在 `GateRule` 里写错指标名 —— 因为 `check` 用 `stats.get(self.name, 0) or 0` 取值（`labs/_shared/platform_kit/report.py:158`），拼成 `passrate` 会读到 0，`>= 0.95` 永远不过，原因串却是 `passrate=0 >= 0.95`，看起来像「通过率真的是 0」。
- **NEVER** 在 `to_html` 的产物里引外链 —— 因为它的定位是「离线单文件」，实测 4 条用例的 1096 字符里 `含 http: False | 含 <script: False`；引一个 CDN 进来，断网打开就是白屏。
- **NEVER** 假定 Markdown 表格只被 `|` 弄坏 —— 因为 `name` 的 `|` 已经转义了（`labs/_shared/platform_kit/report.py:82`），真正的坑是换行：用例名写成 `两行\n名字`，表格会多出一行 `名字 | 1 ms | 1 |  |`，整张表从那一行起错位；另一个坑是截断顺序——先 `replace("|", "\\|")` 再 `[:80]`（`labs/_shared/platform_kit/report.py:81`），80 是转义后的长度，而 `name` 根本不截断，120 字的名字会把整行撑到 222 字符。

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

`(174, 191, 757)` 是同一份一条用例的结果在 Markdown / JUnit / HTML 三种格式下的字符数——HTML 最重，因为它自带样式。

### 7.1 `ch45_extras.py`：八组实验与真实输出

新脚本 `labs/ch45-report/ch45_extras.py`（标准库 + `platform_kit.report`，不碰网络；第 7 组用内存库）把同一批四条结果喂给三种出口，再逐个撞边界。跑法：

```powershell
.\.venv\Scripts\python.exe labs\ch45-report\ch45_extras.py
```

第 1 组的完整输出（真实终端粘贴，下同）：

```text
report.py: labs\_shared\platform_kit\report.py

=== 1) 同一批 Outcome：Markdown / JUnit / gate 各读各的 ===
summarize: {"total": 4, "passed": 3, "failed": 1, "pass_rate": 0.75, "duration_ms": 3760, "p95_ms": 3100, "flaky": 0}
--- to_markdown（全文 12 行 / 297 字符）
# 回归计划 执行报告

- 用例：4 条，通过 3，失败 1，通过率 75.0%
- 耗时：合计 3760 ms，p95 3100 ms
- 重试后通过（可能是环境抖动）：0 条

| 结果 | 用例 | 耗时 | 尝试 | 失败原因 |
| --- | --- | --- | --- | --- |
| ✅ | 正常登录 | 120 ms | 1 |  |
| ✅ | 错误密码 | 90 ms | 1 |  |
| ❌ | 超长昵称 | 3100 ms | 2 | 断言失败 eq status：期望 400，实际 500 |
| ✅ | 并发下单 | 450 ms | 1 |  |
--- to_junit（全文 490 字符）
<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="回归计划" tests="4" failures="1" errors="0" time="3.760">
  <testcase classname="回归计划" name="正常登录" time="0.120">
  </testcase>
  <testcase classname="回归计划" name="错误密码" time="0.090">
  </testcase>
  <testcase classname="回归计划" name="超长昵称" time="3.100">
    <failure message="断言失败 eq status：期望 400，实际 500">断言失败 eq status：期望 400，实际 500</failure>
  </testcase>
  <testcase classname="回归计划" name="并发下单" time="0.450">
  </testcase>
</testsuite>
--- gate
ok = False
blocking = ['pass_rate=0.75 >= 0.95', 'failed=1 <= 0']
warnings = ['p95_ms=3100 <= 2000']
--- to_html: 1096 字符 | 含 http: False | 含 <script: False
```

从这 30 行能读出三件格式之外的事：

- Markdown 的表格把 `attempts=2` 印成「尝试」列（第 3 行那条），JUnit 里没有这个信息——同一条用例在两种报告里能回答的问题不一样。
- `testsuite` 只有 `tests`/`failures`/`errors`/`time` 四个属性，`errors="0"` 是写死的（`labs/_shared/platform_kit/report.py:108`）：这个 kit 不区分「断言失败」与「执行出错」，一律记 `failure`。
- `classname` 填的是计划名而不是用例类名（`labs/_shared/platform_kit/report.py:98`），所以 CI 会把整份计划渲染成一个类下的 N 个方法。

第 3 组的转义输出：

```text
=== 3) JUnit 转义：& < > " ' 与控制字符 ===
<testsuite name="p&amp;1" tests="3" failures="0" errors="0" time="0.020">
  <testcase classname="p&amp;1" name="p&amp;1" time="0.000">
  <testcase classname="p&amp;1" name='&lt;html&gt; "错误" &amp; 页' time="0.010">
  <testcase classname="p&amp;1" name="it's" time="0.010">
解析后 name 还原为: ['p&1', '<html> "错误" & 页', "it's"]
解析后 testsuite name: p&1
--- 控制字符：escape 不处理 XML 1.0 非法字符
  chr(0x00) -> 生成 239 字符, ET.ParseError: not well-formed (invalid token): line 4, column 25
  chr(0x0B) -> 生成 239 字符, ET.ParseError: not well-formed (invalid token): line 4, column 25
  chr(0x1F) -> 生成 239 字符, ET.ParseError: not well-formed (invalid token): line 4, column 25
--- 换行：quoteattr 把它写成字符引用，读回来还在
  XML 原文: <failure message="第一行&#10;第二行">第一行
  写进去: '第一行\n第二行' -> 读出来: '第一行\n第二行'
```

三个细节值得对着看：

1. 含 `"` 的值被 `quoteattr` 改用**单引号**包起来（`name='&lt;html&gt; "错误" &amp; 页'`），所以源码里双引号、单引号两种属性写法都会出现——解析器眼里等价，正则匹配时不等价。
2. `&`、`<`、`>` 全被转成实体，连 `>` 也转（`&gt;`），尽管 XML 里 `>` 可以不转。多转不影响正确性，只影响你按原文 grep 输出。
3. 控制字符一个都没处理。生成的 239 字符 XML 人眼完全正常，`ET.fromstring` 在 `line 4, column 25` 直接拒绝——CI 那边看到的是「报告解析失败」，而不是「某条用例失败」。

第 5、6、8 组的关键行：

```text
=== 5) 跳过用例怎么记：三种编码，三个通过率 ===
记成通过 -> pass_rate = 1.0 | gate.ok = True
记成失败 -> pass_rate = 0.6667 | gate.ok = False
不入 results -> 分母 = 2 | pass_rate = 1.0 | gate.ok = True
Outcome 字段: ['case_id', 'name', 'ok', 'duration_ms', 'attempts', 'error', 'steps']
results 表字段里没有 skipped： True

=== 6) p95 取位、空输入与分母 ===
[10, 2400] -> p95_ms = 2400
1..20 -> p95_ms = 19 （第 19 个，不是最大）
空列表 gate -> False ['pass_rate=0 >= 0.95']

=== 8) compare：两次通过率一样，内容全换了 ===
{"pass_rate_now": 0.5, "pass_rate_before": 0.5, "delta": 0.0, "duration_delta_ms": 10, "broke": ["c1"], "fixed": ["c3"], "new": [], "gone": []}
```

第 4 组（Markdown 表格）的长名字行太长，这里只留结构：

```text
'| ✅ | a\\|b | 1 ms | 1 |  |'
'| ✅ | 两行'
'名字 | 1 ms | 1 |  |'
失败原因单元格长度: 222
名字单元格没截断: True
```

一个 120 字的名字会把整行撑到 222 字符；一个带 `\n` 的名字会让表格多出一行，从那里开始列对齐全乱。这两个都不是 `|` 的问题。

### 7.2 复现本章所有数字的四条命令

| 命令 | 它证明什么 |
| --- | --- |
| `.\.venv\Scripts\python.exe labs\ch45-report\ch45_extras.py` | 八组断言全过，末行 `ASSERTIONS_OK` |
| `.\.venv\Scripts\python.exe -m pytest labs\ch45-report -q` | 本章 11 条用例仍全绿 |
| `.\.venv\Scripts\python.exe scripts\_check_notes_links.py` | 笔记里每条 `labs/...py:行号` 都真实存在且不越界 |
| `.\.venv\Scripts\python.exe -c "from pathlib import Path; print(len(Path('notes/ch45-report.md').read_text(encoding='utf-8').splitlines()))"` | 行数达标（≥ 410） |

四条里任何一条红，都不该说「这一章写完了」。

### 7.3 三种输出的大小，和信息密度

同一批 4 条用例，实测三种格式的体量：

| 格式 | 字符数 | 行数 | 字符/条用例 |
| --- | --- | --- | --- |
| Markdown | 297 | 12 | ≈74 |
| JUnit | 490 | 12 | ≈123 |
| HTML | 1096 | 14 | ≈274 |

JUnit 比 Markdown 重 1.6 倍，重在结构：每个用例都要摊开成 `<testcase>` 开闭标签加 `classname`/`name`/`time` 三个属性。HTML 再重一倍多，但行数只多 2 行——它的重量几乎全在内联样式里，不在结构里。三者里 Markdown 最省，所以 PR 评论里贴它；不是另外两个不好，是它们各自有专门的消费者。

反过来，别拿 Markdown 当归档格式：它省略了 `classname`、`errors`、`time` 的秒级精度，也丢了 `steps`。三个月后要复盘「那次为什么慢」，能回答的只有 JUnit 和库里的原始行。

## 8. 自测问答

**1. 三种格式分别给谁看？**
Markdown 给人（PR 评论、群里贴一行结论）；JUnit 给 CI 的测试报告解析器（它只认 `testsuite`/`testcase`/`failure` 这套字段）；HTML 给离线存档和分享（单文件、无外链、无脚本，发出去双击就能开）。三种读者要的字段并不一样，§0.1 那张表是这一题的完整答案。
**2. 为什么 JUnit 必须转义，不转义会怎样？**
因为 XML 把 `&`、`<`、`"` 当语法字符。计划名 `p&1` 不转义就变成 `name="p&1"`，解析器直接报「实体未定义」，整份报告作废；实测正确输出是 `name="p&amp;1"`，解析回来还是 `p&1`。
**3. `blocking` 和 `warnings` 为什么必须分开？**
前者决定 `ok`、决定流水线红不红；后者只是提醒。默认规则里通过率与失败数是 `block`、p95 是 `warn`：慢了不该拦发布，失败了必须拦。混成一个列表，要么误拦要么漏拦。
**4. `compare` 的 `broke` 与 `fixed` 怎么算？**
按 `case_id` 对齐：`broke` 是上次 `ok` 这次不 `ok`，`fixed` 是上次不 `ok` 这次 `ok`。实测两次都是 `pass_rate: 0.5`、`delta: 0.0`，但 `broke: ["c1"]`、`fixed: ["c3"]`——修好一条、同时坏了一条。
**5. `flaky` 的判定条件是什么？`summarize` 里那个数是同一回事吗？**
不是。SQL 侧：同一 `project_id` 下 `runs >= 2` 且 `0 < ok_runs < runs`，即「历史上既通过过也失败过」，实测 4 次里 2 次通过 → `flaky_rate: 0.5`。`summarize` 侧的条件是 `attempts > 1 and ok`，数的是「这条用例这次重试后过了」；实测造一条 `attempts=2, ok=True` 得 1，而 `attempts=3, ok=False` 得 0。
**6. JUnit 里的 `errors="0"` 是算出来的吗？**
不是，是写死的（`labs/_shared/platform_kit/report.py:108`）。这个 kit 不区分 failure 与 error，所有不通过的用例都写成 `<failure>`，所以 `errors` 永远是 0。CI 上「0 errors」不代表没有异常，只代表这个生成器没报过 error。
**7. 用例名里带换行，Markdown 表格会怎样？**
表格从那一行起错位。实测名字 `两行\n名字` 渲染成两行：`| ✅ | 两行` 和 `名字 | 1 ms | 1 |  |`，第二行只有四个单元格，人读是错的、机器读更是错的。`|` 已经被转义（`labs/_shared/platform_kit/report.py:82`），换行没有。
**8. 两个样本 `[10, 2400]`，`p95_ms` 是 10 还是 2400？**
2400。取位是 `math.ceil(2 * 0.95) - 1 = 1`，拿排序后的第 2 个（`labs/_shared/platform_kit/report.py:53`）。样本 1..20 时 `p95_ms = 19`——是第 19 个，不是最大值。写成 `int()` 才会得到 10，那个版本会让 2 秒的 warn 永不触发。
**9. 一次空执行能不能过门禁？**
不能。`summarize([])` 的 `pass_rate` 是 0.0（`labs/_shared/platform_kit/report.py:58`），默认规则 `pass_rate >= 0.95` 直接阻塞，实测 `gate([])["ok"] = False`、`blocking = ['pass_rate=0 >= 0.95']`。这是刻意的：没有任何结果的执行不该被当成「全过」。
**10. 把跳过的用例记成 `ok=True` 会怎样？**
通过率虚高、门禁放行。实测两条真通过 + 一条跳过记成通过，`pass_rate = 1.0`、`gate.ok = True`；记成失败则 `pass_rate = 0.6667`、`gate.ok = False`；干脆不入库则分母变 2、`pass_rate = 1.0`。三种编码三个结论，团队必须先统一一种（见 §3.2）。

## 9. 延伸知识

- **p95 用 `math.ceil` 而不是 `int`**（`labs/_shared/platform_kit/report.py:53`）。`int(2 * 0.95) - 1 = 0`，两个样本会取到最小值；写成 `math.ceil` 才取到第 2 个，代价是 n=20 时 `p95_ms` 取第 19 个（19，而不是最大值 20）。样本越少，这一舍一入对 warn 的影响越大——`p95_ms <= 2000` 在 n=2 时几乎不会触发。
- **docstring 与字段表不一致**：`Outcome` 的注释提到 evidence（`labs/_shared/platform_kit/report.py:24`），字段里却没有；`steps` 存了每一步明细（`labs/_shared/platform_kit/report.py:32`），但 `to_markdown`、`to_junit`、`to_html` 一个都没读它，`save_result` 也只是原样落库（`labs/_shared/platform_kit/executor.py:422-443`）。想从报告里看「哪一步挂了」，得自己遍历 `steps`。
- **JUnit 的 `classname` 填的是计划名**（`labs/_shared/platform_kit/report.py:98`）。这是为了满足 schema 必填字段，代价是 CI 会把整份计划渲染成同一个类下的 N 个方法，按类聚合时看不出「哪组用例更差」。要分组就得让 `classname` 带上模块名，那已经超出「计划级报告」的定位。
- **`load_outcomes` 按 `rowid` 排序**（`labs/_shared/platform_kit/report.py:248`）。拿回来的是插入顺序，不是计划里的用例顺序；`rowid` 甚至可能因为 vacuum 或重建而变。要按计划顺序展示，排序责任在调用方。
- **JUnit 的 schema 只认 `tests`/`failures`/`errors`/`time`**，没有「跳过数」的位置（`labs/_shared/platform_kit/report.py:108`）。所以哪怕将来给 `Outcome` 加了 skipped，这个生成器也得先决定把它写成 `<skipped/>`（JUnit 有这一元素）还是干脆不报——不报就是现在这样，CI 上「跳过」彻底不可见。

## 10. 学生常问

**Q：同一份结果为什么要出三种读者版（Markdown / JUnit / HTML）？**
A：Markdown 给人看、JUnit 给 CI 看、HTML 给分享看。三者的字段诉求不同：JUnit 只需要 case + 状态 + 耗时，Markdown 还要失败原因，HTML 还要配置指纹与门槛结论。

**Q：门槛要不要写在代码里？**
A：写在配置里、代码只负责执行。写死的话，换个项目就要改代码，CI 里的阈值也没法按环境调。

**Q：`gate()` 为什么返回原因列表而不是布尔？**
A：布尔只能回答「过没过」，列表能回答「哪条不满足、差多少」。后者才是人能行动的。

**Q：报告里的 p95 和平均值冲突怎么办？**
A：以 p95 为准。平均值会被少数快请求拉低，掩盖长尾；报告两个数都写，但门槛只看 p95。

**Q：Markdown 里写「失败 1」，JUnit 里 `failures="1"`，两边会不会对不上？**
A：正常情况下不会——两个数都来自 `summarize` 返回的 `stats['failed']`（Markdown 在 `labs/_shared/platform_kit/report.py:71`，JUnit 在 `labs/_shared/platform_kit/report.py:108`）。会不一致的场景只有一个：有人把 `to_markdown` 的输出复制进文档后又改了数字，报告就不再有单一事实来源。要改就改数据，不要改文本。

**Q：`steps` 里有每一步明细，为什么不写进报告？**
A：因为三种读者都不需要它。Markdown 一行一条用例是为了扫读，展开 steps 会让表变成几十行；JUnit 的 schema 里放 steps 要么塞进 `<system-out>`（污染日志），要么拼进 `message`（污染失败原因）。当前实现索性不读 `steps`（`labs/_shared/platform_kit/report.py:32` 定义了它，`to_markdown`/`to_junit`/`to_html` 都没碰），要用就自己从库里取。

## 11. 面试题

**Q1：一份测试报告最少要有哪几项？**
A：总数、通过数、通过率、失败清单（含原因）、耗时分布、配置指纹。缺任一项，报告都无法支撑一次决策。

**Q2：怎么让报告可信？**
A：每个数字能反查。通过率来自 `results` 行数，耗时要写来源（客户端计时还是服务端），配置指纹要能对上快照。

**Q3：JUnit XML 里最容易错的是什么？**
A：转义。失败信息里的 `<`、`&`、换行必须转义，否则 CI 直接解析失败——这不是「显示难看」，是「报告没了」。比这三个字符更阴的是 XML 1.0 非法控制字符（`\x00`–`\x08` 之类）：`escape` 不管它们，生成的 XML 人眼正常，`ET.fromstring` 在 `line 4, column 25` 报 `not well-formed (invalid token)`，症状看起来像「CI 挂了」而不是「用例挂了」。

**Q6：报告里怎么表达「跳过了 N 条」？**
A：本 kit 没有这能力——`Outcome` 只有 `ok` 布尔（`labs/_shared/platform_kit/report.py:28`），`results.ok` 是 `NOT NULL` 的 0/1（`labs/_shared/platform_kit/store.py:98`），JUnit 那边也没有 `<skipped/>` 的生成逻辑。要么在 `extra` 里手写一句，要么先把跳过从列表里剔除再单独报数（见 §3.2），三条路各有代价，团队得先统一。

**Q4：失败率突然升高，报告能帮你做什么？**
A：先分组再归因：按模块、按接口、按错误类型分组，看是全局上升还是集中在某几个用例；集中在少数用例通常是环境/数据问题，全局上升才更像被测系统退化。

**Q5：报告要不要留存历史？**
A：要，但要轻。留最近 N 次的摘要（通过率、p95、指纹）就够做趋势；全量结果落库，按需查。
