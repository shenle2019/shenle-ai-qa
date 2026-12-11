# 第 23 章 · 框架收口：一个能交给别人的 CLI

本章目标：把前七章拼成一个「别人拿到能跑」的框架——配置驱动、命令行入口、两种报告、退出码正确。

## 1. 交付标准

一个测试框架能不能交给别人，看四件事：

| 标准 | 本章怎么满足 |
| --- | --- |
| 不改代码就能换环境 | `config.yaml` 的 `envs` + `--env` |
| 不改代码就能挑用例 | `--only login` 按 id 过滤 |
| 跑完有可读结论 | Markdown 报告（人看）+ JUnit XML（CI 看） |
| 退出码可判断 | 0 全通过 / 1 有失败 / 2 配置错误 |

## 2. 分层

```
config.yaml   →  fw_runner.py  →  fw_pages.py  →  浏览器
                       ↓
                  fw_report.py  →  .md / .xml
```

- **config**：环境、用例，纯数据；
- **runner**：分派 action、收集 `Result`、汇总 `Report`；
- **pages**：业务动作，不出现选择器；
- **report**：把 `Report` 渲染成两种格式，不做业务判断。

### 2.1 为什么用例里只允许出现 action

先看执行器里真正干活的那 13 行（`labs/ch23-framework/fw_runner.py:142-154`）：

```python
def run_case(page, base_url: str, case: dict) -> Result:
    from time import perf_counter

    start = perf_counter()
    try:
        detail = HANDLERS[case["action"]](page, base_url, case.get("params") or {}, case.get("expect") or {})
        ok = True
    except Exception as exc:  # noqa: BLE001
        ok = False
        detail = f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}"
    finally:
        page.context.clear_cookies()
    return Result(case["id"], case.get("title", ""), ok, detail, int((perf_counter() - start) * 1000))
```

这 13 行里没有 URL、没有选择器、没有 if/elif，只有一次查表：`HANDLERS[case["action"]]`。一条用例从 YAML 变成一次动作，全部信息都压在 `action` 这一个字段上。这么写不是为了短，是为了三件事：

1. **加用例不改代码**。`config.yaml` 里加一条 `action: guard`，runner 一行不动——分派表是数据，`ACTIONS` 直接从它派生（`labs/ch23-framework/fw_runner.py:139`）。
2. **校验和分派共用一份事实**。`load_config` 用 `ACTIONS` 判断 action 合不合法（`labs/ch23-framework/fw_runner.py:75-76`），`run_case` 用 `HANDLERS` 真正调用。两处都从同一个字典来，不会出现「加载时放行、跑到一半 KeyError」。
3. **报错出口唯一**。handler 只做两件事：返回一句人话，或者抛异常；接住、截断、计时全在 `run_case`。报告层因此不需要认识任何业务异常。

分派表本身只有 7 行（`labs/ch23-framework/fw_runner.py:133-139`）：

```python
HANDLERS = {
    "login": do_login,
    "add_todo": do_add_todo,
    "search": do_search,
    "guard": do_guard,
}
ACTIONS = set(HANDLERS)
```

`labs/ch23-framework/ch23_extras.py` 把同一个形状又写了一遍（`labs/ch23-framework/ch23_extras.py:282-287`、`labs/ch23-framework/ch23_extras.py:290-300`），但驱动换成了标准库 urllib。页面对象的方法名（`open`/`submit`/`add`/`search`/`count`）和 `fw_pages.py` 完全一致，说明这一层确实可以整体替换。跑起来看它发了哪些请求：

```powershell
PS> .\.venv\Scripts\python.exe labs\ch23-framework\ch23_extras.py --demo
# ……（1–4 段省略）
== 5. 换驱动：页面对象一行不改，只多发了一层 trace ==
[trace] GET /login -> POST /login -> POST /todos
[trace] 页面对象里没有 action 分支，用例里没有 URL 和请求方法——两边各管一层
```

判断标准：**加一条用例只动配置，加一种动作只动「一个函数 + 字典一行」。** 哪一处做不到，就说明有逻辑漏到了不该待的层。

## 3. 命令行

