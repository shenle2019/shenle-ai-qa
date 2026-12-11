# 第 27 章 · 手势与输入

点击只是最基础的操作。真实用例还要输入、清空、滑动、长按、返回、收键盘。

## 1. 输入：最容易被低估的坑

`adb shell input text` 有三个硬限制：

| 限制 | 表现 | 对策 |
| --- | --- | --- |
| 空格 | 命令被截断 | 传 `%s` |
| 中文/emoji | 直接失败或乱码 | ADBKeyBoard 广播、UiAutomator `setText`、或 App 内测试接口 |
| 输入法联想 | `qa_user` 变成「去啊＿」 | 先切英文输入法，或只断言「内容变了」 |

密码框还要额外注意：读回来的是掩码（`••••`），断言只能比较长度，不能比较内容。

### 1.1 为什么 `input text` 只保证 ASCII

先看 labs 里真正做输入的那几行（`labs/_shared/adb.py:189-192`）：

```python
    def input_text(self, text: str) -> None:
        # adb input text 不认空格和中文，空格转 %s，中文交给输入法或 base64 方案
        escaped = text.replace(" ", "%s")
        self.shell("input", "text", escaped)
```

这段只做了两件事：把空格换成 `%s`，然后把字符串交给 `adb shell`。它没有编码中文，也没有处理引号。

动机得从 `input text` 的实现看。`input` 是设备上的一个 Java 命令，文本最终要经过 `KeyCharacterMap` 映射成按键事件：每个字符先查「对应哪个 keycode、需不需要 Shift」，再注入 DOWN/UP。ASCII 有对应项，中文没有。所以 `adb shell input text 你好` 通常不是「输入乱码」，而是**一个字符都进不去**：找不到 keycode 就报错，部分 ROM 静默跳过。

空格是另一条路。`adb shell input text hello world` 会被设备 shell 拆成两个参数，`input` 只取第一个非选项参数，于是只输入了 `hello`。Android 的 `input` 源码因此约定用 `%s` 代表空格（内部做 `text.replace("%s", " ")`）。这是**命令级占位符**，不是 URL 编码。

labs 的封装只覆盖了空格。要让引号、`$`、`;`、`&` 也安全送进去，还得过设备 shell 的引号规则：

```python
def sh_quote(value: str) -> str:
    safe = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./:@%+=,-")
    if value and all(ch in safe for ch in value):
        return value
    return "'" + value.replace("'", "'\\''") + "'"
```

（`labs/ch27-gestures/ch27_extras.py:156-165`）

真实输出（本机跑 `python labs/ch27-gestures/ch27_extras.py` 第 3 节）：

```text
[文本] 'qa user' -> adb shell input text qa%suser
  - 设备上真正收到的文本是 'qa%suser'
[文本] "it's 50%" -> adb shell input text 'it'\''s%s50%'
  - 设备上真正收到的文本是 "it's%s50%"
[文本] '你好' -> [拒绝] input text 只支持可打印 ASCII，收到 '你'、'好'；中文没有对应的 KeyCharacterMap 键值
[替代] adb shell am broadcast -a ADB_INPUT_TEXT --es msg '你好'
```

判断标准：**编译期能判死的，不要留到真机**。文本里有非 ASCII、换行、字面量 `%s`，就在构造命令时抛异常；能跑的命令必须能用「设备上收到的文本 == 预期文本」验证。中文不是「转义一下」能解决的：装 ADBKeyBoard 走广播、用 UiAutomator 的 `setText`、或在 App 内留测试后门，三条路选一条。

### 1.2 引号到底有几层

`subprocess.run(["adb", "shell", "input", "text", "it's"])` 在 Windows 上不会报错，因为列表参数绕过了**主机** shell。但 `adb` 会把参数用空格拼起来，发给设备上的 `sh -c`，那个单引号会把设备 shell 的引号状态打乱，命令直接语法错误。

链路上有两层：

