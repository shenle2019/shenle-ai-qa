# 第 26 章 · 页面对象与页面栈

上一章能点到控件，但用例里全是「找 id → 点 → 等文字」。这一章把「一个界面会做什么」收进类，用例只写业务动作。

## 1. 页面类的三条约定

| 约定 | 具体做法 | 为什么 |
| --- | --- | --- |
| 定位只出现在类里 | 用例不写 `et_username` | 界面改了只改一处 |
| 动作返回下一个页面 | `open_login()` 返回 `LoginPage` | 调用链读起来像用户操作 |
| 断言只留「可观察结果」 | `result_text()` 返回文字，断言在用例里 | 页面类不替业务做判断 |

## 2. 一个最小的页面类

```python
class LoginDemoPage:
    PACKAGE = "com.shenjiahang.logindemo"
    USERNAME = "et_username"

    def __init__(self, app):
        self.app = app

    def open(self):
        self.app.start(self.PACKAGE)
        self.app.wait_text("登录联调 Demo")
        return self

    def tap_correct(self):
        self.app.tap(text_contains="登录（正确密码）")
        return self

    def result_text(self):
        return self.app.text_of(class_name="TextView", text_contains="code")
```

三个细节：`open()` 返回 `self` 让调用链不断；`tap_correct()` 只负责点，不判断结果；`result_text()` 只取文字，由用例决定「等于 100 才算过」。

上面这段是**示意**，不是仓库里的真代码。真代码在 `labs/ch26-page-object/login_page.py:17`：类里有三个常量（`PACKAGE` / `ACTIVITY` / `TITLE`，`login_page.py:10-12`），`open()` 是「force-stop → start → 等标题」三步（`login_page.py:23-27`），而不是 `app.start(self.PACKAGE)` 一行。

本章反复引用的文件都在这两句里：`labs/ch26-page-object/login_page.py`、`labs/ch26-page-object/test_login_page.py`、本章新增的 `labs/ch26-page-object/ch26_extras.py`，以及共享层 `labs/_shared/app.py`、`labs/_shared/adb.py`、`labs/_shared/ui_tree.py`、导航函数所在的 `labs/ch27-gestures/gestures.py`。后文为了句子短，只写「文件名:行号」，目录按这一句对。

## 为什么一 · `open()` 要先 force-stop 再等首屏

`labs/ch26-page-object/login_page.py:23-27` 原文：

```python
    def open(self, *, timeout: float = 15) -> "LoginDemoPage":
        """冷启动到登录页；返回 self 方便链式调用。"""
        self.app.device.force_stop(PACKAGE)
        self.app.device.start(PACKAGE, ACTIVITY)
        self.app.wait_text(TITLE, timeout=timeout)
        return self
```

**动机。** 上一条用例跑完，App 可能停在任意界面：结果页、半开的弹窗、别的 Activity。如果 `open()` 只发一条 `start`，你无法确定栈里还剩几层——`am start` 对一个已经在任务里的 Activity，常见结果是把它提到前台，而不是重新创建。于是「用例单独跑能过、整批跑就挂」变成常态，而且挂的位置每次都不同。

**代码。** 假设备里同样的三步，`ch26_extras.py:259-264`：

```python
    def open(self) -> "NotesListPage":
        """冷启动：先 force_stop 清栈，再 start。这是「保证从首屏开始」唯一可靠的写法。"""
        self.device.force_stop(PACKAGE)
        self.device.start(self.ACTIVITY)
        self.wait_loaded()
        return self
```

顺序是死的：先清、再进、再等。第三步不能省：`start` 是异步的，界面起来之前的一切操作都在赌。

**真实输出**（`ch26_extras.py` 演示 1 第一行，栈里只有一层）：

```text
[open]        NotesListPage  栈：[ListActivity]
```

三层栈上再调一次 `open()`，栈被清回一层——这条在 `check()` 里是断言，不是打印（`labs/ch26-page-object/ch26_extras.py:509`）：

```text
assert device2.stack == ["ListActivity"], "open() 里的 force_stop 必须把栈清掉"
```

**判断标准。** 打开之后必须满足两条：`len(栈) == 1`，且 `current_activity()` 等于首屏 Activity。两条都成立，才谈得上「用例的起点是确定的」。

