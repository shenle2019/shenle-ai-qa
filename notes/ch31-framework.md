# 第 31 章 · 框架收口：一个能交给别人的 APP CLI

前面七章是零件，这一章把它们装成一台机器：一条命令、一份配置、一份报告。

## 1. 交付标准

一个 APP 自动化框架能不能交给别人，看四件事：

| 标准 | 本章怎么满足 |
| --- | --- |
| 不依赖特定环境 | `config.yaml` 里写包名/Activity/用例路径，不写死个人路径 |
| 不靠改代码跑用例 | `--only` 过滤、yaml 加用例 |
| 跑完有可读结论 | Markdown 报告（给人）+ 结果对象（给程序） |
| 退出码正确 | 0 全通过 / 1 有失败 / 2 配置或设备问题 |

最后一条经常被忽略：CI 只看退出码，退出码永远是 0 的框架等于没有门禁。

### 1.1 为什么「退出码分三档」在代码里是一条链

`labs/ch31-framework/app_framework.py:114-125`：

```python
    parser = argparse.ArgumentParser(description="APP 自动化入口")
    parser.add_argument("--config", default=str(HERE / "config.yaml"))
    parser.add_argument("--only", default=None, help="只跑 id 含该子串的用例")
    parser.add_argument("--report", default=None, help="报告输出路径（.md）")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    try:
        device = Device.first_online(timeout=config["device_timeout"])
    except AdbError as exc:
        print(f"没有可用设备：{exc}")
        return 2
```

**动机**：三档退出码不是三个 `return` 字面量，是「谁先失败、谁来接」的链条。设备找不到那档接住了（`app_framework.py:123-125`）；配置坏掉那档没有——`load_config` 在 `:120` 调用，位置在 `try` 外面。

而 `load_config` 自己确实会挑错，`app_framework.py:75-77`：

```python
    for key in ("package", "activity", "cases"):
        if not raw.get(key):
            raise ConfigError(f"配置缺少 {key}")
```

它抛的是 `ConfigError(ValueError)`（`app_framework.py:24`），没人接，就是 Python 默认行为：打印 traceback，进程退出码 1。

**代码**：这条链的三段分别在 `app_framework.py:120`（读配置，可能抛 `ConfigError`）、`:121-125`（找设备，接 `AdbError` 返 2）、`:139`（跑完，按 `failed` 返 0/1）。

**真实输出**（本机无设备时，真跑）：

```
PS> .\.venv\Scripts\python.exe labs\ch31-framework\app_framework.py --report out/r.md
没有可用设备：没有在线设备：先确认 USB 调试已打开、手机上已点「允许」
PS> $LASTEXITCODE
2
```

把配置里 `activity` 那一行删掉再跑（临时文件，跑完已删）：

```
PS> .\.venv\Scripts\python.exe labs\ch31-framework\app_framework.py --config $env:TEMP\ch31_bad.yaml
  File "…app_framework.py", line 120, in main
    config = load_config(args.config)
             ^^^^^^^^^^^^^^^^^^^^^^^^
  File "…app_framework.py", line 77, in load_config
    raise ConfigError(f"配置缺少 {key}")
ConfigError: 配置缺少 activity
PS> $LASTEXITCODE
1
```

（stderr 只取末尾 6 行，路径前缀省略为 `…`。）

**判断标准**：交付标准表里写「2 = 配置或设备问题」，代码只兑现了一半。验收时别读文档，读退出码——把 `config.yaml` 的 `cases:` 改成 `nope.yaml`，`$LASTEXITCODE` 必须是 2；现在是 1，和「有用例失败」撞在同一个数字上。CI 想区分「环境坏了」和「用例挂了」，就得在 `:120` 外面补一层 `try/except ConfigError: print(...); return 2`。

`labs/ch31-framework/ch31_extras.py:106-118` 里的 `normalize` 就是这个补法的离线版：配置问题一律 `ConfigError`，调用方映射成 2（`ch31_extras.py:293-297` 的 `exit_code_strict` 同一套口径）。

## 2. 分层

```
config.yaml → app_framework.py → login_page.py → 设备
                    ↓
              cases.yaml（ch28）
```

- **配置**：包名、Activity、用例文件路径、设备超时；
- **框架**：读配置、起后端、连设备、跑用例、出报告；
- **页面**：业务动作；
- **报告**：只格式化，不做判断。