| 层 | 谁解析 | 用什么挡 |
| --- | --- | --- |
| 主机 shell | PowerShell / bash | `subprocess` 列表参数（labs 的 `Device.run` 就是这么做的） |
| 设备 shell | Android 上的 `sh` | 自己按 POSIX 规则加引号（`sh_quote`） |

`input text` 自己还有第三层：`%s` 是它认的空格占位符。三层叠起来，最稳的策略是**只让受控字符进命令**：ASCII 可见字符、空格、少量标点；其余在编译期拒绝。

判断标准：看到命令里出现裸的 `'`、`"`、`;`、`&`、`|`、`$`、反引号，先问「这是给哪一层看的」，再决定加不加引号。不要用「多包一层引号」碰运气。

## 2. 清空再输入

```python
def clear_and_type(app, id_short, text):
    field = app.wait_for(lambda t: t.find(id_short=id_short))
    field.click()                      # 先聚焦
    app.device.keyevent("KEYCODE_MOVE_END")
    for _ in range(30):
        app.device.keyevent("KEYCODE_DEL")
    app.device.input_text(text)        # 输入
    return app.text_of(id_short=id_short)
```

「先聚焦」这一步不能省：不聚焦时按键事件发给了当前焦点控件，删除键删的是别人的内容。

### 2.1 为什么顺序是「聚焦 → MOVE_END → 连删」

labs 的真实实现只有十几行（`labs/ch27-gestures/gestures.py:11-23`）：

```python
def clear_and_type(app: App, text: str, *, id_short: str) -> str:
    """点中输入框 → 移到末尾 → 连删 → 输入 → 读回。

    注意：读回的文字不一定等于输入的文字。用户名框会被输入法接管（拼音联想），
    密码框则统一显示掩码点，所以断言要按字段类型来写。
    """
    app.tap(id_short=id_short)
    device = app.device
    device.keyevent("KEYCODE_MOVE_END")
    for _ in range(20):
        device.keyevent("KEYCODE_DEL")
    device.input_text(text)
    return app.wait_for(lambda n: n.id_short == id_short, timeout=8).text or ""
```

三个动作的顺序不是风格，是因果：

1. `app.tap(id_short=...)` 先把焦点交给目标输入框。Android 的按键事件走当前焦点，焦点在别处时 `DEL` 删的是别人的内容。
2. `KEYCODE_MOVE_END` 把光标移到行尾。`DEL` 删的是「光标前一个字符」，光标在中间时删掉的是前半段，后半段还在。
3. 连发 20 次 `DEL`。`input keyevent` 一次只注入一个 DOWN/UP，没有「清空」这个键。

上面那段示意代码里的 `field.click()` 不是 labs 的真实入口；真实版本是 `app.tap(id_short=...)`（`gestures.py:17`），别照着示意抄。

为什么不用 `KEYCODE_CLEAR`（28）？它在部分输入法里是「清空当前编辑区」，在另一些实现里是「删除到行首」，行为不统一；`KEYCODE_DEL` 至少语义单一。这是「可移植性优先于省事」的选择。

真实输出（本机没有设备，5 条真机用例按设计跳过）：

```text
....sssss                                                                 [100%]
SKIPPED [1] labs\ch27-gestures\test_gestures.py:105: 没有可用的 Android 设备：没有在线设备：先确认 USB 调试已打开、手机上已点「允许」
SKIPPED [1] labs\ch27-gestures\test_gestures.py:115: 没有可用的 Android 设备：没有在线设备：先确认 USB 调试已打开、手机上已点「允许」
SKIPPED [1] labs\ch27-gestures\test_gestures.py:122: 没有可用的 Android 设备：没有在线设备：先确认 USB 调试已打开、手机上已点「允许」
SKIPPED [1] labs\ch27-gestures\test_gestures.py:129: 没有可用的 Android 设备：没有在线设备：先确认 USB 调试已打开、手机上已点「允许」
SKIPPED [1] labs\ch27-gestures\test_gestures.py:136: 没有可用的 Android 设备：没有在线设备：先确认 USB 调试已打开、手机上已点「允许」
4 passed, 5 skipped in 8.33s
```