**代价也要说清。** force-stop 是冷启动，比「按返回键退到首屏」慢，而且内存里的登录态会一起没掉（`常见坑` 第 4 条就是这件事）。真机上 `am force-stop` 会把任务栈一起收掉——这条是 Android 的行为，本机没有真机可验，实际依赖它之前先跑一遍 `pytest labs/ch26-page-object -q` 的 device 用例确认。

## 3. 页面栈：从哪来回哪去

真实用例常常「列表 → 详情 → 返回列表」。页面类提供 `back_to_list()` 这类方法，内部用 `press_back()` + `wait_text()`，用例就不必关心是返回键还是左上角箭头。

`current_activity()` 用来确认「我现在到底在哪个界面」。它比找控件更可靠：控件可能同名，Activity 不会。

## 为什么二 · 返回键必须由「当前页」负责

仓库里把返回键真正发出去的代码只有两行：`labs/ch27-gestures/gestures.py:28`（`shell input keyevent KEYCODE_BACK`）和 `:32`（`device.keyevent("KEYCODE_BACK")`），都在 `labs/ch27-gestures/gestures.py:26-36` 这两个函数里：

```python
def hide_keyboard(app: App) -> None:
    """输入完收起键盘，否则下面的按钮可能被键盘挡住点不到。"""
    app.device.shell("input", "keyevent", "KEYCODE_BACK")


def press_back(app: App) -> None:
    """按系统返回键。"""
    app.device.keyevent("KEYCODE_BACK")
```

**动机。** 这个函数只做一件事：发键。它不知道你在哪一页，也不知道按完该到哪。用例直接调它会带来两个问题：一是每一处调用都得自己记住「现在几层、按一次退到哪」；二是按多或按少一次不会当场报错，错误推迟到下一步（演示 5 会把这件事演一遍）。

三种写法摆在一起看：

| 谁按返回 | 好处 | 坏处 |
| --- | --- | --- |
| 用例里直接 `press_back(app)` | 零封装，一行就能退 | 每处都要知道栈深；按错不报错 |
| 页面类 `back()` 返回 `None` | 按键被封装了 | 调用方还得自己 `wait_text` 猜到了哪页 |
| 页面类 `back()` 返回父页面对象 | 到哪页由声明决定，调用链能继续 | 要求每个页面有唯一父页面 |

选第三种。「从哪来回哪去」是 APP 的常态，父页面正好可以写成类属性：`NoteDetailPage.PARENT = NotesListPage`（`ch26_extras.py:279`）。`back()` 自己不需要知道任何页面的名字：

```python
    def back(self, action: str = "back") -> "Page":
        self.require_top(action)
        if self.PARENT is None:
            raise PageError(f"{self.name} 是栈底页面：back() 会退出 App，要回首屏请重新 open()")
        self.device.press_back()
        return self.PARENT(self.app).wait_loaded()
```

（`labs/ch26-page-object/ch26_extras.py:244-253`，`action` 参数只为了报错时说清是哪次调用。）

**真实输出**（演示 2）：

```text
页面              ACTIVITY          PARENT          栈底?
NotesListPage   ListActivity      （无）             是
NoteDetailPage  DetailActivity    NotesListPage   否
NoteEditPage    EditActivity      NoteDetailPage  否
```

三层时的栈和「返回一次」的结果：

```text
三层时的栈（栈底在下，栈顶在上）：
  0: com.demo.notes/ListActivity
  1: com.demo.notes/DetailActivity
  2: com.demo.notes/EditActivity  <- 栈顶
[返回一次] NoteDetailPage 负责；栈：[ListActivity] > [DetailActivity]
```

注意 `[返回一次]` 那行：真正弹掉编辑页的是 `save()`（`finish`），不是返回键。两种「少一层」的动作在调用记录里是两条不同的记录（`#21 device finish(EditActivity)` 和 `#25 device press_back()`），排查时一眼能分出是「保存后退」还是「取消后退」。

**判断标准。** 三条都能对：
1. 用例文件里 `press_back` 出现 0 次——本章目录实测只有 `ch26_extras.py` 内部用，`labs/ch26-page-object` 下的用例文件一次都没调（`grep -rn press_back labs/ch26-page-object` 可复核）；
2. `back()` 的返回类型是页面对象，不是 `None`；
3. 栈底页面调 `back()` 抛 `PageError`（`ch26_extras.py:250-251`），而不是静默把 App 退到桌面。

