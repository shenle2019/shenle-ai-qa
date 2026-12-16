# 标准 Prompt 契约：先说清输入，再让模型写脚本

性能压测里让模型写 Locustfile，最常见的失败不是脚本语法写错，而是**模型根本不知道这次压测的参数从哪来**。它默认 `users=100`、默认跑 5 分钟、默认三个账号随便编，生成出来的脚本能跑，却和这次要测的场景不是一回事。本仓库的解法不是把提示词写得更长，而是给 prompt 定一份可检查的契约：输入有哪些字段、输出长什么样、校验不过怎么办，全部固定下来。

这份契约由三部分组成。**输入契约**说明模型唯一能信的事实来源是 `scenario.yaml` 序列化后的 JSON；**输出契约**规定只输出一个可执行的 Python 代码块；**校验契约**规定生成物先过静态校验，过不了就退回确定性模板，并标记 `fallback: true`。三者分别落在 `perf-lab/prompts/generate-locustfile.md`、`labs/_shared/perf_cli.py` 和 `labs/_shared/perf_scenario.py` 里。

本文不讲怎么“调”模型，而是把这份契约逐层拆开：两份标准 prompt 的 frontmatter 与占位符、缺失字段为什么要求“先问”、六条 Locustfile 约定分别对应渲染器哪段代码、`validate_locust_source` 到底检查了什么、以及 `generate` 在什么情况下会退到模板。读完你应该能回答一个具体问题：**当模型失败时，这条流水线为什么仍然能拿到一份可执行的脚本，以及你怎么知道它降级了。**

## 1. 把 Prompt 当接口，而不是当作文

一份能进流水线的 prompt，至少要有三层约束：

| 层 | 问题 | 本仓库的落点 | 违反后的现象 |
| --- | --- | --- | --- |
| 输入契约 | 模型该拿哪些事实、字段名是什么 | frontmatter 的 `variables`、正文里的 `{{scenario_json}}` | 模型自造默认值，脚本与场景不一致 |
| 输出契约 | 产物是什么格式、文件名、依赖 | “只输出一个 `python` 代码块”“固定 `locustfile.py`” | 回一段解释，或写出不能编译的代码 |
| 校验契约 | 谁来验、验不过怎么办 | `validate_locust_source` + `generate` 的降级分支 | 坏代码落盘，后面压测报错 |

这三层里，**模型只负责中间那段生成**，输入由程序填、输出由程序验、失败由程序收场。所以 prompt 文件里不需要“请尽量保证正确”这类祈使句，需要的是可判定的条件：缺字段就停、必须包含哪些标记、只能用什么依赖。

`perf-cli` 的 CLI 不是把 prompt 直接丢给模型的交互式聊天框，而是一段固定流程：读场景 → 校验 → 渲染 prompt → 调模型 → 校验返回值 → 写出文件。每一步的通过条件都是代码，而不是“看起来没问题”。

### 1.1 契约的最小形式

先看两份 prompt 的开头。`perf-lab/prompts/generate-locustfile.md:1-3` 是：

```yaml
---
variables: [scenario_json]
---
```

`perf-lab/prompts/run-loadtest.md:1-3` 是：

```yaml
---
variables: [scenario_json, locustfile, summary_path]
---
```

frontmatter 用 `variables` 列出这份 prompt 要哪些输入。它不是装饰：`labs/perf-03-generate/test_prompts.py:22-24` 和 `labs/perf-03-generate/test_prompts.py:40-43` 会打开文件读 frontmatter，确认列出的变量名都在。这样以后有人往正文里加了一个 `{{summary_path}}`、却忘了写进 `variables`，测试就会红。

但要注意一个细节：**运行时的 `build_llm_prompt` 并不解析 frontmatter**。它只做字符串替换（`labs/_shared/perf_cli.py:27-30`）。frontmatter 目前由测试消费，作用是让人和测试都能看出这份 prompt 的输入清单；占位符才是运行时真正被替换的东西。两套清单同时存在，改 prompt 时必须一起改，否则测试会拦住。

## 2. 两份标准 Prompt 各管一段

| 对比项 | `generate-locustfile.md` | `run-loadtest.md` |
| --- | --- | --- |
| 输入 | `scenario_json` | `scenario_json`、`locustfile`、`summary_path` |
| 职责 | 把一个场景变成可执行的 Locustfile | 执行一次压测并给出可核对结论 |
| 输出 | 一个完整 Python 代码块 | `summary.json` 与基于它的结论 |
| 是否被 CLI 读取 | 是，`PROMPT_FILE` 指向它（`labs/_shared/perf_cli.py:21`） | 否，仓库里只有结构测试和静态站展示引用它 |
| 失败策略 | 校验不过回退模板（`labs/_shared/perf_cli.py:97-108`） | 明确要求停下报错，不换脚本假装跑过 |