判断标准：清空是否成功，不能看「我发了 20 次 DEL」，要看读回值。用户名框只断言「内容变了且非空」（`test_gestures.py:106-112`），密码框断言长度（`test_gestures.py:116-119`），因为密码框读回的是掩码。

### 2.2 20 次够不够

`for _ in range(20)` 的硬上限是 20 个字符。输入 30 个字符的邮箱，前 10 个会留在框里，新文本接在残留内容后面，断言就会莫名其妙地失败。

三个可选方案，按可靠性排序：

1. **UiAutomator `setText`**：一次性设置，不经过按键，但要 UiAutomator 进程，超出「纯 adb」范围。
2. **长按全选 + DEL**：`input swipe` 同点 700ms 触发全选菜单并不稳定，不推荐。
3. **按实际长度删**：先读 `node.text` 的长度，再决定发多少次 DEL；仍受输入法 composition 影响。

labs 选 20 次，是在「登录 Demo 的字段都很短」这个前提下做的简化。换到真实项目，至少要把它变成参数，并在读回失败时把「期望值 / 实际值 / 发了多少次 DEL」一起打进报错。

判断标准：如果一条清空逻辑没有读回校验，它只是「发了一串按键」，不是「清空了」。

## 3. 手势

| 动作 | 实现 | 用途 |
| --- | --- | --- |
| 点击 | `input tap x y` | 控件可点时优先用 `tap(**criteria)` |
| 长按 | `input swipe x y x y 800` | 起点终点相同 + 时长，就是长按 |
| 滑动 | `input swipe x1 y1 x2 y2 300` | 列表翻页、下拉刷新 |
| 返回 / 主页 | `input keyevent 4` / `3` | 关闭弹层、回到桌面 |

滑动的方向要按屏幕比例算，不要写死像素：`y1` 取 0.7 屏高、`y2` 取 0.3 屏高，换设备也不会滑出屏幕。

### 3.1 为什么长按是「原地 swipe」

`adb shell input` 没有 `longpress` 子命令。labs 的输入三件套是（`labs/_shared/adb.py:180-192`，连 `input_text` 一起截出来方便对照）：

```python
    def tap(self, x: int, y: int) -> None:
        self.shell("input", "tap", str(x), str(y))

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        self.shell("input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms))

    def long_press(self, x: int, y: int, duration_ms: int = 800) -> None:
        self.shell("input", "swipe", str(x), str(y), str(x), str(y), str(duration_ms))

    def input_text(self, text: str) -> None:
        # adb input text 不认空格和中文，空格转 %s，中文交给输入法或 base64 方案
        escaped = text.replace(" ", "%s")
        self.shell("input", "text", escaped)
```

长按 = 按下、保持、抬起。`input swipe` 的语义是「从 (x1,y1) 滑到 (x2,y2)，总时长 duration」；把起点终点设成同一点，位移为 0，剩下的就只有「按住 duration 毫秒」。系统在 `ACTION_DOWN` 后启动 500ms 定时器（`ViewConfiguration.getLongPressTimeout()`），到点且指针没移动超过触摸容差，就分发 long click。

三个数字要对上：

| 数字 | 含义 | labs 里的值 |
| --- | --- | --- |
| 500ms | 系统长按阈值 | `ch27_extras.py:47` |
| 700ms | `long_press_text` 默认时长 | `gestures.py:43` |
| 800ms | `Device.long_press` 默认时长 | `adb.py:186` |

700 和 800 都大于 500，所以能触发；但如果控件 `setLongClickable(false)` 或自定义了手势检测，时间够也没用。

真实输出（`ch27_extras.py` 第 2 节）：

```text
[命令] adb shell input swipe 540 840 540 840 700
  - 起终点都是 (540, 840)，位移 0px
  - 700ms ≥ 系统长按阈值 500ms
[判定] long_press：位移 0px，按住 700ms
```

