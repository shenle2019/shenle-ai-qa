# 第 43 章 · 用例与关键字执行器

一条用例 = 一串步骤，每步是「关键字 + 参数」。执行器要做四件事：把 <code v-pre>{{var}}</code> 换成值、按顺序分发关键字、遇到失败停下、把每一步的请求与响应整理成能落库的结构。代码在 `labs/_shared/platform_kit/executor.py`（443 行，2026-12 核对；旧稿写的 428 行已过期），属于「测试全栈知识库」的平台层。

## 0. 在这台平台上的位置

平台左侧栏的「接口自动化 · 单接口 / 场景执行」就是这一章的能力。

- **它负责**：一条用例从「读配置」到「出断言结果」的全部动作：渲染变量、发请求、断言、抽值回写。
- **它不负责**：不排队、不做计划级重试编排、不生成报告——排队与 worker 归 ch44，报告归 ch45；单步内部的网络层重试是本章自己的事（见 §3 的 `retry` 一条）。
- **在平台上看到的**：平台里点某条接口的「调试」，背后就是本章的 `Executor.run_case`；返回的那份 `CaseResult` 会原样进执行记录。
- **它不读环境变量**：`${VAR}` 在更早的配置层就被 `config.expand` 换掉了（`labs/_shared/platform_kit/config.py:77-103`）；执行器只认 <code v-pre>{{var}}</code> 和调用方传进来的 `Context`。

## 1. 知识地图

读这一章的顺序就是数据流的方向：

- `Context`（`labs/_shared/platform_kit/executor.py:39-61`）：三层变量桶，一条用例共用一份。
- `render` / `pick`（`labs/_shared/platform_kit/executor.py:64-91`）：把 <code v-pre>{{var}}</code> 换成值，把 `data.items.0.id` 取出来。
- `Assertion` / `parse_assertions`（`labs/_shared/platform_kit/executor.py:97-189`）：把断言从「一行字符串」统一成对象。
- `Executor.run_case`（`labs/_shared/platform_kit/executor.py:293-349`）：按 `steps` 逐条分发，失败即停，异常收成结果。
- `StepResult` / `CaseResult`（`labs/_shared/platform_kit/executor.py:195-246`）：结果结构，一行对应 `results` 表的一行。
- `save_result`（`labs/_shared/platform_kit/executor.py:422-443`）：落库；ch45 的报告只读这张表。

上游还要多算一层：`${VAR}` 由 `config.expand` 在配置编译时展开（`labs/_shared/platform_kit/config.py:77-103`），<code v-pre>{{var}}</code> 才轮到本章的 `render`。下游：ch41 的 `Config.for_env()` 提供 `Context(env=...)`；ch44 的 worker 只消费 `CaseResult.ok` 这个布尔；ch45 的 `load_outcomes` 从 `results` 反序列化回 `Outcome`。执行器本身不碰数据库，也不知道「计划」是什么——这是它能被单独测试的原因。

## 2. 核心概念

| 概念 | 一句话定义 | 落点（文件:行号） |
| --- | --- | --- |
| `Context` | 三层作用域容器：`case` / `env` / `global_` | `labs/_shared/platform_kit/executor.py:39-61` |
| `get` / `put` | 按 case → env → global 找键；写默认只写 case | `labs/_shared/platform_kit/executor.py:51-61` |
| `render` | 递归替换 <code v-pre>{{var}}</code>；整串只有一个占位符时返回原值 | `labs/_shared/platform_kit/executor.py:64-75` |
| `pick` | 点号路径取值，支持 `items.0.id` 这类列表下标 | `labs/_shared/platform_kit/executor.py:78-91` |
| `Assertion` | 一条断言：`op` + `target` + `path` + `expect` | `labs/_shared/platform_kit/executor.py:97-146` |
| `parse_assertions` | 把字符串写法与字典写法统一成 `Assertion` 列表 | `labs/_shared/platform_kit/executor.py:149-189` |
| `Executor` | 持有 transport、base_url、默认头与超时 | `labs/_shared/platform_kit/executor.py:271-419` |
| `run_case` | 逐步分发，失败即停，把异常收成 `CaseResult` | `labs/_shared/platform_kit/executor.py:293-349` |
| `StepResult` / `CaseResult` | 步骤级与用例级结果，可直接落库 | `labs/_shared/platform_kit/executor.py:195-246` |
| `save_result` | 写 `results` 表，steps 与 evidence 存 JSON | `labs/_shared/platform_kit/executor.py:422-443` |

六个内置关键字：`http`、`status`、`json`、`extract`、`sleep`、`echo`（`keywords()` 从 `kw_` 前缀的方法名扫出来，`labs/_shared/platform_kit/executor.py:359-361`）。

### 2.1 为什么占位符分两层：`${VAR}` 先消失，<code v-pre>{{var}}</code> 后消失

配置层用 `${...}`（`labs/_shared/platform_kit/config.py:27`），执行层用 <code v-pre>{{...}}</code>（`labs/_shared/platform_kit/executor.py:25`）。两个正则都只认自己那套，互不兜底。实跑：