“生成”和“执行”拆成两份 prompt，是有意的分离：**生成阶段关心代码能不能编译、符不符合六条约定；执行阶段关心数字能不能追溯、阈值过不过。**两个阶段的可信证据不同，一个靠静态校验，一个靠 `summary.json`。混在一份 prompt 里，模型很容易一边写脚本一边自己编结论。

`run-loadtest.md` 目前没有对应的 CLI 函数去渲染 `{{locustfile}}` 和 `{{summary_path}}`，它在仓库里的使用方式是给执行侧 agent（或人）照着做。`labs/_shared/perf_cli.py` 只实现了生成侧的 prompt 渲染，这一点看代码就能确认：`PROMPT_FILE` 只有 `generate-locustfile.md` 一个常量（`labs/_shared/perf_cli.py:21`），全文没有第二个 prompt 路径。不要把“有两份 prompt”理解成“有两个 CLI 子命令”。

### 2.1 `generate` 侧的输入只有 scenario

`build_llm_prompt` 的全文（`labs/_shared/perf_cli.py:27-30`）是：

```python
def build_llm_prompt(scenario: dict) -> str:
    template = PROMPT_FILE.read_text(encoding="utf-8")
    rendered = json.dumps(scenario, ensure_ascii=False, indent=2)
    return template.replace("{{scenario_json}}", rendered)
```

这里做了三件事：

1. 以 UTF-8 读模板，避免中文被平台默认编码吃掉；
2. 用 `json.dumps(..., ensure_ascii=False, indent=2)` 把 dict 变成可读 JSON；
3. 用 `str.replace` 替换唯一占位符。

`ensure_ascii=False` 保证中文接口名、中文账号名不会变成 `\uXXXX`，模型读起来和场景文件一致。`indent=2` 让字段一行一个，模型更容易逐字段核对；如果用压缩成一行的大 JSON，字段漏看更容易发生。

这个函数**只替换、不校验**。如果场景缺字段，`build_llm_prompt` 仍然会渲染出一份缺字段的 JSON。真正拦住它的是上层 `generate`：后者在调用 `llm` 之前先跑 `validate`（`labs/_shared/perf_cli.py:89-91`），有错就抛 `ScenarioError`，根本走不到模型那一步。

## 3. “缺失先问”到底在问谁

两份 prompt 都有同一句要求：

- 生成侧：缺 `users` / `spawn_rate` / `duration_s` / `shape` / `think_time` / `accounts` / `thresholds` / `endpoints` 任一字段，**先问**，不要猜默认值（`perf-lab/prompts/generate-locustfile.md:18`）。
- 执行侧：缺 `users` / `spawn_rate` / `duration_s` / `shape` / `thresholds` 任一字段，**先问**，不要猜（`perf-lab/prompts/run-loadtest.md:21`）。

这里的“问”是对**对话式 agent** 说的：它拿到一段自然语言请求和一份不完整场景时，应该停下来让用户补字段。但 CLI 是无人值守的批处理，没有“问”的通道，本仓库把它落成另一种等价机制：**缺字段直接报错并退出**。

```text
$ .\.venv\Scripts\python.exe -m labs._shared.perf_cli validate --scenario bad.yaml
scenario 不合法: 缺少字段: accounts; 缺少字段: duration_s; 缺少字段: endpoints; 缺少字段: shape; 缺少字段: spawn_rate; 缺少字段: think_time; 缺少字段: thresholds; users 必须是正整数
```

退出码是 `2`（`labs/_shared/perf_cli.py:124-128` 捕获 `ScenarioError` 后返回 2）。`bad.yaml` 里只写了 `name` 和 `users: 0`，所以错误清单里既有七个“缺少字段”，也有“users 必须是正整数”。注意错误按字段名排序，而不是写死顺序：`validate` 遍历的是 `sorted(REQUIRED)`（`labs/_shared/perf_scenario.py:55-57`）。

对写笔记、写测试的人来说，这意味着两件事：

- prompt 里的“先问”是给 agent 的行为约束，**不是**代码里存在一个交互问答流程；
- 真正兜底的是场景校验：在 CLI 里，字段缺失表现为非零退出码和带字段名的错误信息，而不是模型猜一个值。

执行侧 `run-loadtest.md` 的检查范围比生成侧小：只列了 `users` / `spawn_rate` / `duration_s` / `shape` / `thresholds`，没列 `accounts`、`endpoints`、`think_time`、`name`。这不是说执行时这些字段可以没有，而是执行脚本时真正决定流量和判定的是前五个；账号与接口已经写进了 Locustfile。这个差异在阅读 prompt 时容易被忽略。

## 4. 生成侧的六条 Locustfile 约定

`perf-lab/prompts/generate-locustfile.md:21-28` 用一个编号列表给出了六条“必须满足”。它们不是风格建议，每一条都能在渲染器里找到对应代码，也都能在生成物里用字符串找到证据。