**一个容易忽略的细节。** `hide_keyboard()` 用的是同一个 `KEYCODE_BACK`（`gestures.py:26-28`）——键盘弹起时，第一次 BACK 会被输入法消费掉，页面根本没退。所以 `back()` 之前要先确认输入框不聚焦，否则你看到的现象是「按了没反应，再按一次退了两层」。这条是 Android 的输入法行为，本机无真机未验证；但仓库自己的 `hide_keyboard` 就是拿它收键盘的，反过来说明这个键会先被输入法吃掉。

## 4. 页面类不该做的事

- 不读配置文件（那是 runner 的事）；
- 不做数据准备（那是 fixture 的事）；
- 不吞异常（失败要带着界面信息抛出去）；
- 不写日志格式（交给统一封装）。

## 为什么三 · 判断「在栈顶」只信设备，别在对象里记账

`labs/ch26-page-object/login_page.py:71-79` 原文：

```python
    def is_loaded(self) -> bool:
        """登录页是否在前台。返回布尔，用于「可能在也可能不在」的分支。"""
        try:
            self.app.find(text=TITLE)
            return True
        except LookupError:
            return False

    def current_activity(self) -> str:
        return self.app.current_activity()
```

**动机。** 「我在不在这一页」有两种判断法：等一段文字、问一次 Activity。它们在两种情况下正好互相失效：同一个 Activity 里界面变了（文字法失效），不同页面用了同一段文案（文字法也会假阳）。自己再记一个 `self.depth` 是最差的一种——它的真值在系统里，你记的那份迟早漂移。

**代码。** 假设备里三页共用标题「记事本」（`ch26_extras.py:53`），`wait_title()` 因此每页都能通过；真正把关的是 `require_top()`：

```python
    def require_top(self, action: str = "操作") -> "Page":
        actual = self.app.current_activity()
        if actual != self.activity:
            raise NotOnTop(
                f"{self.name}.{action}() 不在栈顶：要求 {self.activity}，"
                f"实际 {actual or '（空栈）'}；当前栈：{self.device.snapshot()}。"
                f"先回到 {self.name} 再操作。"
            )
        return self
```

（`labs/ch26-page-object/ch26_extras.py:223-231`。）

**真实输出**（演示 4）——`wait_title` 通过了，栈顶却是编辑页：

```text
[wait_title]        通过（当前界面：['记事本', '第 3 条', '保存']）
[current_activity]  com.demo.notes/EditActivity
[判断] 标题等在编辑页也命中；栈顶是 EditActivity，不是 ListActivity。
[require_top]       NotOnTop: NotesListPage.open_note() 不在栈顶：要求 com.demo.notes/ListActivity，实际 com.demo.notes/EditActivity；当前栈：[ListActivity] > [DetailActivity] > [EditActivity]。先回到 NotesListPage 再操作。
```

**判断标准。** 按问题分层，别混用：

| 你想知道 | 用哪个 | 出处 |
| --- | --- | --- |
| 在不在某一页 | `current_activity()` / `require_top()` | `login_page.py:78-79`、`ch26_extras.py:223` |
| 这一页走到了哪一步 | `wait_result(keyword)` | `login_page.py:64-69` |
| 页面上有没有某个元素 | `app.find` / `app.maybe` | `app.py:38`、`app.py:41-45` |
| 可能在也可能不在的分支 | `is_loaded()` | `login_page.py:71-76` |

最后一行要留个心眼：`is_loaded()` 只捕 `LookupError`，而 dump 失败抛的是 `AppError`（`app.py:27-36`）。dump 抖一下，`is_loaded()` 不会返回 `False`，它会直接把 `AppError` 冒出去——演示 6 的坑 2 就是这件事。

**还有一个更细的坑：Activity 变了不代表页面状态变了。** 登录页从打开到点完登录，`current_activity()` 一直是 `com.shenjiahang.logindemo.LoginActivity`（`login_page.py:11` 那个常量），变的只是结果区。所以「在哪一页」和「到哪一步」必须分开判断，这也是 `wait_result()` 单独存在的原因。