### 2.1 为什么「分层」只认数据，不认函数调用

`labs/ch31-framework/app_framework.py:88-102`：

```python
def run(page, config: dict[str, Any], *, only: str | None = None) -> Report:
    """跑一遍用例，返回报告。page 是 ch26 的页面对象。"""
    from app_runner import handlers, load_cases, run_case

    table = handlers(page)
    report = Report(started_at=time.strftime("%Y-%m-%d %H:%M:%S"), device=page.app.device.serial)
    for case in load_cases(config["cases"]):
        if only and only not in case.id:
            continue
        started = time.time()
        result = run_case(case, page, table)
        report.results.append(
            Result(result.case_id, result.title, result.ok, result.detail, time.time() - started)
        )
    return report
```

**动机**：如果「分层」只是「A 调用 B、B 调用 C」，那它只能靠读代码看见，换一台设备、换一份报告就得重读一遍。真正能验收的分层是：每一层的输出都是个能打印、能对比、能断言的中间结构。`run` 里那个 `for` 循环干的就是这件事——把「用例表」和「报告」中间的每一次执行，落成 `Result`（`:100`）。

**代码**：四层的中间结构分别是

| 层 | 函数 | 产出的数据 |
| --- | --- | --- |
| 配置 | `load_config`（`:73-85`） | `dict`：`package` / `activity` / `cases` / `device_timeout` |
| 计划 | `build_plan`（`ch31_extras.py:163-188`） | `list[PlanItem]`：`order` / `case_id` / `title` / `action` / `expect` / `serial` / `timeout` |
| 执行 | `run_case`（`ch31_extras.py:239-256`） | `RunRecord`：`ok` / `detail` / `seconds` / `actual` |
| 汇总 | `render_markdown`（`:267-285`）+ `exit_code`（`:288-290`） | `str` 报告 + `int` 退出码 |

**真实输出**（`ch31_extras.py` 第 2、4 层，假设备）：

```
=== 2. 计划层：配置 + 用例 -> 执行计划（还不碰设备） ===
  #  用例            动作          超时  设备
  1  login-correct   login_ok     25s  FAKE-0001
  2  login-wrong     login_bad    25s  FAKE-0001
  3  load-photo      photo        25s  FAKE-0001
  4  title-visible   title        10s  FAKE-0001
  计划第一条的完整结构：
    {'order': 1, 'case_id': 'login-correct', 'title': '正确账号密码能登录成功', 'action': 'login_ok', 'expect': '登录成功', 'serial': 'FAKE-0001', 'timeout': 25}
...
=== 4. 汇总层：[记录] -> summary / 报告 / 退出码 ===
  summary = {'total': 4, 'passed': 4, 'failed': 0}
  exit_code = 0
```

**判断标准**：三句话能验。

1. 每一层都能单独 `print` 出来，且不带设备也能跑（计划层到汇总层都不碰 adb）；
2. 层与层之间条数守恒、身份守恒——`plan` 4 条、`records` 4 条、`summary["total"]` 4，id 顺序一致（`ch31_extras.py:416-419` 把这两条守恒打出来，`--check` 里也断言）；
3. 换设备只改第一层的 `serial`，不改报告那一层的任何一行。做不到这三条，分的不是层，是函数。

## 3. 命令行

```bash
# 跑全部
.\.venv\Scripts\python.exe labs/ch31-framework/app_framework.py

# 只跑某组
.\.venv\Scripts\python.exe labs/ch31-framework/app_framework.py --only login --report out/r.md
```

输出长这样：

```
[PASS] login-correct   5.6s  正确账号密码能登录成功
[PASS] load-photo      5.4s  网络图片能下载并渲染
共 4 条，通过 4，失败 0（设备 FA7B11A03073）
报告已写入：out/r.md
```

### 3.1 上面那段是「报告 + 汇总」压在一起，控制台只有两行

`main` 函数里真正打印的只有两处：`app_framework.py:137` 的 `print(f"报告已写入 {target}")` 和 `:138` 的 `print(f"共 {report.total} 条，通过 {report.passed}，失败 {report.failed}")`。逐条的 `[PASS]` 行是报告表格里的内容（`:63-69`），不是控制台输出。

本机没设备，真跑出来是这样：

