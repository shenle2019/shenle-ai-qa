# 第 29 章 · 稳定性：等待、重试与失败留证

真机自动化的失败有一半不是 Bug，而是「时机不对」。这一章把「时机」变成代码。

## 1. 三类等待

| 类型 | 做法 | 适用 |
| --- | --- | --- |
| 固定等待 | `sleep(2)` | 只在调试时用，正式用例里不该出现 |
| 条件等待 | 轮询窗口树直到条件成立 | 界面切换、控件出现 |
| 隐式等待 | 框架内置超时 | 单次查找 |

条件等待是主力。`wait_until(fn, timeout)` 每隔 `interval` 秒调一次 `fn`，成立就返回 `True`，超时返回 `False`——抛不抛错由调用方决定。

### 1.1 为什么 `wait_until` 用返回值，而不是超时抛异常

先看仓库里的这 8 行（`labs/ch29-stability/stability.py:78`）：

```python
def wait_until(predicate: Callable[[], bool], *, timeout: float = 10, interval: float = 0.3) -> bool:
    """同步等待一个布尔条件，返回是否在超时前成立。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False
```

它做的是三件事：记一个截止时间、在截止前反复问 `predicate`、把「问到没问到」作为布尔值返回。注意它没有 `raise`，也没有记录「最后看到什么」——这两点都和很多教程里的等待封装不一样。

动机来自调用现场。超时抛异常看起来更「严格」，但会带来两个具体问题：

- 异常类型装不下现场。`TimeoutError("等待超时")` 只能说明「没等到」，说不出当时界面停在哪、树里有没有别的文案；要补这些信息，就得在异常里塞一个自定义对象，调用方还得 `except` 之后重新判断。
- 等待失败不总是致命。有时首页没出现，但错误弹窗出现了，用例可以走另一条分支；抛异常会把这个分支逼成 `try/except`，控制流反而更绕。

返回值把「等没等到」降级成普通条件，调用方自己决定是断言、重试还是降级：

```python
ready = wait_until(lambda: app.has_text("登录"), timeout=5)
assert ready, "5 秒内没出现「登录」"
```

真实输出（本机，`interval=0.05`）：

```text
立即成立: True
永不成立: False 耗时 0.30s
```

第二行是重点：`timeout=0.3` 时实际耗时 0.30 秒，返回 `False` 而不是抛异常。这个行为让「超时」变成可组合的值——可以累加进报告，也可以再包一层 `retry`。

判断标准三条：

1. 调用处必须处理 `False`。只调用不判断，等于把等待删了还多花时间。
2. 超时时间要大于正常耗时的 2–3 倍，且写进日志，失败时能看出等的是哪个条件。
3. 需要「最后看到什么」时，由 `predicate` 自己捕获界面或窗口树；`wait_until` 看不到界面，不应硬塞这个职责。

### 1.2 0.3 秒的间隔意味着什么

`wait_until` 的循环是「先判断、再睡 `interval`」，所以 predicate 的调用次数约等于 `timeout / interval`，最坏情况还要多等一个 `interval` 才发现条件已经成立。

本机实测（`timeout` 固定 0.3 秒，predicate 永远返回 `False`）：

| interval | predicate 调用次数 | 实际耗时 |
| --- | --- | --- |
| 0.05s | 6 | 0.30s |
| 0.10s | 3 | 0.30s |

两个读数值得记住：

- 间隔越小，发现越及时，但 predicate 调得越勤。predicate 里如果每次都 dump 窗口树（几百毫秒），0.05 秒的间隔根本执行不到，真实节奏由 predicate 的耗时决定，不由 `interval` 决定。
- 默认 0.3 秒是「一次 dump 的量级」：比这更密，大部分轮询都在排队；比这更疏，界面切换会白等。

判断标准：先用一次正常流程量出 predicate 的单次耗时，再让 `interval` 不小于它。如果 predicate 本身要 1 秒，`interval=0.3` 只是让循环体排队，并不会让发现更快。

## 2. 重试要有边界

```python
retry(tap_photo, attempts=3, delay=0.5, backoff=2.0)
```

三个参数缺一不可：次数（避免无限重试）、首次间隔（给界面一点时间）、退避倍数（网络类失败越等越久）。

哪些能重试、哪些不能，要提前想清楚：

