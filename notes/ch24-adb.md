# 第 24 章 · ADB 与设备连接

真机自动化的第一道坎不是写用例，而是「确认这台设备到底在不在、是什么、能不能被我碰」。这一章把这件事做成可重复的探测。

## 1. 三条命令先摸清底细

| 命令 | 回答什么 | 常见输出解读 |
| --- | --- | --- |
| `adb devices -l` | 有哪些设备、状态如何 | `device` 可用；`offline` 掉线；`unauthorized` 没点手机上的允许 |
| `adb shell getprop ro.product.model` | 型号 | `Pixel 2` 这类硬件名 |
| `adb shell wm size` / `wm density` | 分辨率、像素密度 | 有 `Override` 时以 Override 为准 |

`adb devices` 空列表的典型原因：线只供电不传数据、USB 调试没开、驱动或 adb 服务没起来；没点「允许」的设备会以 `unauthorized` 出现在列表里，不会消失。无线调试在 Android 11 之后要先 `adb pair`，直接扫 5555 端口是连不上的。

判断「这台机器上 adb 到底能不能用」，先看两样东西：版本和列表。下面是本机实测（没有插手机）：

```text
$ adb version
Android Debug Bridge version 1.0.41
Version 30.0.5-6877874
Installed as D:\soft\platform-tools\adb.exe

$ adb devices -l
List of devices attached
```

`devices` 的最后一行是空的，这不是输出被截断——表头之后本来就没有任何设备行。把它按行拆开，得到的是 `['List of devices attached', '']`，所以「零台设备」和「命令失败」是两件事：前者退出码 0，后者退出码 1。后面所有解析都建立在这一点上。

再补一条没有设备时最容易撞上的报错，它的原文值得记住：

```text
$ adb shell getprop ro.product.model
adb.exe: no devices/emulators found        # 退出码 1

$ adb -s FAKE1234 shell wm size
adb.exe: device 'FAKE1234' not found       # 退出码 1
```

两句的区别是「有没有指定 serial」：不带 `-s` 时 adb 先找唯一在线设备，一台都没有就报第一句；带了 `-s` 就直接查这个名字，查不到报第二句。排查时这两句指向的方向完全不同——第一句去查线和授权，第二句去查 serial 抄错没有。

## 1.1 为什么设备列表要用解析器读

先看仓库里已经写好的那一段，`labs/_shared/adb.py:93` 起 15 行：

```python
    @classmethod
    def devices(cls, adb: str | None = None) -> list[DeviceInfo]:
        out = subprocess.run(
            [resolve_adb(adb), "devices", "-l"], capture_output=True, timeout=DEFAULT_TIMEOUT, check=False
        ).stdout.decode("utf-8", "replace")
        result: list[DeviceInfo] = []
        for line in out.splitlines()[1:]:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            serial, state = parts[0], parts[1]
            model = ""
            for part in parts[2:]:
                if part.startswith("model:"):
                    model = part.split(":", 1)[1]
            result.append(DeviceInfo(serial=serial, state=state, model=model))
```

动机很具体：这段输出是给人看的表，不是给程序看的协议。`splitlines()[1:]` 假定第一行永远是表头，`split()[1]` 假定第二列永远是状态。两个假定在三种情况下都会破：

- 如果连 stderr 一起收（CI 里两股流经常被合并），adb 拉起服务时还会多出 `* daemon started successfully *` 这类提示行，它不含 tab，`parts[1]` 直接 IndexError；
- Linux 上 udev 规则没配好，状态整句是 `no permissions (user in plugdev group; are your udev rules wrong?)`，`parts[1]` 只会拿到 `no`；
- `-l` 追加的是 `product:` / `model:` / `device:` / `transport_id:` 这样的键值对，顺序不保证，不能按下标取。

所以解析要做三件事：跳过表头与 adb 自己的提示行、把「认不出的状态」整句保留、把键值对收进字典。`labs/ch24-adb/ch24_extras.py:107` 的 `parse_devices()` 就是这三件事，函数返回 `DeviceRow` 而不是裸字符串：

