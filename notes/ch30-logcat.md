# 第 30 章 · 用 logcat 定位崩溃与 ANR

界面只能告诉你「现在长什么样」，日志才能告诉你「刚才发生了什么」。

## 1. logcat 的四种读法

| 命令 | 拿到什么 | 典型用途 |
| --- | --- | --- |
| `adb logcat -d` | 当前缓冲区全部 | 一次性抓取 |
| `adb logcat -d -t 200` | 最近 200 行 | 失败后快速取证 |
| `adb logcat -d -s <tag>` | 只该 tag | 只看应用自己的日志 |
| `adb logcat -d -b crash` | 崩溃缓冲区 | 只看崩溃 |

`-d` 是「打印后退出」，不加它会一直阻塞——脚本里忘了加就会卡住。仓库里的 `Device.logcat`（`labs/_shared/adb.py:239-243`）把 `-d` 和 `-t` 直接写进参数：

```python
    def logcat(self, lines: int = 200, since: str | None = None) -> str:
        args = ["logcat", "-d", "-t", str(lines)]
        if since:
            args += ["-T", since]
        return self.run(*args)
```

`run` 本身带超时（`labs/_shared/adb.py:70-86`）。所以漏掉 `-d` 的后果不是「永远挂着」，而是等到默认超时后抛 `AdbError: adb 超时：…`——错误信息看起来像设备慢，实际是命令选错了。这两条要分开看：超时是症状，缺 `-d` 是原因。

### 1.1 为什么级别过滤要同时认两种行格式

`adb logcat` 至少有两种常用排版，同一条错误行长得很不一样：

```text
12-11 09:41:02.900  4211  4211 E/AndroidRuntime( 4211): FATAL EXCEPTION: main   # -v brief
12-11 09:41:02.900  4211  4211 E AndroidRuntime: FATAL EXCEPTION: main          # -v threadtime
```

`applog.of_level` 只用两个条件就把两种都收了。下面是函数与它依赖的行切分（`labs/ch30-logcat/applog.py:26-33`，8 行）：

```python
def lines_of(text: str) -> list[str]:
    return [line.rstrip() for line in text.splitlines() if line.strip()]


def of_level(text: str, level: str = "E") -> list[str]:
    """取某一级别的日志（logcat 的行格式是 `时间 级别/标签: 内容`）。"""
    pattern = re.compile(rf"\s{level}/\w+\s*\(")
    return [line for line in lines_of(text) if pattern.search(line) or f" {level} " in line]
```

动机：只写 `line.startswith("E/")`，切到 threadtime 后一行都匹配不到；只找字母 `E`，又会把 `DEBUG`、`ERROR_TAG` 这类词误收。两个条件用 `or` 并起来，才覆盖两种真实输出。顺带一个边界：`lines_of` 会丢掉空行，所以空行不能当日志分段符，要分段就自己打 `[case]` 这类标记（`labs/ch30-logcat/applog.py:26-27`）。

实测（仓库根目录，`.venv` 里的 Python 直接调 `of_level`）：

```text
threadtime E = 12
brief E      = 1
```

第一行是本章 extras 的 24 行样例里 `E` 的条数；第二行是单独一条 brief 行。判断标准：两种格式各给一条样例，`of_level(..., "E")` 都必须 ≥1；只过一种，说明过滤逻辑写死了某一种排版，换台设备或换个 adb 版本就会「日志里什么都没有」。

## 2. 三条特征行

| 特征 | 含义 | 后续怎么看 |
| --- | --- | --- |
| `FATAL EXCEPTION` | Java 层崩溃 | 后面几行的 `at com.xxx` 是调用栈 |
| `ANR in <pkg>` | 主线程卡死 | 看 `Reason:` 与 `CPU usage` |
| `E/AndroidRuntime` | 通常与崩溃同现 | 用别的 tag 交叉验证 |

崩溃行本身信息很少，价值在紧随其后的堆栈；所以「抓崩溃」要连带抓上下文 N 行。

### 2.1 一行 threadtime 日志有七段，不是「时间 + 内容」

把 `12-11 09:41:02.903  4211  4211 E AndroidRuntime: \tat com.demo.Login.onClick(Login.java:88)` 拆开：