```powershell
# 跑默认环境
.\.venv\Scripts\python.exe labs/ch23-framework/run.py

# 只跑登录相关，出 Markdown 报告
.\.venv\Scripts\python.exe labs/ch23-framework/run.py --only login --report reports/login.md

# 指定地址 + JUnit 报告（给 CI）
.\.venv\Scripts\python.exe labs/ch23-framework/run.py --base-url http://127.0.0.1:9000 --report reports/junit.xml
```

输出长这样：

```
[PASS] login-ok               412 ms  登录成功
[FAIL] search-hit             118 ms  AssertionError: 只命中 0 条

合计 5 条，通过 4，失败 1（环境 local · http://127.0.0.1:8000）
报告已写入：reports/login.md
```

### 3.1 一条命令真跑（2026-12-11 实测）

上面那段是输出格式的示意，真跑的数字长这样。先把迷你站起起来——它和 pytest 用的是同一个 `labs/_shared/mini_site.py`：

```powershell
# 终端 A：起站点，占住 8765
.\.venv\Scripts\python.exe -c "import sys,time; sys.path.insert(0,'.'); from labs._shared.mini_site import serve; s=serve(8765); s.__enter__(); print('UP'); time.sleep(900)"

# 终端 B：一条命令跑完五条
$env:PYTHONIOENCODING="utf-8"
.\.venv\Scripts\python.exe labs/ch23-framework/run.py --base-url http://127.0.0.1:8765
```

```text
[PASS] login-ok                 253 ms  登录成功
[PASS] login-wrong-password     121 ms  停在登录页并提示错误
[PASS] add-todo                 241 ms  列表里有「框架加的一条」
[PASS] search-hit               142 ms  命中 1 条
[PASS] guard-anonymous           14 ms  被拦截回登录页

合计 5 条，通过 5，失败 0（环境 local · http://127.0.0.1:8765）
```

`$LASTEXITCODE` = 0。注意汇总行固定带环境名和 base_url——报告被转发到群里时，不用再问「这是在哪个环境跑的」。

不装浏览器的那条路（`ch23_extras.py`，纯标准库，自己起站点，端口由系统分配）：

```powershell
.\.venv\Scripts\python.exe labs/ch23-framework/ch23_extras.py
```

```text
[PASS] login-ok                  4 ms  登录成功
[PASS] login-wrong-password      2 ms  停在登录页并提示错误
[PASS] add-todo                  6 ms  列表里有「框架加的一条」
[PASS] search-hit                1 ms  命中 1 条
[PASS] guard-anonymous           2 ms  被拦截回登录页

合计 5 条，通过 5，失败 0（环境 local · http://127.0.0.1:1896）
```

两边耗时差了 50–200 倍（253 ms 对 4 ms），差的是 Chromium 的启动与页面渲染；用例条数、结论、退出码完全一致。这是「驱动层可整体替换」的量化证据：同一份用例数据，换驱动只改变耗时，不改变判定。

`ch23_extras.py --demo` 把五件事一次演完：两种报告的渲染、配置校验发生在构造驱动之前（构造次数 0）、三种退出码、`--only` 的子串语义、换驱动后多出的 trace 层。

判断标准：**把这条命令抄给没看过代码的人，他能不看你的解释，判断「这次是配置错还是用例挂」。** 判断不了，就是报告或退出码没写到位。

### 3.2 为什么报告格式跟文件后缀走

`write()` 只有 8 行（`labs/ch23-framework/fw_report.py:50-57`）：

```python
def write(report: Report, path: Path | str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() == ".xml":
        target.write_text(to_junit(report), encoding="utf-8")
    else:
        target.write_text(to_markdown(report), encoding="utf-8")
    return target
```

多一个 `--format` 参数就多一种失败：`--format junit --report reports/a.md`，两个来源打架，只能靠约定或再加一条报错。后缀不一样，它在命令行里已经写了一次，CI 的 `artifacts: reports/*.xml` 也是按后缀捞文件——**格式是文件系统里已经存在的意图，不需要再声明一遍**。`mkdir(parents=True, exist_ok=True)` 顺手把「报告目录不存在」也解决了。