- 能重试：点击没生效、列表还没加载、网络抖动；
- 不能重试：断言结果不对（重试三次还是不对，就是 Bug）、账号被锁、权限不足。

### 2.1 为什么退避是乘法，不是加法

看 `retry` 的循环体（`labs/ch29-stability/stability.py:37`，14 行）：

```python
    for index in range(1, attempts + 1):
        try:
            value = func()
        except Exception as exc:  # noqa: BLE001 - 重试的边界就在这里
            last = exc
            if on_attempt:
                on_attempt(Attempt(index, False, f"{type(exc).__name__}: {exc}"))
            if index < attempts:
                time.sleep(wait)
                wait *= backoff
        else:
            if on_attempt:
                on_attempt(Attempt(index, True))
            return value
```

关键只有两行：`time.sleep(wait)` 之后紧跟 `wait *= backoff`。第一次等 `delay`，第二次等 `delay * backoff`，第三次等 `delay * backoff²`。如果写成 `wait += delay`，等待就是线性的：0.5、1.0、1.5……乘法和加法的差别，在失败次数多时会被放大成几倍的执行时间。

动机是失败的性质。瞬时抖动通常在几百毫秒内恢复，固定 0.5 秒的间隔够用；但如果是服务端过载或网络切换，恢复时间可能是几秒，固定频率重试等于持续敲门，既不给对方恢复时间，也让自己一直占着执行槽。乘法退避买的是「越到后面越有耐心」。

最后一次失败不 sleep，条件在 `if index < attempts` 里。这一点常被忽略：`attempts=3` 只 sleep 两次，总等待是 `0.5 + 1.0 = 1.5` 秒，不是三次。

实测（`delay=0.1`，`backoff=2`，前两次失败）：

```text
返回值: ok
attempts: [(1, False, 'RuntimeError: 第 1 次超时'), (2, False, 'RuntimeError: 第 2 次超时'), (3, True, '')]
总耗时: 0.30s
```

读法：

- `index` 从 1 开始，`Attempt.index` 是第几次尝试，不是列表下标；
- 两次等待分别是 0.1 和 0.2，合计 0.3 秒，和实测总耗时对得上；
- 成功那次的 `error` 是空串，因为 `Attempt(index, True)` 只传了两个参数。

判断标准：把尝试序列和等待时间一起打出来。只看「最终成功」看不出退避有没有生效；看到 `(1,False) (2,False) (3,True)` 加 `0.1 + 0.2`，才能确认参数真的按乘法走。

### 2.2 三种策略的对照：把账记在逻辑时钟上

`labs/ch29-stability/ch29_extras.py` 把三类重试放到同一张表里：固定间隔、指数退避、只重试幂等操作。它不连真机，也不真的 `sleep`——每次调用记 0.2 秒，等待时间按策略累加，用逻辑时钟保证同一份输出每次都能复现。

四个场景分别对应四种失败形态：

| 场景 | 操作性质 | 失败形态 |
| --- | --- | --- |
| 瞬时抖动 | 幂等查询 | 0.2 秒内恢复，第二次调用成功 |
| 慢恢复 | 幂等查询 | 1.4 秒才恢复，固定间隔的第三次（1.0 秒）仍失败 |
| 永久故障 | 幂等查询 | 永远不恢复 |
| 提交订单 | 非幂等提交 | 第一次服务端已受理，但客户端只看到超时 |

策略的差别落在两行上（`labs/ch29-stability/ch29_extras.py:93` 与 `labs/ch29-stability/ch29_extras.py:106`）：

```python
    if policy == "idem_only" and not scenario.idempotent:
        limit = 1  # 非幂等操作一次都不重试
...
            pause = DELAY * (BACKOFF ** (attempt - 1)) if policy == "backoff" else DELAY
```

真实输出：

