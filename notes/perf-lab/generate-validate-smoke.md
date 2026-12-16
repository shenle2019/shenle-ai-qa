# 生成、静态校验与 10 秒 smoke

性能压测的第一步不是“把并发拉高”，而是把一次能重复的小流量跑通。一次能跑通的压测需要三样东西：一份描述测什么的上游事实来源、一份能被 Locust 加载的脚本、以及一次只跑几秒钟的试跑。少了第一样，参数会散落在脚本里；少了第二样，压测命令根本起不来；少了第三样，几十个用户刚连上去，你才发现登录接口路径写错、统计 CSV 根本没生成。

本仓库把这三件事拆成三段：`labs/_shared/perf_cli.py` 负责从 `perf-lab/scenario.yaml` 生成 Locustfile，并在生成后做一层静态校验；`labs/_shared/perf_scenario.py` 负责场景字段校验、形状展开和确定性模板渲染；`labs/perf-04-run/run_demo.py` 负责把本地被测服务起起来、用小并发跑一次、解析 Locust 的结果。三段合起来才是一次“可复现的最小压测”。

这一篇只讲生成与 smoke。重点不在“AI 能写出多漂亮的 Locustfile”，而在**写出来的东西经过哪些确定性检查才能被执行**。LLM 生成的代码可能语法正确但语义错误，静态校验能拦住哪一类、拦不住哪一类，要能一条条说清楚。后面出现的每个数字、每条命令都来自仓库代码或本机实跑，不是口头估计。

## 1. 两条生成路径：模板与 `--llm`

`perf_cli.py` 的命令行只有两个子命令：`gen` 生成 Locustfile，`validate` 校验 scenario。两者进入生成前都会先 `load_scenario`，解析失败打印 `scenario 不合法: ...` 并返回退出码 `2`（`labs/_shared/perf_cli.py:124-128`）。`validate` 只做场景校验，成功打印 `scenario OK` 并返回 `0`（`labs/_shared/perf_cli.py:130-132`）；`gen` 在 `--llm` 打开时把 `http_llm` 传给 `generate`，否则传 `None`（`labs/_shared/perf_cli.py:134-135`）。

| 维度 | 模板路径（`llm=None`） | `--llm` 路径 |
| --- | --- | --- |
| 输入 | scenario 字段 + 固定渲染函数 | prompt 模板 + scenario JSON |
| 是否联网 | 不联网 | 调 OpenAI 兼容 `/chat/completions` |
| 输出确定性 | 同一份 scenario 必得同一份文本 | 模型每次可能不同 |
| 校验 | 渲染结果本身来自确定性代码 | 先 `compile` 再查约定标记 |
| 失败处置 | 不会失败（前提是场景先过 validate） | 异常、空返回、校验不过都退回模板 |
| 可追溯字段 | `source=template`、`fallback=False` | 成功时 `source=llm`，退回时 `fallback=True` |

注意最后一行：两种来源在命令行输出里只用两个字段区分，`source` 和 `fallback` 组合起来才能还原真实发生过什么。`source=template, fallback=True` 不是“用了模板”，而是“**你要求用 LLM，模型没有交出合格结果，所以退回模板**”。这个语义在 `generate` 里写死，后面会展开。

### 1.1 `build_llm_prompt`：把 scenario 注入标准 prompt

prompt 模板固定从仓库根的 `perf-lab/prompts/generate-locustfile.md` 读取（`labs/_shared/perf_cli.py:20-21`）。`build_llm_prompt` 做两件事：

```python
def build_llm_prompt(scenario: dict) -> str:
    template = PROMPT_FILE.read_text(encoding="utf-8")
    rendered = json.dumps(scenario, ensure_ascii=False, indent=2)
    return template.replace("{{scenario_json}}", rendered)
```

（`labs/_shared/perf_cli.py:27-30`）

这里没有 Jinja，也没有模板引擎，就是一个 `str.replace`。好处是没有额外依赖，且行为可预测；代价是占位符只认字面量 `{{scenario_json}}`，写错一个花括号不会被发现，prompt 里就会原样多出一段未替换的文本。测试专门盯了这一条：`assert "{{scenario_json}}" not in prompt`（`labs/perf-03-generate/test_prompts.py:60-63`）。

`json.dumps` 用 `ensure_ascii=False`，中文账号名、接口名会原样进入 prompt；用 `indent=2` 是为了让模型读结构而不是读一整行压缩 JSON。场景里的 `accounts` 是**明文样例账号**，prompt 也明确说明只用于本地样例、真实账号由调用方注入（`perf-lab/prompts/generate-locustfile.md:18-19`）。把真实密码写进 scenario 再交给模型，等于把凭据交给第三方接口，这是使用 `--llm` 前必须自己做的边界检查。

### 1.2 `http_llm`：缺 key 或任何异常都返回 `None`

`http_llm` 的契约是“拿不到可用的模型文本就返回 `None`，由调用方决定降级”，不是抛异常给命令行：

```python
def http_llm(prompt: str) -> str | None:
    """OpenAI 兼容 /chat/completions；没有 key 返回 None 由调用方降级模板。"""
    key = os.environ.get("PERF_LLM_API_KEY", "").strip()
    if not key:
        return None
```

（`labs/_shared/perf_cli.py:39-43`）

环境变量与默认值：