```python
rows = parse_devices(SAMPLE_DEVICES)
print(render_devices(rows))
print(summarize_devices(rows))
```

真实输出（第一段是本机 0 台设备的实测，第二段是三种状态的样例）：

```text
[本机实测] repr = 'List of devices attached\n\n'
[解析] 0 台；合计 0 台：无
[判断] 空列表不是异常，是「没有任何设备被 adb 看见」这一事实。

序列号｜状态｜型号｜能不能发命令
emulator-5554｜device｜Pixel_5｜能
R58M123ABC｜unauthorized｜-｜不能
192.168.1.7:5555｜offline｜-｜不能
合计 3 台：device 1，offline 1，unauthorized 1
```

判断标准三条，缺一条就说明解析器还不能进用例：

1. 空输出返回空列表，不抛异常——「零台」是正常状态；
2. `unauthorized` / `offline` 原样保留在 `state` 里，不被归一成 `False`——排查时要靠这个词区分「没授权」和「掉线」；
3. 汇总行同时给总数和各状态计数。只打印「有/没有」，等于把另外两种状态藏起来。

## 1.2 状态不止两种：一张处置表

`device` 只是 `KNOWN_STATES` 里七种之一（`labs/ch24-adb/ch24_extras.py:80`）。把 `adb devices` 可能出现的词列全，再配上去查什么，现场就不用临场想：

| 状态 | 含义 | 下一步 |
| --- | --- | --- |
| `device` | 正常在线，可以发命令 | 直接跑 `shell` / `push` / `reverse` |
| `unauthorized` | 手机没确认这台电脑的调试授权 | 点亮屏幕点「允许 USB 调试」，勾「一律允许」 |
| `offline` | 连接在，但 adb 握手没完成 | 重插线；不行就 `adb kill-server` 再重来 |
| `recovery` / `bootloader` / `sideload` | 设备在特殊模式，不能跑普通 App | 退出该模式，或按对应模式的操作走 |
| `no permissions (...)` | Linux 上当前用户没权限碰 USB 设备 | 配 udev 规则，或换到有权限的口 |
| `unknown` | adb 自己也没认出来 | 先 `adb kill-server && adb devices`，再看驱动 |

这张表在代码里的对应物是 `labs/ch24-adb/ch24_extras.py:363` 的 `classify_error()`：把 stderr 的第一行映射成类别和「下一步」。它不替代人判断，只保证同一句报错每次都被归到同一类，日志可以统计：

```text
[no-device       ] adb.exe: no devices/emulators found        -> 查线、USB 调试开关、驱动
[serial-not-found] adb.exe: device 'FAKE1234' not found       -> 核对 serial：adb devices -l 里那一列
[unauthorized    ] error: device unauthorized.                -> 点亮屏幕，点「允许 USB 调试」
[offline         ] error: device offline                      -> 重插线，或 adb kill-server 后重来
[ambiguous       ] error: more than one device/emulator       -> 加 -s serial，或设 ANDROID_SERIAL
[connection-closed] error: closed                              -> USB 松了或 adb 服务重启过
```

判断标准：同一个现场问题，两次排查得到同一个类别，才算这张表有用。类别名要能直接搜到日志，`unknown` 必须保留原始首行，不许硬猜成某一类——猜错比不猜更费时间。

## 2. 把 adb 包成对象

裸写 `subprocess.run(["adb", "shell", ...])` 会让用例到处都是字符串拼接。封装后有四个好处：

- 路径只解析一次（显式传入 > PATH > 常见安装目录）；
- 会话隔离：每个 `Device` 绑定一个 serial，多设备时不会串；
- 统一超时与报错：所有失败都变成 `AdbError`，并且带 stderr，不再靠猜；
- 二进制安全：`screencap` 走 `exec-out`，不经过换行转换。

```python
from labs._shared.adb import Device

device = Device.first_online(timeout=5)
print(device.model(), device.android_version(), device.size())
```

## 2.1 为什么命令要用列表拼

`labs/_shared/adb.py:64` 起这 15 行是整个封装的地基：

