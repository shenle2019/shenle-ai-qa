# 第 43 章 · 用例与关键字执行器

一条用例 = 一串步骤，每步是「关键字 + 参数」。执行器要做四件事：把 `{{var}}` 换成值、按顺序分发关键字、遇到失败停下、把每一步的请求与响应整理成能落库的结构。代码在 `labs/_shared/platform_kit/executor.py`（428 行），属于「测试全栈知识库」的平台层。

## 0. 在这台平台上的位置

平台左侧栏的「接口自动化 · 单接口 / 场景执行」就是这一章的能力。

- **它负责**：一条用例从「读配置」到「出断言结果」的全部动作：渲染变量、发请求、断言、抽值回写。
- **它不负责**：不排队、不管重试策略、不生成报告——这三件事分别归 ch44 与 ch45。
- **在平台上看到的**：平台里点某条接口的「调试」，背后就是本章的 `Executor.run_case`；返回的那份 `CaseResult` 会原样进执行记录。

## 1. 知识地图

读这一章的顺序就是数据流的方向：

- `Context`（39-61）：三层变量桶，一条用例共用一份。
- `render` / `pick`（64-91）：把 `{{var}}` 换成值，把 `data.items.0.id` 取出来。
- `Assertion` / `parse_assertions`（97-174）：把断言从「一行字符串」统一成对象。
- `Executor.run_case`（278-334）：按 `steps` 逐条分发，失败即停，异常收成结果。
- `StepResult` / `CaseResult`（180-231）：结果结构，一行对应 `results` 表的一行。
- `save_result`（407-428）：落库；ch45 的报告只读这张表。

上下游：ch41 的 `Config.for_env()` 提供 `Context(env=...)`；ch44 的 worker 只消费 `CaseResult.ok` 这个布尔；ch45 的 `load_outcomes` 从 `results` 反序列化回 `Outcome`。执行器本身不碰数据库，也不知道「计划」是什么——这是它能被单独测试的原因。

## 2. 核心概念

| 概念 | 一句话定义 | 落点（文件:行号） |
| --- | --- | --- |
| `Context` | 三层作用域容器：`case` / `env` / `global_` | `platform_kit/executor.py:39-61` |
| `get` / `put` | 按 case → env → global 找键；写默认只写 case | `platform_kit/executor.py:51-61` |
| `render` | 递归替换 `{{var}}`；整串只有一个占位符时返回原值 | `platform_kit/executor.py:64-75` |
| `pick` | 点号路径取值，支持 `items.0.id` 这类列表下标 | `platform_kit/executor.py:78-91` |
| `Assertion` | 一条断言：`op` + `target` + `path` + `expect` | `platform_kit/executor.py:97-136` |
| `parse_assertions` | 把字符串写法与字典写法统一成 `Assertion` 列表 | `platform_kit/executor.py:139-174` |
| `Executor` | 持有 transport、base_url、默认头与超时 | `platform_kit/executor.py:256-405` |
| `run_case` | 逐步分发，失败即停，把异常收成 `CaseResult` | `platform_kit/executor.py:278-334` |
| `StepResult` / `CaseResult` | 步骤级与用例级结果，可直接落库 | `platform_kit/executor.py:180-231` |
| `save_result` | 写 `results` 表，steps 与 evidence 存 JSON | `platform_kit/executor.py:407-428` |

六个内置关键字：`http`、`status`、`json`、`extract`、`sleep`、`echo`（`keywords()` 从 `kw_` 前缀的方法名扫出来，345-346）。

## 3. 设计取舍

- **作用域顺序 case → env → global**：选了什么——读的时候从窄到宽找，写的时候只写 `case`，`extract` 要显式 `scope="global"` 才往上传。
  否决了什么——全局一个大字典，或者让 env 覆盖 case。为什么——用例的临时值必须能盖住环境默认值（环境 `page_size: 20`、用例写 5 就该是 5）；反过来 env 盖 case，刚 `extract` 出来的值在同一条用例里就读不到了。
- **整串单占位符返回原值**：选了什么——`VAR_RE.fullmatch` 命中就直接 `return ctx.get(...)`，不转字符串。
  否决了什么——一律 `sub` 成 `str`。为什么——`{{page_size}}` 要能以 int 进 query，`{{flag}}` 要保住 `False`，转成 `"false"` 之后后端照样判真；混在句子里的仍走拼接，`page={{page_size}}` 得到 `'page=5'`。
- **`Assertion` 的三种 target 分开**：选了什么——`status` 量响应码、`body` 量整段文本、`json` 量解析后的字段，`path` 只在 `json` 下生效。
  否决了什么——一个 `expect` 加自动猜测（先试 JSON 再退回文本）。为什么——混在一起，失败信息会变成「期望 200 实际 None」：响应不是 JSON 时 `json` 域取到的就是 `None`，看的人分不清是接口错了还是断言写错了。