```
PS> .\.venv\Scripts\python.exe labs/ch31-framework/app_framework.py --report out/r.md
没有可用设备：没有在线设备：先确认 USB 调试已打开、手机上已点「允许」
PS> $LASTEXITCODE
2
```

所以「CLI 跑完什么都没打」通常不是 bug，是它在 `:124` 就返回了；有设备时它会打两行（带 `--report`）或一行（不带）。注意 `:137` 打的是 `报告已写入 out/r.md`，冒号没有——上面示意图里那个全角冒号是排版顺手加的，脚本要 grep 这行时按代码来。

### 3.2 为什么 `--only` 是子串匹配，而空计划会假绿

`labs/ch31-framework/app_framework.py:94-101`：

```python
    for case in load_cases(config["cases"]):
        if only and only not in case.id:
            continue
        started = time.time()
        result = run_case(case, page, table)
        report.results.append(
            Result(result.case_id, result.title, result.ok, result.detail, time.time() - started)
        )
```

**动机**：「不靠改代码跑用例」这条交付标准，全靠 `:95` 这一行。它选的是子串（`not in`），不是精确相等，也不是 glob——输 `login` 就能跑两条登录用例，不用记全名。宽容的代价藏在两个边界上：`only` 为空字符串时整行短路（`if only and ...` 直接不成立），等于不过滤；拼错时一条都不匹配，却也不报错。

**代码**：过滤在计划阶段完成，不在执行阶段——所以「跑哪些」是一份可以提前打印、提前核对的数据（`ch31_extras.py:163-188` 的 `build_plan` 同语义，`:172` 那一行就是 `if only and only not in case_id`）。

**真实输出**（`ch31_extras.py` 第 7 段）：

```
=== 7. --only 是子串匹配，空计划会假绿 ===
  --only 'login'         命中 2 条 ['login-correct', 'login-wrong']  exit_code=0  strict=0
  --only 'o'             命中 3 条 ['login-correct', 'login-wrong', 'load-photo']  exit_code=0  strict=0
  --only 'login-corrct'  命中 0 条 []  exit_code=0  strict=2
  --only ''              命中 4 条 ['login-correct', 'login-wrong', 'load-photo', 'title-visible']  exit_code=0  strict=0
```

**判断标准**：`--only` 拼错必须是错误，不能是「0 条通过」。第四章的门禁写法是 `0 if report.failed == 0 else 1`（`app_framework.py:139`）——`total=0` 时 `failed=0`，它返 0，绿得毫无内容。修法只有一行：先判 `report.total == 0` 返 2（`ch31_extras.py:293-297`）。CI 里更稳的一条是「至少跑了 N 条」：`--only` 通过环境变量传进来的场景（比如 PR 只改登录模块），拼错一个有权限的变量，跑 0 条还能绿，是最难查的那种假绿。

## 4. 三个容易做错的地方

1. **配置校验放在启动设备之前**。配置错（比如 `default_env` 写错、`cases` 路径不存在）应该秒报错，不要先花 10 秒连设备再崩。
2. **后端要自己起**。CLI 是给别人用的，不能假设「你先手动开一个服务」。`LoginServer` + `adb reverse` 由入口负责。
3. **CLI 的测试要用子进程**。在 pytest 里直接调 `main()` 会和已经启动的 adb/设备会话打架；用 `subprocess.run([sys.executable, ...])` 才是真正验证「别人拿到能不能跑」。

### 4.1 为什么入口要自己起后端，而且要包进 `with`

`labs/ch31-framework/app_framework.py:127-131`：

```python
    # 入口自己起后端并反代，别人拿到这个目录就能直接跑
    with LoginServer(8080):
        device.reverse(8080)
        page = LoginDemoPage(App(device)).open()
        report = run(page, config, only=args.only)
```

`LoginServer` 的两端都在 `labs/_shared/login_server.py`：`__enter__` 调 `start()`（`:112-113`），`__exit__` 调 `stop()`（`:115-116`），而 `stop()` 里是 `shutdown()` + `server_close()` + `join(timeout=3)`（`:103-110`）。真正干活的是 `:98`：

```python
        self._server = ThreadingHTTPServer(("127.0.0.1", self.port), _Handler)
```