判断标准：不要用 `tap` 代替长按，也不要用 300ms 的 swipe 碰运气。长按的验收信号是「长按菜单/拖拽态出现」，不是「命令返回 0」——`adb shell input` 对大多数无效手势也返回 0。

### 3.2 为什么「滑动一下」有时是 fling、有时是 drag

`input swipe` 只给四个坐标和一个时长，但系统在 `ACTION_UP` 时还会算速度：`VelocityTracker` 取最近若干个 `MotionEvent` 的位移/时间，得到 px/s，再除以 density 换成 dp/s，和 `ViewConfiguration` 的阈值比：

- 小于 `50dp/s`：不 fling，手指离开后列表停住（drag）。
- 大于等于 `50dp/s`：fling，列表按速度继续滚一段再衰减。
- 超过 `8000dp/s`：不同控件处理不同，通常会截断到上限。

`ch27_extras.py` 的假执行器把这套换算压成几行（`labs/ch27-gestures/ch27_extras.py:223-252`）：

```python
distance = abs(float(distance_px))
velocity_px_s = distance * 1000.0 / duration_ms
velocity_dp_s = velocity_px_s / DENSITY
...
elif velocity_dp_s >= MIN_FLING_DP_S:
    kind = "fling"
```

真实输出（同一段 864px，只改时长）：

```text
    时长ms        px/s        dp/s  判定
      30     28800.0   10472.727  fling
     200      4320.0    1570.909  fling
     300      2880.0    1047.273  fling
     600      1440.0     523.636  fling
    1200       720.0     261.818  fling
    3000       288.0     104.727  fling
    6283       137.5      50.005  fling
    6284       137.5      49.997  drag
    6500       132.9      48.336  drag
[翻转] 临界时长 6283.64ms：6283ms 还是 fling，6284ms 变 drag
```

这张表最反直觉的地方：**把 300ms 改成 3000ms，仍然是 fling**。因为 50dp/s 的门槛太低，864px 的滑动要拖到 6.28 秒才降到门槛以下。也就是说，「滑慢一点避免 fling」在正常手势范围内基本无效；真要避免 fling，得改交互（drag 回调、禁用嵌套滚动、滚动后 reset），不是在测试脚本里把 duration 调大。

另一个容易忽略的是分类顺序：先看位移是否小于触摸容差（8dp = 22px），再看速度。20px/300ms 的「滑动」是 tap，不是「速度很小的 fling」。`ch27_extras.py:236-242` 先判容差，就是为了这个。

判断标准：要验证「这一滑会不会 fling」，至少记录三件事：起终点距离、duration、设备 density。只写 `swipe 300` 无法复现，因为 440dpi 和 320dpi 的手机，同一段像素位移换算出的 dp/s 完全不同。

### 3.3 坐标：比例优先，但比例不是万能

labs 的 `tap_coordinates` 用比例（`gestures.py:49-51`）：

```python
def tap_coordinates(app: App, x_ratio: float, y_ratio: float) -> None:
    width, height = app.device.size()
    app.device.tap(int(width * x_ratio), int(height * y_ratio))
```

`device.size()` 读的是 `wm size`，优先 `Override size`（`adb.py:147-153`）。真机执行过 `wm size 1080x1920` 后，`Physical size` 和 `Override size` 会同时出现；必须取 Override，否则坐标按物理分辨率算，点在 override 后的逻辑坐标上会偏。

比例也有失效的时候：

- 屏幕旋转：`size()` 返回的宽高互换，按竖屏比例算的 0.5 会点到横屏的中间偏左。
- 折叠屏/分屏：App 窗口不是全屏，`wm size` 给的是整块屏幕，不是窗口。
- 手势导航条：底部 48dp 被系统占用，`y_ratio=0.98` 可能点进导航条。

真实输出（`ch27_extras.py` 第 7 节）：