| 段 | 样例 | 说明 |
| --- | --- | --- |
| 日期 | `12-11` | Android 默认打印 `MM-DD`（月-日）；跨年只影响绝对日期，不影响窗口内的相对秒数 |
| 时间 | `09:41:02.903` | 毫秒精度，够算 3 秒窗口 |
| PID | `4211` | 进程号，用来区分应用与 `system_server` |
| TID | `4211` | 线程号；主线程通常等于 PID |
| 级别 | `E` | `V/D/I/W/E/F` 六档，`F` 是 Fatal |
| tag | `AndroidRuntime` | 过滤与归类都靠它 |
| message | `\tat com...` | 里面还有空格与制表符，不能按空格取「最后一列」 |

解析这七段的正则只有 9 行（`labs/ch30-logcat/ch30_extras.py:32-40`）：

```python
LINE_RE = re.compile(
    r"^(?P<date>\d{2}-\d{2})\s+"
    r"(?P<clock>\d{2}:\d{2}:\d{2}\.\d{3})\s+"
    r"(?P<pid>\d+)\s+"
    r"(?P<tid>\d+)\s+"
    r"(?P<level>[VDIWEFA])\s+"
    r"(?P<tag>[^:]+):\s?"
    r"(?P<message>.*)$"
)
```

为什么不用 `line.split()`：PID 与 TID 之间是多个空格，message 里也有空格，`split()` 之后 message 会被切成很多段；更稳的做法是一次正则匹配、按命名组取。样例日志的解析结果是 24 行原文全部成为日志条目，PID 集合为 `[900, 4211]`：

```text
原始行        24
日志条目      24（另有栈续行 0 行）
时间范围      09:41:00.120 → 09:42:16.000
出现过的 PID  [900, 4211]
```

### 2.2 为什么崩溃摘要要往后扫 8 行

只抓到 `FATAL EXCEPTION: main` 等于只知道「崩了」，不知道「谁崩、崩在哪」。`find_crashes` 的做法是：从 FATAL 行开始，最多看 6 行找 `Process: 包名, PID: n`，最多看 8 行找异常类型。下面是核心 15 行（`labs/ch30-logcat/applog.py:41-55`）：

```python
        if "FATAL EXCEPTION" in line:
            process = ""
            for follow in rows[index : index + 6]:
                match = FATAL.search(follow)
                if match and match.group("process"):
                    process = match.group("process")
                    break
            summary = "未知异常"
            for follow in rows[index : index + 8]:
                match = CRASH_TYPE.match(follow.split("AndroidRuntime:")[-1].strip())
                if match:
                    summary = match.group("type")
                    if match.group("message"):
                        summary += f"：{match.group('message').strip()}"
                    break
```

动机：`FATAL EXCEPTION` 行只带线程名（`main`），进程名在下一行 `Process: ...`，异常类型在再下一行。这三个信息在真实崩溃里通常相邻，但系统偶尔会插一行 `E ActivityManager` 之类的噪音，所以不能硬编码「下一行就是类型」，得给一个扫描窗口。6 与 8 不是拍脑袋的无限大：窗口越大，越容易把下一条崩溃的信息串到这一条上。

实测（extras 的样例，一次崩溃 + 一次 ANR）：

```text
[CRASH] 09:41:02.900  pid=4211  process=com.shenjiahang.logindemo
  摘要        java.lang.IllegalStateException：登录按钮状态丢失
  首个栈帧    at com.shenjiahang.logindemo.LoginActivity.onClick(LoginActivity.java:88)
  Caused by   Caused by: java.lang.NullPointerException: Attempt to invoke virtual method 'int android.widget.TextView.getVisibility()' on a null object reference
[ANR] 09:42:15.010  pid=900  process=com.shenjiahang.logindemo
  摘要        主线程被阻塞
  ANR 原因    Input dispatching timed out (Waiting to send key event because the focused window has not finished processing all of the input events)
```

判断标准：摘要必须同时有「类型 + 进程」；只有 `未知异常` 或进程为空，说明扫描窗口不够或日志被截断，应该回去看原文，而不是把这条当「已定位」。`Caused by` 是根因链，首行异常只是最外层包装，报告里两个都要留。

## 3. 按包名过滤，但别只信它

测试里的用法直接取自 `labs/ch30-logcat/test_applog.py:52-57`：

```python
    related = errors_related_to(CRASH_LOG, "com.demo.app")
```