**动机**：登录那两条用例的断言都靠服务端给——`登录成功` 来自 `/login` 成功分支（`login_server.py:68`），`用户名或密码错误` 来自失败分支（`:70`），`load-photo` 拿的是 `/photo` 回的 PNG（`:72-79`）。只要入口假设「你先手动起个服务」，这份目录交给别人就是跑不起来的：文档少写一步，对方看到的现象是「所有用例都超时」。所以起服务必须写在入口里，和连设备在同一条时间线上。

**代码**：三件事绑在一个 `with` 里——起服务（`:128`）、`adb reverse tcp:8080`（`:129`，实现见 `labs/_shared/adb.py:208-211`）、开页面跑用例（`:130-131`）。`with` 不是为了好看：跑用例中途抛任何异常，`__exit__` 都会关服务，不会留一个占着 8080 的进程让下一次运行 bind 失败。

**判断标准**：交付前用「冷启动」验一遍——先确认没有残留服务（`netstat -ano | findstr :8080`），再一条命令跑完全程。能起来、能跑完、退出码对，才叫「别人拿到能跑」。反过来，真机连上了却一条用例都没跑、报告里设备号有值结果 0 条，先查 `adb reverse --list`（`adb.py:213`），别先怀疑断言。

## 5. 本章实操

`labs/ch31-framework/`：`config.yaml`、`app_framework.py`（`load_config` / `run` / `Report` / `main`）、`test_app_framework.py`。

```bash
.\.venv\Scripts\python.exe -m pytest labs/ch31-framework -q
.\.venv\Scripts\python.exe labs/ch31-framework/app_framework.py --report out/report.md
```

报告含：设备号、开始时间、总通过数、逐条耗时与失败说明。

### 5.1 跟着 login-correct 走完四层

一条命令进来，`login-correct` 要经过四份数据。第一份在 `app_framework.py:73-85`：配置被读成 dict，`cases` 按 config 文件所在目录解析成绝对路径（`:78-80`，不是按 cwd），`device_timeout` 缺省 10（`:84`）。

第二份是计划。`ch31_extras.py:163-188` 的 `build_plan` 把「配置 + 用例」压成一张表，每行带 `serial` 和 `timeout`。注意超时不是配置里那个 10：

- `login_ok` / `login_bad` / `photo` 都是 `timeout=25`（`labs/ch28-data-driven/app_runner.py:71`、`:75`、`:79`）；
- `title` 是 `timeout=10`（`:83`）；
- `device_timeout=10` 管的是「找设备」（`app_framework.py:122` 的 `Device.first_online(timeout=...)`），不是单条用例。

两个 10 撞在一起很容易被当成同一个旋钮，这是本章最值得指出的一处。计划层打出来的样子：

```
  #  用例            动作          超时  设备
  1  login-correct   login_ok     25s  FAKE-0001
  2  login-wrong     login_bad    25s  FAKE-0001
  3  load-photo      photo        25s  FAKE-0001
  4  title-visible   title        10s  FAKE-0001
```

第三份是执行。`run_case`（`ch31_extras.py:239-256`）按动作调页面方法，判定只有一行：`ok = item.expect in actual`，与 `app_runner.py:96` 同义；失败时 `detail` 是 `期望包含 'ImageView'，实际 'TextView 0x276x0'`（`app_runner.py:97` 的格式）。假设备把每次调用按顺序记下来，正好能看清「一条用例」到底碰了几次设备：

```
  假设备被调用的顺序 = ['open()', 'tap_correct()', "wait_result('登录成功', timeout=25)", 'tap_wrong()', "wait_result('用户名或密码错误', timeout=25)", 'tap_photo()', "wait_result('ImageView', timeout=25)", "wait_text('登录联调 Demo', timeout=10)"]
```

真机上这四次 `tap_*` 分别落在 `labs/ch26-page-object/login_page.py:29`、`:33`、`:37` 和 `:64` 的 `wait_result`。

第四份是汇总。`Report.to_markdown`（`app_framework.py:55-70`）只做格式化：表头固定 5 列（`:63`），`通过/失败` 二选一（`:67`），`detail` 里 `|` 换 `/` 再截 80 字（`:68`）。退出码不在这里算，在 `:139`。

### 5.2 不接手机能验到哪一层

这张表决定「没有设备时，哪部分验收可以现在就做完」：