## 5. 本章实操

`labs/ch26-page-object/login_page.py`：`open` / `tap_correct` / `tap_wrong` / `tap_photo` / `set_credentials` / `result_text` / `wait_result` / `is_loaded` / `current_activity`。

```bash
.\.venv\Scripts\python.exe -m pytest labs/ch26-page-object -q
```

真机上三条断言：正确密码结果含 `"code": 100`、错误密码含 `"code": 101`、加载图片后出现宽高均大于 100 的 `ImageView`。

## 补充实操 · 用假设备跑一遍页面栈

真机上想看见「栈里多了一层」很难：你得先让 App 跳到一个中间页，再想办法把现场留住。本章补了一个离线实验，把设备换成记录器——每次调用 append 进 list，Activity 栈用一个普通 list 模拟，`start` 入栈、`press_back` / `finish` 出栈、`force_stop` 清空。

`labs/ch26-page-object/ch26_extras.py` 的结构：

| 部分 | 位置 | 作用 |
| --- | --- | --- |
| `Call` | `ch26_extras.py:64` | 一条调用记录：序号、谁调的、方法、参数 |
| `FakeDevice` | `ch26_extras.py:80` | 维护栈、按栈顶返回界面文字、记下每次调用 |
| `FakeApp` | `ch26_extras.py:156` | 页面类看到的 app：`wait_text` / `tap_text` / `current_activity` |
| `PageError` / `NotOnTop` | `ch26_extras.py:185` / `:189` | 页面类自己的错误类型 |
| `Page` | `ch26_extras.py:197` | `require_top` / `wait_title` / `wait_loaded` / `back` |
| 三个页面类 | `ch26_extras.py:256` / `:277` / `:292` | 列表 / 详情 / 编辑，各自声明 `PARENT` |
| 七段演示 | `ch26_extras.py:315` 起 | 每段返回 bool，`main()` 汇总成「自检 N/7」 |
| `check()` | `ch26_extras.py:463` | `--check` 用，只断言不打印 |

跑法两条：

```bash
.\.venv\Scripts\python.exe labs\ch26-page-object\ch26_extras.py
.\.venv\Scripts\python.exe labs\ch26-page-object\ch26_extras.py --check
```

第二条只输出一行：`ch26_extras 自检通过：7 段演示、0 个真机依赖`。

### 演示 1：进入 → 操作 → 返回

```text
[open]        NotesListPage  栈：[ListActivity]
[open_note]   NoteDetailPage 栈：[ListActivity] > [DetailActivity]
[tap_edit]    NoteEditPage   栈：[ListActivity] > [DetailActivity] > [EditActivity]
[save]        NoteDetailPage 栈：[ListActivity] > [DetailActivity]
[back_to_list] NotesListPage 栈：[ListActivity]
[核对] 返回对象=NotesListPage；current_activity=com.demo.notes/ListActivity；列表=['第 1 条', '第 2 条', '第 3 条']
```

最后一行是「返回对象」和「设备说的事实」对齐的样子：对象是 `NotesListPage`，`current_activity()` 也是 `ListActivity`。两者不一致就是演示 5 的静默错页。

### 演示 2：谁负责返回

上面「为什么二」里贴的两段输出就是这一段。补一句：`PARENT` 是类属性而不是构造参数，好处是「页面之间的关系」写在类定义里，扫一眼文件就知道谁接谁；坏处是一个页面只能有一个父页面，遇到「详情能从列表进也能从搜索进」就得拆成两个页面类，或者让 `back()` 接受一个显式目标。

### 演示 3：不在栈顶就操作

```text
[场景 a] 手里还留着列表页对象，直接让它开详情：
  NotOnTop: NotesListPage.open_note() 不在栈顶：要求 com.demo.notes/ListActivity，实际 com.demo.notes/EditActivity；当前栈：[ListActivity] > [DetailActivity] > [EditActivity]。先回到 NotesListPage 再操作。
[场景 b] 在编辑页上，让详情页回列表：
  NotOnTop: NoteDetailPage.back_to_list() 不在栈顶：要求 com.demo.notes/DetailActivity，实际 com.demo.notes/EditActivity；当前栈：[ListActivity] > [DetailActivity] > [EditActivity]。先回到 NoteDetailPage 再操作。
[栈没动] [ListActivity] > [DetailActivity] > [EditActivity]
```