- **`retry` 只对网络层失败生效**：选了什么——`retriable = action == "http" and "网络层失败" in str(exc)`（314），断言失败不重试，退避 `min(0.05 * attempts, 0.3)`。
  否决了什么——所有失败都重试 N 次。为什么——断言失败是确定性的，重试只是把一次失败变成三次失败、耗时翻三倍；只有超时、连接重置这类「这次不算」的失败值得再试。
- **`RenderError` 从 `run_case` 直接抛出**：选了什么——捕获 `RunError` 后先判 `isinstance(exc, RenderError)`，是就 `raise`（312-313），交上层按配置错误处理。
  否决了什么——也收成 `ok=False` 的结果行。为什么——变量没绑上是「配置/计划写错了」，不是「被测系统坏了」；收成用例失败，同一个配置错误会在 200 条用例里报 200 次，还把红灯指向错误的模块。
- **断言失败不抛异常，落成 `ok=False`**：选了什么——`RunError` 被 `run_case` 接住，写进 `result.error`，格式 `步骤名 失败：原因`。
  否决了什么——直接 `assert`、让 `AssertionError` 穿出去。为什么——一条用例失败不能停整批；ch44 的 worker 只认布尔返回值，异常会击穿 worker 线程。
- **`soft: true` 软断言**：选了什么——这一步失败时记进 `evidence["soft_failures"]` 并继续跑后续步骤，但整条用例最终仍是 `ok=False`（322-333）。
  否决了什么——软失败算通过，或者软失败也立刻 break。为什么——一个页面 5 个检查点，硬断言在第一个就停，只能修一个再跑一次；软断言一次拿全 5 个问题。但整体仍判失败，否则「全软」等于永远绿灯。
- **未知关键字立即报错**：选了什么——`_dispatch` 找不到 `kw_<action>` 就抛 `RunError`，并列出全部可用关键字（338-342）。
  否决了什么——静默跳过不认识的步骤。为什么——跳过等于假通过，而且要到很久以后才发现这一步从来没执行过。

## 4. 契约

```python
class RunError(RuntimeError)          # 用例执行失败（退出码 1）
class RenderError(RunError)           # 变量未绑定 / 抽取失败（配置错误，退出码 2 范畴）

@dataclass
class Context:
    case: dict[str, Any]; env: dict[str, Any]; global_: dict[str, Any]
    def get(self, key: str) -> Any                                    # 找不到抛 RenderError
    def put(self, key: str, value: Any, scope: str = "case") -> None   # 未知 scope 抛 RunError

def render(value: Any, ctx: Context) -> Any                          # str/dict/list 递归
def pick(source: Any, path: str) -> Any                              # 取不到抛 RenderError
@dataclass
class Assertion:
    op: str; target: str = "json"; path: str | None = None; expect: Any = None
    def check(self, status: int, body: Any) -> tuple[bool, str]
def parse_assertions(raw: list[Any] | None) -> list[Assertion]
class Executor:
    def __init__(self, transport: Transport = urllib_transport, *, base_url: str = "",
                 default_headers: Mapping[str, str] | None = None,
                 default_timeout: float = 5.0, max_steps: int = 30) -> None
    def run_case(self, case: Mapping[str, Any], ctx: Context | None = None) -> CaseResult
    @classmethod
    def keywords(cls) -> list[str]

def save_result(store, execution_id: str, result: CaseResult) -> str
```

| 调用 | 参数 | 返回 | 抛错 |
| --- | --- | --- | --- |
| `run_case` | 用例映射（`id`/`name`/`steps`）+ 可选 `Context` | `CaseResult`，步骤失败时 `ok=False` | 没有 steps、超过 `max_steps`、未知关键字、`RenderError` |
| `check` | `status: int`、`body: Any` | `(bool, 说明文字)`，说明文字无论成败都会生成 | 未知 `op` 抛 `RunError`；`json` 路径取不到时 `pick` 抛 `RenderError` |
| `parse_assertions` | 列表，元素可为字符串或映射 | `list[Assertion]` | 写法无法识别、元素类型不支持时抛 `RunError` |

字符串断言四个前缀：`>=` 翻成 `len_gte`、`==` 翻成 `eq`、`!=` 翻成 `ne`、`~` 翻成 `regex`；`status` 与 `body` 是保留名，其余左值当 JSON 路径（147-160）。`eq`/`ne` 的右值是纯数字时转成 int。

## 5. 常见坑