```python
    def _base(self) -> list[str]:
        cmd = [self.adb]
        if self.serial:
            cmd += ["-s", self.serial]
        return cmd

    def run(self, *args: str, timeout: float | None = None, binary: bool = False):
        cmd = self._base() + [str(a) for a in args]
        try:
            out = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout or self.timeout,
                check=False,
            )
```

动机：`adb shell` 后面的参数会被 adb 拼成一条命令，再交给设备上的 `sh` 重新分一次词。你在本机拼字符串时，空格、引号、`&&` 会先被本机 shell 解释一遍；剩下的一层再到设备上解释一遍。典型翻车是 `input text hello world`：本意是输入「hello world」，设备上 `input text` 只取一个参数，`world` 要么被当成多余参数、要么直接报参数错误。同理，路径里有空格、文本里有 `$` 或 `;`，拼字符串都会被当成语法。

正确做法是每一步都保持列表：本机不经过 shell，参数原样进 argv。`labs/ch24-adb/ch24_extras.py:164` 的 `build_adb()` 把这个约定做成可检查的函数——空参数直接拒绝（adb 会把它吞掉，等于少传一个），serial 含空白也拒绝：

```python
single = build_adb("shell", "getprop", "ro.product.model")
multi = build_adb("shell", "wm", "size", serial="emulator-5554")
print(single)
print(multi)
print(escape_input_text("hello world"))
```

真实输出：

```text
[单设备] ['adb', 'shell', 'getprop', 'ro.product.model']
[多设备] ['adb', '-s', 'emulator-5554', 'shell', 'wm', 'size']
[转义] 'hello world' -> 'hello%sworld'
[拒绝] input text 只保证 ASCII；中文走输入法或 base64 转发
```

`-s` 的位置是硬约束：它必须排在子命令前面。`adb shell -s S1 wm size` 会被当成「在设备上执行 `-s`」，而不是「选中 S1」。`_base()` 只在开头插一次，`run()` 再用 `+` 接参数，顺序天然正确——这就是「`-s` 只在一个地方拼」的价值。

空格能靠 `%s` 绕过（`labs/_shared/adb.py:191` 的 `text.replace(" ", "%s")`），中文不行：`input text` 到设备上仍要过一遍 shell 解码，非 ASCII 的结果不是原字。要发中文只有两条路：调起输入法，或把文本 base64 后由被测 App 侧解码。

判断标准：把要执行的命令 `print` 出来，如果是一个 list、`-s` 在子命令前、每个参数各占一项，就对了；如果打出来是一整条带空格的字符串，说明还有一层 shell 没拆掉。

## 2.2 三个默认值：超时、PNG 魔数、adb 路径

封装里有三个值平时看不见，出问题时全都会跳出来。

**超时 20 秒**（`labs/_shared/adb.py:18`）。`run()` 把它传给 `subprocess.run`，超时抛 `AdbError` 而不是让用例挂死。`wait_ready()` 是例外：它自己带 `timeout` 参数（`labs/_shared/adb.py:126`），因为它要循环等 `sys.boot_completed` 变成 `1`，用 20 秒去等开机是不够的。

**PNG 魔数**。截图走 `exec-out screencap -p`（`labs/_shared/adb.py:167`），拿到字节后先判断开头是不是 `\x89PNG`（`labs/_shared/adb.py:168`），不是就报「截图不是 PNG，可能被设备截断」。这一步防的是「文件写成功了，打开却是花的」——那种失败最容易被当成 UI 问题。

**adb 路径解析顺序**（`labs/_shared/adb.py:26`）：显式传入 > `shutil.which("adb")` > 三个常见安装目录。本机 PATH 里就有 `D:\soft\platform-tools\adb.exe`，所以走第二档；换一台没配 PATH 的机器，第三档的候选路径能救一次。三个都找不到才抛 `AdbError`，报错文案直接告诉你「把 platform-tools 加进 PATH 或显式传入路径」。

判断标准：`adb` 找不到时，报错要能指出「找过哪些位置」；截图失败时，报错要能区分「命令失败」和「字节不是 PNG」。两条都做到，这三个默认值才算设对。