代价也说清楚：`else` 分支把一切非 `.xml` 都当 Markdown。`--report out.json` 得到的是一份后缀叫 json 的 Markdown，且不报错（见「常见坑」第 6 条）。

同一份 `Report`，两种渲染，实测文件内容：

```text
# reports/demo.md
# 执行报告 · local

- 地址：http://127.0.0.1:8765
- 合计：1 条，通过 1，失败 0

| 用例 | 标题 | 结果 | 耗时 | 说明 |
| --- | --- | --- | --- | --- |
| search-hit | 搜索能命中 | 通过 | 830 ms | 命中 1 条 |
```

```text
# reports/demo.xml
<testsuite name="web-local" tests="1" failures="0" errors="0"><testcase classname="web.local" name="guard-anonymous" time="0.034" /></testsuite>
```

两处细节值得记：Markdown 的耗时是 `830 ms`，XML 里是 `0.034`（秒），来自 `labs/ch23-framework/fw_report.py:42` 的 `f"{item.duration_ms / 1000:.3f}"`；XML 里没有 `title`，只有 `name`（用例 id）和 `classname`（`web.<env>`）。CI 按这两个字段分组建树，所以 id 里别放空格。

判断标准：**两种格式必须来自同一个 `Report` 对象，新增一种格式只加一个渲染函数 + 一个后缀分支。** 如果为了出一份报告要重跑一遍用例，分层就白做了。

## 4. 两个容易做错的地方

**配置校验要放在启动浏览器之前**。否则 `--env nope` 这种低级错误会先花 1 秒起浏览器再报错，CI 里尤其浪费。本章的实现是：`load_config` → `pick_env` → 校验 `--only` 是否命中 → 再启动 Playwright。

**CLI 的测试要用子进程**。在 pytest 里直接调 `main()`，会和已经启动的 `sync_playwright` 撞「Sync API inside asyncio loop」——因为 CLI 自己也开了一个 Playwright 上下文。用 `subprocess.run([sys.executable, "run.py", ...])` 才是真的在测 CLI。

### 4.1 为什么「配置错」和「跑挂了」必须是两个退出码

`main()` 的前 12 行（`labs/ch23-framework/run.py:42-53`）：

```python
    try:
        config = load_config(args.config)
        env_name, env_conf = pick_env(config, args.env)
        url = args.base_url or env_conf["base_url"]
        cases = config["cases"]
        if args.only:
            cases = [case for case in cases if any(token in case["id"] for token in args.only)]
            if not cases:
                raise ConfigError(f"没有用例匹配 {args.only}")
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2
```

这段的顺序就是退出码的语义：**能在启动浏览器之前发现的问题返回 2，必须真的跑起来才知道的问题返回 1。**

- `--env nope`：查表就知道，Chromium 都不用起，返回 2；
- `--base-url` 指向一个没起的端口：配置本身合法，要发请求才知道，返回 1。

如果两者都返回 1，CI 上「环境名拼错」和「用例挂了」长得一模一样，值班的人得点进日志才能分辨。实测：

```text
PS> .\.venv\Scripts\python.exe labs\ch23-framework\run.py --env nope
配置错误：环境 'nope' 不存在，可选：['local', 'staging']      （stderr，EXIT=2）

PS> .\.venv\Scripts\python.exe labs\ch23-framework\run.py --base-url http://127.0.0.1:1 --only login-ok
[FAIL] login-ok                  19 ms  Error: Page.goto: net::ERR_UNSAFE_PORT at http://127.0.0.1:1/login

合计 1 条，通过 0，失败 1（环境 local · http://127.0.0.1:1）      （EXIT=1）
```

顺带一个「顺序能省多少」的实测（同一台机器，各跑 3 次）：

| 路径 | 第 1 次 | 第 2 次 | 第 3 次 |
| --- | --- | --- | --- |
| `--env nope`（校验完就返回） | 492 ms | 479 ms | 462 ms |
| `--only guard-anonymous`（起浏览器） | 1713 ms | 1742 ms | 1709 ms |

差出来的 1.2 秒就是 Chromium 启动加第一个页面。配置写错这件事，在 CI 上一天可能发生十几次。