```text
[1080x1920] 0.5,0.5 -> (540, 960)
[1440x3200] 0.5,0.5 -> (720, 1600)
```

判断标准：能用控件就用控件；必须用坐标时，比例只解决「分辨率不同」，不解决「窗口不同」。窗口尺寸要用 `dumpsys window` 里的 `mFrame`/`mBounds`，不是 `wm size`。

## 4. 键盘与遮挡

软键盘弹出会遮住下半屏，导致「控件存在但点不到」。两个办法：`keyevent 111`（ESC）或 `input keyevent 4` 先收键盘；更稳的是点一下空白区域，让焦点离开输入框。

### 4.1 为什么收键盘首选 BACK

labs 的 `hide_keyboard` 只有一行（`gestures.py:26-28`）：

```python
def hide_keyboard(app: App) -> None:
    """输入完收起键盘，否则下面的按钮可能被键盘挡住点不到。"""
    app.device.shell("input", "keyevent", "KEYCODE_BACK")
```

`KEYCODE_BACK=4`。它的行为是「先交给当前窗口处理」：输入法显示时，BACK 先收键盘；键盘已经收起时，BACK 才走页面返回。也就是说，**同一个键在不同状态下做不同的事**，这既是它好用的原因，也是它危险的原因。

`KEYCODE_ESCAPE=111` 在部分 App 里也能收键盘，但它同时可能触发「取消当前编辑」「关闭弹窗」，行为比 BACK 更不确定。上面把 ESC 和 BACK 并列成「两个办法」，严格说不对等：BACK 是系统级「先消费 IME」，ESC 是 App 自己决定要不要处理。

真实输出（同一批用例，摘末行）：

```text
4 passed, 5 skipped in 8.33s
```

判断标准：收键盘后不要立刻点下面的按钮。先确认输入法真的收了：`adb shell dumpsys input_method | grep mInputShown` 看到 `mInputShown=false`，或者截图看底部区域恢复。只 sleep 1 秒是在赌动画时长。

### 4.2 收完键盘，页面可能已经变了

键盘收起会触发 `windowSoftInputMode=adjustResize` 的窗口重排：原本在键盘下方的按钮上移，原本在屏幕外的内容进入视口。此时用「收键盘前算好的坐标」去点，点到的可能是另一个控件。

正确顺序是：收键盘 → 等窗口稳定（`dumpsys window` 里 `mCurrentFocus` 不变，或截图对比）→ 重新 dump → 按控件点。labs 的 `hide_keyboard` 只负责第一步，后面两步要在用例里补。

判断标准：如果一条用例在「有键盘」和「无键盘」两种状态下都能过，说明它没有依赖固定坐标；只在其中一种状态下能过，说明坐标是写死的。

## 5. 本章实操

`labs/ch27-gestures/gestures.py`：`clear_and_type` / `hide_keyboard` / `press_back` / `press_home` / `swipe_up` / `long_press_text` / `tap_coordinates` / `foreground_package`。

```bash
.\.venv\Scripts\python.exe -m pytest labs/ch27-gestures -q
```

### 5.1 `ch27_extras.py`：把手势意图编译成命令

`labs/ch27-gestures/ch27_extras.py` 不连设备，纯标准库，做三件事：

1. 把「点击/滑动/长按/按键/输入/回车」编译成 `AdbCommand`（`ch27_extras.py:67-86`），打印时带上每个参数的解释；
2. 把文本编译成设备侧安全的参数：空格→`%s`、单引号→`'\''`、中文→编译期拒绝（`:168-191`）；
3. 用假执行器 `classify_swipe` 算速度、判 fling（`:223-252`），并给出临界时长（`:255-257`）。

跑法：

```bash
.\.venv\Scripts\python.exe labs\ch27-gestures\ch27_extras.py
.\.venv\Scripts\python.exe labs\ch27-gestures\ch27_extras.py --check
```

真实输出（第 1 节，本机跑）：