应用自己的错误通常带包名或类名；但系统级问题（OOM、系统服务崩）可能不带。所以过滤结果为空时，要退回看全量 `E` 行——这条是踩过的坑：某次「日志里没有异常」其实是过滤太狠。

### 3.1 为什么「过滤后为空」不能写成「无异常」

`errors_related_to` 与 `digest` 的回退逻辑在同一个文件里（`labs/ch30-logcat/applog.py:63-78`，16 行）：

```python
def errors_related_to(text: str, package: str) -> list[str]:
    """只看某个包的错误行，过滤掉系统噪声。"""
    return [line for line in of_level(text, "E") if package in line]


def digest(text: str, package: str = "", *, limit: int = 5) -> str:
    """给失败用例附一段人能读的日志摘要。"""
    parts: list[str] = []
    crashes = find_crashes(text)
    for crash in crashes[:limit]:
        parts.append(crash.as_line())
    if not crashes:
        noisy = errors_related_to(text, package) if package else []
        if not noisy:
            noisy = of_level(text, "E")
        parts.extend(noisy[:limit])
```

动机：包名过滤是「降噪」，不是「判空」。一条 `E lowmemorykiller: Kill ...`、一条 `E ActivityManager: Force stopping ...` 都可能完全不提被测包，但它们照样是错误。如果直接把过滤结果为空翻译成「没有异常」，报告就把系统问题洗白了。

实测一段系统错误（不含被测包名），三个函数给出三种答案：

```text
包名过滤 E   = 0
system 全量 E   = 2
digest 回退     -> 12-11 09:43:00.001   900   900 E lowmemorykiller: Kill 0x1234 (com.android.chrome), uid 10123, oom_score_adj 900
12-11 09:43:00.002   900   900 E ActivityManager: Force stopping com.android.chrome
```

判断标准：`errors_related_to` 为空时，必须再跑一次 `of_level(text, "E")`。两个都为空，才能写「日志里没有 E 级记录」；只有包名过滤为空，报告要写「包名过滤后为空，全量 E 有 N 条」并附上那几条。这不是措辞问题——前者会让一个真实崩溃从报告里消失。

## 4. 摘要比全文好用

一次执行几千行日志，人不会读。`digest()` 只输出：最多 5 条崩溃/ANR 摘要；一条崩溃都没有时，退回最多 5 条 `E` 级错误行。报告里放摘要，原始日志落文件。

### 4.1 摘要函数的三条取舍

`digest` 的 `limit` 默认是 5（`labs/ch30-logcat/applog.py:68`），取舍很明确：

1. **崩溃优先于普通错误**：有 `find_crashes` 的结果就只列崩溃，不再列 `E` 行；否则报告里会被「网络重试失败」这类噪音淹没。
2. **条数封顶**：最多 5 条，宁可少列也不把报告撑爆；完整日志写文件，报告里只留路径。
3. **兜底不静默**：包名过滤为空时退回全量 `E`（`labs/ch30-logcat/applog.py:75-78`），最后都没有才输出「日志里没有异常」。

判断标准：一段摘要能不能在三秒内回答「崩没崩、什么类型、在哪个进程」。答不上来，摘要就是失败的；此时应贴原始行号，而不是继续压缩。

### 4.2 摘要进报告，原文进文件

两者的读者不同，落盘方式也不同：

| 产物 | 内容 | 放哪 | 保留多久 |
| --- | --- | --- | --- |
| 报告摘要 | 用例名、崩溃类型、进程、前 3 秒窗口、原文路径 | 测试报告 / 缺陷单 | 跟报告同寿命 |
| 原始日志 | `adb logcat -d -t 400` 的全文 | `out/logcat/<case>-<timestamp>.txt` | 至少到缺陷关闭 |

报告里只放摘要，不放全文：全文几千行，贴进缺陷单没人读，还会把关键行埋掉。但摘要必须带原文路径，否则复现的人拿不到上下文。

判断标准：只读报告的人能不能判断「要不要打开原文」；只读原文的人能不能知道「该看哪一段」。两个都能，摘要与原文的分工就成立。

## 5. 本章实操

`labs/ch30-logcat/applog.py`：`lines_of` / `of_level` / `find_crashes` / `errors_related_to` / `digest` / `Crash`。
`labs/ch30-logcat/ch30_extras.py`：`parse_log` / `at_least` / `group_by_tag` / `find_crashes` / `window_before` / `align_steps`。