两条消息都把「要求哪页、实际哪页、完整栈、该回哪」写全了。没有这四项，日志里只剩一句「点不到」，得重跑一遍才能定位。注意 `[栈没动]`：校验失败时不发任何导航动作，所以现场还在。

### 演示 4：用文字判断页面，会假阳

输出在「为什么三」。一句话总结：不是文案会变，而是同一段文案会出现在多个页面——三个页面共用标题时，`wait_text` 证明的只是「App 起来了」。

### 演示 5：不带守卫的返回

```text
[back_to_list] 返回 NotesListPage；栈：[ListActivity] > [DetailActivity]；栈顶=com.demo.notes/DetailActivity
[wait_title]   通过：['记事本', '第 3 条', '编辑']
[判定] 对象说是列表页，Activity 说还在详情页——静默错页。
[下一步] NotOnTop: NotesListPage.open_note() 不在栈顶：要求 com.demo.notes/ListActivity，实际 com.demo.notes/DetailActivity；当前栈：[ListActivity] > [DetailActivity]。先回到 NotesListPage 再操作。
```

`back_to_list()` 不看栈顶，`press_back` 弹掉的是编辑页；返回的对象却说自己是列表页，`wait_title` 也通过。错误直到下一次 `open_note` 才炸，离现场已经隔了一步。**这就是「返回要由当前页负责」的全部理由**：只有当前页知道自己在第几层。

### 演示 6：两个真代码的坑，离线就能复现

```text
[login ACTIVITY] com.shenjiahang.logindemo.LoginActivity
[坑 1] AttributeError: 'NoDeviceApp' object has no attribute 'device'
[坑 2] AppError: 取窗口树失败：device offline
```

坑 1：页面类假定 `app` 有 `device`，`open()` 第一行就是 `self.app.device.force_stop(PACKAGE)`（`login_page.py:24`）。只实现 `wait_text` 的假 app 跑得通 `test_login_page.py` 里的用例（因为那些用例只调 `tap_text` / `find`），一调 `open()` 立刻炸。

坑 2：`is_loaded()` 只捕 `LookupError`（`login_page.py:75`），dump 失败抛的是 `AppError`（`app.py:36`）。两种错误不是一条链，`is_loaded()` 于是变成「本想说 False，结果抛异常」。

### 演示 7：全量调用记录

```text
  #01 device force_stop(com.demo.notes)
  #02 device start(ListActivity)
  #03 app    wait_text('记事本')
  #04 device current_activity()
  #05 device current_activity()
  ...
  #25 device press_back()
  #26 app    wait_text('记事本')
  #27 device current_activity()
[统计] 共 27 次调用：current_activity 9，wait_text 5，start 3，tap_text 3，tap 3，force_stop 1，set_note 1，finish 1，press_back 1
```

中间 19 行略掉了，跑一次就有全量。统计行值得多看一眼：27 次调用里 9 次是 `current_activity`，也就是「判断栈顶」占了三分之一——它不是免费的，真机上每条都是一次窗口焦点读取（`labs/_shared/adb.py:219-237`）。所以校验要放在「跨页」的位置（进入、返回、跳转），页内连续操作一次覆盖就够了。

### 判断标准

- 页面类里 `press_back` 只出现在 `Page.back()` 一处；
- `back()` 返回页面对象，不是 `None`；
- 七段演示全部返回 `True`（`自检 7/7 通过`），`--check` 退出码 0；
- 假设备上的格式与真代码一致：`current_activity()` 是 `包名/Activity`（`login_page.py:11` + `adb.py:219-237`），`open()` 是 force-stop → start → 等标题。

### 这个假设备没覆盖什么

说清楚边界，免得把模型当成 App 的行为：

- **键盘与返回键的争夺**：真机上键盘弹起时第一次 BACK 被输入法吃掉，模型里 `press_back` 一定弹层；
- **Activity 复用与弹层**：同一 Activity 上的弹窗、底部抽屉，模型里没有；真机上它们不改 Activity，`require_top()` 会判「还在这一页」；
- **冷启动的真实耗时和初始化失败**：模型里 `start` 必定成功。