```text
场景            操作性质        策略          结果            尝试    调用秒    等待秒    合计秒  服务端副作用
瞬时抖动        幂等查询        固定重试      成功               2      0.40      0.50      0.90  -
瞬时抖动        幂等查询        指数退避      成功               2      0.40      0.50      0.90  -
瞬时抖动        幂等查询        只重试幂等    成功               2      0.40      0.50      0.90  -
慢恢复          幂等查询        固定重试      失败               3      0.60      1.00      1.60  -
慢恢复          幂等查询        指数退避      成功               3      0.60      1.50      2.10  -
慢恢复          幂等查询        只重试幂等    失败               3      0.60      1.00      1.60  -
永久故障        幂等查询        固定重试      失败               3      0.60      1.00      1.60  -
永久故障        幂等查询        指数退避      失败               3      0.60      1.50      2.10  -
永久故障        幂等查询        只重试幂等    失败               3      0.60      1.00      1.60  -
提交订单        非幂等提交      固定重试      成功               2      0.40      0.50      0.90  2 单（重复）
提交订单        非幂等提交      指数退避      成功               2      0.40      0.50      0.90  2 单（重复）
提交订单        非幂等提交      只重试幂等    超时               1      0.20      0.00      0.20  1 单（已成，客户端不知道）
```

四句话读完这张表：

1. 抖动场景三种策略完全一样。0.5 秒的间隔已经覆盖 0.2 秒的恢复时间，退避没有额外收益——退避不是「更高级」，只是「更长的观察窗口」。
2. 慢恢复是退避唯一赢的场景。固定间隔的三次分别落在 0、0.5、1.0 秒，都早于 1.4 秒；退避的第三次落在 1.5 秒，刚好跨过恢复点。代价是总耗时 2.10 秒，比固定的 1.60 秒更贵，而且失败时更晚返回。
3. 永久故障三种策略都失败。重试不能修 Bug，只能把一次失败变成三次调用；退避还会多花 0.5 秒。这正是「重试放大」最纯粹的形态。
4. 非幂等提交没有免费选项。固定和退避都成功，但服务端扣了 2 单；只重试幂等只扣 1 单，代价是客户端只能报超时，真实状态未知。

判断标准：选策略前先答三个问题——失败是瞬时的还是系统性的？操作是否幂等？超时后能不能查到真实状态？三个问题里只要有一个答案不利，就不该套默认的三次重试。

### 2.3 重试放大的边界

「重试放大」不是一句口号，它有三个可以量的方向。同一次运行的后半段输出：

```text
[尝试放大] 永久故障：1 次操作变成固定 3 次 / 退避 3 次调用，成功率 0 → 0，收益为零
[时间放大] 永久故障：固定 1.60s，退避 2.10s，退避多花 0.50s 仍然失败
[副作用放大] 提交订单：固定重试扣 2 单（重复），只重试幂等扣 1 单但客户端只能报超时
[收益边界] 慢恢复：固定间隔第 3 次在 1.00s 仍失败，退避第 3 次在 1.50s 成功；抖动场景两者都在第 2 次成功，退避没有额外收益
```

第一行是调用次数：`attempts` 是上限，不是期望。系统性问题会让每条用例都打满上限，N 条用例就变成 3N 次调用。第二行是时间：退避的等待是乘法增长，失败越久越贵。第三行最容易被忽略：非幂等操作的重试会放大副作用，`charges` 从 1 变 2，报告上却只显示「成功」。

如果失败是独立的，重试的收益可以用一个很小的公式算。设单次失败率是 q，最多试 3 次，期望调用次数是 `1 + q + q²`，最终成功率是 `1 - q³`：

| 单次失败率 | 最终成功率 | 期望调用 | 相对单次放大 |
| --- | --- | --- | --- |
| 10% | 99.9% | 1.11 | 1.11x |
| 30% | 97.3% | 1.39 | 1.39x |
| 50% | 87.5% | 1.75 | 1.75x |

这张表说明两件事。q 越小，重试越划算：10% 的偶发失败只多打 11% 的调用，却把成功率从 90% 抬到 99.9%。q 越大，重试越像安慰剂：50% 的失败率下，三次重试仍有 12.5% 最终失败，平均多打 75% 的调用。

所以边界可以写成一句话：**只有「失败是瞬时的、每次重试相互独立、操作幂等」三条同时成立，重试才是正收益。** 三条里破一条，收益就要重新算；破两条，重试通常只是把失败推迟，顺便把账单做大。

落到用例上，按下表处置，比背「重试三次」有用：