```bash
.\.venv\Scripts\python.exe -m pytest labs/ch30-logcat -q
```

### 5.1 extras 跑出来的六段结果

`ch30_extras.py` 的输入是一段按 `adb logcat -v threadtime` 列序手写的样例（`labs/ch30-logcat/ch30_extras.py:48-73`），不是真机抓取；所有数字都来自下面这次运行：

```text
== 1. 解析概览 ==
原始行        24
日志条目      24（另有栈续行 0 行）
时间范围      09:41:00.120 → 09:42:16.000
出现过的 PID  [900, 4211]

== 2. 按级别过滤（阈值 E，含 F）==
各级条数      D=4  I=7  W=1  E=12
  09:41:02.887 E ViewRootImpl    sendUserActionEvent() returned
  09:41:02.900 E AndroidRuntime  FATAL EXCEPTION: main
  09:41:02.901 E AndroidRuntime  Process: com.shenjiahang.logindemo, PID: 4211
  09:41:02.902 E AndroidRuntime  java.lang.IllegalStateException: 登录按钮状态丢失
  09:41:02.903 E AndroidRuntime  	at com.shenjiahang.logindemo.LoginActivity.onClick(Logi
  09:41:02.904 E AndroidRuntime  	at android.view.View.performClick(View.java:7448)
  09:41:02.905 E AndroidRuntime  Caused by: java.lang.NullPointerException: Attempt to in
  09:41:02.906 E AndroidRuntime  	at com.shenjiahang.logindemo.LoginActivity.refreshState
  09:41:02.907 E AndroidRuntime  	... 11 more
  09:42:15.010 E ActivityManager ANR in com.shenjiahang.logindemo
  09:42:15.011 E ActivityManager Reason: Input dispatching timed out (Waiting to send key
  09:42:15.012 E ActivityManager PID: 4211

== 3. 按 tag 归类（条数降序）==
  AndroidRuntime     8
  TestRunner         6
  NetworkClient      4
  ActivityManager    3
  InputDispatcher    1
  LoginActivity      1
  ViewRootImpl       1

== 4. 崩溃提取 ==
[CRASH] 09:41:02.900  pid=4211  process=com.shenjiahang.logindemo
  摘要        java.lang.IllegalStateException：登录按钮状态丢失
  首个栈帧    at com.shenjiahang.logindemo.LoginActivity.onClick(LoginActivity.java:88)
  Caused by   Caused by: java.lang.NullPointerException: Attempt to invoke virtual method 'int android.widget.TextView.getVisibility()' on a null object reference
[ANR] 09:42:15.010  pid=900  process=com.shenjiahang.logindemo
  摘要        主线程被阻塞
  ANR 原因    Input dispatching timed out (Waiting to send key event because the focused window has not finished processing all of the input events)

== 5. 事件前 3 秒窗口 ==
[CRASH] 09:41:02.900 前 3 秒：
  -2.780s  4211/4211 I TestRunner      [step] launch
  -2.388s  4211/4211 I LoginActivity   onCreate btn=null
  -1.896s  4211/4288 D NetworkClient   POST /login -> 200 (183 ms)
  -1.880s  4211/4211 I TestRunner      [step] tap_login
  -1.720s  4211/4211 W InputDispatcher slow dispatch 412 ms
  -0.013s  4211/4211 E ViewRootImpl    sendUserActionEvent() returned
[ANR] 09:42:15.010 前 3 秒：
  -2.610s  4211/4288 D NetworkClient   heartbeat ok
  -1.610s  4211/4288 D NetworkClient   heartbeat ok
  -0.610s  4211/4288 D NetworkClient   heartbeat ok

== 6. CRASH / ANR 与用例步骤对齐 ==
  CRASH 09:41:02.900  ← 步骤 tap_login  距步骤开始 +1.880s
  ANR   09:42:15.010  ← 步骤 tap_pay    距步骤开始 +5.010s
```

这六段分别回答六个问题：日志一共多少行、错误有多少、哪个 tag 最吵、崩的是什么、崩前 3 秒发生了什么、崩在哪个用例步骤。报告里放第 4、5、6 段就够，第 2、3 段留给排查的人。