```text
== 1. 滑动：起点、终点、时长 ==
[命令] adb shell input swipe 540 1440 540 576 300
  - 起点 (540, 1440)、终点 (540, 576)，位移 864.0px
  - 时长 300ms；同样是 864px，300ms 和 6284ms 的判定相反（见第 5 节）
[换算] 864px / 300ms = 2880.0px/s = 1047.3dp/s
[判定] fling（1047.273dp/s ≥ 下限 50dp/s）
```

`--check` 的输出：

```text
ch27_extras 自检通过：6 类命令编译、1 个 fling 模型、0 个真机依赖
```

注意 `AdbCommand.args` 里是**已经加过引号**的参数（`:67-86`）。原因在 1.2 说过：`adb shell` 会把参数拼成字符串再交给设备 sh，主机侧的列表参数不等于设备侧的安全参数。这个设计让 `cmd.line` 可以直接复制到终端，但也意味着调用方不能再 quote 一次，否则会变成双重引号。

判断标准：编译出来的命令要满足两条——复制到 `adb shell` 能直接跑；每个参数都能在打印里找到「为什么是这个值」。只打印一行 `adb shell input swipe ...` 而不解释，等于把调试成本推给下一个人。

## 常见坑

1. **`input text` 输入空格失败**：症状是只进去第一个词。原因是主机/设备两层 shell 把空格当分隔符，`input` 只取第一个参数。怎么查：把命令打印出来看空格有没有变成 `%s`；用 `adb shell input text 'hello%sworld'` 对比。
2. **中文输入不进去**：症状是命令返回 0，但框里一个字都没有；个别 ROM 会显示乱码。原因是 `KeyCharacterMap` 没有中文键值，不是编码问题。怎么查：`adb shell input text 你好` 看是否报 `Error: Invalid arguments`；改用 ADBKeyBoard 广播或 UiAutomator `setText`。
3. **滑动没反应，或滑过头**：症状是列表不动/一下翻好几屏。原因不一定是「时长太短」：时长越短速度越快，越容易 fling；300ms 也不是保险值。怎么查：按 3.2 算 dp/s，确认是否 ≥50dp/s；用 `getevent` 看 `ACTION_UP` 前的位移。
4. **删除键删不掉**：症状是发了 20 次 DEL，框里还有残留。原因是焦点不在目标框，或光标不在末尾。怎么查：先 dump 看 `focused=true` 的节点；输入前补 `KEYCODE_MOVE_END`，读回长度。
5. **长按没触发菜单**：症状是只有一次普通点击，或完全没反应。原因是用了 `tap`、duration <500ms，或控件没注册长按。怎么查：命令必须是同点 swipe 且 ≥500ms；dump 看控件 `long-clickable`；换 800ms 再试。
6. **读回文本和输入不一致**：症状是 `assert after == "qa_user"` 失败。原因是输入法联想、密码掩码、清空不净。怎么查：用户名只断言非空/包含，密码断言长度；打印 `repr(after)` 看有没有组合字符。
7. **多步滑动越滑越偏**：症状是第一步对，第三步点错。原因是每步都按固定像素滑，列表有回弹/吸顶。怎么查：每步后重新 dump 目标节点位置，按节点坐标滑，不按累计位移。
8. **BACK 把 App 退了**：症状是想收键盘，结果回到桌面/上一页。原因是键盘已经收起，BACK 走了页面返回。怎么查：先 `dumpsys input_method` 确认 `mInputShown`；键盘没显示时改用页面内的返回按钮或显式导航。

## 自测

1. `input text "hello world"` 为什么会失败，怎么写才对？
2. 长按是怎么用 `input swipe` 实现的？
3. 密码框为什么不能断言具体内容？
4. 键盘遮挡导致控件点不到，有哪两种处理方式？
5. `%s` 和 URL 编码的 `%20` 是一回事吗？
6. 864px 的滑动，duration 6283ms 和 6284ms 的判定为什么相反？临界值怎么算？
7. `input swipe 540 840 540 840 300` 为什么不是长按？
8. 收键盘后立刻点按钮，可能点到什么？怎么避免？
9. `input text` 里的 `it's` 为什么要写成 `'it'\''s'`？