| 失败形态 | 重试有用吗 | 该做什么 |
| --- | --- | --- |
| 瞬时抖动 + 幂等查询 | 有用 | 固定间隔 2–3 次即可，不必上退避 |
| 慢恢复 + 幂等查询 | 退避有用 | 退避 + 上限，同时把总耗时写进报告 |
| 永久故障 | 无用 | 直接失败并告警，重试只会掩盖问题 |
| 非幂等操作超时 | 危险 | 先查真实状态（订单列表、余额），再决定是否重放 |

## 3. 失败要留三样证据

| 证据 | 内容 | 用途 |
| --- | --- | --- |
| 截图 | 失败瞬间的界面 | 一眼看出停在哪 |
| 窗口树 | 当时的控件结构 | 判断是「没出现」还是「文案变了」 |
| logcat | 最近若干行日志 | 看有没有崩溃、ANR |

`capture_on_failure` 把这三样按「用例名 + 时间戳」落到一个目录，报告里只贴路径。

### 3.1 为什么截图和日志要分开 try

看失败处理这一段（`labs/ch29-stability/stability.py:66`，10 行）：

```python
        try:
            app.screenshot(shot)
        except Exception as exc:  # noqa: BLE001 - 截图失败不能掩盖原始错误
            shot = Path(f"<截图失败：{exc}>")
        try:
            log.write_text(app.device.logcat(lines=300), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            log = Path(f"<日志抓取失败：{exc}>")
        trace.write_text(traceback.format_exc(), encoding="utf-8")
        raise
```

动机很具体：失败处理本身也会失败。设备可能已经掉线，截图命令超时；logcat 可能被别的进程占着；目录可能只读。如果三段共用一个 `try`，截图一挂，后面的日志和 traceback 全部跳过——最该留的证据反而丢了。

分开 `try` 之后，每一段都能独立降级：截图失败就记一句「截图失败」，日志继续抓；日志失败就记一句「日志抓取失败」，traceback 继续写。最后那个 `raise` 是裸 `raise`，抛的还是原始异常，类型和消息都不变。

本机用 StubApp 跑了两遍，第一遍截图正常，第二遍截图抛 `RuntimeError("adb exec-out 超时")`：

```text
[shot_ok=True] 原异常: AssertionError: 界面没出现
  login-20261211-153110.log  87 B
  login-20261211-153110.png  108 B
  login-20261211-153110.txt  245 B

[shot_ok=False] 原异常: AssertionError: 界面没出现
  login-20261211-153110.log  87 B
  login-20261211-153110.txt  245 B
```

第二段里没有 `.png`，但 `.log` 和 `.txt` 都在，抛出的仍然是原来的 `AssertionError`。这就是「截图失败不能掩盖原始错误」的实际含义：证据少一件，失败原因不能被换掉。

判断标准三条：

1. 原始异常的类型和消息在进出前后完全一致；用 `raise` 而不是 `raise last`，也不包成新异常。
2. `.txt`（traceback）是最后一道保险，它必须最先保证落盘；截图和日志都可以缺，它不能缺。
3. 缺哪一样要在报告里显式写出来。静默少一张图，排查的人会以为「当时没截」，而不是「截图失败了」。

### 3.2 一次失败到底留下什么

上面的输出只回答了「有几件」，没回答「长什么样」。文件名由 `f"{name}-{stamp}.png"` 拼出来，`stamp` 是 `time.strftime("%Y%m%d-%H%M%S")`（`labs/ch29-stability/stability.py:62`），三件证据共用同一个时间戳。

一个实际目录的样子：

```text
login-20261211-153110.log   87 B    logcat 最近 300 行
login-20261211-153110.png  108 B    失败瞬间截图
login-20261211-153110.txt  245 B    traceback.format_exc()
```

三件事从这个清单里读出来：

- 三件证据同名不同后缀，靠 `name` 就能对上是哪条用例；报告里贴一个路径，人能找到另外两个。
- 时间戳只到秒。同一秒内两条用例失败，后一条会覆盖前一条——不是「多留了一份」，是「前一份没了」。要并行或高频失败，得在 `name` 里加用例 id 或进程号。
- 成功时不会留下任何文件，但 `directory.mkdir(parents=True, exist_ok=True)` 在 `try` 之前执行（`labs/ch29-stability/stability.py:58`），目录本身会被建出来。断言「目录为空」和断言「目录不存在」是两件事。