所以这个文件证明的是**页面类的结构**（谁负责、怎么判断、错了抛什么），App 的行为还得靠 `pytest labs/ch26-page-object -q`。本机没有真机，那三条 device 用例会被 `conftest.py:53-62` 的 `device` 夹具 skip 掉——实测 `4 passed, 3 skipped`。

## 常见坑

1. **页面类里塞断言**：一旦断言写进页面类，换一个业务场景就得改页面类，复用性没了。
2. **`open()` 不等首屏**：直接点按钮时界面还没起来，随机失败。`open()` 里要有一次 `wait_text`。
3. **方法名写成 `click_login_button_1`**：名字要描述业务意图（`tap_correct`），不要描述控件。
4. **登录态没处理**：每次 `force-stop` 后都是未登录，页面类要么自己处理，要么明确「调用前需要已登录」。
5. **用例里直接发 `press_back`**：症状是用例偶发失败，失败点在下一次找控件；原因是没人对「按完在哪一页」负责，按多按少都合法。怎么查：`grep -rn press_back` 看调用点是否都在页面类里，返回后立刻打印 `current_activity()`。
6. **假 App 只实现了被用到的方法**：`RecordingApp`（`test_login_page.py:22-60`）没有 `device` 属性，它跑得通用例只因为那些用例没调 `open()`；一调 `LoginDemoPage(假app).open()` 就是 `AttributeError`（演示 6）。怎么查：给假 app 补 `device`，或者干脆用 `ch26_extras.py` 里的 `FakeDevice`。
7. **`is_loaded()` 当守卫用**：dump 抖动时它抛 `AppError` 而不是返回 `False`（`login_page.py:75` 只捕 `LookupError`，`app.py:36` 抛的是 `AppError`）。怎么查：把 dump 换成必失败的假设备跑一次（`labs/ch26-page-object/ch26_extras.py:416` 的演示 6 坑 2）。
8. **拿标题判断「到了哪一页」**：标题常常每页都有（本章假设备三页共用「记事本」），`wait_text` 永远通过。怎么查：把 `wait_text` 换成 `require_top()`，或同时打印 `current_activity()` 对照（演示 4）。

## 自测

1. 为什么 `open()` 要返回 `self`？
2. 页面类里能不能写 `assert "100" in self.result_text()`？
3. `current_activity()` 相比「找某个控件」好在哪？
4. 一个页面有 40 个控件，全写成 property 好吗？
5. `open()` 里为什么先 `force_stop` 再 `start`？只 `start` 会怎样？
6. `back()` 除了按返回键，还该做哪两件事？返回 `None` 有什么问题？
7. 页面 A 的方法在页面 B 上被调用，你希望抛什么错？为什么不是 `AppError`？
8. 三个页面共用同一个标题，`wait_title()` 还能判断「到了哪一页」吗？
9. `is_loaded()` 和 `require_top()` 各适合什么场景，能不能互相替代？
10. 一条链路 27 次调用里有 9 次是 `current_activity`，这代价值不值？

## 附：自测答案