| # | prompt 里的约定 | 渲染器落点 | 生成物里的样子 |
| --- | --- | --- | --- |
| 1 | `HttpUser` 子类 + `wait_time = between(think_time[0], think_time[1])` | `labs/_shared/perf_scenario.py:233-234`，导入在 `labs/_shared/perf_scenario.py:208` | `class MiniShopUser(HttpUser):` / `wait_time = between(0.2, 0.8)` |
| 2 | 账号参数化，`ACCOUNTS` 列表，`on_start` 按 `user_count % len(ACCOUNTS)` 取账号 | `labs/_shared/perf_scenario.py:160-161`、`labs/_shared/perf_scenario.py:211`、`labs/_shared/perf_scenario.py:236-246` | `ACCOUNTS = [{...}, {...}, {...}]` |
| 3 | 每个 endpoint 一个 `@task(1)` 方法 | `labs/_shared/perf_scenario.py:176-199`、`labs/_shared/perf_scenario.py:262` | 三个 `@task(1)` |
| 4 | 方法定义顺序保持“登录 → 查询 → 下单 → 查订单” | `labs/_shared/perf_scenario.py:174` 按 `endpoints` 顺序遍历，`labs/_shared/perf_scenario.py:201` 拼接 | 默认场景顺序是 `products` → `create_order` → `order_detail` |
| 5 | 用 `gevent.event.Event` 自实现 `_Rendezvous`，`on_start` 末尾等齐用户 | `labs/_shared/perf_scenario.py:215-227`、`labs/_shared/perf_scenario.py:230`、`labs/_shared/perf_scenario.py:246` | `_rendezvous = _Rendezvous(max(1, 10))` |
| 6 | `LoadTestShape` + `STAGES`，模块顶部 `SMOKE_SECONDS = 10` | `labs/_shared/perf_scenario.py:127-157` 生成阶段，`labs/_shared/perf_scenario.py:210-212` 写常量，`labs/_shared/perf_scenario.py:264-274` 写 shape | `STAGES = [[2.5, 2, 2], ...]` |

六条里有三处值得展开。

**第 3 条和顺序。**渲染器只给 `endpoints` 里每个非登录项生成一个方法，方法是 `GET` 就 `self.client.get`，否则走 `self.client.post`（`labs/_shared/perf_scenario.py:183-198`）。`endpoints` 里含 `name == "login"` 或 `path` 以 `/api/login` 结尾的项会被跳过（`labs/_shared/perf_scenario.py:181-182`），因为登录已经在 `on_start` 里做了。跳过时只按 `name` 和 `path` 判断，不按 `method`。

**第 4 条的实际含义。**“方法定义顺序保持这个顺序”指的是源码里的定义顺序，由 `endpoints` 列表顺序决定。它不等于运行时的请求顺序：每个方法都是 `@task(1)`，权重相等，Locust 的任务调度自己挑任务。真正按顺序执行的是 `on_start` 里的登录，以及之后任务被挑中时的相对顺序不受保证。这一点在第三篇会展开，这里只强调契约文本和运行模型之间的区别。

**第 6 条的类名。**prompt 第 28 行写的是 `class LoadTestShape(LoadTestShape)`，而渲染器实际生成的类名是 `ShopShape`（`labs/_shared/perf_scenario.py:264` 的模板文字）。两者都能继承 Locust 的 `LoadTestShape`，但不要照抄 prompt 里的类名，否则会和导入的基类同名；以渲染器产物为准。静态校验只检查字符串 `LoadTestShape` 是否出现（`labs/_shared/perf_cli.py:73`），并不检查类名具体叫什么。

## 5. 输出契约：一个代码块，能编译

`perf-lab/prompts/generate-locustfile.md:30-36` 的输出契约包含四条硬要求：

1. 文件名固定 `locustfile.py`；
2. 只输出一个 `python` 代码块，内容是完整 Locustfile（含 import），不输出解释；
3. 代码必须能 `compile()` 通过，只能用 `locust`、标准库和 `gevent`；
4. 不写真实域名/IP，走 `self.client` 相对路径，Base URL 由 `--host` 传入。

第 2 条对应 `perf_cli` 里的 `_strip_code_fence`（`labs/_shared/perf_cli.py:33-36`）：

```python
def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    m = re.match(r"^```(?:python)?\s*\n(.*)\n```\s*$", stripped, flags=re.S)
    return m.group(1) if m else stripped
```

它只处理**整段回复就是一个围栏代码块**的情况。模型如果先说“下面是生成的脚本”，再放代码块，正则不会匹配（开头不是三个反引号），`stripped` 原样返回；接下来 `compile()` 会因为第一行是中文而失败，触发降级。这一点是设计选择：宁可退回模板，也不从夹杂自然语言的回复里“猜”哪段是代码。

调用模型的那段在 `http_llm`（`labs/_shared/perf_cli.py:39-62`）：