| 层 | 离线可验 | 需要真机 | 本章怎么验 |
| --- | --- | --- | --- |
| 配置 | 是 | 否 | `test_app_framework.py:23` 断言路径解析、`:30` / `:38` 断言两条报错 |
| 计划 | 是 | 否 | `ch31_extras.py:163-188`，`--check` 断言 4 条与超时序列 |
| 判定逻辑 | 是 | 否 | 假页面回一段文本，`expect in actual` 走通（`ch31_extras.py:239-256`） |
| `actual` 从哪来 | 否 | 是 | 只有 `dumpsys` / uiautomator 能给真值 |
| 报告 | 是 | 否 | `test_app_framework.py:45` / `:58` 断言行格式与竖线转义 |
| 退出码 | 是 | 否 | `test_app_framework.py:63` 用 monkeypatch 把 `first_online` 换掉，断言返 2 |

真跑一遍：

```
PS> .\.venv\Scripts\python.exe -m pytest labs\ch31-framework -q
......ss                                                                 [100%]
6 passed, 2 skipped, 1 warning in 1.22s
```

`ss` 那两条是 `@pytest.mark.device` 的真机用例（`test_app_framework.py:73-82` 的 `real_device` fixture 里 `pytest.skip("没有连接安卓设备")`）。skip 不是通过：报数时必须把两个数一起说，`6 passed, 2 skipped` 意味着「有设备的机器上还欠两次真机跑」。

### 5.3 真机报告长什么样

`labs/ch31-framework/out/report.md` 是之前一次真机跑留下的原文，12 行照抄：

```
# APP 自动化执行报告

- 设备：FA7B11A03073
- 开始时间：2026-11-19 12:42:45
- 结果：共 4 条，通过 4，失败 0

| 用例 | 标题 | 结果 | 耗时 | 说明 |
| --- | --- | --- | --- | --- |
| login-correct | 正确账号密码能登录成功 | 通过 | 5.6s |  |
| login-wrong | 错误密码被服务端拒绝 | 通过 | 5.6s |  |
| load-photo | 网络图片能下载并渲染 | 通过 | 5.4s |  |
| title-visible | 首屏标题可见 | 通过 | 2.3s |  |
```

三处对着代码看：

- **「说明」列通过时是空的**：`Result.detail` 默认 `""`（`app_framework.py:33`），只有失败才写（`app_runner.py:97`）。所以空列是正常的，不是字段丢了；想加「实际值」就把 `actual` 也存进 `Result`。
- **耗时是 `time.time()` 的前后差**（`app_framework.py:97` 与 `:100`），包住了「点击 + 等文本出现」，不是一次元素查找的耗时。5.6s 里大头是 `wait_result` 的轮询等待，别拿它当性能指标。
- **设备号来自 `page.app.device.serial`**（`:93`），配合报告文件名，构成「这条结果能复现」的最小信息。没有设备号，报告只能说明「某台手机上过了」。

`started_at` 也是 `:93` 取的 `time.strftime`，时刻是 `run()` 开始，不是 CLI 启动；文件名的时间戳要在 `--report` 里自己给（`:133-136` 只负责建父目录并写文件）。

## 常见坑

1. **模块路径**：直接 `python xxx.py` 跑时，`labs` 包不在 `sys.path` 里，要在入口把仓库根和需要的章目录插进去。
2. **退出码不设**：跑挂也返回 0，CI 永远绿。
3. **报告写相对路径**：从别的目录调用就写错地方，应基于脚本位置解析。
4. **用例与设备耦合**：用例里写死 serial，换机器就跑不了；serial 由入口传入。
5. **`@pytest.mark.device` 打在 fixture 上不生效**。症状：以为给 fixture 加了标记就能整体跳过，结果 pytest 报一条 `PytestRemovedIn9Warning`，标记被忽略。原因：自定义 mark 只对测试函数/类有语义，fixture 上的 mark 在 9.0 会被移除。怎么查：`pytest labs/ch31-framework -q` 的 warnings summary 里就写着 `labs\ch31-framework\test_app_framework.py:73: PytestRemovedIn9Warning: Marks applied to fixtures have no effect`；把 `-W error` 加上，它会直接变红。
6. **两个「相对路径」基准不一样**。`cases:` 相对 **config 文件**（`app_framework.py:78-80`），`--report` 相对 **当前工作目录**（`:134` 的 `Path(args.report)`）。症状：换个目录调用，报告写到别处去了。怎么查：跑之前 `print(Path(args.report).resolve())`；或者干脆把 `--report` 传绝对路径。既有坑 3 说「应基于脚本位置解析」，那是建议，不是现状——`:134` 现在就是 cwd 相对。
7. **`--only` 拼错 → 0 条 → 退出码 0**。这是坑 2 的升级版：退出码逻辑写了，但 `failed == 0` 在「一条没跑」时也成立。症状：CI 绿，报告里 0 行，没人发现。怎么查：看报告首部的「共 N 条」，或加一条断言 `report.total > 0`。修法见 §3.2。
8. **报告里的失败信息被腰斩**。`app_framework.py:68` 把 `detail` 截到 80 字，还把 `|` 换成 `/`。症状：真实报错（比如一整段 XML 片段）在报告里只剩半句。原因：不截断会撑破 Markdown 表格。怎么查：把截断长度调大跑一遍看是否撑破；要完整信息就另存一份 JSON（`Result` 本身就是 dataclass，`asdict` 一行就够）。