```text
config.expand 带值： Bearer t-1
config.expand 默认值： guest
缺环境变量： ConfigError | 环境变量未设置：TOKEN（写法 ${TOKEN} 或 ${TOKEN:-默认值}）
配置层替换后： Bearer t-1
执行层再渲染： Bearer t-1
执行器不认 ${}： '${TOKEN}'
```

`${TOKEN}` 的三种结局（`labs/_shared/platform_kit/config.py:91-93`）：有值就替换；`${TOKEN:-guest}` 取默认值；都没有就抛 `ConfigError`，报错里连两种写法一起给出。`config.expand` 还会递归展开（`labs/_shared/platform_kit/config.py:96-98`），并用深度上限 5 挡住循环引用（`labs/_shared/platform_kit/config.py:83-84`）。

为什么不在执行器里合并成一套语法：

- **时机不同**：配置在计划编译时展开一次，值来自 `os.environ` 与配置文件；<code v-pre>{{var}}</code> 每一步都可能变（`extract` 刚写进去的 id，下一步就要用），必须在 `run_case` 里按 `Context` 现算。
- **职责不同**：执行器不 `import os`，也就不可能知道环境变量。要让 <code v-pre>{{VAR}}</code> 也读环境，就得把 `os.environ` 塞进 `Context.env`——那等于让「被测系统的响应」和「部署机的密钥」共享一个命名空间。
- **错误归属不同**：`${}` 缺值是配置错误（`ConfigError`，计划根本编不出来）；<code v-pre>{{}}</code> 缺值是渲染错误（`RenderError`，某条用例的某一步失败）。分开才能让 ch44 只跳过一条用例，而不是整批崩。

### 2.2 <code v-pre>{{var}}</code> 的取值顺序：case → env → global_

`Context.get` 就是一个 for 循环（`labs/_shared/platform_kit/executor.py:51-55`）：先 `self.case`，再 `self.env`，最后 `self.global_`，都没有才抛 `RenderError`。`put` 默认写 `case`（`labs/_shared/platform_kit/executor.py:57-61`），所以 `extract` 抽出来的值天然只影响当前用例。

实跑（同一个键 `page_size` 在三层分别放 5 / 20 / 100）：

```text
优先级 case > env > global_： 5
没有 case 时 env > global_： 20
只有 global_ 时： 100
三处都没有： 变量未绑定：{{missing}}
```

平台编排层还要再叠两层。ch46 的 `resolve_factory`（`labs/ch46-toolchain/ch46_runner.py:287-307`）顺序是 **变量池 > task 注入 > case 默认 > 环境变量**，代码里 `task_inputs` 的判断在 `case_inputs` 之前（`labs/ch46-toolchain/ch46_runner.py:294-305`）。注意方向：在那一层 task 会盖住 case，和本章「case 盖 env」不是同一套顺序；写笔记或排查时先问「这是执行器还是 runner」。

为什么是这个顺序：查找要从最具体到最通用。用例里写的值优先于环境默认值（环境 `page_size: 20`、用例写 5 就该是 5）；反过来 env 盖 case，刚 `extract` 出来的值在同一条用例里立刻失效。`global_` 放最后，因为它是跨用例的兜底，最不该抢戏。

### 2.3 为什么整串只有一个占位符时要返回原值

`render` 先看 `VAR_RE.fullmatch(value.strip())`（`labs/_shared/platform_kit/executor.py:67-69`）：整串只有一个 <code v-pre>{{var}}</code> 就直接 `ctx.get` 返回，不做 `str` 转换；否则才走 `sub` 拼接（`labs/_shared/platform_kit/executor.py:70`）。实跑：

```text
render('{{page_size}}') -> 5 (int)
render('page={{page_size}}') -> 'page=5' (str)
render('{{flag}}') -> False (bool)
render('  {{page_size}}  ') -> 5 (int)
```

四个结果里有两个容易被忽略：

- **类型保住了**：`5` 还是 int，`False` 还是 bool。若统一 `str`，`False` 会变成 `'False'`——非空字符串在 Python 里判真，塞进 JSON body 也成了字符串而不是布尔；`page_size` 也会从数字变成 `'5'`。
- **空格被吃掉**：<code v-pre>"  <span v-pre>{{page_size}}</span>  "</code> 也命中 `fullmatch`，前后空格随 `strip()` 一起消失。要保留空格就不能让整串只有一个占位符——这是有意的取舍，不是 bug。

另一个细节：<code v-pre>{{data.id}}</code> 查的是**键名就叫 `data.id`** 的扁平值，不是嵌套字典。`Context(case={"data.id": 9})` 能取到 9；`Context(case={"data": {"id": 1}})` 取不到，报 <code v-pre>变量未绑定：<span v-pre>{{data.id}}</span></code>。嵌套取值要用 `pick` 或 `extract` 的 `path`，别指望变量名里的点。

### 2.4 `pick` 的 JSONPath 子集：只有点号和列表下标

`pick(source, path)`（`labs/_shared/platform_kit/executor.py:78-91`）按 `.` 切段，Mapping 查键，list 转 int 下标；没有 `$`、没有 `[...]`、没有通配符。实跑：