| 变量 | 默认值 | 作用 |
| --- | --- | --- |
| `PERF_LLM_API_KEY` | 空 | 为空直接返回 `None` |
| `PERF_LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容接口根地址 |
| `PERF_LLM_MODEL` | `deepseek-chat` | 模型名 |

（`labs/_shared/perf_cli.py:23-24`、`labs/_shared/perf_cli.py:44-45`）

请求体里 `temperature` 固定为 `0`（`labs/_shared/perf_cli.py:46-50`），目的是尽量降低采样的随机性，但**不能保证**同一 prompt 每次返回完全相同的文本——温度只是采样参数，不改变模型推理的随机性。请求超时是 `120` 秒（`labs/_shared/perf_cli.py:58`），捕获的是宽泛的 `Exception`，任何网络错、JSON 结构不符、响应缺 `choices[0].message.content` 都会落到 `return None`（`labs/_shared/perf_cli.py:57-62`）。

返回值会经过 `_strip_code_fence`：如果模型按 prompt 要求输出一个完整的 ```python 代码块，就把围栏剥掉；否则原样返回（`labs/_shared/perf_cli.py:33-36`）。这个正则只匹配“整段文本恰好以一个代码块包住”的情形，前后有解释文字就剥不掉——那些文字会留在候选源码里，交给静态校验先 `compile`，多数情况会因解释文字不是 Python 语法而失败，然后降级。反过来说，如果解释文字恰好是 `#` 开头的注释，它可能绕过 `compile`，这是静态校验的边界之一。

### 1.3 模板路径：确定性来自 `render_locustfile`

`llm=None` 时写出的内容完全由 `render_locustfile(scenario)` 决定（`labs/_shared/perf_scenario.py:168-275`）。它按固定顺序渲染：

- 顶部写注释、`SMOKE_SECONDS = 10`、`ACCOUNTS`、`STAGES`（`labs/_shared/perf_scenario.py:202-212`）；
- 生成 `_Rendezvous` 集合点类，用 `gevent.event.Event` 实现“等齐 `users` 个用户再发业务请求”（`labs/_shared/perf_scenario.py:215-230`）；
- 生成 `MiniShopUser`：`wait_time = between(think_min, think_max)`，`on_start` 里按 `user_count % len(ACCOUNTS)` 取账号登录（`labs/_shared/perf_scenario.py:233-252`）；
- 每个非登录 endpoint 渲染一个 `@task(1)` 方法。GET 走 `self.client.get`，其余方法走 `self.client.post` 并带固定 JSON 体 `{"product_id": 1, "qty": 1}`（`labs/_shared/perf_scenario.py:176-199`）；
- 生成 `ShopShape(LoadTestShape)`，用 `STAGES` 的 `(dur_s, users, spawn_rate)` 逐段返回并发（`labs/_shared/perf_scenario.py:264-274`）。

渲染前会跳过 `name == "login"` 或路径以 `/api/login` 结尾的 endpoint（`labs/_shared/perf_scenario.py:181-182`），因为登录逻辑已经在 `on_start` 里固定实现，不应再占一个业务 task。这个判断同时影响后面静态校验的 `@task` 数量。写 scenario 时如果把登录接口的路径写成 `/login`（不以 `/api/login` 结尾），就会被当成业务接口多渲染一个 task，且登录不会自动走 `on_start` 的路径，脚本行为会和你以为的不一样。

## 2. `generate()` 的四种输入与 `fallback` 语义

`generate` 先校验 scenario，场景不合法直接 `raise ScenarioError`，不会创建输出文件：

```python
def generate(scenario: dict, out_path: str | Path, llm=None) -> dict:
    errors = validate(scenario)
    if errors:
        raise ScenarioError("; ".join(errors))
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fallback = False
    if llm is not None:
        try:
            candidate = llm(build_llm_prompt(scenario))
        except Exception:
            candidate = None
        if candidate and not validate_locust_source(candidate, scenario):
            out.write_text(candidate, encoding="utf-8")
            return {"source": "llm", "fallback": False, "path": str(out)}
        fallback = True
    out.write_text(render_locustfile(scenario), encoding="utf-8")
    return {"source": "template", "fallback": fallback, "path": str(out)}
```

（`labs/_shared/perf_cli.py:87-108`）

把四种输入情况列成表，语义就没有歧义了：

| `llm` | 模型返回 | 静态校验 | 结果 `source` | 结果 `fallback` | 落盘内容 |
| --- | --- | --- | --- | --- | --- |
| `None` | 没调用 | 不适用 | `template` | `False` | 模板渲染 |
| 有 | 语法错误 / 缺标记 / 为空 | 失败 | `template` | `True` | 模板渲染 |
| 有 | 抛异常 | 没拿到候选 | `template` | `True` | 模板渲染 |
| 有 | 合法 Python 且检查全过 | 通过 | `llm` | `False` | 模型返回的文本 |

三个容易混淆的点：

1. **`fallback` 初始为 `False`，只有真正走过 LLM 分支且失败才置 `True`**（`labs/_shared/perf_cli.py:95`、`labs/_shared/perf_cli.py:105`）。因此命令行的 `fallback=False` 有两种可能：没开 `--llm`，或者开了且模型成功。必须结合 `source` 看。
2. **`candidate` 为空字符串也走降级**。`if candidate and not ...` 先判真值，空串不进入成功分支。
3. **成功分支返回模型源码，不返回模板源码**。落盘的是 `candidate`，但不会把 `llm` 的原始 prompt/响应另存成证据；想复现“模型当时写了什么”，只能看输出文件或自己加日志。失败分支则会把落盘内容覆盖成模板（`labs/_shared/perf_cli.py:107`）。

命令行打印固定格式：

```python
print(f"wrote {result['path']} source={result['source']} fallback={result['fallback']}")
```

（`labs/_shared/perf_cli.py:136`）

一个容易忽略的后果：`--llm` 请求失败不会让命令以非零退出。`main` 无论成功、失败还是降级都 `return 0`（`labs/_shared/perf_cli.py:137`）。在 CI 里只看退出码，会把“模型挂了、其实用了模板”当成“LLM 生成成功”。要判断真实来源，必须解析 stdout 里的 `source`/`fallback`，或者调用 `generate` 并检查返回字典。

## 3. `validate_locust_source`：每条 marker 与数量检查

静态校验函数先 `compile` 候选源码，语法不过直接返回单条错误，**不再检查任何 marker**：