判断标准：失败目录里至少要有 `.txt`；`.png` 和 `.log` 允许缺失，但缺失原因要能从报告里读到。文件名必须能唯一定位到一次执行，不能只靠秒级时间戳。

## 4. 崩溃与 ANR

`logcat` 里两条特征最关键：

- `FATAL EXCEPTION`：Java 层崩溃，后面几行是堆栈；
- `ANR in`：主线程被阻塞到超时——输入事件 5 秒、前台 Broadcast 10 秒、前台 Service 20 秒，三类都会 ANR。

按包名过滤能去掉系统噪音；过滤后为空时不要直接说「没问题」，要退回看全量错误行——系统级错误可能不带你包名。

### 4.1 logcat 是环形缓冲区，不是用例专属

`logcat` 是环形缓冲区，不是「本次用例专属」。上一条用例的崩溃、系统的 WiFi 报错、别的 App 的 ANR 都可能还在里面。失败时抓最近 300 行，很容易把上一条的 `FATAL EXCEPTION` 算到这一条头上。

封装里已经提供了清空入口：`labs/_shared/adb.py:245` 的 `clear_logcat()` 执行 `self.run("logcat", "-c")`，`labs/_shared/adb.py:239` 的 `logcat()` 用 `-d -t <lines>` 只取最近若干行、取完即走。两条命令配合，才是「这条用例的日志」。

第 30 章的 `find_crashes()` 把「有没有崩」变成结构（`labs/ch30-logcat/applog.py:36`）：

```python
    for index, line in enumerate(rows):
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
            found.append(Crash("CRASH", process, summary))
        elif "ANR in" in line:
            match = ANR.search(line)
            found.append(Crash("ANR", match.group("process") if match else "", "主线程被阻塞"))
```

拿一段手写的 logcat 样例跑 `find_crashes` 和 `digest`，真实输出：

```text
crashes: ["CRASH com.demo：java.lang.NullPointerException：Attempt to invoke virtual method 'int java.lang.String.length()' on a null object reference", 'ANR com.demo：主线程被阻塞']
按包名: ['12-11 15:20:01.123  1234  1234 E AndroidRuntime: Process: com.demo, PID: 4242', '12-11 15:20:01.200  1234  1234 E AndroidRuntime: \tat com.demo.Login.onClick(Login.java:42)', '12-11 15:20:02.000  1234  1234 E ActivityManager: ANR in com.demo']
共 3 行
digest:
CRASH com.demo：java.lang.NullPointerException：Attempt to invoke virtual method 'int java.lang.String.length()' on a null object reference
ANR com.demo：主线程被阻塞
```

两个细节：`process` 不是从 `FATAL EXCEPTION` 那一行拿的，而是往后看 6 行找 `Process:`；异常类型往后看 8 行，从 `AndroidRuntime:` 后面的内容里匹配。所以日志被截断到只剩第一行时，摘要会退化成「未知异常」，不会硬猜。

判断标准：每条用例前清一次；失败后只取本次时间窗内的日志；摘要必须同时带 `kind`、`process`、`summary` 三样。按包名过滤为空时，退回 `of_level(text, "E")` 看全量错误，再下结论。

## 5. 本章实操

`labs/ch29-stability/`：

- `stability.py`：`retry` / `wait_until` / `capture_on_failure` / `Attempt`
- `test_stability.py`：8 条，其中 1 条标 `device`，只有真机在才会跑
- `ch29_extras.py`：4 个场景 × 3 种策略的对照实验 + 8 条自检断言，不依赖真机

`labs/ch30-logcat/applog.py`：`lines_of` / `of_level` / `find_crashes` / `errors_related_to` / `digest`。

```bash
.\.venv\Scripts\python.exe labs/ch29-stability/ch29_extras.py
.\.venv\Scripts\python.exe labs/ch29-stability/ch29_extras.py --check
.\.venv\Scripts\python.exe -m pytest labs/ch29-stability labs/ch30-logcat -q
```

### 5.1 自检：8 条断言在验什么

`--check` 不打印表格，只跑断言，输出一行：

```text
[check] 8/8 通过
```

8 条覆盖的是这张表里最容易被参数改动破坏的事实：