```text
pick('data.items.0.name') -> a
pick('data.items.-1.name') -> b
pick('data.items.2.name') -> RenderError: 抽取失败：data.items.2.name 在列表下标 2 处越界
pick('data.nope') -> RenderError: 抽取失败：data.nope 在 nope 处不存在
pick('$.data.items') -> RenderError: 抽取失败：$.data.items 在 $ 处不存在
```

支持与不支持，一张表看清：

| 写法 | 是否支持 | 说明 |
| --- | --- | --- |
| `data.items.0.name` | ✅ | 点号 + 列表下标 |
| `data.items.-1.name` | ✅ | Python 负下标，取最后一个 |
| `data.items[0].name` | ❌ | 不认方括号，`items[0]` 会被当成字面键名 |
| `$.data.items` | ❌ | 不认 `$`，第一段就找不到 |
| `data.*` | ❌ | 没有通配符 |
| `data["a.b"]` | ❌ | 不认引号；键名本身带点只能整体当一个键 |

为什么不用 `jsonpath-ng`：这段一共 14 行（`labs/_shared/platform_kit/executor.py:78-91`），标准库零依赖，出错信息能精确到「哪一段、是越界还是不存在」。代价是上面那张「不支持」列——真需要过滤、通配时，ch46 的 `pick_json`（`labs/ch46-toolchain/ch46_runner.py:123-143`）另有一套支持 `$.a[0].b` 的实现，别把两者混着引用。

### 2.5 六种断言的失败文案：`check` 只负责说人话

`Assertion.check`（`labs/_shared/platform_kit/executor.py:110-146`）返回 `(bool, detail)`，`detail` **无论成败都会生成**。六种操作符的真实输出：

| op | 代码 | 实测（失败时） |
| --- | --- | --- |
| `eq` | `labs/_shared/platform_kit/executor.py:123-124` | `期望 200，实际 201` |
| `ne` | `labs/_shared/platform_kit/executor.py:125-126` | `期望不等于 'paid'，实际 'paid'` |
| `exists` | `labs/_shared/platform_kit/executor.py:127-128` | `值为 None` |
| `contains` | `labs/_shared/platform_kit/executor.py:129-130` | `'zzz' 不在 'xxabcxx' 里` |
| `regex` | `labs/_shared/platform_kit/executor.py:131-132` | `'abc' 不匹配 /^\d{3}$/` |
| `len_gte` | `labs/_shared/platform_kit/executor.py:143-145` | `长度是 2，要求 >= 3` |

三个必须知道的行为：

- **成功也生成文案**：`contains` 命中时返回 `(True, "'abc' 不在 'xxabcxx' 里")`——第二个值仍然是失败句式。调用方只能看第一个布尔，别把 detail 当「失败原因」直接展示。
- **`regex` 是 `re.search` 不是 `fullmatch`**（`labs/_shared/platform_kit/executor.py:132`）：`^\d{3}$` 这种写法才等价于全串匹配；只写 `\d{3}` 会在 `abc123def` 里命中。
- **`exists` 只判 `None`**（`labs/_shared/platform_kit/executor.py:127-128`）：空字符串、0、`False` 都算存在。要判非空得用 `len_gte` 或 `ne`。

`eq`/`ne` 的右值只在**纯数字**时转 int（`labs/_shared/platform_kit/executor.py:163-166`）：`status==200` 是 int 200，`data.delta==-1` 却是字符串 `'-1'`（负号不满足 `isdigit()`）。`gt`/`lt`/`ge`/`le` 宽松一些，允许前导负号（`labs/_shared/platform_kit/executor.py:165-166`），所以 `data.delta>=-1` 会得到 int `-1`。`null` 会被转成 `None`（`labs/_shared/platform_kit/executor.py:167-168`），所以 `data.name!=null` 的语义是「不等于 None」，不是「字段存在」。

## 3. 设计取舍

- **作用域顺序 case → env → global**：读的时候从窄到宽找，写的时候只写 `case`（`labs/_shared/platform_kit/executor.py:51-61`），`extract` 要显式 `scope="global"` 才往上传。
  否决了什么——全局一个大字典，或者让 env 覆盖 case。为什么——用例的临时值必须能盖住环境默认值（环境 `page_size: 20`、用例写 5 就该是 5）；反过来 env 盖 case，刚 `extract` 出来的值在同一条用例里就读不到了。
- **整串单占位符返回原值**：选了什么——`VAR_RE.fullmatch` 命中就直接 `return ctx.get(...)`，不转字符串（`labs/_shared/platform_kit/executor.py:67-69`）。
  否决了什么——一律 `sub` 成 `str`。为什么——<code v-pre>{{page_size}}</code> 要能以 int 进 query，<code v-pre>{{flag}}</code> 要保住 `False`，转成 `"false"` 之后后端照样判真；混在句子里的仍走拼接，<code v-pre>page=<span v-pre>{{page_size}}</span></code> 得到 `'page=5'`。