### 5.2 3 秒窗口与步骤对齐怎么算

窗口函数只有 5 行（`labs/ch30-logcat/ch30_extras.py:197-201`）：

```python
def window_before(rows: list[LogLine], event: CrashEvent, seconds: float = 3.0) -> list[tuple[LogLine, float]]:
    """崩溃/ANR 前 N 秒的窗口，返回 (日志行, 相对秒数)，按时间正序。"""
    start = event.at.dt - timedelta(seconds=seconds)
    picked = [row for row in rows if start <= row.dt < event.at.dt]
    return [(row, round((row.dt - event.at.dt).total_seconds(), 3)) for row in picked]
```

区间是左闭右开 `[t-3, t)`：包含 3 秒前那一刻，排除崩溃行本身。这样「崩溃前」和「崩溃现场」不会混在一起；要看崩溃行，直接读 `event.at`。

步骤对齐取「事件之前最近的一个 step」（`labs/ch30-logcat/ch30_extras.py:213-219`）：

```python
def align_steps(rows: list[LogLine], event: CrashEvent) -> tuple[str, float]:
    """事件落在哪个步骤里：取事件之前最近的一个 step，返回到该 step 的秒数。"""
    previous = [(when, name) for when, name in steps_of(rows) if when <= event.at.dt]
    if not previous:
        return "<无步骤>", 0.0
    when, name = previous[-1]
    return name, round((event.at.dt - when).total_seconds(), 3)
```

样例里崩溃落在 `tap_login` 之后 1.880 秒，ANR 落在 `tap_pay` 之后 5.010 秒。没有 step 标记时返回 `<无步骤>`，不会假装对齐成功——这是判断「这套日志能不能用于定责」的第一道门。

窗口里还有一个容易被忽略的信号：崩溃前 3 秒有 6 行，包含 `onCreate`、网络返回、点击、慢分发；ANR 前 3 秒只有 3 条后台线程的 `heartbeat ok`，主线程一行都没有。这正是「主线程被卡住」的日志形态——不是没有日志，而是主线程不再打日志，后台线程还在跑。

### 5.3 `--check` 把「解析对不对」变成 10 条断言

样例日志最怕改了一行解析代码，输出看起来还在、其实字段错位。extras 的 `--check` 把关键结论写成断言（`labs/ch30-logcat/ch30_extras.py:269-290`），失败退出码 1，可以直接挂进 CI：

```text
$ .\.venv\Scripts\python.exe labs\ch30-logcat\ch30_extras.py --check
  OK   崩溃条数为 2
  OK   首条是 CRASH
  OK   进程名正确
  OK   异常类型正确
  OK   首个栈帧指向 LoginActivity.java:88
  OK   Caused by 链非空
  OK   ANR 原因带输入超时
  OK   崩溃前窗口 6 行
  OK   崩溃对齐到 tap_login
  OK   ANR 对齐到 tap_pay
CHECK OK（10/10）
```

这 10 条不是「跑通就行」：前 6 条验证崩溃字段（条数、进程、类型、栈帧、根因链），第 7 条验证 ANR 原因，第 8 条验证窗口边界，最后 2 条验证步骤对齐。任何一条挂了，先修解析，再谈报告——否则报告里的「崩溃前 3 秒」可能只是解析器自己算错了。

判断标准：换一段真实日志，`--check` 里的硬编码值当然要跟着换；但断言的结构不变——每条都必须能指出「哪个字段、哪一行、期望什么」。只打印不断言的脚本，改坏了也看不出来。

## 常见坑