- **NEVER** 把 `{{var}}` 写进 URL 却不给默认值或环境声明 —— 因为 `render` 找不到就抛 `RenderError`，用例根本产不出 `CaseResult`，批量里表现为「计划直接崩」而不是「这条失败」。
- **NEVER** 用 `status>=200` 断言状态码 —— 因为 `parse_assertions` 把 `>=` 一律翻成 `len_gte`，`len(200)` 直接 `TypeError`，而这个异常不是 `RunError`，会击穿 `run_case`（实测报错 `object of type 'int' has no len()`）。
- **NEVER** 用 `data.name!=null` 判字段非空 —— 因为 `null` 被当成字符串 `'null'`：真值为 `None` 时 `None != 'null'` 恒真，字段压根不存在时 `pick` 先抛 `RenderError`。
- **NEVER** 指望 `retry` 把断言失败重试过去 —— 因为重试条件写死 `action == "http" and "网络层失败" in str(exc)`，断言失败时 `attempts` 恒为 1。
- **NEVER** 把 `soft: true` 当成「忽略失败」 —— 因为软失败仍会把整条 `ok` 置 False、仍写 `evidence["soft_failures"]`，只是不中断后面的步骤（`soft` 也可以直接写成断言列表，只让列出来的那几条变软）。
- **NEVER** 用 `extract` 的 `scope="global"` 给下一条用例传值 —— 因为并发时下一条可能先跑，读到的是上上次的值；跨用例依赖要写成计划里的显式顺序。

## 6. Skill 封装

技能名 `shenle-platform-kit`，frontmatter 的 description 里必须出现「用例 / 关键字 / 断言 / 重试 / 落库」五个词，否则写用例时它不会被触发。

**本章对应的片段：**

- 触发语：「写一条 platform_kit 用例」「这条用例为什么直接崩了」「断言失败和配置错误怎么分」。
- 硬规则三条：变量必须有默认值或在 `env` 里声明；断言只允许 `status==`、`body~`、`数据路径 op 值` 三种写法；`retry` 只给 `http` 步且不超过 2。
- 一份最小用例模板（`http` → `extract` → `echo` 三步骤），加一份失败自查顺序：先看 `error` 的开头是「断言失败」还是「变量未绑定」，再决定改断言还是改配置。

**技能与代码的分工：**

| 归技能 | 归代码 |
| --- | --- |
| 写用例前先问：变量从哪来、失败算谁的、要不要软断言 | `RenderError` 抛出、`max_steps` 上限 |
| 失败时的排查顺序与话术 | `attempts` 计数、`soft_failures` 进 evidence |
| 用例模板与禁写清单 | 未知关键字直接报错 |

能靠代码拦住的约束就不要写进技能：技能是给人和 agent 的判断依据，代码是最后一道闸。把「变量必须有默认值」写进技能、把「没有就抛」写进代码，两边都省事。