- 瞬时抖动下固定重试第 2 次成功（验证 `attempts=3` 时不会提前放弃）；
- 慢恢复下固定重试 3 次全失败、退避第 3 次成功（验证 `BACKOFF=2.0` 真的把第三次推到 1.5 秒）；
- 永久故障下固定重试打满 3 次（验证最后一次不再 sleep，但调用次数仍是 3）；
- 提交订单下只重试幂等扣 1 单但报超时、固定重试扣 2 单（验证副作用与结果状态是两回事）；
- `expected_calls(0.1) == 1.11`（验证公式 `1 + q + q²` 没写反）。

自检的价值在改参数时：把 `DELAY` 从 0.5 改成 0.3，慢恢复那条会从「退避成功」变成「退避也失败」，断言立刻红——比对着表格肉眼找差异可靠。

### 5.2 没有真机时，这章在测什么

本机没插手机，跑 `pytest labs/ch29-stability -q` 的真实结果：

```text
.......s                                                                 [100%]
7 passed, 1 skipped in 8.63s
```

7 条通过的是逻辑层：`labs/ch29-stability/test_stability.py:32` 起用 `Flaky` 假函数验证重试次数与返回值，`labs/ch29-stability/test_stability.py:45` 验证 `on_attempt` 的记录顺序，`labs/ch29-stability/test_stability.py:52` 验证 `attempts=0` 抛 `ValueError`，`labs/ch29-stability/test_stability.py:57` 验证 `wait_until` 的真/假两条路径，`labs/ch29-stability/test_stability.py:91` 与 `labs/ch29-stability/test_stability.py:106` 用 `StubApp` 验证失败落三件、成功不落文件。这些和有没有手机无关。

1 条跳过的是真机冒烟（`labs/ch29-stability/test_stability.py:112` 标了 `@pytest.mark.device`），它挂在 `labs/conftest.py:54` 的 `device` 夹具上：`Device.first_online(timeout=8)` 找不到设备就 `pytest.skip`（`labs/conftest.py:59`）。skip 不是通过，它是「这一条没被验证」的记录。

那 8.63 秒也值得说清楚。加 `--durations=3` 再跑一次：

```text
8.26s setup    labs/ch29-stability/test_stability.py::test_capture_on_real_device
0.23s call     labs/ch29-stability/test_stability.py::test_wait_until_true_and_false
0.01s setup    labs/ch29-stability/test_stability.py::test_capture_on_failure_writes_three_files
7 passed, 1 skipped in 8.63s
```

8.26 秒全花在那条被跳过的用例的 setup 上：`device` 夹具要先花 8 秒找设备，找不到才 skip。最慢的一条逻辑测试是 0.23 秒，其余都在 0.01 秒量级。这也解释了为什么「没真机时跑 APP 章节特别慢」——慢的不是测试，是设备探测的超时。

所以不能为了「全绿」删掉这个 skip。删了只有两种结局：要么断言在有设备的机器上才有意义、在 CI 上直接红；要么改成假绿，让「真机没连」这件事从报告里消失。正确的做法是保留 skip，另用纯函数把逻辑层覆盖满（就是 `ch29_extras.py --check` 干的事）。

判断标准：本地 `7 passed, 1 skipped`；接上手机后同一个命令应该变成 `8 passed`。数字变化本身就是「真机链路通了」的证据。

## 常见坑

1. **重试把真 Bug 也吞了**
   - 症状：报告里这条用例总是「重试后通过」，但线上同样的操作还是失败。
   - 原因：把断言失败也包进了 `retry`。断言不符是确定性的，重试三次结果一样，只是把红色拖成绿色。
   - 怎么查：看 `on_attempt` 记录里失败的类型。`AssertionError` 不该重试；`RuntimeError` / 超时类才考虑。重试只包「操作」，不包「断言」。

2. **重试了非幂等操作，多下一单**
   - 症状：用例报成功，订单列表里出现两条一样的记录；或者报超时，但服务端已经扣款。
   - 原因：第一次请求服务端已受理，客户端只看到超时；重试又发了一次。`ch29_extras.py` 的表里，固定重试那一行写的就是 `2 单（重复）`。
   - 怎么查：重试前先查真实状态（订单列表、余额、消息记录）；查不到状态就别重试，把「未知」如实报出去。