1. **没加 `-d` 导致阻塞**：症状是脚本挂住、最后抛 `AdbError: adb 超时：…`；原因是 `adb logcat` 默认持续输出；怎么查：看 `Device.logcat` 的参数（`labs/_shared/adb.py:239-243`）里有没有 `-d`，再对照报错是不是超时而不是「无设备」。
2. **缓冲区被冲掉**：症状是失败后抓日志，崩溃段只剩半截；原因是日志滚动很快，尤其是开了 `-v long` 或高频网络日志；怎么查：失败后立刻 `adb logcat -d -t 400`，同时用 `-b crash` 单独抓崩溃缓冲区，别等跑完十条再抓。
3. **用例之间不清空**：症状是上一条的崩溃算到这一条，误判率极高；原因是 `logcat` 是整机共享缓冲区；怎么查：每条用例前调 `Device.clear_logcat()`（`labs/_shared/adb.py:245-246`），并在日志里打 `[case]` 标记确认边界。
4. **只看 `FATAL`**：症状是报告「无崩溃」但用户看到界面卡死；原因是 ANR 不一定有 FATAL，`ANR in` 是另一条特征行；怎么查：`FATAL EXCEPTION` 与 `ANR in` 分别搜，再补 `Reason:` 与主线程堆栈。
5. **只用包名过滤**：症状是过滤结果为空，报告写「无异常」；原因是系统级错误不带应用包名；怎么查：过滤为空时退回 `of_level(text, "E")`，两个都空才算没有 E（`labs/ch30-logcat/applog.py:75-78`）。
6. **只抓 `FATAL` 那一行**：症状是知道崩了但不知道崩在哪；原因是类型、进程、栈帧都在后续行；怎么查：至少连带抓 8 行，或用 `find_crashes` 的扫描窗口（`labs/ch30-logcat/applog.py:41-55`）。
7. **时间窗口取反**：症状是窗口里全是崩溃后的日志，看起来「崩之前很安静」；原因是把 `t-3` 写成了 `t+3`，或用错设备与主机的时区；怎么查：窗口函数只比较同一份日志里的时间戳（`labs/ch30-logcat/ch30_extras.py:197-201`），打印相对秒数应为负数。
8. **级别过滤写死一种格式**：症状是 brief 能过滤、threadtime 一条都不过；原因是只匹配 ` E/Tag(` 或只匹配 `" E "`；怎么查：两种格式各跑一条样例，`of_level` 必须都能命中（`labs/ch30-logcat/applog.py:30-33`）。

## 自测

1. `adb logcat` 与 `adb logcat -d` 的区别？
2. 崩溃日志里最有价值的部分是哪几行？
3. 为什么每条用例前要 `logcat -c`？
4. 关键错误行有哪三个特征词？
5. threadtime 一行有哪七段？为什么不能按空格 `split()` 取 message？
6. `find_crashes` 为什么要从 FATAL 行往后扫，而不是只读 FATAL 那一行？
7. 崩溃前 3 秒窗口为什么用 `[t-3, t)` 而不是 `[t-3, t]`？
8. `errors_related_to` 返回空、`of_level(text, "E")` 非空，说明什么？
9. ANR 日志里 `Reason:` 与主线程堆栈，先看哪个？

## 附：自测答案

1. 不带 `-d` 会持续输出并阻塞，`-d` 打印当前缓冲区后退出。仓库的 `Device.logcat` 把 `-d` 写死在参数里，避免脚本挂住。
2. `FATAL EXCEPTION` 之后的堆栈行（`at 包名.类名.方法`），它指出崩溃位置；同时要看 `Process:` 行确认进程，别把输入法或桌面的崩溃算到应用头上。
3. 清空缓冲区，保证日志只属于本条用例，避免张冠李戴。`logcat -c` 清的是共享缓冲区，不清就会把上一条的崩溃带进来。
4. `FATAL EXCEPTION`、`ANR in`、`E/AndroidRuntime`。前两个是事件，第三个是常见 tag，用来交叉验证。
5. 日期、时间、PID、TID、级别、tag、message 七段。message 里有空格和制表符，`split()` 后段数不固定；应该用带命名组的正则一次取出（`labs/ch30-logcat/ch30_extras.py:32-40`）。
6. FATAL 行只有线程名（如 `main`），进程名在下一行 `Process: ...`，异常类型在再下一行；不往后扫就只能得到「崩了」，得不到「谁崩、崩在哪」（`labs/ch30-logcat/applog.py:41-55`）。
7. 左闭右开把「3 秒前那一刻」算进窗口，把崩溃行本身排除；否则窗口会混入崩溃现场，算「之前」的日志时多一条无关行。
8. 说明包名过滤没有命中，但全量 E 级日志里有内容，很可能是系统级错误（不带应用包名）。此时不能写「无异常」，要附全量 E 行（`labs/ch30-logcat/applog.py:75-78`）。
9. 先看 `Reason:` 判断卡在哪类事件（输入分发、Broadcast、Service），再看主线程堆栈定位具体调用；`Reason:` 给方向，堆栈给位置，两个都缺才需要复现。