```python
def validate_locust_source(source: str, scenario: dict) -> list[str]:
    """静态校验 LLM 产物：能 compile + 6 条约定 marker 检查。"""
    errors: list[str] = []
    try:
        compile(source, "<locustfile>", "exec")
    except SyntaxError as exc:
        return [f"compile 失败: {exc}"]
    required = ["HttpUser", "wait_time", "_rendezvous", "LoadTestShape", "SMOKE_SECONDS = 10"]
    for marker in required:
        if marker not in source:
            errors.append(f"缺少约定标记: {marker}")
    for acc in scenario.get("accounts", []):
        if acc.get("username") and acc["username"] not in source:
            errors.append(f"缺少账号参数化: {acc['username']}")
    business = [e for e in scenario.get("endpoints", []) if not e["path"].endswith("/api/login")]
    tasks = source.count("@task(")
    if tasks < len(business):
        errors.append(f"@task 数量不足: {tasks} < {len(business)}")
    return errors
```

（`labs/_shared/perf_cli.py:65-84`）

### 3.1 compile 与五条约定 marker

`required` 列表里实际是 5 条字符串，不是 6 条；docstring 里的“6 条约定 marker 检查”与代码不一致，应以代码为准（`labs/_shared/perf_cli.py:73`）。逐条说明：

| marker | 检查方式 | 想防什么 | 拦不住的 |
| --- | --- | --- | --- |
| `HttpUser` | 子串存在 | 生成物根本不是 Locust 用户类 | 类名、继承关系是否正确 |
| `wait_time` | 子串存在 | 没有思考时间，压力会打满且不可解释 | `wait_time` 是否真的是 `between(...)` |
| `_rendezvous` | 子串存在 | 缺少集合点实现 | 集合点是否真在 `on_start` 被等待 |
| `LoadTestShape` | 子串存在 | 缺少梯度加压类 | shape 的阶段数值是否与 scenario 一致 |
| `SMOKE_SECONDS = 10` | **整段精确子串** | 常量被删或改值 | 常量是否被任何逻辑引用 |

最后一条对格式极敏感：模型写成 `SMOKE_SECONDS=10`（等号两侧无空格）会命中 `缺少约定标记: SMOKE_SECONDS = 10`。这不是功能错误，而是“约定格式不匹配”，因为校验器只做字符串包含，不做 AST 解析。模板路径在 `labs/_shared/perf_scenario.py:210` 用同样的字面量输出，保证模板一定过。

`compile` 只能证明“这是合法 Python”，不能证明它 import 的 `locust` 存在、不能证明任务方法被装饰器正确绑定、不能证明相对路径对上了 `--host`。这些只能靠后面的 Locust 加载测试和真实 smoke 覆盖。测试里有一条专门加载生成物：`test_generated_locustfile_loads_with_locust` 在子进程里加载脚本，断言恰好一个 `HttpUser` 子类、三个 `task_` 方法、`SMOKE_SECONDS == 10`、存在 `LoadTestShape` 子类（`labs/perf-04-run/test_locust_integration.py:45-58`）。

### 3.2 账号参数化检查

对 scenario 的每个账号，检查 `username` 是否出现在源码里（`labs/_shared/perf_cli.py:77-79`）。这只能证明字符串出现过，不能证明它进了 `ACCOUNTS` 列表，也不能证明登录时按 `user_count % len(ACCOUNTS)` 取值。更糟的情况是模型把账号写进注释，子串检查同样通过。模板路径会把全部账号渲染成 `ACCOUNTS = [...]`（`labs/_shared/perf_scenario.py:160-161`、`labs/_shared/perf_scenario.py:211`），所以模板侧不存在这个问题；风险只在 `--llm` 成功分支。

### 3.3 `@task` 数量检查

`business` 是 scenario 里所有路径不以 `/api/login` 结尾的 endpoint（`labs/_shared/perf_cli.py:80`），比较 `source.count("@task(")` 是否不少于业务接口数（`labs/_shared/perf_cli.py:81-83`）。只数“出现次数”，不检查每个 task 是否对应正确的 path 或 method。一个模型返回 3 个都打 `/api/products` 的 task，也会通过。`@task(1)` 还是 `@task` 带参数？`count("@task(")` 只匹配带左括号的写法，`@task` 不带括号不会被计数。

### 3.4 一次坏候选的实际输出

用空字符串与只有 `class X` 的源码调用校验器，实测会一次列出所有缺失项：

```text
empty source errors:
 - 缺少约定标记: HttpUser
 - 缺少约定标记: wait_time
 - 缺少约定标记: _rendezvous
 - 缺少约定标记: LoadTestShape
 - 缺少约定标记: SMOKE_SECONDS = 10
 - 缺少账号参数化: alice
 - 缺少账号参数化: bob
 - 缺少账号参数化: carol
 - @task 数量不足: 0 < 3
bad markers errors:
 - 缺少约定标记: HttpUser
 - 缺少约定标记: wait_time
 - 缺少约定标记: _rendezvous
 - 缺少约定标记: LoadTestShape
 - 缺少约定标记: SMOKE_SECONDS = 10
 - 缺少账号参数化: alice
 - 缺少账号参数化: bob
 - 缺少账号参数化: carol
 - @task 数量不足: 0 < 3
valid template check: []
```

这份输出对应 `perf-lab/scenario.yaml` 的 3 个账号、3 个业务接口（`endpoints` 里没有 `/api/login`，login 在 `on_start` 里另写）。空源码也返回全部 9 条，说明校验是收集式而不是遇错即停；只有 `SyntaxError` 会让它提前返回一条。

## 4. 模板里的 `SMOKE_SECONDS` 与 `ShopShape`

`perf_scenario.py` 顶层定义 `SMOKE_SECONDS = 10`（`labs/_shared/perf_scenario.py:29`），校验 `duration_s` 时要求不小于它（`labs/_shared/perf_scenario.py:70-73`）。渲染时这个常量被写进 Locustfile（`labs/_shared/perf_scenario.py:210`），但模板生成的用户类与 `ShopShape` 都**没有读取它**：