- **`Assertion` 的三种 target 分开**：选了什么——`status` 量响应码、`body` 量整段文本、`json` 量解析后的字段，`path` 只在 `json` 下生效（`labs/_shared/platform_kit/executor.py:114-119`）。
  否决了什么——一个 `expect` 加自动猜测（先试 JSON 再退回文本）。为什么——混在一起，失败信息会变成「期望 200 实际 None」：响应不是 JSON 时 `json` 域取到的就是 `None`，看的人分不清是接口错了还是断言写错了。
- **`retry` 只对网络层失败生效**：选了什么——`retriable = action == "http" and "网络层失败" in str(exc)`（`labs/_shared/platform_kit/executor.py:329`），断言失败不重试，退避 `min(0.05 * attempts, 0.3)`（`labs/_shared/platform_kit/executor.py:332`）。
  否决了什么——所有失败都重试 N 次。为什么——断言失败是确定性的，重试只是把一次失败变成三次失败、耗时翻三倍；只有超时、连接重置这类「这次不算」的失败值得再试。
- **`RenderError` 从 `run_case` 直接抛出**：选了什么——捕获 `RunError` 后先判 `isinstance(exc, RenderError)`，是就 `raise`（`labs/_shared/platform_kit/executor.py:327-328`），交上层按配置错误处理。
  否决了什么——也收成 `ok=False` 的结果行。为什么——变量没绑上是「配置/计划写错了」，不是「被测系统坏了」；收成用例失败，同一个配置错误会在 200 条用例里报 200 次，还把红灯指向错误的模块。
- **断言失败不抛异常，落成 `ok=False`**：选了什么——`RunError` 被 `run_case` 接住，写进 `result.error`，格式 `步骤名 失败：原因`（`labs/_shared/platform_kit/executor.py:336-342`）。
  否决了什么——直接 `assert`、让 `AssertionError` 穿出去。为什么——一条用例失败不能停整批；ch44 的 worker 只认布尔返回值，异常会击穿 worker 线程。
- **`soft: true` 软断言**：选了什么——这一步失败时记进 `evidence["soft_failures"]` 并继续跑后续步骤，但整条用例最终仍是 `ok=False`（`labs/_shared/platform_kit/executor.py:336-348`）。
  否决了什么——软失败算通过，或者软失败也立刻 break。为什么——一个页面 5 个检查点，硬断言在第一个就停，只能修一个再跑一次；软断言一次拿全 5 个问题。但整体仍判失败，否则「全软」等于永远绿灯。
- **未知关键字立即报错**：选了什么——`_dispatch` 找不到 `kw_<action>` 就抛 `RunError`，并列出全部可用关键字（`labs/_shared/platform_kit/executor.py:353-357`）。
  否决了什么——静默跳过不认识的步骤。为什么——跳过等于假通过，而且要到很久以后才发现这一步从来没执行过。
- **占位符分两层而不是一套语法**：`${}` 归 `config.expand`（`labs/_shared/platform_kit/config.py:77-103`），<code v-pre>{{}}</code> 归 `render`（`labs/_shared/platform_kit/executor.py:64-75`）。否决在执行器里同时读 `os.environ`。为什么——配置错误和用例错误要分开报，密钥也只该在配置层出现一次。
- **`pick` 不引第三方 JSONPath**：14 行、零依赖、错误能精确到段（`labs/_shared/platform_kit/executor.py:78-91`）。否决 `jsonpath-ng`。为什么——本章只需要「取一个已知路径」，过滤、通配会把依赖和语法一起带进来；真需要时 ch46 另有 `pick_json`（`labs/ch46-toolchain/ch46_runner.py:123-143`）。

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
| `check` | `status: int`、`body: Any` | `(bool, 说明文字)`，说明文字无论成败都会生成 | 未知 `op` 抛 `RunError`；`json` 路径取不到时 `pick` 抛 `RenderError`，被 `check` 接住后返回 `(False, "取不到值：…")` |
| `parse_assertions` | 列表，元素可为字符串或映射 | `list[Assertion]` | 写法无法识别、元素类型不支持时抛 `RunError` |

字符串断言的分隔符按固定顺序匹配：`>=`、`<=`、`==`、`!=`、`>`、`<`、`~`（`labs/_shared/platform_kit/executor.py:158`），所以 `>=` 不会先被 `>` 截断。`status` 与 `body` 是保留名，其余左值当 JSON 路径（`labs/_shared/platform_kit/executor.py:169-174`）。

### 4.1 字符串断言怎么变成 `Assertion`

实跑六种写法，解析结果如下：

| 写法 | 解析结果 |
| --- | --- |
| `status>=200` | `op=ge, target=status, path=None, expect=200` |
| `status==200` | `op=eq, target=status, path=None, expect=200` |
| `data.name!=null` | `op=ne, target=json, path=data.name, expect=None` |
| `data.count>=10` | `op=ge, target=json, path=data.count, expect=10` |
| `data.delta==-1` | `op=eq, target=json, path=data.delta, expect='-1'` |
| `body~token` | `op=regex, target=body, path=None, expect=token` |

两处反直觉：