判断标准：**把 `pw.chromium.launch` 注释掉，配置错误还应该报得出来。** 报不出来，就说明校验顺序反了。

## 5. 本章实操

`labs/ch23-framework/`：

| 文件 | 作用 |
| --- | --- |
| `config.yaml` | 2 个环境 + 5 条用例 |
| `fw_pages.py` | `LoginPage` / `TodoPage` / `SearchPage` |
| `fw_runner.py` | `load_config` / `pick_env` / `HANDLERS` / `run` / `Result` / `Report` |
| `fw_report.py` | `to_markdown` / `to_junit` / `write` |
| `run.py` | CLI：`--env` `--only` `--base-url` `--report` `--headed` |
| `tests/test_runner.py` | 10 条：配置校验（默认环境、id 重复）、环境解析、`--only` 过滤、全量跑通、失败被记录且不中断、两种报告格式、CLI 退出码 0/2、子进程跑真 CLI |

跑法：

```powershell
.\.venv\Scripts\python.exe -m pytest labs/ch23-framework -q
```

### 5.1 每一层不该出现什么

分层讲完容易停在「有四层」，落到自查还得反过来看：每一层**出现什么词**就说明越界了。

| 层 | 文件 | 允许出现 | 出现即分层失败 |
| --- | --- | --- | --- |
| 配置 | `config.yaml` | 环境名、base_url、用例 id、action、params、expect | 任何 URL 拼接、任何选择器 |
| 驱动 | `run.py:55-61` | 浏览器启动、context、viewport | 业务字段名、断言 |
| 页面对象 | `fw_pages.py` | 选择器、业务动作、等待 | 环境名、报告格式 |
| 执行器 | `fw_runner.py` | 分派、计时、异常归一 | 具体页面的元素 |
| 报告 | `fw_report.py` | 渲染、转义、写盘 | 通过/失败的判定 |

这张表是自查清单：任何一行的「允许」列里出现了右边的词，改一层就会牵动另一层。

交付时还有一条更硬的判据：**把仓库克隆到一台新机器，只做「装依赖 → 起站点 → 上面两条命令之一」，五分钟内能看到「合计 N 条」。** 做不到，就还没收口。

## 6. 自测

1. 为什么配置校验要放在启动浏览器之前？
2. `Report.ok` 为什么要单独做成属性？
3. 为什么 CLI 的测试要用子进程？
4. 报告里除了通过率，还该有什么？

## 附：自测答案

1. 因为「环境名写错」这类错误不需要浏览器就能发现。先起浏览器再报错，等于每次配置错误都多花 1–2 秒，而且 CI 里会显示成「测试失败」而不是「配置错误」。
2. 因为「整批是否通过」和「有没有失败」是同一件事的两个表达，重复写 `failed == 0` 容易在某处写成 `passed > 0`。收成一个属性，调用方只读它。
3. 因为 pytest 进程里可能已经有 Playwright 上下文，而 CLI 会再开一个，同线程双开 sync API 会直接报错。子进程还能顺带验证「真实退出码」和「真实 stdout」。
4. 耗时分布与环境信息。只有通过率，看不出「这批慢了 3 倍」，也分不清 staging 的失败是不是环境问题。

## 自测（续）：6 题

前 4 题在上面，这 6 题都得翻代码才能答：

5. `Report.passed` 用 `sum(1 for item in self.results if item.ok)`，为什么不写成 `total - failed`？
6. `load_config` 为什么要在加载阶段就检查 `action` 是否在 `ACTIONS` 里？
7. `run_case` 的 `clear_cookies()` 放在 `finally`，和放在 `except` 有什么区别？
8. `--only` 的过滤在 `run.py:47-50` 和 `fw_runner.py:161-164` 各写了一遍，是不是重复？
9. `--report out.JSON`（大写）会写成什么格式？为什么？
10. `Report.ok` 在 0 条用例时返回 `True`，CLI 为什么没被这个坑咬到？

## 自测（续）答案