## 3. 设备画像：一次采集，多处复用

`collect()` 把型号、系统版本、分辨率、密度、前台界面、截图结果收进一个字典；某一项失败只写进 `errors`，不影响其他项。这一点很重要：真机常常「大部分能用、个别命令抽风」，一次全崩会让人误判。

`report()` 再把它排成几行文字，失败时直接贴进报告或工单。

## 3.1 为什么画像要逐项 try

`labs/ch24-adb/probe.py:13` 起 15 行：

```python
def collect(device: Device, *, screenshot_to=None) -> dict[str, Any]:
    """采集设备画像。任何一项失败都记进 errors，不中断整体探测。"""
    info: dict[str, Any] = {"serial": device.serial}
    errors: dict[str, str] = {}

    def attempt(key: str, func) -> None:
        try:
            info[key] = func()
        except AdbError as exc:
            info[key] = None
            errors[key] = str(exc)

    attempt("model", device.model)
    attempt("android", device.android_version)
    attempt("sdk", device.sdk)
```

动机：这六项是六个独立的 adb 往返，不是一次事务。真机上常见的组合是 `getprop` 正常、`wm density` 超时、`dumpsys window` 返回空——如果整体包一个 try，第一项失败后面全不采，报告只剩一句「设备异常」，等于什么都没查。逐项 try 之后，失败项进 `errors`、其余照常，报告能回答「哪几项坏了」。

`errors` 在 `labs/ch24-adb/probe.py:34` 被塞回同一个字典，`report()` 在 `labs/ch24-adb/probe.py:51` 把它渲染成 `[失败] key：首行`。首行很重要：adb 的 stderr 经常是多行，全贴进报告没人看，取第一行足够定位。

用一份手工构造的画像调 `report()`（模拟 `model` 和 `density` 两项失败），真实输出：

```text
设备序列号：emulator-5554
型号：未知
系统：Android 13（API 33）
分辨率：720x1560 @ ?dpi
当前界面：com.demo.app/com.demo.app.TodoList
[失败] model：adb 失败(getprop ro.product.model)：error: closed
[失败] density：adb 超时：adb -s emulator-5554 shell wm density
```

判断标准：一份「部分失败」的画像要同时满足三点——失败项显示「未知」而不是整段消失；`errors` 里能读到命令名和首行原因；其余四项仍然是真实值。满足这三点，用例失败时才能一眼分清「环境缺了一项」和「断言不对」。

## 4. 端口反代：让手机访问你本机的服务

```bash
adb reverse tcp:8080 tcp:8080
```

手机里访问 `127.0.0.1:8080` 就打到电脑的 8080。这件事的意义是：被测 App 不需要改代码去连局域网 IP，联调环境随身携带。

## 4.1 reverse 的三条命令与自检顺序

封装里对应三个方法：`reverse()`（`labs/_shared/adb.py:208`）、`reverse_list()`（`labs/_shared/adb.py:213`）、`clear_reverse()`（`labs/_shared/adb.py:216`）。它们都走 `run()`，所以报错同样是 `AdbError`。

`reverse` 的方向容易记反：`adb reverse tcp:<设备端口> tcp:<本机端口>`，左边是手机上的监听端口，右边是电脑上的服务端口。两个都写 8080 时看不出区别，一旦本机服务在 8000、想让手机访问 8080，就必须写成 `adb reverse tcp:8080 tcp:8000`。

没有设备时这条命令的报错是实测过的：

```text
$ adb reverse tcp:8080 tcp:8080
adb.exe: error: no devices/emulators found        # 退出码 1

$ adb reverse --list
error: no devices/emulators found                 # 退出码 1
```

注意第二句没有 `adb.exe:` 前缀——同一个工具的两条子命令，报错格式都不统一，所以按前缀做匹配一定会漏；按关键词 `no devices/emulators found` 匹配才稳（`labs/ch24-adb/ch24_extras.py:363` 就是这么做的）。

联调时的自检顺序，三步都过才算通：