1. 为了链式调用，让用例一行写完「打开 → 点 → 读结果」，读起来就是业务动作。
2. 不建议。断言属于用例，页面类只提供「可观察的结果」；写死断言会让这个页面类只能服务一个场景。
3. Activity 是系统层的唯一标识，不受控件文案变化影响；控件可能重名或延迟加载。
4. 不好。只封装用例真正会用的少数控件，其余留在方法内部，避免页面类变成「控件字典」。
5. 只 `start` 不能保证栈里只有首屏：对已经在任务里的 Activity，`am start` 常见结果是提到前台，栈深取决于上一条用例停在哪。force-stop 把进程和任务一起收掉，`open()` 之后的栈深才是确定的 1 层。代价是冷启动慢、内存里的登录态丢。参照 `login_page.py:23-27`。
6. 还要：确认自己在栈顶（否则按下去弹的是别人的页）、返回父页面对象（否则调用方还得自己猜到了哪页并再等一次）。返回 `None` 的问题是「按了」和「到了」之间没有断言点，错页会静默传给下一步（演示 5 实测：对象说列表页，栈顶是详情页，`wait_title` 还通过）。
7. 抛 `NotOnTop`（`PageError` 的子类）。`AppError` 的含义是「界面上找不到 / 等不到东西」，排查方向是控件、等待、dump；`NotOnTop` 的含义是「页面对象被用在了错误的界面」，排查方向是调用顺序和返回链。混成一个异常，日志里就看不出该改哪边。
8. 不能。演示 4 实测：`wait_title` 通过时当前界面是 `['记事本', '第 3 条', '保存']`，栈顶是 `EditActivity`。标题只能证明「App 起来了」，证明不了「在第几层」，要判断页得用 `current_activity()`。
9. `is_loaded()` 适合「可能在也可能不在」的分支（首次启动的引导页、弹窗），返回布尔不抛错；`require_top()` 适合「这一步必须在这一页」的前置条件，不在就立刻失败。不能互相替代：前者只找文字，文字可能每页都有；后者只看 Activity，看不出页内状态。
10. 值一半。跨页的位置（进入、返回、跳转）必须校验，因为错页的代价是后续一串假通过；页内连续点击不用每次校验，进入这一页时校验一次即可。9 次里只要有一次挡住静默错页就回本了，但别把它加在循环体里。

## 学生常问

**Q：页面类要不要按屏幕拆？**

A：按「用户能感知到的界面」拆。同一个 Activity 里的不同弹层，如果行为差异大，可以拆成两个类，互相 `open()`。

**Q：PO 和 Screenplay 的区别？**

A：PO 把「界面」当对象，Screenplay 把「用户任务」当对象（Actor 执行 Task）。小型项目 PO 够用，大型项目 Screenplay 更好扩展。

**Q：页面类怎么处理加载中状态？**

A：`wait_result()` 这类方法里轮询「结果区出现」，而不是在构造函数里等；加载是动作的一部分，不是对象的状态。

## 面试题

**Q：PO 模式解决了什么问题？**

A：把「界面结构」和「业务用例」解耦。界面改动只影响页面类，用例表达的是业务意图，可读性和可维护性都提升。

**Q：怎么保证页面类不腐化？**

A：三条纪律：定位只在类里、动作返回下一页、断言不进页面类。再配合「用例里不出现 id」这条检查，腐化会立刻暴露。

**Q：页面类和 fixture 的边界在哪？**

A：fixture 负责「准备好一个可用的世界」（设备、后端、登录态），页面类负责「在这个世界里操作界面」。两者都不该替对方做事。

## 延伸知识

- 页面类可以有 `is_loaded()`，返回布尔而不是抛错，用于「可能在也可能不在」的场景。
- 多页面共享的导航（返回、首页、抽屉）放 `BasePage`。
- 页面类里避免 `time.sleep`，统一用 `app.wait_*`。
- 给页面类写一个「真实 dump 校验」的单测：断言类里用到的 id 都存在于 dump 中，能提前发现改版。

### 四处可以直接指到代码的取舍

- **`current_activity()` 的格式**：`labs/_shared/adb.py:219-237` 先读 `mCurrentFocus`，读不到退 `mFocusedApp`，再把 `.Activity` 补成 `包名/Activity`；所以页面类里和它比的是 `f"{PACKAGE}.{ACTIVITY}"`（`login_page.py:11`），不是裸类名。
- **重试是 `tree()` 的事，不是 `is_loaded()` 的事**：`labs/_shared/app.py:27-36` 重试 `dump_retries=3` 次后抛 `AppError`；`is_loaded()` 捕的是 `LookupError`。想把两者接上，只能改 `is_loaded()`，而这一章不改 labs 文件，所以只记录这个缺口。
- **`tap` 用整除算中心**：`app.py:96-100` 取 `node.center`，`labs/_shared/ui_tree.py:41-42` 的 `center` 是 `(x1 + x2) // 2` 和 `(y1 + y2) // 2`，不是 `/ 2`。整数坐标不会出现 `.5`，所以弹窗边缘一个像素的偏差不会把点打到框外。
- **`foreground_package()` 用的是同一套判断**：`labs/ch27-gestures/gestures.py:54-56` 直接 `current_activity().split("/", 1)[0]`。要判断「现在是不是我的 App」，用它，不要用「首页文字在不在」。