1. **`>=` 翻成 `ge`，不是 `len_gte`**。旧稿说「`status>=200` 会 `len(200)` 崩掉」，实测不成立——它走 `ge`，比较的是数值大小。`len_gte` 在字符串语法里**没有**入口，只能写字典：`{"op": "len_gte", "target": "json", "path": "data.items", "value": 3}`。
2. **`==`/`!=` 的负数不转 int**：`data.delta==-1` 的 expect 是字符串 `'-1'`，拿它和实际 `-1` 比永远不相等（实测 `期望 '-1'，实际 -1`）。要判负数就写字典形式并给 `value: -1`，或改用 `>=`（`ge` 允许前导负号）。

字典写法（`labs/_shared/platform_kit/executor.py:178-186`）的默认值是 `op="exists"`、`target="json"`、`expect=item.get("value")`；也就是说 `{"path": "data.id"}` 等价于「id 存在且不为 None」。字符串左值里出现不认识的写法直接 `RunError`（`labs/_shared/platform_kit/executor.py:176-177`）；元素既不是字符串也不是映射，同样报错（`labs/_shared/platform_kit/executor.py:187-188`）。

`check` 支持 11 种 op：`eq`、`ne`、`exists`、`contains`、`regex`、`gt`、`lt`、`ge`、`le`、`in`、`len_gte`。字符串语法只能写出其中七种（`eq`、`ne`、`gt`、`lt`、`ge`、`le`、`regex`），`exists`、`contains`、`in`、`len_gte` 必须走字典写法。未知 op 在 `check` 里抛 `RunError`（`labs/_shared/platform_kit/executor.py:146`），不是在解析阶段。

## 5. 常见坑

- **NEVER** 把 `${TOKEN}` 写进步骤参数 —— `render` 只认 <code v-pre>{{}}</code>（`labs/_shared/platform_kit/executor.py:25`），实测 `render("${TOKEN}")` 原样返回 `'${TOKEN}'`。URL 里带 `${}` 会变成字面路径；更糟的是没有断言的步骤对 404 照样 `ok=True`（见下一条），你以为在测接口，其实在测「404 页面」。
- **NEVER** 以为 404 会让用例失败 —— `kw_http` 只在 `status >= 500` 且没有断言时抛 `RunError`（`labs/_shared/platform_kit/executor.py:390-391`）；4xx 原样进 `StepResult.response`，没有断言就 `ok=True`。实测 404 步骤 `ok=True`，500 步骤 `步骤1 失败：服务端错误：HTTP 500`。要判 404 就写 `status==404`。
- **NEVER** 在第一个 `http` 之前写 `json`/`status` —— 它们读 `__last_body`/`__last_status`，`ctx.get` 找不到就抛 `RenderError`（`labs/_shared/platform_kit/executor.py:399-404`、`labs/_shared/platform_kit/executor.py:393-397`），而 `run_case` 对 `RenderError` 是直接 `raise`（`labs/_shared/platform_kit/executor.py:327-328`），整条用例连结果行都没有。
- **NEVER** 对 int 用 `len_gte` —— `len(actual)` 抛 `TypeError: object of type 'int' has no len()`（`labs/_shared/platform_kit/executor.py:143-145`），不是 `RunError`，会穿出 `run_case`。要量数值用 `ge`，要量长度先确认字段是 list 或 str。
- **NEVER** 用 `==`/`!=` 断言负数 —— `data.delta==-1` 的 expect 是 `'-1'` 而不是 `-1`（`labs/_shared/platform_kit/executor.py:163-168`），断言永远不过。写字典 `{"op": "eq", "path": "data.delta", "value": -1}`，或改用 `data.delta>=-1`（`ge` 允许前导负号）。
- **NEVER** 用 `data.name!=null` 证明字段存在 —— 字段缺失时 `pick` 抛 `RenderError`，`check` 捕获后返回 `(False, "取不到值：抽取失败：data.name 在 name 处不存在")`；字段存在但值是 `None` 时 `ne` 才返回 True。两种「不对」的结论一样是 `ok=False`，但原因不同，看 detail 前缀。
- **NEVER** 指望 `retry` 把断言失败重试过去 —— `retriable` 写死 `action == "http" and "网络层失败" in str(exc)`（`labs/_shared/platform_kit/executor.py:329`），断言失败时 `attempts` 恒为 1；`retry=2` 最多 3 次尝试（`labs/_shared/platform_kit/executor.py:330`），退避 `min(0.05 * attempts, 0.3)`（`labs/_shared/platform_kit/executor.py:332`）。实测网络层失败 3 次调用、断言失败 1 次调用。
- **NEVER** 用 `extract` 的 `scope="global"` 给下一条用例传值 —— 并发时下一条可能先跑，读到的是上上次的值；跨用例依赖要写成计划里的显式顺序。

## 6. Skill 封装

技能名 `shenle-platform-kit`，`SKILL.md` 的 description 走的是「造平台六模块」的叙事（`store/config/assets/executor/plans/report`），并没有逐条列本章关键字；所以触发语得在正文里补，别指望 description 自动命中「断言失败」「变量未绑定」这类词。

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

`[OK] 用例结果: (True, [True, True, True])` 是验收点：三步全通过，且 `extract` 之后 `echo` 能读到 <code v-pre>{{order_id}}</code>。