5. 因为 `failed` 的定义就是 `total - passed`（`labs/ch23-framework/fw_runner.py:45-47`），反过来写会互相定义。`sum` 对空列表返回 0，也顺手给了「空报告 ok」的行为——这正是下一题要防的。
6. 因为 `HANDLERS[case["action"]]` 在运行期才取值（`labs/ch23-framework/fw_runner.py:147`）。不校验的话，未知 action 会抛 `KeyError`，被 `run_case` 统一记成「用例失败」，走退出码 1。可这明明是配置错，应该在 `load_config` 阶段抛 `ConfigError`，走退出码 2。
7. `except` 只在异常时执行，正常通过的用例就不清了，下一条会带着上一条的登录态，出现「单跑过、一起跑挂」。`finally` 两条路径都清。
8. 不是重复，两个入口各管一段：`run.py` 那次是为了在启动浏览器**之前**报错（返回 2）；`fw_runner.run()` 那次是给「直接调 `run()` 的代码」兜底——`tests/test_runner.py:63-68` 就是绕过 CLI 直接调 `run(page, config, ...)` 的。
9. 写成 Markdown。`labs/ch23-framework/fw_report.py:53` 用的是 `target.suffix.lower() == ".xml"`，`.JSON` 小写后是 `.json`，不等于 `.xml`，落进 `else`。同理 `.XML` 会写成 JUnit：决定格式的是「是不是 xml」，不是大小写。
10. 因为 CLI 路径上到不了「空用例」：`load_config` 拒绝空 `cases`（`labs/ch23-framework/fw_runner.py:65-66`），`--only` 无命中抛 `ConfigError`（`labs/ch23-framework/fw_runner.py:163-164`）。但只要有人直接 `run(page, cfg)` 传一个 `cases=[]` 的字典，就会拿到 `ok=True`、退出码 0。所以这个漏洞是被「入口层的两道校验」兜住的，不是 `ok` 本身正确。

## 常见坑（8 条）

每条按「症状 / 原因 / 怎么查」写，都能在本章代码里对上号。

**坑 1：CI 红了，但一条用例都没跑。**
症状：流水线报失败，日志里只有一行 `配置错误：环境 'nope' 不存在`，没有任何 `[PASS]/[FAIL]`。
原因：把「配置错误」也当成了「测试失败」。`run.py:53` 返回的是 2，CI 脚本却只判 `if exit != 0 then fail`，于是分不清「没跑」和「跑了挂了」。
怎么查：`run.py --env nope; echo $LASTEXITCODE` 必须是 2；CI 里给 2 单独出一条「配置/用法错误」的提示。

**坑 2：`--only login` 跑出了两条。**
症状：只想跑登录成功，结果 `login-wrong-password` 也跑了。
原因：`labs/ch23-framework/fw_runner.py:162` 用的是子串匹配 `token in case["id"]`，本章故意保持简单。
怎么查：先列命中，再跑：

```powershell
.\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'labs/ch23-framework'); from fw_runner import load_config; print([c['id'] for c in load_config('labs/ch23-framework/config.yaml')['cases'] if 'login' in c['id']])"
# ['login-ok', 'login-wrong-password']
```

要精确就写全 id（`--only login-ok`），生产里换成标签。

**坑 3：`--only a b` 不是「同时满足」。**
症状：以为 `--only login search` 只跑「既是 login 又是 search」的用例，实际跑了 3 条。
原因：`any(token in ... for token in only)`（`labs/ch23-framework/fw_runner.py:162`），多个 token 是**或**。
怎么查：看汇总行的「合计 3 条」就知道过滤宽了。

**坑 4：Windows 管道里中文全是乱码。**
症状：`[PASS] login-ok  4 ms  ��¼�ɹ�`，但浏览器里页面是正常中文。
原因：stdout 被重定向时 Python 按系统 locale（这台是 GBK）编码，而页面和报告是 UTF-8。
怎么查：`python -c "import sys; print(sys.stdout.encoding)"`，输出 `gbk` 就是它。
怎么修：设 `$env:PYTHONIOENCODING="utf-8"`，或在入口 `reconfigure`（`labs/ch23-framework/ch23_extras.py:35-37` 就是这么做的，两个流都改）。