## 自测

1. 为什么配置校验要放在连设备之前？
2. CLI 退出码 0/1/2 分别代表什么？
3. 为什么测试 CLI 要用子进程而不是直接调 `main()`？
4. 报告里最该有哪三样信息？
5. `load_config` 里 `raw.setdefault("device_timeout", 10)`（`app_framework.py:84`）这个 10 秒，管的是哪件事？和 `app_runner.py:71` 的 `timeout=25` 是什么关系？
6. `--only login` 和 `--only login-correct` 分别命中几条？为什么？
7. `Report.to_markdown` 为什么要把 `|` 换成 `/`？
8. 一条用例的 `expect in actual` 判成了真，但功能其实是坏的——报告会怎么显示？怎么防？
9. 「报告生成成功、退出码 0」在什么情况下是错的？
10. 要让「换台设备也能跑」，哪几层一行都不该改？

## 附：自测答案

1. 配置错是「还没开始就能知道」的错误，先报错能省掉一次设备连接与一次误导性的失败。
2. 0 = 全部通过；1 = 有用例失败；2 = 配置/设备/环境问题（没跑起来）。
3. 同进程里已经存在 adb 与设备会话，直接调 `main()` 会互相干扰；子进程才是「别人拿来用」的真实场景。
4. 设备标识、逐条结果（含耗时与失败原因）、总通过率。没有设备号就无法复现。
5. 这个 10 只管「找设备」：`app_framework.py:122` 把它传给 `Device.first_online(timeout=...)`，超时就抛 `AdbError`，入口返 2。单条用例的超时是动作自己的属性——`login`/`photo` 25 秒、`title` 10 秒，写在 `app_runner.py:71/75/79/83` 的 handler 里。两者同名不同义，改错地方会出现「设备不超时但用例永远等不到」。
6. 两条和一条。`--only` 是子串匹配（`app_framework.py:95` 的 `only not in case.id`），`login` 同时命中 `login-correct` 和 `login-wrong`；`login-correct` 只命中一条。想精确只能传全名——但那仍然不是「等于」，只是恰好只有一个 id 包含它。
7. 因为报告是 Markdown 表格，`detail` 里出现一个 `|` 就会多切一列，整张表错位。`app_framework.py:68` 用 `replace("|", "/")` 把它降级成一个普通字符，代价是原文失真——要原文就不能只存 Markdown。
8. 报告显示「通过」。`expect in actual` 是子串判定（`app_runner.py:96`），断言越短越容易偶然命中（`登录` 比 `登录成功` 弱得多）。防法：断言带上区分度高的关键词（状态码、错误文案全文、元素 class + 尺寸）、再加一条反向用例（该失败的时候必须失败），否则永远不知道这条断言有没有牙。
9. 当 `report.total == 0` 时。`failed == 0` 恒成立，`:139` 返 0。零条用例跑完等于没跑，必须单独判成「配置/筛选问题」（返 2），或至少在 CI 里断言条数。
10. 用例层（`cases.yaml` 一个字不改）和报告层。`serial` 由入口从 `page.app.device.serial` 取（`app_framework.py:93`），设备只出现在配置和报告头部；写死 serial 就是用例与设备耦合。

## 学生常问