## 7. 本章实操

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe labs\_shared\platform_kit\_smoke_e2e.py
```

实际输出（首尾照抄，中间省略配置/资产/报告段）：

```text
[OK] 配置继承 common.headers: platform-kit
[OK] 配置展开 ${API_BASE:-…}: http://127.0.0.1:8765
[OK] 用例结果: (True, [True, True, True])
[OK] 抽取到的 id: 1
[OK] 执行状态: passed
[OK] 进度: {'id': 'run-95b326616d', 'status': 'passed', 'total': 1, 'done': 1, 'passed': 1, 'failed': 0, 'percent': 100}
[OK] 幂等复用执行号: (True, False)
SMOKE_OK
```

`[OK] 用例结果: (True, [True, True, True])` 是验收点：三步全通过，且 `extract` 之后 `echo` 能读到 `{{order_id}}`。

```powershell
.\.venv\Scripts\python.exe -m pytest labs/ch40-45-e2e -q
```

```text
...................                                                      [100%]
19 passed in 0.43s
```

章节目录里早期那份独立实现（用 `${var}` 与 `CaseError`，和 `platform_kit` 不是同一套 API）已在本轮重写中删除，能力全部并入 `labs/_shared/platform_kit/executor.py`；本章自己的测试是 `pytest labs/ch43-executor -q` → `12 passed in 0.09s`（12 条：断言七种算子、软断言、重试、变量三源、脱敏、限步数）。

同一进程里逐条喂的反例实测（`python -` 从标准输入读脚本）：

```text
lone int: 5
lone bool: False
embedded: 'page=5'
miss: RenderError 变量未绑定：{{missing}}
net retry: True 3 calls= 3
assert retry: False 1 calls= 1 | 步骤1 失败：断言失败 eq status：期望 200，实际 500
soft: False 2 1 个软断言未通过 {'soft_failures': ['页面-1: 断言失败 eq status：期望 200，实际 500']}
```

这七行一次证明四个关键点：单占位符保住 int 与 bool、缺变量抛 `RenderError`、只有网络层失败会被重试三次、软断言继续执行但整条仍判失败。

## 8. 自测问答

**1. 为什么作用域顺序是 case → env → global，而不是反过来？**
查找要从最具体到最通用：用例里写的值优先于环境默认值，环境值优先于跨用例的全局值。反过来会让「临时覆盖」失效，`extract` 刚存进 case 的值也会被 env 的同名键盖掉。

**2. `render("{{page_size}}")` 和 `render("page={{page_size}}")` 返回什么？**
前者返回 `5`（int，实测），后者返回 `'page=5'`（str）。判据是 `VAR_RE.fullmatch`：整串只有一个占位符才走「返回原值」分支，否则走字符串替换。

**3. 三种 `target` 为什么必须分开？**
因为三者量的东西不同：`status` 是响应码、`body` 是整段文本、`json` 是解析后的字段。合并成一个字段后，非 JSON 响应的 `json` 取值是 `None`，失败信息会变成「期望 200 实际 None」，看不出是接口坏了还是断言写错了。

**4. 什么情况下 `run_case` 抛异常而不是返回 `ok=False`？**
四种：没有 `steps`、步骤数超过 `max_steps`、未知关键字、任意一步抛出 `RenderError`。前三种是计划写错了，第四种是配置错了，都不是「被测系统不符合预期」。

**5. `soft: true` 的失败算通过吗？**
不算。实测 `soft: False 2 1 个软断言未通过`：整条 `ok=False`，`steps` 有 2 条（软断言那步 + 后面继续跑的 echo），原因在 `evidence["soft_failures"]`。它的价值是「一次跑完全部检查点」，不是「放过失败」。

## 9. 延伸知识

- `save_result` 用 `INSERT OR REPLACE`，主键是 `f"{execution_id}-{case_id}"`（412）。同一条用例重跑会覆盖上一次的结果行，「一个执行里一条用例只留最后一份结果」是主键决定的，不是业务逻辑决定的。
- `StepResult.as_dict(mask_secrets=True)` 会把 `authorization`、`token`、`x-api-key` 三个头的值过一遍 `config.mask`（191-197）。报告能贴出去靠的是这一步，不是靠「记得别贴」。
- `urllib_transport` 把 4xx/5xx 当数据返回（250-251），只有 `URLError` 才抛「网络层失败」（252-253）。这个分界就是 `retry` 判定的前提：5xx 若也抛异常，重试条件就得再加一条状态码判断。
- `run_case` 把 `result.attempts` 硬写成 1（328），步骤级的 `attempts` 才是真实重试次数。所以 ch45 的 `summarize()["flaky"]`（`attempts > 1 and ok`）在执行器这条链路上恒为 0，真正的 flaky 判定得看 `report.flaky()` 那三条 SQL。

## 10. 学生常问

**Q：为什么关键字只有五个（http/status/json/extract/sleep）？**
A：五个够描述一条链路用例的全部动作：发请求、判状态码、判字段、抽变量、等一会儿。关键字越多，用例越像一门小语言，写用例的人要先学语言——那就背离了「用例给人写」的初衷。

**Q：断言为什么不用 eval / exec？**
A：因为用例文件可能来自别人。`parse_assertions()` 只认 `path op value` 的白名单写法（`executor.py` 里的 `OPERATORS`），非法写法直接报错，不给代码执行留口子。

**Q：变量 `${token}` 取不到时应该报错还是变空？**
A：报错，且要指出变量名。变成空字符串会拼出一个「看起来正常」的请求，错误被推迟到服务端返回 401，定位成本翻十倍。

**Q：为什么把 `status` 从 `http` 里拆出来？**
A：拆开才能区分「请求失败」和「断言失败」。合在一起时，一个 500 你分不清是网络层挂了还是服务端真返回了 500。

## 11. 面试题

**Q1：一个执行器最少要有什么？**
A：四件事：渲染（变量替换）、发送、断言、落结果。少任何一个，都无法回答「这条用例为什么过了/没过」。

**Q2：执行器怎么保证同一条用例可重复执行？**
A：用例自己造数据、自己清理（fixture 思路）；断言只依赖本次响应；不依赖上一条用例留下的状态。

**Q3：`extract` 抽不到字段怎么办？**
A：抛错并终止这条用例，`CaseResult.error` 里带 JSONPath 与响应片段。静默跳过会让后续步骤用空值继续跑，把错误放大到整条链路。

**Q4：并发执行时执行器要注意什么？**
A：上下文（变量池）必须按用例隔离，不能共享；共享了就出现「A 用例的 token 覆盖了 B 用例的」——这类 bug 只在并发下复现。

**Q5：为什么结果结构里既有 `steps` 又有 `ok`？**
A：`ok` 给机器做统计，`steps` 给人做定位。只有 `ok` 的报告没法回答「卡在第几步」。