```powershell
.\.venv\Scripts\python.exe -m pytest labs/ch40-45-e2e -q
```

```text
...................                                                      [100%]
19 passed in 0.48s
```

章节目录里早期那份独立实现（用 `${var}` 与 `CaseError`，和 `platform_kit` 不是同一套 API）已在本轮重写中删除，能力全部并入 `labs/_shared/platform_kit/executor.py`；本章自己的测试是：

```powershell
.\.venv\Scripts\python.exe -m pytest labs/ch43-executor -q
```

```text
............                                                             [100%]
12 passed in 0.24s
```

同一台机器、同一个临时 HTTP 服务上，`labs/ch43-executor/ch43_extras.py` 把本章的关键行为串成一条可复跑的演示（纯标准库，`urllib_transport` 打本地端口）：

```powershell
$env:PYTHONIOENCODING="utf-8"
.\.venv\Scripts\python.exe labs\ch43-executor\ch43_extras.py
```

实际输出（只把随机端口替换成 `$BASE`；`duration_ms` 每次运行会变）：

```text
== 两层占位符：${VAR} 在配置层，{{var}} 在执行层 ==
config.expand 带值： Bearer t-1
config.expand 默认值： guest
缺环境变量： ConfigError | 环境变量未设置：TOKEN（写法 ${TOKEN} 或 ${TOKEN:-默认值}）
配置层替换后： Bearer t-1
执行层再渲染： Bearer t-1
render('{{page_size}}') -> 5 (int)
render('page={{page_size}}') -> 'page=5' (str)
render('{{flag}}') -> False (bool)
render('  {{page_size}}  ') -> 5 (int)
点号不是嵌套取值： 变量未绑定：{{data.id}}
扁平键 'data.id' 才能命中： 9
执行器不认 ${}： '${TOKEN}'
优先级 case > env > global_： 5
没有 case 时 env > global_： 20
只有 global_ 时： 100
三处都没有： 变量未绑定：{{missing}}

== pick：点号 + 列表下标，没有 JSONPath 的 $ / [ ] / 通配 ==
pick('data.items.0.name') -> a
pick('data.items.-1.name') -> b
pick('data.items.2.name') -> RenderError: 抽取失败：data.items.2.name 在列表下标 2 处越界
pick('data.nope') -> RenderError: 抽取失败：data.nope 在 nope 处不存在
pick('$.data.items') -> RenderError: 抽取失败：$.data.items 在 $ 处不存在

== 断言：六种操作符的失败文案 ==
eq       ok=False 期望 200，实际 201
ne       ok=False 期望不等于 'paid'，实际 'paid'
exists   ok=False 值为 None
contains ok=False 'zzz' 不在 'xxabcxx' 里
regex    ok=False 'abc' 不匹配 /^\d{3}$/
len_gte  ok=False 长度是 2，要求 >= 3
注意：contains 命中时 ok=True，第二个返回值仍是失败句式：'abc' 不在 'xxabcxx' 里

字符串写法解析成什么：
  status>=200          -> op=ge, target=status, path=None, expect=200
  status==200          -> op=eq, target=status, path=None, expect=200
  data.name!=null      -> op=ne, target=json, path=data.name, expect=None
  data.count>=10       -> op=ge, target=json, path=data.count, expect=10
  data.delta==-1       -> op=eq, target=json, path=data.delta, expect='-1'
len_gte 只能走字典写法： Assertion(op='len_gte', target='json', path='data.items', expect=3)
len_gte 量到 int：TypeError: object of type 'int' has no len()

== retry：只对网络层失败生效，retry=2 最多 3 次尝试 ==
网络层失败 + retry=2：ok=True, attempts=3, 真实调用=3 次
断言失败   + retry=3：ok=False, attempts=1, 真实调用=1 次

== 一条失败用例的完整 CaseResult ==
ok=False | steps=2 | error=步骤2 失败：断言失败 eq data.status：期望 'new'，实际 'paid'
duration_ms 每次运行会变，其余字段可逐字对照：
{
 "case_id": "f1",
 "name": "详情页状态断言",
 "ok": false,
 "attempts": 1,
 "duration_ms": 2,
 "steps": [
  {
   "action": "http",
   "name": "步骤1",
   "ok": true,
   "attempts": 1,
   "duration_ms": 1,
   "request": {
    "method": "GET",
    "url": "$BASE/ok",
    "headers": {},
    "body": null,
    "timeout": 5.0
   },
   "response": {
    "status": 200,
    "headers": {
     "content-type": "application/json",
     "content-length": "78"
    },
    "body": {
     "data": {
      "id": 7,
      "status": "paid",
      "items": [
       {
        "name": "a"
       },
       {
        "name": "b"
       }
      ]
     }
    },
    "text": "{\"data\": {\"id\": 7, \"status\": \"paid\", \"items\": [{\"name\": \"a\"}, {\"name\": \"b\"}]}}"
   },
   "error": ""
  },
  {
   "action": "http",
   "name": "步骤2",
   "ok": false,
   "attempts": 1,
   "duration_ms": 1,
   "request": {
    "method": "GET",
    "url": "$BASE/ok",
    "headers": {},
    "body": null,
    "timeout": 5.0
   },
   "response": {
    "status": 200,
    "headers": {
     "content-type": "application/json",
     "content-length": "78"
    },
    "body": {
     "data": {
      "id": 7,
      "status": "paid",
      "items": [
       {
        "name": "a"
       },
       {
        "name": "b"
       }
      ]
     }
    },
    "text": "{\"data\": {\"id\": 7, \"status\": \"paid\", \"items\": [{\"name\": \"a\"}, {\"name\": \"b\"}]}}"
   },
   "error": "断言失败 eq data.status：期望 'new'，实际 'paid'"
  }
 ],
 "error": "步骤2 失败：断言失败 eq data.status：期望 'new'，实际 'paid'",
 "evidence": {}
}

== 步骤失败即停 vs 单条失败不拖垮整批 ==
p1   ok=True  steps=1 error=''
f1   ok=False steps=2 error="步骤2 失败：断言失败 eq data.status：期望 'new'，实际 'paid'"
p2   ok=True  steps=1 error=''
批内 ok 序列： [True, False, True]
RenderError 不写结果行，直接抛给上层： 变量未绑定：{{nope}}
soft：ok=False, steps=2, evidence=["步骤1: 断言失败 eq data.status：期望 'new'，实际 'paid'"]

全部演示完成。
```