**坑 5：Markdown 报告多出一列。**
症状：表格错位，某一行比表头多一格。
原因：`labs/ch23-framework/fw_report.py:23` 只转义了 `detail` 里的竖线，`labs/ch23-framework/fw_report.py:24` 拼进去的 `title` 没转义。
实测：给一条标题为 `A|B` 的用例，渲染结果是：

```text
| 用例 | 标题 | 结果 | 耗时 | 说明 |
| --- | --- | --- | --- | --- |
| a | A|B | 失败 | 5 ms | AssertionError: 期望 a\|b |
```

`detail` 里的 `|` 变成了 `\|`，`title` 里的还是裸的。怎么查：报告里搜竖线，或渲染一次数列数。

**坑 6：`--report out.json` 写出来的是 Markdown。**
症状：CI 的 JUnit 插件解析失败，打开文件第一行是 `# 执行报告 · local`。
原因：`labs/ch23-framework/fw_report.py:53-56` 只认 `.xml`，其余全走 Markdown，且不报错。
怎么查：`Get-Content out.json -TotalCount 1`，首行是 `<testsuite` 才对。

**坑 7：0 条用例也算通过。**
症状：报告写着「合计 0 条」，退出码 0。
原因：`Report.ok` 是 `failed == 0`（`labs/ch23-framework/fw_runner.py:49-51`），空列表自然为真。实测：

```text
total 3 passed 2 failed 1 ok False
empty: total 0 ok True
```

怎么查：CI 里加一条断言「报告条数 > 0」。CLI 目前没被咬到，是因为上游有两道防线（见自测第 10 题的答案）；直接调 `run()` 的脚本没有。

**坑 8：换台机器就报 `Executable doesn't exist`。**
症状：本地好好的，CI 上第一句 `pw.chromium.launch()` 就炸。
原因：`run.py:22-24` 只在 `.pw-browsers/` 存在时才设 `PLAYWRIGHT_BROWSERS_PATH`，否则用 Playwright 默认缓存目录；新机器上没跑过 `playwright install chromium` 就没有浏览器。
怎么查：`python -c "from playwright.sync_api import sync_playwright as s; p=s().start(); print(p.chromium.executable_path); p.stop()"`，看路径是否存在。
修法：CI 里先 `playwright install --with-deps chromium`，并把 `.pw-browsers` 加进缓存。

## 学生常问

**Q：为什么不直接用 pytest 当框架，非要自己写 CLI？**

A：两者都要：pytest 管「用例级断言」与 IDE/CI 集成，CLI 管「按配置跑一批、出报告、给非技术同学用」。本章的 CLI 是一种「业务视角入口」，内部照样可以调 pytest。

**Q：JUnit XML 为什么还要支持？**

A：因为 CI 都认它。GitHub Actions、Jenkins、GitLab 都能把 JUnit 渲染成「哪些用例失败」，比自己解析 Markdown 省事。

**Q：`--only` 用子串匹配会不会误伤？**

A：会（`login` 会匹配到 `login-ok` 和 `relogin`）。本章故意保持简单，生产里建议用精确 id 或标签（`--tag smoke`）——标签比子串稳。

## 学生常问（续）：3 个

**Q：为什么不让 pytest 直接读 YAML 生成用例，还要另写一个 runner？**

A：pytest 的用例收集发生在 import 期，而 YAML 是运行期数据。要让 pytest 读 YAML，得写 `pytest_generate_tests` 把参数化塞进收集阶段；这能跑，但交付物就变成「一个必须装 pytest 才能用的东西」，报告格式和退出码也全被 pytest 接管了。本章要的是「业务同学给我一个 yaml，我给他一份 md 和一个退出码」——所以 runner 只做调度，断言仍留在 handler 里，pytest 那条线继续服务开发期（`labs/ch23-framework/tests/test_runner.py`）。两条腿，不冲突。

**Q：页面对象里到底能不能写断言？**

A：写「等待/取值」可以，写「业务结论」不行。`TodoPage` 用的是 `expect(...)` 那套等待（`labs/ch23-framework/fw_pages.py:57-58`），它等的是「页面上出现这个名字」这个**事实**；而「登录成功」这个**结论**放在 `do_login` 里（`labs/ch23-framework/fw_runner.py:104`）。判断方法：把这句话读给产品听，如果它是一句业务结论，就不该待在 pages。