1. `adb reverse --list` 里有 `tcp:8080 tcp:8080` 这一行——没有就是没建成功；
2. 电脑上的服务确实在监听 8080——用浏览器或 `curl` 打本机地址；
3. 手机上访问 `127.0.0.1:8080`——前两步都对但这一步不通，多半是 App 连了别的地址。

两个坑：`reverse` 绑定在「当前这次连接」上，拔线、重启 adb 服务、设备重启之后都会消失，必须重做；多设备时每个 serial 各做一次，`reverse --list` 也要带上 `-s` 看，否则看到的是「默认那台」的。

## 5. 本章实操

`labs/ch24-adb/`：

- `probe.py`：`collect()` / `report()` / `quick_check()`
- `demo_probe.py`：接上手机打印真实画像，没接就打印排查顺序
- `test_probe.py`：6 条，其中 1 条标 `device`，只有真机在才会跑
- `ch24_extras.py`：7 个纯函数，把 adb 的文本输出解析成结构，不依赖真机

```bash
.\.venv\Scripts\python.exe labs/ch24-adb/demo_probe.py
.\.venv\Scripts\python.exe labs/ch24-adb/ch24_extras.py
.\.venv\Scripts\python.exe labs/ch24-adb/ch24_extras.py --check
.\.venv\Scripts\python.exe -m pytest labs/ch24-adb -q
```

## 5.1 从 dump 到坐标：XML 变 tap 点

`uiautomator dump` 拿到的是整棵窗口树，`input tap` 要的是两个整数。中间这一步不做，坐标就只能靠猜。

仓库里已经有一层树解析：`labs/_shared/ui_tree.py:191` 的 `parse_dump()` 把 XML 变成带父子指针的 `Node`，`find()` 支持按 text / resource-id / clickable 等条件查，多命中会报错并列出候选（`labs/_shared/ui_tree.py:102`）。`labs/_shared/app.py:32` 就是 `parse_dump(self.device.dump_ui())`——先 dump 再解析，页面对象里不出现 XML。

但「点得准」还需要另一份输出：可点元素的中心点清单。`labs/ch24-adb/ch24_extras.py:290` 的 `parse_dump()` 只保留 `clickable="true"` 且 `enabled="true"` 的节点，按面积从大到小排；`labs/ch24-adb/ch24_extras.py:323` 的 `taps_inside()` 再按有效分辨率筛掉屏幕外的点：

```python
targets = parse_dump(SAMPLE_DUMP_XML)
for target in targets:
    print(target.label, target.short_id, target.area, target.center)
inside, outside = taps_inside(targets, 720, 1560)
```

真实输出：

```text
[可点] root_box id=root_box 面积=2008800 center=(540, 1170)
[可点] 新增 id=add 面积=28800 center=(930, 2180)
[统计] 2 个可点元素（clickable=true 且 enabled=true）
[提醒] 面积最大的是 'root_box'（root_box），点它等于点一大片空白
[按 720x1560 筛] 屏内 1 个，屏外 1 个：['新增']
```

三件事从这段输出里直接读出来：

- 面积最大的可点节点是容器，不是按钮。按「第一个可点节点」点下去，点的是整块空白——所以排序要按面积降序，让这种节点先暴露出来；
- `enabled="false"` 的按钮即使 `clickable="true"` 也要剔掉，点它不会有任何反应；
- dump 是按 1080x2340 采的，按 720x1560 筛之后「新增」跑到屏幕外了。这说明坐标必须和「当前有效分辨率」用同一套，否则 tap 会安静地打偏。

判断标准：每次 tap 之前，日志里能打出 `label + 中心点 + 面积`；点完没反应时，先怀疑「点到容器/点到屏外」，再怀疑「元素没渲染完」。dump 里 `visible-to-user` 一类属性不参与判断时，用中心点是否落在屏幕内兜底，比猜稳。

还有一个兜底：文字节点自己通常不可点，可点的父节点才是目标。`labs/_shared/ui_tree.py:141` 的 `clickable_ancestor()` 就是往上找最近的可点父节点；`tap` 之前先试节点本身，不可点再上溯，比写死坐标可靠。