- 没设 `PERF_LLM_API_KEY` 时直接返回 `None`（`labs/_shared/perf_cli.py:41-42`）；
- `PERF_LLM_BASE_URL` 与 `PERF_LLM_MODEL` 可覆盖默认地址与模型（`labs/_shared/perf_cli.py:44-45`）；
- 请求体里 `temperature: 0`（`labs/_shared/perf_cli.py:48`），减少同一输入的随机漂移；
- 超时 120 秒（`labs/_shared/perf_cli.py:58`）；
- 任何异常都返回 `None`（`labs/_shared/perf_cli.py:61-62`），把“模型不可用”统一成一种降级路径。

`temperature: 0` 和“失败回退模板”是配套的：模型不是这条链路正确性的唯一保证，模板才是。

第 4 条“不写真实域名”在渲染器里体现为所有请求都用相对路径（`labs/_shared/perf_scenario.py:187`、`labs/_shared/perf_scenario.py:195`），没有 `host` 常量。真实地址由 `run_demo.py` 的 `--host` 或 `run-loadtest.md` 的 `--host` 传入。

## 6. 静态校验能证明什么，不能证明什么

`validate_locust_source`（`labs/_shared/perf_cli.py:65-84`）分四步：

1. `compile(source, "<locustfile>", "exec")`，不过就立刻返回 `compile 失败: ...`（`labs/_shared/perf_cli.py:68-71`）；
2. 检查五个字符串标记：`HttpUser`、`wait_time`、`_rendezvous`、`LoadTestShape`、`SMOKE_SECONDS = 10`（`labs/_shared/perf_cli.py:73-76`）；
3. 检查每个账号的 `username` 是否出现在源码里（`labs/_shared/perf_cli.py:77-79`）；
4. 统计 `@task(` 出现次数，不能少于业务接口数（扣除 `/api/login` 结尾的项）（`labs/_shared/perf_cli.py:80-83`）。

这张清单要看清它的边界：

| 它能检查 | 它不能检查 |
| --- | --- |
| Python 语法能过 `compile()` | import 之后能否真正加载（`compile` 不 import） |
| 五个约定字样是否出现 | 字样是否在注释或字符串里，是否真的生效 |
| 账号名是否被写进源码 | 账号是否真用于登录、登录路径对不对 |
| `@task` 数量不少于业务接口数 | task 的方法体、请求路径、方法、断言是否正确 |
| 账号存在时缺失会报错 | 六条约定的细节（顺序、`between` 值、集合点等待） |
| — | 是否写了真实域名、是否用了禁止的第三方库 |

所以它是一道**降低失败面的闸门**，不是正确性证明。真正能证明生成物可用的是后面的真实执行：`labs/perf-04-run/test_locust_integration.py:19-40` 会用 `load_locustfile` 加载生成物，检查有且只有一个 `HttpUser` 子类、三个 task 方法、`SMOKE_SECONDS == 10`、有 `LoadTestShape` 子类；`run_demo.py` 再起本地服务真跑 10 秒。

注意第 4 步的计数是按字符串 `@task(` 数的。如果模型把 `@task(1)` 写在三行注释里，计数也能过；如果模型用 `@task` 不带括号，计数会少。这是有意的轻量校验：不写 AST 解析器，靠后续 smoke 测试兜底。

### 6.1 测试把契约钉住

`labs/perf-03-generate/test_prompts.py` 的断言就是契约的镜像：

- `test_generate_prompt_structure`：检查 `scenario_json` 在 frontmatter、正文含 `HttpUser`、`wait_time`、`ACCOUNTS`、`@task(1)`、`_Rendezvous`、`LoadTestShape`、`SMOKE_SECONDS = 10`、`locustfile.py`（`labs/perf-03-generate/test_prompts.py:22-38`）；
- `test_run_prompt_structure`：检查三个变量、10 秒 smoke、`--headless`、`summary.json`、`gate`、`p95_ms`、`error_rate`、`rps`（`labs/perf-03-generate/test_prompts.py:40-58`）；
- `test_build_prompt_fills_scenario_json`：确认占位符被替换，场景名、`spawn_rate`、`endpoints`、`thresholds` 出现在渲染结果里（`labs/perf-03-generate/test_prompts.py:60-66`）。

这些测试的失败方式很直接：以后有人删掉 prompt 里的“集合点”段落，或者把 `{{scenario_json}}` 改名成 `{{scenario}}`，测试马上报错。**契约不是写在文档里等人自觉遵守，而是被测试钉住。**

## 7. fallback：失败不是异常，是一次有标记的降级

`generate`（`labs/_shared/perf_cli.py:87-108`）的流程可以压成下面的伪代码：

```text
validate(scenario) 有错 → 抛 ScenarioError
若 llm is not None:
    candidate = llm(build_llm_prompt(scenario))   # 异常吞掉 → None
    若 candidate 非空 且 validate_locust_source(candidate, scenario) 返回空:
        写 candidate，返回 {source: "llm", fallback: False}
    fallback = True
写 render_locustfile(scenario)，返回 {source: "template", fallback: fallback}
```