3. **用固定 `sleep` 等界面**
   - 症状：快设备上白等几秒，慢设备上还是失败；同一份用例换台机器结果就变。
   - 原因：`sleep` 等的是时间，不是条件。界面出现的时间取决于设备、网络、数据量，不是一个常数。
   - 怎么查：把 `sleep` 换成 `wait_until`，并在 predicate 里等具体的控件或文案；超时值按正常耗时的 2–3 倍设。

4. **截图失败，日志和 traceback 也一起没了**
   - 症状：失败目录里只有一张坏图，或者什么都没有，报告只剩一句「用例失败」。
   - 原因：截图、logcat、traceback 共用一个 `try`，第一段抛异常，后面两段不执行。
   - 怎么查：看 `capture_on_failure` 是否每段独立 `try`（`labs/ch29-stability/stability.py:66`）；故意让 `screenshot` 抛异常跑一遍，确认 `.txt` 仍然落盘。

5. **同一秒的两次失败互相覆盖**
   - 症状：并行跑用例，失败目录里的文件数比失败次数少。
   - 原因：`stamp` 只到秒（`labs/ch29-stability/stability.py:62`），文件名是 `name-秒`，同一秒内同名用例的后一次会覆盖前一次。
   - 怎么查：在文件名里加用例 id、worker id 或毫秒；或者按执行批次建子目录。别只看「文件存在」就以为证据留下了。

6. **logcat 没清空，上一条的崩溃算到这一条头上**
   - 症状：这条用例明明是断言失败，日志摘要里却有一条 `FATAL EXCEPTION`，堆栈还是上一个页面的。
   - 原因：`logcat` 是环形缓冲区，失败时抓的最近 300 行里混着旧日志。
   - 怎么查：每条用例前调 `clear_logcat()`（`labs/_shared/adb.py:245`）；失败后确认日志时间戳落在本次执行窗口内。

7. **超时时间拍脑袋**
   - 症状：本地偶尔过、CI 经常挂；或者一条用例要跑十几秒。
   - 原因：超时值没有依据。太短会把「慢」判成「失败」，太长会把真失败拖成十几秒的等待。
   - 怎么查：先量正常流程的耗时，取 3 倍左右；把超时值和实际耗时一起打进日志，下次调整有据可依。

8. **把「只重试幂等」当成万能药**
   - 症状：非幂等操作超时后不重试，客户端报失败，但服务端其实已经成功；用户看到「提交失败」，又点了一次，最终两单。
   - 原因：只重试幂等解决的是「不要重复执行」，没解决「超时后状态未知」。它把重复的风险换成了误报的风险，不是消除风险。
   - 怎么查：超时后先查状态接口；查不到就明确标记「结果未知」，让上层决定是提示用户还是人工核对，不要静默当成失败。

## 自测

1. `wait_until` 超时返回什么？调用方为什么必须处理这个返回值？
2. `timeout=2`、`interval=0.3` 时，predicate 大约被调用几次？最坏要多等多久才发现条件成立？
3. `retry` 里 `wait *= backoff` 为什么放在 `time.sleep(wait)` 之后？`attempts=3, delay=0.5, backoff=2` 的总等待是多少？
4. 为什么断言失败不该重试？如果重试了，报告会出现什么假象？
5. 慢恢复场景里，固定重试为什么三次都失败，退避为什么能成功？代价是什么？
6. 非幂等提交重试有哪两种坏结果？「只重试幂等」为什么也不是免费午餐？
7. `capture_on_failure` 为什么把截图和日志分开 `try`？截图失败时还会留下哪些文件？
8. 同一秒内两条用例失败，证据文件会发生什么？怎么改文件名避免？
9. 没有真机时 `7 passed, 1 skipped` 说明什么、不说明什么？那 8.26 秒花在哪？
10. 举出三个判据，说明一次重试是正收益还是负收益。

## 附：自测答案