```python
class ShopShape(LoadTestShape):
    """梯度加压：STAGES 里每段 (时长秒, 用户数, 每秒启动数)。"""

    def tick(self):
        run_time = self.get_run_time()
        elapsed = 0.0
        for dur, users, spawn in STAGES:
            elapsed += dur
            if run_time <= elapsed:
                return (users, spawn)
        return None
```

（`labs/_shared/perf_scenario.py:264-274`）

因此要分清两件事：

- **常量存在**：生成物里有 `SMOKE_SECONDS = 10`，静态校验要求它，测试也从加载出的模块读取并断言它的值为 10（`labs/perf-04-run/test_locust_integration.py:57`）。
- **常量被使用**：没有任何代码用 `SMOKE_SECONDS` 来决定跑几秒。实际运行时 `run_demo` 用 `--duration` 覆盖 scenario 的 `duration_s`，`ShopShape` 用 `STAGES` 的时长（由 `shape_stages` 从 `duration_s` 派生）控制阶段，`SMOKE_SECONDS` 只是一个“约定标记”。

为什么还要保留这个常量？它是**生成契约的可检查项**：一旦模型把 smoke 约定删掉，静态校验立刻报缺失；同时也是文档里“先 10 秒 smoke”这个流程在代码上的锚点。但它不构成执行逻辑，不能指望它自动让压测只跑 10 秒。测试 prompt 里对它的要求更细：必须出现 `SMOKE_SECONDS = 10`（`labs/perf-03-generate/test_prompts.py:26-37`）。

`STAGES` 由 `shape_stages` 派生（`labs/_shared/perf_scenario.py:127-157`）：`constant` 只有一段；`spike` 按 30%/40%/30% 拆成预热、峰值、回落三段，人数分别是 `users//2`、`users`、`users//4`；`step` 拆成 4 段，人数线性抬升，最后一段等于 `users`。`run_demo` 在调用 `generate` 前把 `shape` 强制改成 `constant`（`labs/perf-04-run/run_demo.py:46`），所以用 `run_demo` 跑出来的 Locustfile 不包含 step/spike 的 stage 结构；要看梯度形状，得直接用 `perf_cli gen` 对原始 scenario 生成。

## 5. `run_demo.py` 的 smoke 逻辑

`run_demo.py` 是“起服务 + 生成 + 跑 Locust + 汇总 + 报告”的一体化最小演示。命令行参数与默认值：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--scenario` | `perf-lab/scenario.yaml` | 场景文件 |
| `--out-dir` | `perf-lab/out` | Locust CSV、summary.json、report.html 的目录 |
| `--users` | `2` | 覆盖 scenario 的用户数 |
| `--duration` | `10` | 覆盖 scenario 的时长（秒） |
| `--host` | 空 | 非空时改打外部地址 |

（`labs/perf-04-run/run_demo.py:34-40`）

`--users 2 --duration 10` 正好是这份参数表的默认值。执行顺序如下：

1. `load_scenario` 后立即覆写 `users`、`duration_s`、`shape`，把形状设为 `constant`（`labs/perf-04-run/run_demo.py:45-46`）。覆写发生在 `generate` 之前，因此 `generate` 里的 `validate` 会检查新的时长；传 `--duration 5` 会因 `duration_s < SMOKE_SECONDS` 抛出 `ScenarioError`。
2. `reset()` 清空 mini_shop 的模块级状态，`serve()` 起一个随机端口的本地 HTTP 服务（`labs/perf-04-run/run_demo.py:48-49`）。
3. `generate(scenario, locustfile)` 不带 `llm`，永远走模板路径（`labs/perf-04-run/run_demo.py:53`）。
4. 拼 Locust 命令并用 `subprocess.run` 捕获输出（`labs/perf-04-run/run_demo.py:55-71`）。
5. 只打印合并输出的最后 12 行（`labs/perf-04-run/run_demo.py:72-73`）。
6. 检查 `locust_stats.csv` 是否存在；不存在打印 `no stats csv produced` 并返回 `2`（`labs/perf-04-run/run_demo.py:75-78`）。
7. 解析 CSV、汇总、过阈值门禁，写 `summary.json` 与 `report.html`（`labs/perf-04-run/run_demo.py:79-92`）。
8. 打印 `gate: {...}`，返回 `0`（通过）或 `1`（不通过）（`labs/perf-04-run/run_demo.py:93-95`）。

Locust 命令的关键参数：

```text
python -m locust -f <out>/locustfile.py --headless --host <base> \
  --csv <out>/locust --only-summary --stop-timeout 1