把各种情形列成表：

| 调用方式 / 模型结果 | `source` | `fallback` | 写出的内容 |
| --- | --- | --- | --- |
| `generate(scenario, out)`，不传 `llm` | `template` | `False` | 模板渲染 |
| 传 `llm`，返回的代码通过静态校验 | `llm` | `False` | 模型返回的代码 |
| 传 `llm`，返回 `None` | `template` | `True` | 模板渲染 |
| 传 `llm`，抛异常 | `template` | `True` | 模板渲染 |
| 传 `llm`，返回的代码语法错或缺少标记 | `template` | `True` | 模板渲染 |

这份行为对应 `labs/perf-03-locustfile/test_perf_cli.py` 的四条降级测试：

- `test_generate_template_without_llm`（`labs/perf-03-locustfile/test_perf_cli.py:25-34`）；
- `test_generate_uses_llm_when_it_returns_valid_code`（`labs/perf-03-locustfile/test_perf_cli.py:37-47`）；
- `test_generate_falls_back_when_llm_returns_none`（`labs/perf-03-locustfile/test_perf_cli.py:50-56`）；
- `test_generate_falls_back_when_llm_raises`（`labs/perf-03-locustfile/test_perf_cli.py:59-68`）。

还有一个容易漏的细节：**`fallback` 为 `True` 只表示“这次走 `llm` 参数但没用上它”，不等于“必然出错”**。不传 `llm` 时是 False，传了但模型没返回可用结果时为 True。所以看到 `fallback=False` 也不能直接断定“这次是模型生成的”，还要看 `source`。

CLI 的打印（`labs/_shared/perf_cli.py:135-137`）把两者都带出来了：

```text
$ .\.venv\Scripts\python.exe -m labs._shared.perf_cli gen --scenario perf-lab/scenario.yaml --out perf-lab/out/_note_gen.py
wrote perf-lab\out\_note_gen.py source=template fallback=False
```

带 `--llm` 但没有设置 `PERF_LLM_API_KEY` 时：

```text
$ .\.venv\Scripts\python.exe -m labs._shared.perf_cli gen --scenario perf-lab/scenario.yaml --out perf-lab/out/_note_gen_llm.py --llm
wrote perf-lab\out\_note_gen_llm.py source=template fallback=True
```

退出码仍然是 `0`（`labs/_shared/perf_cli.py:137`）。这是“降级”而非“失败”的定义：模板有能力产出完整脚本，所以链路继续；但调用方必须读回结果里的 `fallback`，否则会以为模型已被使用。

`run_demo.py` 其实没有消费 `generate` 的返回值（`labs/perf-04-run/run_demo.py:53` 直接 `generate(scenario, locustfile)`，不接结果），所以这条执行路径不会打印 `fallback`。如果要在自动化里盯降级，得改调用点，不能只看 `run_demo` 的屏幕输出。

### 7.1 为什么要有确定性模板

`render_locustfile`（`labs/_shared/perf_scenario.py:168-275`）是纯函数：输入同一个 scenario，输出逐字节相同。它不调用模型、不读时间、不取随机数。这一点让三件事成立：

1. **回归基准**：测试可以拿它当“正确产物”的参照（`test_scenario.py:123-137`）；
2. **离线可用**：没有 key、网络断掉，仍然能生成脚本；
3. **失败可见**：模型失败不阻塞流程，但 `fallback` 字段把“这次是谁生成的”记录下来。

如果只写 prompt 不写模板，模型的输出就成了唯一产物；模型挂了或漂移，流水线就断了。模板和 prompt 的分工是：**模板是下限，prompt 是上限。**

## 8. 改这份契约时按什么顺序改

把一条新约定加进流水线，涉及四处，缺一处就会有一边不同步：

| 顺序 | 改哪里 | 为什么 |
| --- | --- | --- |
| 1 | `perf-lab/prompts/generate-locustfile.md` 的“必须满足”或“输出契约” | 先让模型看到新要求 |
| 2 | `labs/_shared/perf_scenario.py` 的 `render_locustfile` 模板 | 模板是降级路径，必须也能满足 |
| 3 | `labs/_shared/perf_cli.py` 的 `validate_locust_source` 标记列表 | 否则 LLM 产物缺这条也能通过 |
| 4 | `labs/perf-03-generate/test_prompts.py` 与 `labs/perf-02-scenario/test_scenario.py` | 用测试把四处钉在同一版上 |

如果只改 prompt，测试不一定红（测试检查的是关键词存在），但降级模板会不满足新约定，`fallback` 路径生成的东西就不合格。**prompt 与模板必须同时演进**，这是这份契约最重要的维护规则。

## 本章实操