## 5.2 没有设备时，这批用例在测什么

`labs/ch24-adb` 在没插手机的机器上跑，结果是固定的：

```text
.....s                                                                   [100%]
=========================== short test summary info ===========================
SKIPPED [1] labs\ch24-adb\test_probe.py:96: 没有可用的 Android 设备：没有在线设备：先确认 USB 调试已打开、手机上已点「允许」
5 passed, 1 skipped in 8.36s
```

5 条通过的是逻辑层：`test_probe.py:27` 的 `fake_adb` 夹具用 `monkeypatch` 换掉 `subprocess.run`，喂固定的字符串，验证 `collect()` 收齐字段、失败只进 `errors`、`report()` 的排版、`quick_check()` 在掉线时返回 `False`。这些和有没有手机无关，所以任何机器上都该绿。

1 条跳过的是真机冒烟（`test_probe.py:96` 标了 `@pytest.mark.device`），它挂在 `labs/conftest.py:54` 的 `device` 夹具上：`Device.first_online(timeout=8)` 找不到设备就 `pytest.skip`（`labs/conftest.py:61`），并把原因写进报告。skip 不是通过，它是「这一条没被验证」的记录。

所以不能为了「全绿」删掉这个 skip。删了只有两种结局：要么断言在有设备的机器上才有意义、在 CI 上直接红；要么改成假绿，让「真机没连」这件事从报告里消失。前者挡住提交，后者更糟——它把「没验证」伪装成「验证过」。正确的做法是保留 skip，另用纯函数把逻辑层覆盖满（就是 `ch24_extras.py --check` 干的事）。

判断标准：本地 `5 passed, 1 skipped`；接上手机后同一个命令变成 `6 passed`。数字变化本身就是「真机链路通了」的证据。

## 常见坑

1. **看到 `unauthorized` 就以为设备坏了**
   - 症状：`adb devices` 里设备在，但任何 `shell` 都失败。
   - 原因：手机没确认这台电脑的调试授权，连接是通的，权限没给。
   - 怎么查：点亮屏幕看有没有「允许 USB 调试」弹窗；点允许并勾「一律允许」。别急着重装驱动。

2. **截图拿到的字节不是 PNG**
   - 症状：文件生成了，打不开或只显示上半截。
   - 原因：用了 `adb shell screencap -p` 而非 `exec-out`，字节经过 PTY，`\n` 被改写成 `\r\n`，PNG 结构被破坏。
   - 怎么查：看文件头是不是 `\x89PNG`；封装在 `labs/_shared/adb.py:168` 已经判了，报「截图不是 PNG」就是这一类。

3. **`wm size` 只读了 Physical**
   - 症状：坐标整体偏移，或点到了相邻控件。
   - 原因：开发者选项里改过分辨率/密度，实际渲染按 Override 走。
   - 怎么查：`adb shell wm size` 看有没有 `Override size`；有就按它算（`labs/_shared/adb.py:150` 的正则就是 Override 优先）。

4. **多设备时命令直接失败**
   - 症状：`error: more than one device/emulator`，一台都没执行。
   - 原因：没带 `-s serial`（或 `ANDROID_SERIAL`），adb 不知道该发给谁，直接退出而不是随便挑一台。
   - 怎么查：`adb devices -l` 拿 serial，所有命令补 `-s`；封装里 `Device(serial=...)` 一次绑定，后面自动带。

5. **`input text` 发出去的文字少了一半**
   - 症状：输入框里只有第一个词，或干脆是乱码。
   - 原因：空格在设备侧被当成参数分隔符；中文过不了 shell 解码。
   - 怎么查：空格用 `%s`（`labs/_shared/adb.py:191`）；中文改用输入法或 base64 转发，别指望 `input text`。