**Q：为什么不直接用 pytest 当框架？**

A：可以，而且 CI 里更常见。本章的 CLI 是「生产化」视角：配置驱动、可传参、退出码、给人看的报告。两者不冲突，pytest 负责断言，CLI 负责编排。

**Q：报告为什么要两种格式？**

A：Markdown 给人看（贴到 PR 或工单），JSON/对象给程序看（接钉钉、接看板）。生成时共用同一个结果对象。

**Q：多设备怎么扩展？**

A：把「设备」变成循环变量：每台设备一个 `App`，用例按设备并行；报告按 serial 分组。配置里加一个 `devices:` 列表就够了。

**Q：真机用例 skip 了，pytest 还是显示「通过」，这算测过吗？**

A：不算。skip 只说明「这台机器验不了」，它既不是通过也不是失败。验收报数要把两个数一起报（本章是 `6 passed, 2 skipped`），并且在有设备的机器上把那 2 条补跑——否则你交付的是一份「设备依赖部分从未被验证」的框架。

## 面试题

**Q：一个自动化框架，你最先保证哪件事？**

A：可重复。同一条命令在同一环境下结果稳定，否则后面的报告、门禁都不可信。

**Q：怎么让别人愿意用你的框架？**

A：三条命令能跑起来（装依赖、改配置、运行），失败信息说人话，报告能直接贴给别人。

**Q：框架里的「配置」应该包含什么、不该包含什么？**

A：包含环境相关（包名、Activity、设备、路径、超时）；不包含业务断言与账号密码（前者属用例，后者属密钥管理）。

## 延伸知识

- 退出码 2 与 1 分开，CI 才能区分「环境坏了」和「用例挂了」。
- 报告文件名带时间戳，历史结果可对比。
- 配置支持环境变量覆盖（`APP_PACKAGE=...`），同一条命令切环境。
- 把「重试后通过」单独计数，能看出哪些用例长期不稳。

补充四条，都能在代码里指到行：

- `ConfigError` 继承的是 `ValueError` 而不是 `Exception`（`app_framework.py:24`）。好处是它天然属于「值不对」那一类；坏处是上层如果写了宽泛的 `except ValueError`，会把配置错误一起吞掉，退出码又变回 1。
- `Report.passed` 用生成器求和（`:49`），`failed` 直接 `total - passed`（`:53`）。这两个是 `@property`，所以加字段（比如「重试次数」）时不用改任何调用方。
- 入口在 `:19-21` 往 `sys.path` 插了三处（仓库根、ch26、ch28），这才让 `python app_framework.py` 能直接跑。这是「模块路径」坑的正式解法，不是权宜之计——插的是目录，不是文件。
- `:143` 用的是 `sys.exit(main())`，退出码来自 `main` 的返回值。写成 `main(); sys.exit(0)` 就把三档退出码全废了——这种写法在仓库里能搜到不少，看到就该改。

## 附：本章命令清单

```powershell
cd E:\ailearning\shenle-ai-qa

# 1) 离线四层演示：配置 → 计划 → 执行 → 汇总，每层都打印中间结构
.\.venv\Scripts\python.exe labs\ch31-framework\ch31_extras.py
.\.venv\Scripts\python.exe labs\ch31-framework\ch31_extras.py --check   # 自检 29 项

# 2) 本章测试：6 条离线 + 2 条真机（没设备就 skip，不是失败）
.\.venv\Scripts\python.exe -m pytest labs\ch31-framework -q

# 3) 真机跑一遍（没设备会在 :124 返 2）
.\.venv\Scripts\python.exe labs\ch31-framework/app_framework.py --report out/report.md

# 4) 笔记里的代码引用是否还指得到文件（只查存在性与行号越界）
.\.venv\Scripts\python.exe scripts\_check_notes_links.py

# 5) 数行数：别用 (Get-Content).Count，PS 5.1 会把中文少算
$env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -c "from pathlib import Path; print(len(Path('notes/ch31-framework.md').read_text(encoding='utf-8').splitlines()))"
```

`ch31_extras.py` 是纯标准库，`--check` 的 29 项覆盖了配置解析、`--only` 四种边界、一条失败的判定与退出码、`0 条假绿`、报告格式；不带参数时它会把这四层从头到尾打一遍，70 行输出，适合当「框架长什么样」的演示材料。