## 学生常问

**Q：日志里全是系统噪音怎么办？**

A：先按包名或 tag 过滤，再按等级 `E`/`F` 收窄；仍然太多就只取最近 N 行。具体顺序是：`-t 400` 限行 → `--pid` 或包名限进程 → `of_level("E")` 限级别。三步之后还剩几十行，就按 tag 归类（本章 extras 的第 3 段），先看条数最多的那个 tag。不要一上来就 `grep Exception`，那样会漏掉 ANR。

**Q：ANR 一定要复现才能修吗？**

A：不一定。ANR 日志里有 `Reason:`（比如输入事件超时）与主线程堆栈，很多问题看日志就能定位到具体调用。先看 `Reason:` 属于哪一类：`Input dispatching timed out` 查主线程卡在哪个锁或 IO，`Broadcast of Intent` 查广播接收器，`executing service` 查服务。只有日志被冲掉、堆栈缺失时，才需要按复现步骤再抓一次。

**Q：崩溃日志要进仓库吗？**

A：不进。日志属于运行产物，落到 `out/` 并写进 `.gitignore`，报告里留路径与摘要。仓库里只保留可复现的样例（比如本章 extras 顶部那段手写日志），因为它是测试数据，不是某次运行的产物。判断标准：这份日志换一台机器还能不能复现？不能，就只进 `out/`。

## 面试题

**Q：线上崩溃和测试环境崩溃的排查差异？**

A：测试环境能随时抓 logcat 与截图；线上要靠崩溃上报（堆栈 + 设备信息 + 版本），所以测试阶段就要养成「崩了立刻留三样证据」的习惯。三样是截图、窗口树、logcat；线上对应的是崩溃堆栈、设备/系统版本、前后各若干行日志。测试环境能拿到「崩溃前 3 秒」，线上往往只有崩溃瞬间，所以测试阶段更要把窗口日志留全。

**Q：怎么判断一个失败是应用崩溃还是断言写错？**

A：先看前台 Activity 是否还在、界面是否还是预期页面，再看 logcat 有没有 FATAL/ANR。都没有，多半是断言或数据问题。顺序不能反：先看界面能排除「应用已经没了但断言还在等元素」，再看日志能排除「界面还在但主线程卡死」。两个都正常，才回去读断言。

**Q：日志级别怎么用才不乱？**

A：约定清楚：`E` 只给真实错误、`W` 给可恢复异常、`I` 给关键流程节点。级别用错，过滤就失效。一个可执行的约定是：`E` 必须能对应一条用户可见的失败；`W` 必须带重试或降级；`I` 每条用例不超过 20 行，只打步骤开始/结束与关键返回值。超过这个量，说明把调试日志留在了 `I`。

**Q：为什么崩溃摘要里要保留 `Caused by`，只留第一行异常不行吗？**

A：第一行异常是最外层包装，`Caused by` 才是根因。比如 `IllegalStateException` 可能只是「状态不对」，真正的 `NullPointerException` 在下一层；只留第一行，修的时候会去改状态判断，而不是补空对象检查。判断标准：拿掉 `Caused by` 后，能不能仅凭摘要写出修复方案？写不出，就说明摘要不完整。

## 延伸知识

- `adb logcat -d --pid=<pid>`：只看某个进程。仓库的 `Device.logcat(lines=200, since=...)` 还会追加 `-T <time>`（`labs/_shared/adb.py:239-243`），用来取「某个时刻之后」的日志，比 `-t` 更适合按时间窗口取证。
- `adb shell dumpsys activity processes | grep <pkg>`：确认进程是否还活着。崩溃后 PID 会变，先确认「还是不是同一个进程」，再谈日志归属。
- `-b crash` 与主缓冲区可以分别抓。`clear_logcat` 用 `logcat -c`（`labs/_shared/adb.py:245-246`）；要确保崩溃缓冲区也清掉，就显式跑 `adb logcat -b crash -c`，别假设默认清了哪些缓冲区。
- 真机用例只保留被测进程的崩溃：`labs/ch30-logcat/test_applog.py:79-81` 先 `find_crashes`，再按 `"logindemo" in c.process` 过滤，因为整机日志里常混着输入法、桌面等其它进程的崩溃/ANR。