这份输出一次覆盖了七件事：两层占位符、取值优先级、`pick` 的子集与报错、六种断言的失败文案、`retry` 的真实尝试次数、一条失败用例的完整 `CaseResult`、以及「步骤失败即停」与「单条失败不拖垮整批」的区别。

失败用例的 `steps` 只有 2 条（用例本身写了 3 步），因为步骤 2 的硬断言失败后直接 `break`（`labs/_shared/platform_kit/executor.py:336-342`），步骤 3 的 `echo` 根本没跑。同一份输出里批量的 `ok` 序列是 `[True, False, True]`：中间那条失败没有影响前后两条。

## 8. 自测问答

**1. 为什么作用域顺序是 case → env → global，而不是反过来？**
查找要从最具体到最通用：用例里写的值优先于环境默认值，环境值优先于跨用例的全局值。反过来会让「临时覆盖」失效，`extract` 刚存进 case 的值也会被 env 的同名键盖掉。注意 ch46 的 runner 是另一套顺序（池 > task > case > env），引用时写明是哪一层。

**2. <code v-pre>render("<span v-pre>{{page_size}}</span>")</code> 和 <code v-pre>render("page=<span v-pre>{{page_size}}</span>")</code> 返回什么？**
前者返回 `5`（int，实测），后者返回 `'page=5'`（str）。判据是 `VAR_RE.fullmatch`：整串只有一个占位符才走「返回原值」分支，否则走字符串替换。前者的前后空格会被 `strip()` 吃掉。

**3. `${TOKEN}` 和 <code v-pre>{{TOKEN}}</code> 有什么区别？**
`${TOKEN}` 是配置层语法，由 `config.expand` 在计划编译时展开，支持 `${TOKEN:-默认值}`，缺值抛 `ConfigError`；<code v-pre>{{TOKEN}}</code> 是执行层语法，由 `render` 在每一步按 `Context` 展开，缺值抛 `RenderError`。执行器不认 `${}`，实测原样返回 `'${TOKEN}'`。

**4. 三种 `target` 为什么必须分开？**
因为三者量的东西不同：`status` 是响应码、`body` 是整段文本、`json` 是解析后的字段。合并成一个字段后，非 JSON 响应的 `json` 取值是 `None`，失败信息会变成「期望 200 实际 None」，看不出是接口坏了还是断言写错了。

**5. 什么情况下 `run_case` 抛异常而不是返回 `ok=False`？**
四种：没有 `steps`、步骤数超过 `max_steps`、未知关键字、任意一步抛出 `RenderError`。前三种是计划写错了，第四种是配置错了，都不是「被测系统不符合预期」。`len_gte` 量到 int 的 `TypeError` 也会穿出去，但那是实现缺口，不是设计意图。

**6. `soft: true` 的失败算通过吗？**
不算。实测 `soft：ok=False, steps=2, evidence=["步骤1: 断言失败 eq data.status：期望 'new'，实际 'paid'"]`：整条 `ok=False`，`steps` 有 2 条（软断言那步 + 后面继续跑的步骤），原因在 `evidence["soft_failures"]`。它的价值是「一次跑完全部检查点」，不是「放过失败」。

**7. `pick` 支持 `$.data.items[0]` 吗？**
不支持。`pick` 只按 `.` 切段、只认 Mapping 键与 list 下标：`data.items.0.name` 可以，`$.data.items` 与 `data.items[0]` 都会在对应段报 `抽取失败`。要 `$` 与方括号就去用 ch46 的 `pick_json`，它是另一套实现。

**8. `status>=200` 会崩吗？`len_gte` 该怎么写？**
不会。`>=` 被解析成 `ge`，比较数值。`len_gte` 只能在字典写法里用：`{"op": "len_gte", "target": "json", "path": "data.items", "value": 3}`；如果 `data.items` 是 int，`len()` 抛 `TypeError`，且不会被 `run_case` 收成结果行。