```

（`labs/perf-04-run/run_demo.py:55-69`）

- `--headless`：不开 Web UI，直接按参数启动。
- `--csv <prefix>`：把统计写成 `<prefix>_stats.csv`、`_stats_history.csv`、`_failures.csv`、`_exceptions.csv`。
- `--only-summary`：结束后只打印汇总表，不刷实时行。`run_demo` 里 `tail` 只取最后 12 行，这个参数能减少输出噪声。
- `--stop-timeout 1`：停止时最多等 1 秒让用户收尾。
- `cwd=out_dir`：Locust 以输出目录为工作目录启动；`-f` 传的是绝对路径，所以 locustfile 能找到。

**注意两个没有被代码保证的地方**：

1. `run_demo` 不检查 `proc.returncode`。Locust 进程非零退出但只要 `locust_stats.csv` 存在，后续仍会照常解析；CSV 可能是上一次运行留下的旧文件——因为 `run_demo` 只检查“文件存在”，不检查时间戳或是否被本次覆盖。脚本先起服务、再跑 Locust，若本次 Locust 提前失败，旧 CSV 会让报告看起来“有数据”。
2. `run_demo` 不是“先跑 10 秒 smoke，再跑正式压测”的两段执行器。它只有一次 Locust 调用，默认值让它成为一次 smoke。`perf-lab/prompts/run-loadtest.md:27-31` 里的“先 10 秒 smoke、再正式压测、再汇总”是**流程约定**，由执行者分两次命令完成；`run_demo` 只实现了其中“小跑一次 + 汇总”的最小闭环。

## 6. 为什么必须先小后大

先小后大不是形式主义，而是把失败分成两类、按成本从低到高排查。小流量验证的是**链路通不通**：服务能不能起、端口通不通、登录能不能拿到 token、Locust 能不能加载脚本、CSV 能不能生成。大流量验证的是**容量够不够**：p95、错误率、吞吐是否达标。把两类问题混在一次大压测里，失败时你无法区分“脚本写错”和“服务扛不住”。

具体理由：

1. **低并发下错误更容易归因**。2 个用户跑 10 秒，任何 401/404 都只出现几次，能直接翻 failures CSV 看具体请求；50 个用户同时上来，错误可能是超时、限流、连接拒绝混在一起。
2. **集合点机制要求所有用户先登录**。模板的 `_rendezvous` 等齐 `users` 个用户才放行（`labs/_shared/perf_scenario.py:230`、`labs/_shared/perf_scenario.py:246`）。如果账号配错、token 拿不到，低并发下立刻暴露；高并发下大量用户卡在集合点，业务请求数可能是 0，最后只会看到一个“没样本”的报告。
3. **短时长的样本量足够暴露“稳定复现的错误”**。10 秒、2 用户在本机实跑也能拿到几十条请求；在这个规模下，404、认证失败这类确定性问题每次都会出现。反过来，p95 这种统计量在几十个样本上不稳定，所以 smoke 不用于下性能结论，只看“通不通”。
4. **成本低、可反复跑**。10 秒一次，改路径、改账号、改阈值可以反复验证；大压测一次几十秒到几分钟，不适合当作调试循环。
5. **避免把污染数据带进正式结论**。smoke 产生的 CSV 和正式压测的 CSV 如果用同一个前缀会互相覆盖，所以流程上要把两者分开（`perf-lab/prompts/run-loadtest.md:27-28` 用 `smoke` 与 `load` 两个前缀）。

一次本机实跑正好说明第 1 点。2026-12-16 用默认参数 `--users 2 --duration 10` 跑 `run_demo`，10 秒内 `order_detail` 出现 404、2 个失败，错误率 `0.051282 > 0.05`，门禁直接判失败。这个错误在 2 个用户时就能看到；如果直接上 10 个用户，只是把同样的 404 放大成 20 次，并不会让归因更容易。输出见下一节。

## 7. 相关测试：`perf-02-*` 与 `perf-03-*`

与生成、校验直接相关的测试分布在 `.venv` 的 pytest 收集里，当前共 25 条（`perf-02-scenario` 14 条、`perf-03-locustfile` 8 条、`perf-03-generate` 3 条）。它们各自盯的契约：

| 测试文件 | 条数 | 盯什么 | 代表用例 |
| --- | --- | --- | --- |
| `labs/perf-02-scenario/test_scenario.py` | 14 | 场景字段校验、形状展开、渲染契约 | `test_render_locustfile_compiles_and_has_video_contract`（`labs/perf-02-scenario/test_scenario.py:123-137`） |
| `labs/perf-03-locustfile/test_perf_cli.py` | 8 | gen/validate、prompt 填充、LLM 降级 | `test_generate_falls_back_when_llm_returns_none`（`labs/perf-03-locustfile/test_perf_cli.py:50-56`） |
| `labs/perf-03-generate/test_prompts.py` | 3 | 两份标准 prompt 的结构契约 | `test_generate_prompt_structure`（`labs/perf-03-generate/test_prompts.py:22-37`） |

`test_scenario.py` 覆盖的点容易和生成校验混淆，拆开看：

- 字段校验：`users=0`、`spawn_rate=99`（大于 users）、`shape="bogus"`、`think_time=[-1, 2]` 都要求错误信息里带字段名（`labs/perf-02-scenario/test_scenario.py:62-76`）；`thresholds.p95_ms=0` 报 thresholds 相关错误（`labs/perf-02-scenario/test_scenario.py:79-83`）；缺字段要报缺失字段名（`labs/perf-02-scenario/test_scenario.py:86-90`）。
- YAML 语法错和字段错都转成 `ScenarioError`（`labs/perf-02-scenario/test_scenario.py:100-104`）。
- 形状：step 人数单调、最后一段等于 users、各段时长和为 duration（`labs/perf-02-scenario/test_scenario.py:107-113`）；constant 只有一段（`labs/perf-02-scenario/test_scenario.py:116-120`）。
- 渲染：生成物能 compile，含 `HttpUser`、`wait_time`、三个账号、`_rendezvous`、`LoadTestShape`、`SMOKE_SECONDS = 10`，且 `@task(` 出现 3 次（`labs/perf-02-scenario/test_scenario.py:123-137`）；`think_time` 会进 `between(0.5, 1.5)`（`labs/perf-02-scenario/test_scenario.py:140-144`）。

`test_perf_cli.py` 覆盖的是降级路径：

```python
def test_generate_falls_back_when_llm_returns_none(tmp_path):
    scenario = load_scenario(SCENARIO)
    out = tmp_path / "locustfile.py"
    result = generate(scenario, out, llm=lambda prompt: None)
    assert result["source"] == "template"
    assert result["fallback"] is True
    assert "HttpUser" in out.read_text(encoding="utf-8")
```

（`labs/perf-03-locustfile/test_perf_cli.py:50-56`）

同文件还验证：模型返回合法代码时 `source == "llm"` 且文件以模型注释开头（`labs/perf-03-locustfile/test_perf_cli.py:37-47`）；模型抛异常时降级且 `fallback is True`（`labs/perf-03-locustfile/test_perf_cli.py:59-68`）；无 key 时 CLI 仍能生成文件且退出码 0（`labs/perf-03-locustfile/test_perf_cli.py:77-82`）；`validate` 对合法/非法场景分别返回 0/2（`labs/perf-03-locustfile/test_perf_cli.py:85-89`）。

`test_prompts.py` 盯的是 prompt 文件本身：frontmatter 里有变量名、正文有 `{{scenario_json}}`、`HttpUser`、`@task(1)`、`_Rendezvous`、`LoadTestShape`、`SMOKE_SECONDS = 10`、`locustfile.py` 等标记（`labs/perf-03-generate/test_prompts.py:22-37`）；执行 prompt 还要有 `--headless`、`summary.json`、`gate`、`p95_ms`、`error_rate`、`rps`、`10 秒 smoke`（`labs/perf-03-generate/test_prompts.py:40-57`）。prompt 的检查比代码校验器更宽：它检查的是“告诉模型的要求”，不是“生成物真的满足”。

这些测试不代表生成物已经经过 Locust 运行时验证。真正加载 Locustfile 的测试在 `labs/perf-04-run/test_locust_integration.py:45-58`：它把加载放到子进程里，避免 `import locust` 触发的 gevent monkey patch 挂死同一 pytest 进程中的线程型测试；子进程检查用户类数量、task 方法数量、`wait_time`、`SMOKE_SECONDS` 值与 `LoadTestShape` 数量。语义层面的业务断言（下单返回 200、查询跨用户隔离）仍然要靠后面的执行与混合测试。

## 本章实操

在仓库根执行。第一条是场景校验：

```powershell
.\.venv\Scripts\python.exe -m labs._shared.perf_cli validate --scenario perf-lab/scenario.yaml
```

真实输出：

```text
scenario OK
```

退出码 `0`。把 scenario 改成只有 `name` 字段会得到多条缺失字段错误，退出码 `2`：

```text
scenario 不合法: 缺少字段: accounts; 缺少字段: duration_s; 缺少字段: endpoints; 缺少字段: shape; 缺少字段: spawn_rate; 缺少字段: think_time; 缺少字段: thresholds; 缺少字段: users
```

第二条是模板生成与带 `--llm` 但在没有 key 时生成（输出路径换成临时目录避免覆盖仓库文件）：

```powershell
.\.venv\Scripts\python.exe -m labs._shared.perf_cli gen --scenario perf-lab/scenario.yaml --out $env:TEMP\a.py
.\.venv\Scripts\python.exe -m labs._shared.perf_cli gen --scenario perf-lab/scenario.yaml --out $env:TEMP\b.py --llm
```

真实输出（临时路径按本机用户名缩写显示，原样如此）：

```text
wrote C:\Users\ADMINI~1\AppData\Local\Temp\perf-cli-check\a.py source=template fallback=False
wrote C:\Users\ADMINI~1\AppData\Local\Temp\perf-cli-check\b.py source=template fallback=True
```

第二条没有任何报错，退出码仍是 `0`；差异只在 `fallback=True`。这说明“没有 key”被安静地当成“模型失败”，降级模板。

第三条是默认 smoke：

```powershell
.\.venv\Scripts\python.exe labs\perf-04-run\run_demo.py --users 2 --duration 10
```

2026-12-16 18:12:07 的实跑尾部输出（`--out-dir` 指向临时目录，避免覆盖 `perf-lab/out`）：

```text
         Aggregated                                                                        40     0(0.00%) |      3       2      17      3 |    3.98        0.00

Response time percentiles (approximated)
Type     Name                                                                                  50%    66%    75%    80%    90%    95%    98%    99%  99.9% 99.99%   100% # reqs
--------|--------------------------------------------------------------------------------|--------|------|------|------|------|------|------|------|------|------|------|------
POST     create_order                                                                            3      3      3      3      3      3      3      3      3      3      3     17
POST     login                                                                                  17     17     17     17     17     17     17     17     17     17     17      2
GET      order_detail                                                                            3      3      3      3      3      3      3      3      3      3      3      7
GET      products                                                                                3      3      3      3      3      3      3      3      3      3      3     14
--------|--------------------------------------------------------------------------------|--------|------|------|------|------|------|------|------|------|------|------
         Aggregated                                                                              3      3      3      3      3      5     17     17     17     17     17     40

gate: {"ok": true, "failures": []}
summary: C:\Users\ADMINI~1\AppData\Local\Temp\perf-lab-run-check2\summary.json
```

退出码 `0`。这次 40 条 Locust 请求（Aggregated 行）经过 `parse_locust_stats_csv` 后，报告里的 `totals.requests` 是 `80`——因为 `Aggregated` 行又被当成一条接口计入，数值被重复累加。这是 `perf_report.py` 的解析口径问题，下一篇会详细拆；这里先记住：**看到 summary 的请求数约等于 Locust Aggregated 行的两倍，不是压测真跑了两倍流量**。

另一轮同样参数（18:11:37）拿到了失败结果：`order_detail` 对 `/api/orders/1` 的查询在订单尚未创建时返回 404，`failure count` 为 2、`error_rate=0.051282`，门禁失败并返回退出码 `1`。两次结果不同说明 smoke 只能证明“链路基本通”，业务请求的到达顺序仍可能让查询接口偶发失败；要稳定复现业务顺序，需要在脚本里让“创建订单”先于“查询订单”，而不是依赖 task 的随机调度。

生成校验的测试条数用 `--collect-only` 现取：

```powershell
.\.venv\Scripts\python.exe -m pytest labs\perf-02-scenario labs\perf-03-locustfile labs\perf-03-generate -q --collect-only
```

输出末行会给出 `25 tests collected`（14 + 8 + 3）。收集成功只证明测试可被发现，不代表全部通过；本仓库验收时还要真跑这三个目录。

## 常见坑

1. **把 `fallback=False` 当成“模型成功了”**。原因：没开 `--llm` 时 `fallback` 也是 `False`（`labs/_shared/perf_cli.py:95`），必须同时看 `source`。正确判断：`source=llm` 才是模型产物，`source=template, fallback=True` 才是“模型失败后用模板兜底”。
2. **以为 `--llm` 失败会报错退出**。原因：`http_llm` 捕获所有异常返回 `None`（`labs/_shared/perf_cli.py:61-62`），`main` 总是返回 `0`（`labs/_shared/perf_cli.py:137`）。后果是 CI 看不出模型服务不可用；要在 stdout 里抓 `source/fallback`，或给 `generate` 加调用日志。
3. **模型代码 `SMOKE_SECONDS=10` 没有空格，被判缺 marker**。原因：校验是字面子串匹配（`labs/_shared/perf_cli.py:73-76`），不是 AST。修法：prompt 里强调格式，或把校验改成正则；不能把校验结果直接当成“模型不会写”。
4. **把 scenario 的 `duration_s` 设成 5 秒还期望 smoke 通过**。原因：`validate` 要求 `duration_s >= SMOKE_SECONDS`（`labs/_shared/perf_scenario.py:70-73`），`run_demo` 覆写后再生成时触发 `ScenarioError`。要更短只能改常量或绕过校验，不建议在正式场景文件里做。
5. **用 `run_demo` 验证 `shape: step` 或 `spike`**。原因：`run_demo` 在 `generate` 前把 `shape` 强制设为 `"constant"`（`labs/perf-04-run/run_demo.py:46`）。要验证梯度形状，直接用 `perf_cli gen` 对原始 scenario 生成并加载。
6. **Locust 起不来但报告“有数据”**。原因：`run_demo` 只检查 `locust_stats.csv` 是否存在（`labs/perf-04-run/run_demo.py:75-78`），不检查 Locust 退出码，也不删除旧的 CSV。跑之前清空 `--out-dir`，或者把报告文件名带上本次运行标识。
7. **只看静态校验通过就认为脚本语义正确**。原因：校验只查语法、子串、账号名和 `@task(` 数量（`labs/_shared/perf_cli.py:65-84`）；模型完全可以写三个都打同一个接口的 task 通过检查。语义正确性必须靠 Locust 加载测试和真实 smoke 暴露。
8. **真实账号写进 scenario 后再用 `--llm`**。原因：`build_llm_prompt` 会把整个 scenario JSON 发给外部接口（`labs/_shared/perf_cli.py:27-30`）；prompt 里只提示“本地样例账号”，代码没有任何脱敏逻辑。需要模型生成真实环境脚本时，先把账号替换成占位符，由执行侧注入。

## 自测

1. `generate` 在 `llm=None` 时返回的 `fallback` 是什么？`source` 是什么？
2. 什么情况下 `source=template` 且 `fallback=True`？举出两种触发方式。
3. `validate_locust_source` 的 5 条 marker 分别是什么？`compile` 失败时还会检查 marker 吗？
4. `@task` 数量检查为什么不能证明每个接口都被正确压到？
5. `SMOKE_SECONDS = 10` 在生成的 Locustfile 里起什么作用？`ShopShape` 读它吗？
6. 为什么 `run_demo --users 2 --duration 10` 可以称为 smoke，而 `--users 50 --duration 60` 不是？
7. `run_demo` 的退出码 0、1、2 分别代表什么？
8. 为什么必须先小后大？结合集合点与错误归因各说一句。

## 附：自测答案

1. `llm=None` 时 `fallback=False`、`source="template"`（`labs/_shared/perf_cli.py:95-108`）。`fallback` 只有在进入 `llm is not None` 分支且模型结果不可用时才置 `True`。
2. 两种触发方式：模型返回 `None`/空串；模型抛异常；模型返回的源码 `compile` 失败或缺 marker/账号/`@task` 数量不足（`labs/_shared/perf_cli.py:97-105`）。三条里任一条都落到 `source=template` 与 `fallback=True`。
3. 5 条：`HttpUser`、`wait_time`、`_rendezvous`、`LoadTestShape`、`SMOKE_SECONDS = 10`（`labs/_shared/perf_cli.py:73`）。`compile` 失败时函数直接 `return [f"compile 失败: {exc}"]`（`labs/_shared/perf_cli.py:68-71`），不再查 marker。
4. 它只数 `@task(` 子串出现次数并与业务接口数比较（`labs/_shared/perf_cli.py:80-83`），不检查每个 task 的 `path`/`method`、也不检查不同 task 是否指向不同接口。三个都打 `/api/products` 的 task 也能通过。
5. 它只作为模块级常量存在（`labs/_shared/perf_scenario.py:210`），是静态校验标记和生成契约；`ShopShape.tick` 只读 `STAGES`（`labs/_shared/perf_scenario.py:267-273`），不读 `SMOKE_SECONDS`。执行时长由 `run_demo` 传的 `--duration` 和派生的 stage 决定。
6. 因为 2 用户、10 秒的数据量只够验证链路与低并发行为；p95 等统计量在几十条样本上不稳定，不能拿来下容量结论。50 用户、60 秒是容量测试，应在 smoke 通过后单独跑，并用不同的 CSV 前缀。
7. `0`：门禁通过；`1`：门禁不通过（`labs/perf-04-run/run_demo.py:95`）；`2`：没有找到 `locust_stats.csv`（`labs/perf-04-run/run_demo.py:75-78`）。场景非法抛 `ScenarioError` 未被 `run_demo` 捕获，会以异常结束，不是 `2`。
8. 集合点要求先有一定数量的用户完成登录并等齐（`labs/_shared/perf_scenario.py:230`、`labs/_shared/perf_scenario.py:246`），账号错或登录路径错在小流量就会卡住/报错；低并发下失败请求数量少，能逐条翻 failures CSV 定位到具体路径与状态码，而不是在几十上百条错误里猜原因。

## 学生常问

**Q：模板和 `--llm` 到底该用哪个？**

A：默认用模板。模板是确定性的，同一份 scenario 永远生成同一份脚本，适合进 CI、适合复现。`--llm` 的价值在探索新接口、新场景时给出一个可用起点，但它必须过静态校验，且校验不过就自动退回模板。把它当成“生成器”而不是“唯一真源”，真源始终是 `scenario.yaml`。

**Q：为什么静态校验不做得更聪明，比如解析 AST 检查 Login 顺序？**

A：因为生成物是要在 Locust 运行时才成立的，AST 能检查的语法结构有限，真正的“顺序对不对、并发数对不对”要靠加载测试和 smoke。当前校验的设计目标是拦住最常见、最便宜的坏产物：语法错、关键类缺失、账号没参数化、task 数量不足。把校验做重会带来维护成本，也会让降级策略更复杂；本仓库选择“轻校验 + 真运行”的组合。

**Q：没有 API key，`--llm` 为什么还返回 0？**

A：设计上把“模型不可用”当成可降级事件而不是命令失败，这样本地没有 key 也能用同一条命令流程跑通模板。代价是自动化里不能只看退出码；要看 stdout 的 `fallback`，或者改用 `generate` 函数检查返回字典。CI 如果必须要求模型参与，应在命令后解析输出，或自己传一个必定成功的 `llm` 并断言 `source == "llm"`。

**Q：`perf-lab/out/` 里的旧 CSV 会不会影响我的 smoke？**

A：会。`run_demo` 指定 `--csv <out-dir>/locust`，而检查的是 `<out-dir>/locust_stats.csv` 是否存在（`labs/perf-04-run/run_demo.py:75-78`）。如果本次 Locust 失败但旧文件还在，后续解析会拿旧数据生成报告。做法是每次用新的 `--out-dir`，或跑前删掉旧文件。另外 `--csv` 在 Locust 里是前缀，不是文件名，别把 `locust_stats.csv` 直接当参数传。

**Q：smoke 通过就能宣布性能达标吗？**

A：不能。smoke 只看链路通不通、错误率是否明显异常，样本量不足以稳定估计 p95，也不能验证高并发下的排队、连接池、限流等行为。它通过之后的正式压测才对照 `thresholds` 的 p95、错误率和（可选的）`min_rps` 做门禁。顺序反过来——直接跑大压测——只会让失败更难归因。

## 面试题

**Q：如果让你设计一个“LLM 生成压测脚本”的流水线，怎么保证生成物可信？**

A：三层。第一层是输入校验：scenario 字段类型、范围、必填项先过 `validate`，不合法的输入根本不应进入模型。第二层是产物静态校验：至少 `compile`、检查关键类与约定标记、账号参数化、task 数量；对语义要求更高的可以再做导入测试和方法名/路径检查。第三层是真实 smoke：用最小并发跑一次，检查退出码、错误类型、统计文件与关键接口的响应码。任一层不过就降级到确定性模板，并把降级原因记录下来，而不是静默替换。

**Q：为什么模板生成和 LLM 生成要共用同一个校验器？**

A：共用校验器才能保证“两种来源的输出满足同一份契约”。如果模板不校验，模板改了字段名（比如把 `SMOKE_SECONDS` 删了）不会被发现；如果 LLM 不走校验，模型就会交出 compile 不过或不符合约定的脚本。当前模板路径本身不调用 `validate_locust_source`（只在 LLM 分支调用，`labs/_shared/perf_cli.py:102`），但测试 `test_render_locustfile_compiles_and_has_video_contract`（`labs/perf-02-scenario/test_scenario.py:123-137`）把同样的 marker 列表盯住了模板，等于用测试补上了这条约束。

**Q：静态校验和运行测试的边界在哪里？**

A：静态校验回答“这份文本是不是符合约定的 Python 程序”，不回答“程序跑起来会不会打对接口、并发是否按场景生效、服务端返回是否正常”。运行测试回答后一类问题，但会受环境、端口、并发时序影响。工程上两者都要有：只做静态校验会漏语义错误，只做运行测试则失败时定位成本高、无法提前拦住明显坏产物。

**Q：为什么要保留 `fallback` 这个布尔值，而不是只打印 source？**

A：它区分“本来就用模板”和“本来要用模型但失败了”。前者是正常路径，后者是异常路径，运维和 CI 需要分别统计。只打印 source 会把两种 `template` 混在一起，看不到模型失败率；有了 `fallback`，可以直接统计“请求 LLM 的生成里有多少比例退回模板”，这是评估模型可用性的最小指标。

## 延伸知识

- `_strip_code_fence` 的正则要求整段文本被一个代码块完整包住（`labs/_shared/perf_cli.py:33-36`）；模型前面加一句“以下是代码”就剥不掉。更稳的约定要么在 prompt 里严格“只输出代码块”，要么在解析侧先提取围栏内容再校验。本仓库只做了前者，失败就靠降级兜底。
- `_Rendezvous.wait` 的默认超时是 5 秒（`labs/_shared/perf_scenario.py:223-227`），`on_start` 调用时没有接返回值（`labs/_shared/perf_scenario.py:246`）。也就是说到齐不了时，用户最多等 5 秒就继续；这个行为让 smoke 不会永远卡死，但也意味着“集合点对齐”是尽力而为，超时后就开始发业务请求。
- `_Rendezvous` 用单个 `gevent.event.Event` 做一次性门闩（`labs/_shared/perf_scenario.py:215-227`），事件一旦 `set` 不会复位；如果在同一进程里跑多轮且复用同一个模块实例，后续用户不会再被拦住。这个限制在单轮 smoke 里看不出来，写长跑脚本时要重新构造 rendezvous。
- 渲染时所有非 GET 请求都被固定成 POST + `{"product_id": 1, "qty": 1}`（`labs/_shared/perf_scenario.py:191-198`）。这意味着模板无法正确表达 PUT/DELETE 或不同的请求体；遇到这类接口，要么扩展模板渲染，要么承认模板只适合“读多写少的演示场景”，不能拿它当通用压测生成器。
- `run_demo` 只截取 Locust 输出的最后 12 行（`labs/perf-04-run/run_demo.py:72-73`）。如果错误发生在启动阶段（例如 import 失败、端口冲突），那张报错表可能在更前面，截断后只剩 `no stats csv produced`。排查时直接运行完整的 Locust 命令，或把 `--out-dir` 下的 CSV 与完整 stdout 保留下来。