以下命令都在仓库根目录执行，输出是 2026-12-16 本机实跑的结果。

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe -m labs._shared.perf_cli validate --scenario perf-lab/scenario.yaml
.\.venv\Scripts\python.exe -m labs._shared.perf_cli gen --scenario perf-lab/scenario.yaml --out perf-lab/out/_note_gen.py
.\.venv\Scripts\python.exe -m pytest labs/perf-03-generate labs/perf-03-locustfile -q
```

真实输出：

```text
scenario OK
wrote perf-lab\out\_note_gen.py source=template fallback=False
11 passed in 0.24s
```

第一条只证明场景合法；第二条证明默认路径走模板、没有降级；第三条的 11 条测试分别盯两份 prompt 的结构和生成器的降级分支。

再验证一次“缺字段先问”在 CLI 里的等价表现。准备一个只写了两行的坏场景：

```yaml
name: x
users: 0
```

```powershell
$bad = "$env:TEMP\bad-scenario.yaml"
@"
name: x
users: 0
"@ | Out-File -FilePath $bad -Encoding utf8
.\.venv\Scripts\python.exe -m labs._shared.perf_cli validate --scenario $bad
```

真实输出（按 UTF-8 显示）：

```text
scenario 不合法: 缺少字段: accounts; 缺少字段: duration_s; 缺少字段: endpoints; 缺少字段: shape; 缺少字段: spawn_rate; 缺少字段: think_time; 缺少字段: thresholds; users 必须是正整数
```

退出码 2。注意 `name` 没报“缺少字段”，因为它存在；`users` 因为值不合法另报一条。这和 `validate` 先列缺键、再逐字段查值的实现一致（`labs/_shared/perf_scenario.py:55-61`）。

最后看渲染后的 prompt 确实替换了占位符、带上了场景 JSON：

```powershell
.\.venv\Scripts\python.exe -c "from labs._shared.perf_cli import build_llm_prompt; from labs._shared.perf_scenario import load_scenario; p=build_llm_prompt(load_scenario('perf-lab/scenario.yaml')); print('len', len(p)); print('has_placeholder', '{{scenario_json}}' in p); print(p.splitlines()[12]); print(p.splitlines()[13]); print(p.splitlines()[14])"
```

真实输出：

```text
len 2209
has_placeholder False
{
  "name": "mini-shop",
  "users": 10,
```

上面的临时文件 `perf-lab/out/_note_gen.py` 用完请删掉；它只是演示 `--out` 的落点，不是仓库要保留的产物。

## 常见坑

1. **以为 `build_llm_prompt` 会校验场景。**它不做校验，只替换占位符（`labs/_shared/perf_cli.py:27-30`）。直接调用它传一个缺字段的 dict 也能拿到 prompt；要拦住非法场景必须先过 `validate` 或走 `generate`。原因是它只负责模板渲染，校验是 `generate` 的职责（`labs/_shared/perf_cli.py:89-91`）。

2. **以为 prompt 里的“先问”在 CLI 里也会发生。**CLI 没有问答通道，缺字段就是退出码 2 和错误文本。把 agent 的行为约束和批处理的失败模式混为一谈，会让你在 CI 里等一个永远不会出现的提问。

3. **模型回复带解释文字。**`_strip_code_fence` 只接受“整段就是一个围栏代码块”；前面多一句中文，正则就不匹配，`compile` 失败，降级。想提高模型成功率，prompt 里那句“不要输出解释”是必要约束（`perf-lab/prompts/generate-locustfile.md:32`），不是客套话。

4. **只检查 `fallback=False` 就认为模型被用了。**不传 `llm` 时 `source=template`、`fallback=False`；要看 `source` 字段才能知道是谁生成的。CI 判据建议写成 `source == "llm"` 或显式接受 `fallback is True`。

5. **用 `run_demo.py` 的输出判断有没有降级。**`run_demo.py` 调用 `generate` 时没接收返回值（`labs/perf-04-run/run_demo.py:53`），不会打印 `fallback`。要盯降级得在调用点读结果，或者直接走 `perf_cli gen`。

6. **加了新约定只改 prompt。**模板是降级路径；只改 prompt 会让“模板渲染”这一支不满足新约定，而 `fallback` 恰恰是模型失败时才会走的路。测试只检查关键词是否出现，未必能发现语义缺失。四处一起改，见第 8 节。

7. **把账号明文当真实凭证。**prompt 明确说账号只用于本地压测样例（`perf-lab/prompts/generate-locustfile.md:19`），生成物里的 `ACCOUNTS` 是明文。真实环境的账号应由调用方注入，不能把这份渲染结果提交到公开仓库。

8. **把 `SMOKE_SECONDS = 10` 当成执行逻辑。**渲染器只在模块顶部写这个常量（`labs/_shared/perf_scenario.py:210`），生成物里没有任何地方用它来限制 smoke 时长；真正的 10 秒 smoke 在 `run-loadtest.md` 的执行顺序里。常量在这里是契约标记，不是计时器。

9. **把 `run-loadtest.md` 当成 CLI 已实现的 prompt。**`labs/_shared/perf_cli.py` 只加载 `generate-locustfile.md`；`run-loadtest.md` 目前只被测试和站点静态展示引用。看到文件存在就以为有对应函数会踩空。

10. **在 prompt 里再写一套默认值。**设计约束是“prompt 只用占位符，不重复定义默认值；参数默认值只在 scenario.yaml”（`docs/plans/2026-12-16-perf-lab-design.md:53`）。一旦 prompt 里写“默认 10 并发”，模型在场景缺字段时就可能用这个默认值代替“先问”，场景就成了第二顺位来源。

## 自测

1. 这份契约的三层分别是什么？各由一个什么文件或函数负责？
2. `build_llm_prompt` 为什么不先跑 `validate` 再渲染？这会导致什么使用注意事项？
3. `perf-lab/prompts/generate-locustfile.md` 的 frontmatter 里 `variables` 在运行时被谁消费？
4. 生成侧 prompt 要求“缺字段先问”，CLI 等价的行为是什么？错误信息里字段名从哪来？
5. 六条约定中，`_Rendezvous` 对应 `perf_scenario.py` 哪几行？`SMOKE_SECONDS = 10` 对应哪一行？
6. `validate_locust_source` 会检查顺序、`wait_time` 的数值、`between` 的参数吗？它具体查什么？
7. 模型返回 `None`、返回语法错误代码、不传 `llm` 三种情况，`source` 与 `fallback` 分别是什么？
8. 只改 prompt 不改渲染器，会有什么风险？为什么测试未必能发现？

## 附：自测答案

1. 输入契约（`perf-lab/prompts/*.md` 的 `variables` 与占位符、`build_llm_prompt` 的替换）、输出契约（prompt 里的格式要求与 `_strip_code_fence` / `validate_locust_source`）、校验与降级契约（`generate` 的先校验、静态校验、回退模板并返回 `source`/`fallback`）。三层分别由 prompt 文件、`labs/_shared/perf_cli.py` 和 `labs/_shared/perf_scenario.py:168-275` 的模板承担。

2. 因为函数职责单一：它只读模板、替换占位符。校验放在 `generate`（`labs/_shared/perf_cli.py:89-91`），保证所有生成入口共用同一道校验。直接拿它的结果去调模型就绕过了字段校验，所以它适合在 `generate` 内部使用，不适合被当作独立入口。

3. 由测试消费。`labs/perf-03-generate/test_prompts.py:16-19` 读取 frontmatter 文本，再检查变量名是否出现（`:22-24`、`:40-43`）。运行时 `build_llm_prompt` 不读 frontmatter，只做字符串替换。

4. 等价行为是场景校验失败、输出带字段名的错误、退出码 `2`（`labs/_shared/perf_cli.py:124-128`）。字段名来自 `validate` 遍历 `sorted(REQUIRED)` 拼出的 `缺少字段: <key>`（`labs/_shared/perf_scenario.py:55-57`），以及各字段自己的错误文案。

5. `_Rendezvous` 类定义在 `labs/_shared/perf_scenario.py:215-227`，实例化在 `:230`，`on_start` 里等待在 `:246`。`SMOKE_SECONDS = 10` 常量定义在 `labs/_shared/perf_scenario.py:29`，写进产物的模板位置在 `:210`。

6. 都不检查。它只做 `compile()`、五个字符串标记、账号 `username` 是否出现、`@task(` 数量是否不少于业务接口数（`labs/_shared/perf_cli.py:68-83`）。顺序、数值、请求方法、方法体、真实域名都不在它的检查范围。

7. 返回 `None`：`source=template`、`fallback=True`；返回语法错误代码：`source=template`、`fallback=True`；不传 `llm`：`source=template`、`fallback=False`。前两种是因为 `llm is not None` 但 candidate 不可用（`labs/_shared/perf_cli.py:97-108`），后一种根本没走模型分支。

8. 风险是降级模板不实现新约定，模型失败时产出的脚本不合格；而 `test_prompts.py` 只检查关键词出现，`test_scenario.py` 检查固定标记，未必覆盖新约定的语义，所以测试可能仍绿。维护规则是 prompt、渲染器、静态校验标记、测试四处同步改（见第 8 节）。

## 学生常问

**Q：为什么不把 prompt 写得更详细，让模型自己保证正确，而是再做一套模板和校验？**

A：因为模型输出不可重复。同一份输入，模型可能这次生成三个 task、下次生成两个；如果它是唯一产物，回归就没法比较。模板提供确定性下限，校验把明显不合格的输出拦在落盘前，`fallback` 把降级事实暴露出来。三者不是不信任模型，而是让模型的失败不阻塞整条流水线。

**Q：`run-loadtest.md` 没有被代码读取，那它还有用吗？**

A：有。它是执行侧 agent 或人照着执行的契约：先 10 秒 smoke、再正式压测、再汇总、最后只引用 `summary.json` 里的数字。仓库里目前只实现了生成侧的 CLI，所以这份 prompt 的“落地”是流程约束而不是函数。把它当成“已经有一个 run 子命令”会误判现状；后续若补执行脚本，read 这个模板就能知道要填哪三个占位符。

**Q：为什么缺失字段要“先问”，而不是给一套合理默认值？**

A：压测参数决定结论。`users=10` 和 `users=100` 测出来的 p95、错误率不是一个东西；默认值看起来方便，实际上把“这次到底想测什么”这个问题藏起来了。设计上参数默认值只放 `scenario.yaml` 一处，prompt 不重复定义（`docs/plans/2026-12-16-perf-lab-design.md:53`），缺字段就停下来，才能保证报告里的数字对得上某一份场景。

**Q：`validate_locust_source` 用字符串标记，模型会不会“骗过”它？**

A：能骗过。把 `# HttpUser wait_time _rendezvous LoadTestShape SMOKE_SECONDS = 10` 写进注释，前五条标记就都出现了。这道校验的设计目标不是防对抗，而是拦常见形状错误（没生成、语法坏、漏账号、少 task）；真正要证明可用，还得靠 `load_locustfile` 加载和 `run_demo` 真跑。把它当“最低门槛”而不是“安全证明”来理解。

**Q：`fallback: true` 是错误吗？要不要让 CI 失败？**

A：它表示“调用方传了 `llm` 但没用上”，不是脚本错误。CI 要不要失败取决于你对模型的依赖程度：如果只要求“每次都能产出一份可执行脚本”，模板降级是允许的，CI 应记一条 warning；如果要求“必须由模型生成”，就让 CI 检查 `source == "llm"` 并在降级时失败。两种都合理，关键是别把降级当成功静默吞掉。

## 面试题

**Q：如果让你设计“模型生成压测脚本”的 prompt，你怎么保证它可回归？**

A：先把参数抽成唯一事实来源（场景文件），prompt 只做占位符注入；把输出格式定死（固定文件名、单个代码块、禁止解释）；在落盘前做静态校验（能编译、必需标记、账号、task 数量）；校验不过走确定性模板，并记录 `source` 与 `fallback`。回归测试检查的不只是 prompt 文本，还有渲染器和降级分支——否则模型换了、模板坏了也发现不了。

**Q：为什么 `build_llm_prompt` 只做 `replace`，不做更复杂的模板引擎？**

A：输入只有一个 JSON，占位符只有一个，`str.replace` 足够且可预测。引入模板引擎会增加转义规则、语法依赖和调试成本，收益几乎没有。真正复杂的是“输入合不合法”和“输出合不合格”，这两件事分别由 `validate` 和 `validate_locust_source` 做，不需要塞进字符串渲染层。

**Q：静态校验不通过就回退，而不是让任务失败，这样会不会掩盖问题？**

A：会，前提是你只看“有没有写出文件”而不看结果。所以 `generate` 返回 `source/fallback/path`，CLI 也会打印这两个字段；调用方可以按需要告警或失败。回退的收益是“模型故障不阻塞产出”，代价是“降级必须显式可见”。如果把 `fallback` 丢掉，只留一个 `locustfile.py`，那就真掩盖了。

**Q：`run-loadtest.md` 要求“每个数字都能在 `summary.json` 找到出处”，这条为什么重要？**

A：执行报告最容易被模型编一个“大概 200ms”“看起来还行”。结论一旦不可追溯，阈值门禁就变成摆设。把数字来源限定到 `summary.json`，再要求逐条对照 `thresholds`，才能让通过/不通过是代码算出来的，不是模型“感觉”出来的。这也解释了为什么阈值要留在场景里、由 `perf_report.gate` 计算，而不是让模型在结论里判断。

## 延伸知识

- `build_llm_prompt` 用 `ensure_ascii=False`，所以中文账号、中文接口名在 prompt 里保持可读；如果改成默认的 `ensure_ascii=True`，模型拿到的会是 `\uXXXX` 转义，排查时很难看出字段值。（`labs/_shared/perf_cli.py:29`）
- 请求体 `temperature: 0`（`labs/_shared/perf_cli.py:48`）只是尽量降低采样随机性，不等于完全确定性；因此“同输入同输出”仍然要靠模板而不是模型。
- `http_llm` 的异常吞成 `None`（`labs/_shared/perf_cli.py:61-62`），把网络错误、鉴权错误、超时统一进降级路径；副作用是排查模型为什么失败时，调用方看不到具体异常，需要额外的日志才能定位。
- prompt 里“账号明文只用于本地压测样例”（`perf-lab/prompts/generate-locustfile.md:19`）是一条安全边界：生成物会把密码写进源码，因此真实账号应由调用方注入，不要走这条渲染路径。
- `render_locustfile` 的文档字符串写明“确定性渲染：相同 scenario 一定得到相同 Locustfile”（`labs/_shared/perf_scenario.py:169`），这是把模板当回归基准的前提，也是 `fallback` 能无条件兜底的原因。