6. **dump 出来的是上一屏**
   - 症状：XML 里的界面和眼前看到的不一致，点击全落空。
   - 原因：`uiautomator dump` 在界面动画没停时会失败或拿到旧文件，而 `/sdcard/window_dump.xml` 是覆盖写，读到的可能是上一次的。
   - 怎么查：先看 dump 命令自己的输出，`ERROR: could not get idle state.` 就是没等到 idle；等界面稳定后重 dump，或把「dump 成功」当作前置断言。

7. **`reverse` 昨天还好，今天不通了**
   - 症状：手机访问 `127.0.0.1:8080` 连接被拒。
   - 原因：`reverse` 绑在当前连接上，拔线、重启 adb、设备重启都会清掉。
   - 怎么查：`adb reverse --list` 看还有没有那一行；没有就重建。多设备时每个 serial 各建一次。

## 自测

1. `adb devices -l` 的 `-l` 多给了什么？为什么脚本不能拿 `split()[1]` 直接当状态？
2. `device`、`unauthorized`、`offline` 三种状态，各自下一步做什么？
3. 为什么 `-s` 必须放在子命令前面？封装里哪一行保证了这件事？
4. 截图为什么用 `exec-out`？封装里怎么判断拿到的字节没坏？
5. `wm size` 同时有 `Physical` 与 `Override` 时为什么用后者？密度也是同样的规则吗？
6. `input text hello world` 会发生什么？封装怎么处理空格？中文为什么不行？
7. dump 出来的 XML 里，为什么要筛 `clickable=true` 且 `enabled=true`？
8. 画像采集时某一项失败，为什么要记进 `errors` 而不是抛异常？
9. 没有真机时 `pytest labs/ch24-adb` 显示 `5 passed, 1 skipped`，这个结果能说明什么、不能说明什么？

## 附：自测答案

1. `-l` 追加 `product:` / `model:` / `device:` / `transport_id:` 这些键值对，用来区分同型号设备、拿型号名。不能按下标取状态，是因为 adb 会先打印 `* daemon started successfully *` 这类提示行，Linux 权限不足时状态又是一整句 `no permissions (...)`，按下标取只会拿到 `*` 或 `no`。
2. `device` 直接跑；`unauthorized` 点亮屏幕点「允许 USB 调试」；`offline` 重插线，不行就 `adb kill-server` 后重来。三者都别急着重装驱动。
3. 因为 `-s` 是 adb 的全局参数，必须排在子命令前；写成 `adb shell -s S1 wm size` 会被当成在设备上执行 `-s`。`labs/_shared/adb.py:64` 的 `_base()` 把 `[adb, "-s", serial]` 拼在开头，`run()` 再往后接参数，顺序只在一个地方决定。
4. `shell` 会经过 PTY，`\n` 被改写成 `\r\n`，PNG 二进制被破坏；`exec-out` 是原始字节流。封装在 `labs/_shared/adb.py:168` 判断开头是不是 `\x89PNG`，不是就抛 `AdbError`。
5. App 渲染用的是 Override 后的逻辑分辨率，坐标换算必须跟它一致，否则点击位置偏移。密度同理：`labs/_shared/adb.py:157` 也是 Override 优先，dp→px 的换算基数错了，控件尺寸会整体差一档。
6. 设备侧只收到 `hello`，`world` 被当成另一个参数。封装把空格换成 `%s`（`labs/_shared/adb.py:191`）。中文不行是因为 `input text` 到设备上还要过一遍 shell 解码，非 ASCII 的结果不是原字，只能走输入法或 base64。
7. 因为 dump 里大部分节点是纯文本或容器，真正能接收 tap 的是少数；不筛就会点到不可点节点，表现为「命令成功、界面没动」。`enabled=false` 的控件即使 clickable 也不响应，同样要剔掉。
8. 六项是六次独立的 adb 往返，真机上常见「大部分能用、个别抽风」。整体 try 会让第一项失败吞掉后面全部结果，报告只剩一句「设备异常」；逐项 try 能保留其余真实值，并在 `errors` 里写清哪一项、什么原因。
9. 能说明逻辑层被覆盖：5 条用假 adb 验证解析、容错、报告排版、掉线判定，任何机器都该绿。不能说明真机链路通过——那 1 条被 skip 了，`skip` 是「未验证」，不是「通过」。接上手机后应变成 `6 passed`，数字变化才是真机可用的证据。