**9. 一个没有断言的 404 步骤，`ok` 是什么？**
`True`。`kw_http` 只在 `status >= 500` 且没有断言时抛「服务端错误」，4xx 当成正常响应返回。要判 404 必须自己写 `status==404`——否则你真的在测「404 页面能不能访问」。

**10. 「步骤失败即停」和「单条失败不拖垮整批」矛盾吗？**
不矛盾，它们在不同层。`run_case` 内部一条用例失败就 `break`，后面的步骤不跑；批量层对每条用例单独调用 `run_case`，一条返回 `ok=False` 不影响下一条。实测三条用例（过 / 失败 / 过）的 `ok` 序列是 `[True, False, True]`。

## 9. 延伸知识

- `save_result` 用 `INSERT OR REPLACE`，主键是 `f"{execution_id}-{case_id}"`（`labs/_shared/platform_kit/executor.py:431`）。同一条用例重跑会覆盖上一次的结果行，「一个执行里一条用例只留最后一份结果」是主键决定的，不是业务逻辑决定的。
- `StepResult.as_dict(mask_secrets=True)` 会把 `authorization`、`token`、`x-api-key` 三个头的值过一遍 `config.mask`（`labs/_shared/platform_kit/executor.py:206-222`，键名在 210 行）。报告能贴出去靠的是这一步，不是靠「记得别贴」。
- `urllib_transport` 把 4xx/5xx 当数据返回（`labs/_shared/platform_kit/executor.py:265-266`），只有 `URLError` 才抛「网络层失败」（`labs/_shared/platform_kit/executor.py:267-268`）。这个分界就是 `retry` 判定的前提：5xx 若也抛异常，重试条件就得再加一条状态码判断。
- `run_case` 的 `result.attempts` 取所有步骤 `attempts` 的最大值（`labs/_shared/platform_kit/executor.py:343`），不是硬写 1。实测 `retry=2` 且前两次网络层失败、第三次成功时，`CaseResult.attempts=3`；单看那次断言失败的步骤是 1，但整条仍可能因为别的步骤重试过而大于 1。

## 10. 学生常问

**Q：为什么关键字是六个（http/status/json/extract/sleep/echo）？**
A：六个够描述一条链路用例的全部动作：发请求、判状态码、判字段、抽变量、等一会儿、留一条回显方便定位。关键字越多，用例越像一门小语言，写用例的人要先学语言——那就背离了「用例给人写」的初衷。

**Q：断言为什么不用 eval / exec？**
A：因为用例文件可能来自别人。`parse_assertions()` 只认固定分隔符与 `Assertion` 的已知 op，未知写法直接 `RunError`，`check` 遇到未知 op 也抛错，不给代码执行留口子。

**Q：变量 `${token}` 取不到时应该报错还是变空？**
A：报错，且要指出变量名。`config.expand` 抛 `ConfigError` 时会把两种写法一起打出来；变成空字符串则会拼出一个「看起来正常」的请求，错误被推迟到服务端返回 401，定位成本翻十倍。

**Q：为什么把 `status` 从 `http` 里拆出来？**
A：拆开才能区分「请求失败」和「断言失败」。合在一起时，一个 500 你分不清是网络层挂了还是服务端真返回了 500。现在 `http` 负责把状态码放进 `StepResult.response`，`status` 负责下判断。

**Q：`${TOKEN}` 为什么不能直接写在步骤里？**
A：执行器的 `VAR_RE` 只匹配 <code v-pre>{{}}</code>（`labs/_shared/platform_kit/executor.py:25`），`${}` 在配置编译时就已经处理完了。步骤里的 `${TOKEN}` 会原样留在 URL/头里；要在用例里引用变量，写 <code v-pre>{{token}}</code>，并确保 `Context` 里有这个键。

## 11. 面试题

**Q1：一个执行器最少要有什么？**
A：四件事：渲染（变量替换）、发送、断言、落结果。少任何一个，都无法回答「这条用例为什么过了/没过」。

**Q2：执行器怎么保证同一条用例可重复执行？**
A：用例自己造数据、自己清理（fixture 思路）；断言只依赖本次响应；不依赖上一条用例留下的状态。

**Q3：`extract` 抽不到字段怎么办？**
A：抛 `RenderError` 并终止这条用例，`CaseResult.error` 里带步骤名与 `pick` 的原始报错（如 `抽取失败：data.x 在 x 处不存在`）。静默跳过会让后续步骤用空值继续跑，把错误放大到整条链路。

**Q4：并发执行时执行器要注意什么？**
A：上下文（变量池）必须按用例隔离，不能共享；共享了就出现「A 用例的 token 覆盖了 B 用例的」——这类 bug 只在并发下复现。`extract` 的 `scope="global"` 是唯一的跨用例写入口，并发下不要用它传依赖。

**Q5：为什么结果结构里既有 `steps` 又有 `ok`？**
A：`ok` 给机器做统计，`steps` 给人做定位。只有 `ok` 的报告没法回答「卡在第几步」；只有 `steps` 的报告要在每次统计时重新遍历全部步骤。