## 附：自测答案

1. 空格会被命令解析截断；用 `hello%sworld`（`%s` 代表空格）。
2. 起点终点相同、时长设为 800ms 左右，系统会判定为长按。
3. 密码框显示的是掩码，读回来是 `••••`；只能比较长度或断言「非空」。
4. 先收键盘（`keyevent 4` / 点空白）再点；或改用 `tap` 坐标前先把键盘收起。
5. 不是。`%s` 是 Android `input` 命令自己的空格占位符（内部 `text.replace("%s", " ")`）；`%20` 是 URL 百分号编码，`input text` 不会解码，通常按字面输入 `%20`。
6. 速度 = 864×1000/duration/2.75 dp/s。6283ms 得 50.005dp/s ≥50，判 fling；6284ms 得 49.997 <50，判 drag。临界值是 864000/(50×2.75)=6283.64ms。
7. 300ms < 500ms 系统长按阈值；位移 0 又在 22px 触摸容差内，分类先落到 tap。要 ≥500ms 才是长按。
8. 可能点到被键盘顶上去的另一个控件，或点进底部导航条。先确认 `mInputShown=false`、等窗口稳定、重新 dump，再按控件点。
9. 设备 shell 用单引号包参数，文本里的 `'` 会提前结束引号；按 POSIX 规则写成 `'\''`（结束引号、转义单引号、再开引号），`input` 最终收到 `it's`。

## 学生常问

**Q：为什么不用 `set_text` 这类 API？**

A：这里只用 adb，没有 App 进程内的接口权限。`set_text` 属于 UiAutomator/Appium 的能力，底层仍然要注入事件。labs 的 `Device` 只封装了 shell/input（`adb.py:180-195`），确实没有 UiAutomator 桥。

**Q：输入法联想可以彻底避免吗？**

A：最稳的是把设备输入法切成「英文/无联想」；退一步是把断言改成「内容非空且长度合理」，不要断言具体字符串。labs 的密码框用例就是按长度断言（`test_gestures.py:116-119`）。

**Q：滑动查找列表项怎么做？**

A：循环「在当前树里找 → 找不到就 `swipe_up` → 再 dump」，同时设置最大次数，避免死循环。`swipe_up` 默认 `steps=1`（`app.py:114-118`），循环上限要自己加。

## 面试题

**Q：移动端自动化的「不稳定」主要来自哪里？**

A：异步渲染（界面没出来）、输入法（文本被改写）、动画（坐标在动）、网络（结果延迟）。四类各有对策：等待、切输入法、等动画结束、轮询结果。

**Q：怎么保证输入类用例可重复？**

A：每次先清空并确认已聚焦，输入后读回校验（或校验长度），不依赖上一条用例留下的内容。

**Q：坐标点击和控件点击怎么选？**

A：控件可点就点控件；控件不可点但父容器可点时点父容器；只有在 dump 拿不到结构（WebView、游戏）时才用坐标，并按屏幕比例换算。

## 延伸知识

- `adb shell input keyevent KEYCODE_MOVE_END`（`gestures.py:19`）：光标移到行尾，配合 `KEYCODE_DEL` 才是从后往前删；光标在中间时删的是前半段。
- `adb shell settings put secure default_input_method <ime>`：切换输入法，ID 用 `adb shell ime list -s` 找。labs 没有封装，属于 adb 原生命令。
- `adb shell wm size`（`adb.py:147-153`）和 `wm density`（`adb.py:155-160`）：坐标与 dp 换算的基准；改过分辨率后优先读 `Override size`。
- 长按拖拽排序：起点终点不同、时长较长（`adb.py:183-184` 的 `swipe`）。一次 `input swipe` 无法在中途停顿触发拖拽态；Android 11+ 的部分设备可试 `input draganddrop`，或改用 UiAutomator 的拖拽手势。