## 学生常问

**Q：为什么不用 Appium？**

A：这一阶段的目标是理解「设备是怎么被驱动的」。adb 是底座，Appium 在它上面又叠了一层服务与协议；先把 dump、input、screencap 用熟，换任何框架都能对上号。等需要跨平台控件查找（XCUITest、Windows）时再上 Appium 更划算。

**Q：真机忽然连不上，怎么快速判断是环境还是用例的问题？**

A：先跑 `demo_probe.py`。它能出型号就是环境好的，问题在用例；它报 `adb devices` 为空就是环境问题。这个脚本就是给自己留的「第一层排除法」（`labs/ch24-adb/demo_probe.py:20`）。再加一步：`adb devices -l` 看状态词，`unauthorized` 和 `offline` 的处理完全不同。

**Q：无线调试为什么扫不到 5555？**

A：Android 11 起无线调试要先 `adb pair <ip>:<port> <code>` 配对，配对用的端口每次随机，不是 5555。5555 是老的 `adb tcpip 5555` 方式，需要先插线开一次。

**Q：extras 为什么不直接调 adb，非要自己造样例字符串？**

A：因为要测的是「文本到结构」这一段，不是「手机在不在」。样例字符串是固定的，断言可以精确到某个字段；真机输出随型号、系统版本、当前界面变，拿它做断言等于每换一台机器改一次测试。真正的设备层交给 `test_probe.py:96` 那条带 `device` 标记的冒烟，两边分工。

**Q：adb 版本不一致会怎样？**

A：客户端会尝试启动与自身版本匹配的 server；本机同时装了两份 platform-tools 时，容易出现「刚连上又掉」。排查时先 `adb version` 确认用的是哪一份，再 `adb kill-server` 让当前客户端重新拉起 server，别在两份之间来回切。

## 面试题

**Q：怎么保证设备自动化的稳定性？**

A：三层：连接层（在线检测 + 掉线重连）、操作层（等待代替 sleep、定位带兜底）、证据层（失败截图 + logcat）。缺任何一层，失败都会变成「不知道发生了什么」。

**Q：多设备并发时要注意什么？**

A：serial 必须显式绑定；端口反代每个设备各做一次；截图与日志目录按 serial 分；不要共用同一个后端端口，除非你能接受互相干扰。

**Q：为什么要把「设备画像」单独做一层？**

A：它把不稳定因素（连接、分辨率、系统版本）从用例里剥离出来。用例失败时先看画像是否正常，能快速区分「环境不对」和「断言不对」。

**Q：没有真机的 CI 上，APP 用例怎么保证不是白跑？**

A：把可测的部分抽成纯函数：命令构造、`devices` 解析、`wm size` 解析、dump 的 XML 解析、报错归因，全部用样例字符串覆盖，任何机器上都跑；真机相关的只留一条冒烟，用 `device` 标记 + skip 显式记录「这次没验证」。这样 CI 绿代表逻辑没坏，真机绿代表链路通了，两种绿的含义不混。

## 延伸知识

- `adb shell settings get global device_provisioned`：判断设备是否已过开机向导。
- `adb shell dumpsys window | grep mCurrentFocus`：不用 dump 也能知道前台是哪个界面；Windows 上把 `grep` 换成 `Select-String`。
- `adb exec-out screencap -p > shot.png`：命令行直接存图，排查问题时最快。
- `adb shell getprop ro.build.version.sdk`：按 API 号而不是版本号写兼容分支更稳。
- `labs/_shared/adb.py:126` 的 `wait_ready()` 用 `getprop sys.boot_completed == "1"` 判断开机完成，比 `sleep 10` 稳：慢机器不会误判，快机器不用干等。
- `labs/_shared/ui_tree.py:102` 的 `find()` 在多命中时抛错并列出候选（label 加 bounds），比「取第一个」安全——定位歧义在写用例时就暴露，而不是等到线上点错。