**Q：`run()` 为什么要求调用方把 `page` 传进来，而不是自己创建？**

A：因为 page 的生命周期有两个主人。pytest 里由 `labs/conftest.py:45-50` 的 `page` fixture 管（每条用例一个新 context）；CLI 里由 `labs/ch23-framework/run.py:55-61` 自己开。`run()` 只做「给我一个 page，我给你一份 Report」，两边都能用，测试里也才能注入。自己 new 一个 browser 的 runner，在 pytest 里就会撞上「Sync API inside asyncio loop」。

## 面试题

**Q：一个测试框架你怎么分层？**

A：四层：配置（环境/用例数据）、驱动（浏览器与 HTTP 客户端）、页面对象（业务动作）、执行与报告（调度、汇总、输出）。分层的判断标准是「改一层不影响上层」：换浏览器只改驱动，加用例只加配置。

**Q：框架交付给别人，你最在意什么？**

A：文档里三行能跑起来（安装 → 配置 → 一条命令），以及失败信息能自己说话。别人跑挂了第一件事是看你留下的报错，报错里没有「哪条用例、哪一步、什么值」，框架就等于没交付。

**Q：怎么让框架在 CI 里稳定？**

A：四件事：固定浏览器版本——锁的是 `playwright` 包版本（如 `playwright==1.65.2`）并缓存 `PLAYWRIGHT_BROWSERS_PATH`，`playwright install chromium` 只装该包绑定的那版，包一升它就跟着换；固定测试数据（唯一前缀 + 清理）；给整批设超时；失败自动上传截图与 trace。缺一件就会开始出现「本地过 CI 不过」。

**Q：测试报告你会放哪些信息？**

A：环境（base_url、浏览器版本）、用例（id、标题、结果、耗时）、失败详情（异常类型、关键值、截图/trace 路径）、汇总（通过率、慢用例 Top3）。报告是给人排查用的，不是给领导看数字的。

## 延伸知识

- **`exit code 2` 的约定**：多数 CLI 用 2 表示「用法/配置错误」，把它和「测试失败」区分开，CI 才能给出不同提示。
- **报告目录进 `.gitignore`**：`reports/` 是运行产物，每次跑都变，提交会把 diff 撑爆。
- **`--headed` 与 `--slowmo`**：演示与排错时打开，`slowmo=200` 能看清每一步；日常必须 headless。
- **配置的「环境矩阵」**：`--env local,staging` 跑两遍是常见需求，实现只需在外层循环，但报告要按环境分开，否则通过率会混在一起。

## 延伸知识（续）：4 条

- **`argparse` 的参数错误本身就是退出码 2**。`run.py --bogus` 不用你写一行代码，argparse 自己 `error()` 并退出 2（实测：`run.py: error: unrecognized arguments: --bogus`）。所以「用法错误 = 2」不是本章发明的约定，是跟标准库对齐；你只要保证自己的配置校验也返回 2，两类错误就对上了。
- **JUnit 的 `failure` 与 `error` 是两回事**。断言不通过记 `<failure>`，用例抛异常记 `<error>`。本章 `labs/ch23-framework/fw_report.py:44-46` 一律写 `failure`，且 `errors="0"` 写死（`labs/ch23-framework/fw_report.py:35`）。代价是 CI 里「浏览器崩了」也显示成「断言失败」。要分开，就在 `run_case` 里按异常类型打标，报告层按标选择标签。
- **`field(default_factory=list)` 不是啰嗦**。`Report.results` 若写成 `= []`，所有实例会共享同一个列表，第二份报告会带着第一份的结果。dataclass 对可变默认值直接报错，`default_factory` 是官方给的出口（`labs/ch23-framework/fw_runner.py:35`）。
- **子进程测试要显式指定编码**。`tests/test_runner.py:115-124` 里 `subprocess.run(..., text=True, encoding="utf-8", errors="replace")`——Windows 上 `text=True` 默认用 locale 解码，被测进程一输出中文，断言 `"合计 1 条" in result.stdout` 就会随机挂。这不是框架的问题，是测试代码自己的坑。