1. 返回 `False`，不抛异常（`labs/ch29-stability/stability.py:85`）。不处理返回值，等待就退化成「多花时间什么也没做」：条件没成立，用例继续往下跑，失败点会漂到后面更难解释的地方。
2. 约 `2 / 0.3 ≈ 6.7` 次，实测边界上会取 6 或 7 次；最坏要多等一个 `interval`（0.3 秒）才发现条件已经成立，因为判断发生在 sleep 之前。
3. 因为第一次等待要用 `delay` 本身，乘完之后下一次才变成 `delay * backoff`；如果先乘，第一次就会等 1.0 秒。总等待是 `0.5 + 1.0 = 1.5` 秒，最后一次失败不 sleep（`labs/ch29-stability/stability.py:44`）。
4. 断言失败是确定性的：同样的界面、同样的数据，重试只会得到同样的结果。重试它只会把「稳定失败」拖成「重试后通过」，报告变绿，Bug 还在；更糟的是平均耗时被拉长，真正的不稳定信号被淹没。
5. 固定间隔的第三次落在 1.0 秒，早于 1.4 秒的恢复点；退避的第三次落在 1.5 秒，跨过恢复点。代价是总耗时从 1.60 秒涨到 2.10 秒，永久故障时还会晚 0.5 秒返回——退避买的是更长的观察窗口，不是更快的失败。
6. 两种坏结果：重复执行（扣 2 单）和误报失败（服务端已成单，客户端报超时）。「只重试幂等」避免了重复执行，但超时后的真实状态仍然未知，只能报失败或去查状态；它把风险从「重复」换成了「误报」，没有消除风险。
7. 因为失败处理本身也会失败：截图可能超时、logcat 可能被占。共用 `try` 会让第一段失败吞掉后面的日志和 traceback。截图失败时仍然留下 `.log` 和 `.txt`，原始异常照常抛出（`labs/ch29-stability/stability.py:66`）。
8. 后一条会覆盖前一条：文件名是 `name-YYYYmmdd-HHMMSS`，秒级时间戳相同就同名。要在 `name` 里加用例 id、worker id，或把时间戳降到毫秒、按批次建子目录。
9. 说明 7 条逻辑测试被覆盖：重试次数、`on_attempt` 顺序、参数校验、`wait_until` 真假路径、失败落三件、成功不落文件。不说明真机链路通过——那条被 skip 了，skip 是「未验证」。8.26 秒是 `device` 夹具里 `first_online(timeout=8)` 的探测超时，不是测试本身慢。
10. 三个判据：失败是否瞬时（系统性故障重试无用）、每次重试是否独立（相关性故障重试无用）、操作是否幂等（非幂等重试会放大副作用）。三条同时成立才是正收益；破一条就要重算，破两条通常应放弃重试。

## 学生常问

**Q：重试几次合适？**

A：三次。第一次给界面时间，第二次给网络时间，第三次基本能确认是真问题；再多就是浪费。

**Q：截图要不要压缩？**

A：落盘保留原图，报告里放缩略图；原图用于比对像素，压缩会失真。

**Q：怎么区分「环境问题」和「代码问题」？**

A：看证据：设备掉线是环境（`adb devices` 空）、界面停在错误页是代码或数据、有崩溃堆栈是应用 Bug。

## 面试题

**Q：怎么把「不稳定」变成可度量？**

A：统计同一用例连续多次执行的通过率、失败原因分类（超时/断言/崩溃）、平均耗时；数字比感觉可靠。

**Q：重试机制有什么风险？**

A：掩盖真实缺陷、放大执行时间、让报告失真。缓解办法：重试只包住「操作」，断言不重试，并在报告里标出「重试后通过」。

**Q：失败证据应该自动化到什么程度？**

A：全自动。人工补截图一定会漏，而且事后无法复现。

## 延伸知识

- `adb logcat -b crash` 只看崩溃缓冲区，噪音更少；封装里的 `logcat()` 用 `-d -t` 取完即走（`labs/_shared/adb.py:239`），适合失败瞬间抓取。
- `-v time`（或 `-v threadtime`）让每行带时间戳，和截图时间对得上；`capture_on_failure` 的 `stamp` 与日志时间戳对齐后，才能判断「截图时崩溃是否已经发生」。
- 截图命名带用例 id，报告里可以直接链接；当前实现只拼了 `name` 和秒级时间戳（`labs/ch29-stability/stability.py:63`），并行执行时要自己补唯一标识。
- 把「重试后通过」单独计数，能看出哪些用例长期不稳；`Attempt` 已经带了 `index` 和 `ok`（`labs/ch29-stability/stability.py:17`），在 `on_attempt` 里累加即可，不必改 `retry` 本身。
