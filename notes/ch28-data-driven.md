# 第 28 章 · 数据驱动与多用例

一条用例用三个账号跑，不该复制三份；一条挂了，不该拖垮后面九条。

## 1. 用例写成数据

```yaml
- id: login-correct
  title: 正确账号密码能登录成功
  action: login
  params: {username: justin, password: "123"}
  expect: {text_contains: '"code": 100'}
```

四个字段就够了：`id`（唯一、用于按条筛选与失败定位）、`title`（报告里给人看）、`action`（对应一个函数）、`params` + `expect`（输入与预期）。

### 1.1 为什么 ch28 的 `expect` 是一个字符串

先把本章真正加载的那份数据摘出来（`labs/ch28-data-driven/cases.yaml:1`）：

```yaml
cases:
  - id: login-correct
    title: 正确账号密码能登录成功
    action: login_ok
    expect: "登录成功"
  - id: login-wrong
    title: 错误密码被服务端拒绝
    action: login_bad
    expect: "用户名或密码错误"
  - id: load-photo
    title: 网络图片能下载并渲染
    action: photo
    expect: "ImageView"
```

**动机**：上面 §1 的示例给的是 `expect: {text_contains: ...}`，一个字典；本章的 `cases.yaml` 给的是 `"登录成功"`，一个字符串。这不是笔误。APP 阶段的「实际值」不是 HTTP 响应体，而是一棵 UI 树——你能稳定拿到的证据是「界面上出现了哪句话」，没有稳定的字段名可以断言。字典在这里只会多一层包装：`{"text_contains": "登录成功"}` 除了让加载器多写一个分支，什么也没换来。

**代码**：判定只有两行（`labs/ch28-data-driven/app_runner.py:96`）：

```python
    ok = case.expect in actual
    return Result(case.id, case.title, ok, "" if ok else f"期望包含 {case.expect!r}，实际 {actual[:80]!r}")
```

`actual` 是 handler 返回的「界面文字」：`login_ok` 返回 `page.wait_result(...)` 的节点文本（`labs/ch28-data-driven/app_runner.py:71`），`photo` 返回 `class_name` 拼上 `bounds.width x bounds.height` 的串（`labs/ch28-data-driven/app_runner.py:80`），替身值是 `ImageView 1080x1920`，真机上是节点实际尺寸。`in` 就是全部断言逻辑。

**真实输出**：把首屏文案换成「首页」，用真实的 `run_case` 跑（`labs/ch28-data-driven/ch28_extras.py:278` 第 7 段）：

```
  首屏换成「首页」: ok=False detail="期望包含 '登录联调 Demo'，实际 '首页'"
  expect='登录' 对 '登录成功' -> ok=True（第 5 段的假阳性在真实 runner 上同样成立）
```

第一行是正常失败：期望和实际都被完整打进 `detail`，不用回去翻代码就知道差在哪。第二行暴露了字符串断言的另一面：`"登录"` 是 `"登录成功"` 的子串，所以 PASS；换成实际值 `"登录失败"`，它照样 PASS。

**判断标准**：`expect` 要选「能区分成功与失败的那句话」，而不是「成功时会出现的一个词」。`"登录成功"` 合格，`"登录"` 不合格——因为失败文案 `"用户名或密码错误"` 里没有它，但 `"登录失败，请重试"` 里有。写完一条断言，先假设界面坏了，问自己「这句话还会不会命中」；会命中就换长一点的片段。

### 1.2 为什么 `params` 在这套 runner 里没人读

摘本章的四个 handler（`labs/ch28-data-driven/app_runner.py:69`）：

```python
    def login_ok(case: Case) -> str:
        page.tap_correct()
        return page.wait_result(case.expect, timeout=25)

    def login_bad(case: Case) -> str:
        page.tap_wrong()
        return page.wait_result(case.expect, timeout=25)

    def photo(case: Case) -> str:
        page.tap_photo()
        node = page.app.wait_for(lambda n: "网络图片" in (n.content_desc or ""), timeout=25)
        return f"{node.class_name} {node.bounds.width}x{node.bounds.height}"
```

**动机**：四个 handler 里只有三个读 `case.expect`（`photo` 连 expect 都不读：它把尺寸拼成 actual，交给 `run_case` 去比），而**四个都没有读 `case.params`**。而 `Case` 确实有 `params` 字段（`labs/ch28-data-driven/app_runner.py:21`），`load_cases` 也确实把它填进去了（`labs/ch28-data-driven/app_runner.py:60`）。也就是说：你在 YAML 里写 `params: {username: justin, password: "123"}`，跑起来不会产生任何影响——界面上点的是「登录（正确密码）」按钮，密码是 App 自己带的。

**证据**：整个文件里 `params` 只出现两次，一次定义、一次赋值，没有消费方：

```powershell
Select-String -Path labs\ch28-data-driven\app_runner.py -Pattern "params" | ForEach-Object { "$($_.LineNumber): $($_.Line.Trim())" }
```

```
21: params: dict[str, Any] = field(default_factory=dict)
60: params=dict(item.get("params") or {}),
```

页面类里其实有真正吃参数的方法 `set_credentials`（`labs/ch26-page-object/login_page.py:41`），但 `app_runner` 一处都没调用。所以本章的 `params` 是「为下一章留的口子」，不是当前生效的输入。

**判断标准**：一个字段只有在「有人读它」时才算数据，否则它只是注释。加字段前先写消费它的那行代码；先加字段、再指望以后有人用，结果是数据文件和实现悄悄脱节——改了 `params` 不生效，你还以为用例在覆盖新账号。

## 2. 动作表：数据到函数的桥

```python
HANDLERS = {
    "login": lambda page, p: page.set_credentials(p["username"], p["password"]).tap_correct(),
    "login_wrong": lambda page, p: page.set_credentials(p["username"], p["password"]).tap_wrong(),
    "load_photo": lambda page, p: page.tap_photo(),
}
```

新增一种操作就是加一行，不用改 runner。动作名写错最好在**加载阶段**就报错，别等到执行到一半才发现——但本章的加载器只校验字段，`action` 拼错要到执行时才炸，见 §2.1。

### 2.1 为什么「加载阶段报错」这条纪律，本章其实没做到

**动机**：上一段是我希望的行为，不是 `app_runner.py` 的现状。翻 `load_cases` 的校验（`labs/ch28-data-driven/app_runner.py:48`）：

```python
    for index, item in enumerate(items):
        for key in ("id", "title", "action", "expect"):
            if not item.get(key):
                raise CaseError(f"第 {index + 1} 条缺少字段 {key}")
        if item["id"] in seen:
            raise CaseError(f"用例 id 重复：{item['id']}")
        seen.add(item["id"])
```

它只查「四个字段非空」和「id 不重复」，**不查 `action` 有没有注册**。原因是结构性的：动作表由 `handlers(page)` 生成（`labs/ch28-data-driven/app_runner.py:66`），构造它需要一个 `page`，而加载阶段还没有连设备。所以 action 拼错只能等到执行时暴露，暴露的位置在 `run_case`（`labs/ch28-data-driven/app_runner.py:89`）：

```python
def run_case(case: Case, page, table: dict[str, Callable[[Case], str]]) -> Result:
    handler = table.get(case.action)
    if handler is None:
        raise CaseError(f"未知 action：{case.action}")
    try:
        actual = handler(case)
```

`raise` 在 `try` 外面。这不是疏忽：未知 action 是「整批的配置错」，不该降级成一条业务 FAIL。但副作用是整批停在这里，后面一条都不跑。

**真实输出**：三条用例，第二条把 `action` 写成没注册的 `login`（`labs/ch28-data-driven/ch28_extras.py:256` 第 6 段）：

```
  第 1 条 a-ok     -> PASS
  第 2 条 b-typo   -> KeyError: 未知 action：login
  结果条数 1 / 用例条数 3
  结果条数小于用例条数 = 异常从批处理里穿透了，先查 action 有没有注册
```

**判断标准**：`summary()["total"]` 必须恒等于 `len(cases)`。一旦小于，先别怀疑页面，先查是不是有异常从批处理里穿出去了（未知 action、YAML 解析失败、`Case` 构造参数错）。真要在加载期拦住 action，就得把动作名提成模块级常量（`ACTION_NAMES = frozenset({"login_ok", ...})`），让 `load_cases` 不依赖 `page` 也能校验——这是本章代码可以改进的地方，不是它已经做到的事。

## 3. 失败不中断

`run_case` 里把异常收进 `Result(ok=False, detail=...)`，`run_all` 继续跑下一条。这一条看起来简单，但它决定了报告的价值：一次跑完能看到「哪几条挂了」，而不是「第一条挂了，剩下的没跑」。

重启不在 `run_all` 里：`login_app` fixture（`labs/conftest.py:80`）在每条测试前 `force_stop` + 冷启动，`LoginDemoPage.open()`（`labs/ch26-page-object/login_page.py:23`）做同样的事。代价是每条多一次冷启动，收益是可单独重跑。

### 3.1 重启到底发生在哪一行

**动机**：很多人以为 `run_all` 每跑一条就重启一次 App，于是放心地在批内共享登录态——然后被「上一条登录了，下一条 `title-visible` 已经在首页」咬一口。实际的重启点在夹具里，不在 runner 里。

摘夹具（`labs/conftest.py:79`）：

```python
@pytest.fixture()
def login_app(device, backend):
    """每条用例都从干净的首屏开始：杀进程 → 冷启动 → 等首屏出现。"""
    from labs._shared.app import App

    device.force_stop(APP_PACKAGE)
    device.start(APP_PACKAGE, APP_ACTIVITY)
    app = App(device)
    app.wait_text("登录联调 Demo", timeout=15)
    yield app
    device.force_stop(APP_PACKAGE)
```

**代码**：`run_all` 本身只有一行列表推导（`labs/ch28-data-driven/app_runner.py:100`）：

```python
def run_all(cases: list[Case], page, table=None) -> list[Result]:
    table = table or handlers(page)
    return [run_case(case, page, table) for case in cases]
```

没有 `force_stop`、没有 `start`、没有 sleep。批内四条用例共用同一个 `page`，也就共用同一个 App 进程。

**证据**：在三个文件里搜 `force_stop`，`app_runner.py` 零命中：

```powershell
Select-String -Path labs\conftest.py,labs\ch26-page-object\login_page.py,labs\ch28-data-driven\app_runner.py -Pattern "force_stop" | ForEach-Object { "$($_.Path):$($_.LineNumber): $($_.Line.Trim())" }
```

```
E:\ailearning\shenle-ai-qa\labs\conftest.py:84: device.force_stop(APP_PACKAGE)
E:\ailearning\shenle-ai-qa\labs\conftest.py:89: device.force_stop(APP_PACKAGE)
E:\ailearning\shenle-ai-qa\labs\ch26-page-object\login_page.py:24: self.app.device.force_stop(PACKAGE)
```

两条在夹具（前置 + 后置），一条在页面对象的 `open()`。`run_all` 一次都没有。

**判断标准**：状态的边界由夹具定义，不由 runner 定义。所以「每条用例前重启」这句话，只有在走 `login_app` 夹具时成立；直接调 `run_all(cases, page)`（比如在 REPL 里、在自己的脚本里）不成立，你得自己先 `LoginDemoPage(app).open()`。同一个道理：想让批内隔离，别改 `run_all`，去改你构造 `page` 的那一层。

## 4. 汇总要能给人看

`summary()` 只回三个计数，「共 N 条，通过 X，失败 Y」由它算；失败名单不归它，留在每条 `Result.detail` 里。名单比总数更重要：它就是第二天的待办列表。

### 4.1 为什么 `summary()` 只返回三个数字

**动机**：如果 `summary()` 也负责拼失败名单，它就得知道报告长什么样；而报告要改版（加截图、加耗时、加设备号）时，你会去改一个名叫 `summary` 的函数。职责分开之后，汇总只做算术，明细留在每条 `Result` 里。

**代码**（`labs/ch28-data-driven/app_runner.py:105`）：

```python
def summary(results: list[Result]) -> dict[str, Any]:
    passed = sum(1 for r in results if r.ok)
    return {"total": len(results), "passed": passed, "failed": len(results) - passed}
```

三个键、三个数，没有字符串、没有嵌套。人读的部分在 `Result.detail`（`labs/ch28-data-driven/app_runner.py:29`）和 `Result.as_dict()`（`labs/ch28-data-driven/app_runner.py:31`）：

```python
    def as_dict(self) -> dict[str, Any]:
        return {"id": self.case_id, "ok": self.ok, "detail": self.detail}
```

**真实输出**：同一套判定，一次全过、一次故意挂一条（`labs/ch28-data-driven/ch28_extras.py:159` 与 `labs/ch28-data-driven/ch28_extras.py:278`）：

```
  summary = {'total': 6, 'passed': 5, 'failed': 1}
  summary = {'total': 4, 'passed': 4, 'failed': 0}
```

**判断标准**：汇总层给机器（三个 int，CI 直接 `json.loads` 后断言 `failed == 0`），明细层给人（`detail` 里要有期望、实际、异常类型）。两层混在一起的典型症状是：`summary` 返回一段中文句子，CI 只能用 `"失败" in msg` 去猜——那是把展示逻辑塞进了契约层。

## 5. 本章实操

`labs/ch28-data-driven/`：`cases.yaml`（4 条）、`app_runner.py`（`load_cases` / `handlers` / `run_case` / `run_all` / `summary`）、`test_app_runner.py`、`ch28_extras.py`（不接手机的 7 段验证）。

```bash
.\.venv\Scripts\python.exe -m pytest labs/ch28-data-driven -q
```

不带设备时是 7 passed、1 skipped：`test_all_cases_pass_on_device` 挂了 `device` 标记与 `login_app` 夹具（`labs/ch28-data-driven/test_app_runner.py:78`），没有真机就跳过，其余 7 条离线用例照跑。

### 5.1 跟着 `load-photo` 走完整条链路

挑一条**断言最短、失败形态最清楚**的用例从 YAML 跟到报告。`login-*` 两条依赖后端返回 JSON，`title-visible` 只读一行文字；`load-photo` 中间隔了一次网络下载，链路上能出错的地方最多。

**第 1 步，数据行**（`labs/ch28-data-driven/cases.yaml:10`）：

```yaml
  - id: load-photo
    title: 网络图片能下载并渲染
    action: photo
    expect: "ImageView"
```

**第 2 步，加载**：`load_cases`（`labs/ch28-data-driven/app_runner.py:39`）用 `yaml.safe_load` 读文件，拿到 4 条，校验 id 唯一后转成 `Case` 对象。真实输出里这一步的形状是：

```
  cases.yaml -> 4 条：[('login-correct', 'login_ok'), ('login-wrong', 'login_bad'), ('load-photo', 'photo'), ('title-visible', 'title')]
```

**第 3 步，分派**：`handlers(page)` 在 `labs/ch28-data-driven/app_runner.py:85` 返回四元表，`run_case` 取 `table["photo"]`。

**第 4 步，动作**：`page.tap_photo()` 点「加载网络图片」（`labs/ch26-page-object/login_page.py:38`），然后 `page.app.wait_for(lambda n: "网络图片" in (n.content_desc or ""), timeout=25)`（`labs/ch28-data-driven/app_runner.py:79`）——等的不是 `text`，是 `content_desc`（图片节点的可读描述）。

**第 5 步，返回实际值**：`labs/ch28-data-driven/app_runner.py:80` 拼出 `f"{node.class_name} {node.bounds.width}x{node.bounds.height}"`。真机上这两个数字随分辨率变，本节沿用假动作表的替身值 `ImageView 1080x1920` 往下走。

**第 6 步，断言**：`"ImageView" in "ImageView 1080x1920"`（`labs/ch28-data-driven/app_runner.py:96`，替身值同第 5 步）为真，`Result(ok=True, detail="")`。`expect: ImageView` 只断言控件类型，图被压变形这条照样绿。

**第 7 步，报告**：真机用例断言 `stats["failed"] == 0`（`labs/ch28-data-driven/test_app_runner.py:83`）且 `stats["total"] == 4`（`labs/ch28-data-driven/test_app_runner.py:84`）；失败时它把 `[r.as_dict() for r in results if not r.ok]` 整个打进断言消息，一次看到全部失败明细。

**第 8 步，如果图没渲染**：`wait_for` 在 25 秒后抛 `AppError`（`labs/_shared/app.py:71`），被 `labs/ch28-data-driven/app_runner.py:94` 的 `except Exception` 接住，变成 `Result(ok=False, detail="AppError: 等待 25s 仍未出现目标节点；当前界面：...")`，`run_all` 继续跑 `title-visible`。

这条链路上有四个可以注入错误的点，落在四个不同阶段：YAML 少字段在第 2 步抛 `CaseError`（`labs/ch28-data-driven/app_runner.py:50`）；id 重复也在第 2 步（`labs/ch28-data-driven/app_runner.py:52`）；action 拼错在第 3 步之后、`try` 之前（`labs/ch28-data-driven/app_runner.py:91`）；`content_desc` 里没有「网络图片」在第 4 步超时。报告形态完全不同——这就是「加载期错误」和「执行期错误」要分开看的原因。

### 5.2 不接手机怎么验证这批数据

真机只验证「动作能不能点通」，数据层的问题（字段缺失、id 重复、空值、中文、展开条数）不需要设备。`ch28_extras.py` 用纯标准库把这条链重跑一遍：内联 CSV 当用例表（`labs/ch28-data-driven/ch28_extras.py:34`）、JSON 矩阵展开（`labs/ch28-data-driven/ch28_extras.py:49`）、一张假动作表（`labs/ch28-data-driven/ch28_extras.py:75`）代替真机，判定逻辑复刻 `run_case`。跑完七段、`exit 0`，本机实测输出见 §1.1、§2.1、§4.1 与下面「常见坑」各条。装不上 PyYAML 时第 7 段自动跳过，前六段照跑。

## 常见坑

1. **yaml 里 `password: 123` 读成整数**：加引号，或加载时统一 `str()`。
2. **用例之间互相污染**：上一条登录了，下一条 `title-visible` 就直接在首页。每条前重启 App。
3. **`expect` 写太死**：断言整段 JSON 会在字段顺序变化时挂，断 `"code": 100` 这种关键片段更稳。
4. **`id` 重名**：加载时校验唯一性，否则按 id 筛用例、按 id 出报告都会撞车（`load_cases` 在 `labs/ch28-data-driven/app_runner.py:52` 抛 `CaseError`）。

**坑 5：`expect` 是空串，每条用例都 PASS**

- 症状：自己写的 CSV/JSON 加载器漏了 `expect` 列，或写了 `expect: ""`，用例全绿，页面明明已经坏了。本章的 `cases.yaml` 走不到这一步：`if not item.get(key)` 在加载期就抛 `CaseError`。
- 原因：判定是 `case.expect in actual`（`labs/ch28-data-driven/app_runner.py:96`），而 `"" in "任意文字"` 恒为 `True`。空串不是「没有期望」，是「期望任何东西」。
- 怎么查：`labs/ch28-data-driven/ch28_extras.py:200` 第 4.2 段直接把两种空值摊开：

```
  '' in '任意文字' -> True   空 expect 会让每条用例都 PASS
  None in '任意文字' -> TypeError: 'in <string>' requires string as left operand, not NoneType
  app_runner 在 load_cases 里用 if not item.get(key) 把这两种都挡在加载期
```

`None` 至少会炸，空串连炸都不炸。本章的 `load_cases` 用 `if not item.get(key)`（`labs/ch28-data-driven/app_runner.py:49`）把两种都挡在加载期——所以坑不在 YAML，在你自己写的 CSV/JSON 加载器：加一句 `if not case["expect"].strip(): raise CaseError(...)`。

**坑 6：`expect` 太短，成功和失败都命中**

- 症状：把成功文案改成「登录失败，请重试」，用例照样绿。
- 原因：断言是子串包含。`"登录"` 同时是 `"登录成功"` 和 `"登录失败"` 的子串。
- 怎么查：`labs/ch28-data-driven/ch28_extras.py:246` 第 5 段给出对照：

```
  expect='登录'     actual='登录失败，请重试'     -> True
  expect='登录成功'   actual='登录失败，请重试'     -> False
```

查法叫 mutation check：故意把界面文案改坏一次，用例必须红；不红就是断言太松。这条比「读一遍断言」可靠，因为松断言读起来往往很合理。

**坑 7：action 拼错，`summary["total"]` 小于用例数**

- 症状：`failed` 是 0，看起来全过，但报告里只有 1 条——后面两条根本没跑。
- 原因：`table.get(case.action)` 取不到时在 `try` 之前 `raise`（`labs/ch28-data-driven/app_runner.py:90`），异常穿出 `run_all`，列表推导中断。
- 怎么查：对 `summary()["total"]` 和 `len(cases)` 做断言（真机用例在 `labs/ch28-data-driven/test_app_runner.py:84` 就断言了 `total == 4`）。`labs/ch28-data-driven/ch28_extras.py:256` 第 6 段复刻了现场：

```
  结果条数 1 / 用例条数 3
  结果条数小于用例条数 = 异常从批处理里穿透了，先查 action 有没有注册
```

**坑 8：中文、空值、重复 key 从数据文件里带进来**

- 症状三种：中文 id 在报告里对不齐；行比表头短时读到 `None`，拿去做 `in` 比较直接 `TypeError`（列为空的单元格是 `""`，不报错，只恒真）；JSON 里同名 key 只剩最后一个，前一个期望悄悄没了。
- 原因：`csv.DictReader` 对「有空列」给 `""`、对「行比表头短」给 `None`，两种空不是一回事；`json.loads` 默认后者覆盖前者，不报错；`len("登录成功")` 是 4，终端里却占 8 格。
- 怎么查：`labs/ch28-data-driven/ch28_extras.py:186` 第 4.1 段对比两种补空格方式（`f"{text:<12}"` vs 按 `east_asian_width` 算宽度），`labs/ch28-data-driven/ch28_extras.py:217` 第 4.3 段用 `object_pairs_hook` 把重复 key 变成 `ValueError`：

```
  json.loads 默认 -> {'id': 'a', 'expect': '首页'}  （前一个 expect 悄悄没了）
  object_pairs_hook -> ValueError: 重复 key：expect
```

## 自测

1. 理想情况下，为什么 `action` 应该在加载阶段就校验，而不是执行时？
2. 一条用例失败后，为什么还要继续跑后面的？
3. 每条用例前都重启 App，代价是什么？收益是什么？
4. `expect` 里为什么建议用「片段包含」而不是「全等」？
5. 本章的 `load_cases` 其实没校验 action，为什么？该怎么补？
6. 什么情况下 `expect in actual` 会给出假阳性？怎么用一次实验证明？
7. `Result.as_dict()` 为什么丢掉 `title`？
8. `run_all(cases, page, table=None)` 里 `table or handlers(page)` 有什么坑？
9. 真机用例为什么用 `failed == 0` 一次断言，而不是逐条 assert？
10. 6 条数据里故意挂 1 条，为什么 extras 还是 `exit 0`？

## 附：自测答案

1. 加载阶段校验能在跑之前就告诉你有几条配错，避免「跑了一半才发现 action 拼错」（本章没做到，原因见第 5 题）。
2. 失败不中断能一次拿到全部问题；否则修一个跑一次，迭代成本高。
3. 代价是时间（每条多一次冷启动），收益是隔离（不吃上一条的登录态、滚动位置）。
4. 全等对格式敏感（空格、字段顺序），片段包含更能反映「业务上要看到什么」。

5. 因为动作表是 `handlers(page)` 生成的（`labs/ch28-data-driven/app_runner.py:66`），构造它需要 `page`，加载时还没连设备，所以 `load_cases` 只校验四个字段非空与 id 唯一（`labs/ch28-data-driven/app_runner.py:48`）。补法是把动作名提成模块级 `frozenset`，让加载器不依赖 `page` 也能查；否则只能接受「拼错在执行期炸」，并靠 `summary["total"] == len(cases)` 兜底发现。
6. 当 `expect` 是 `actual` 的子串、但两者语义相反时。`"登录"` 对 `"登录失败"` 就是。证明方法：写一条 `expect="登录"` 的用例，把实际值设成失败文案，跑一次看它是否 PASS（`labs/ch28-data-driven/ch28_extras.py:246` 第 5 段）。
7. 因为 `as_dict()` 是给 CI 解析的稳定契约，键越少越不容易变；`title` 是给人看的、会随文案改，留在 `Result` 上就够了。接 CI 时按 `id` / `ok` / `detail` 三个键解析（`labs/ch28-data-driven/app_runner.py:31`）。
8. `or` 把空字典也当成「没传」：`table={}` 会静默回退到 `handlers(page)`，你以为禁用了所有动作，实际打到了真机。要允许空表就写 `if table is None: table = handlers(page)`。
9. 因为一次能看到全部失败项：断言消息里带的是 `[r.as_dict() for r in results if not r.ok]`（`labs/ch28-data-driven/test_app_runner.py:83`），逐条 assert 会在第一条失败处停下，你还得再跑一次才知道第二条也挂了。
10. 因为脚本验的是「机制符合预期」，不是「被测系统全绿」。那条故意挂的用例被 `assert tail["failed"] == 1`（`labs/ch28-data-driven/ch28_extras.py:169`）钉住：它必须挂，挂的原因必须是「期望包含 '登录成功'，实际 '用户名或密码错误'」。脚本的绿和被测系统的绿是两件事。

## 学生常问

**Q：数据驱动和参数化有什么区别？**

A：本质一样，粒度不同。`@pytest.mark.parametrize` 是「一个函数多组数据」；数据驱动是「一个 yaml 描述整个流程」，更适合跨界面、跨动作的长链路。

**Q：用例数据放仓库里安全吗？**

A：账号密码这类敏感值放环境变量或用测试专用账号；yaml 里只放不敏感的参数。

**Q：要不要给每条用例加前置条件？**

A：要，但要简单。这里用「重启 App」统一处理；如果某条需要特殊前置（比如已登录），就单独写一个 `action`。

**Q：CSV 和 YAML 怎么选？**

A：列固定、行多、要交给非开发同学填，用 CSV（Excel 能直接编辑，`csv.DictReader` 一行读进来，`labs/ch28-data-driven/ch28_extras.py:34`）；要嵌套 `params`、要写注释，用 YAML。本章的 `expect` 是字符串、字段是平的，两种都够用——关键不是格式，是加载后都要过同一套校验（字段非空、id 唯一、expect 非空）。

**Q：不接手机，数据驱动还能验证什么？**

A：能验数据层（字段、id 唯一、空值、中文、展开条数）和分派层（未知 action、异常收进 Result、汇总数字）；验不了真机时序（`wait_result` 的 25 秒超时、图片下载耗时）。`ch28_extras.py` 第 7 段用假动作表跑真实 `run_all`，划的就是这条边界：runner 的契约能离线验，UI 的时序不能。

## 面试题

**Q：怎么设计一个可扩展的用例引擎？**

A：三个组件：用例数据（yaml）、动作表（name → 函数）、执行器（循环 + 结果收集）。新增能力只加动作，不改执行器。

**Q：批量执行时怎么定位失败原因？**

A：每条结果带 `detail`（异常信息 + 当前界面摘要），失败的用例附截图。只有「通过了」才算过，其它都要有可追的证据。

**Q：几十条用例跑 10 分钟，怎么提速？**

A：能并行的按设备分组；不能并行的去掉不必要的重启（只在改状态的用例前后重启）；把等待改成条件轮询。

**Q：数据驱动最容易出的假通过是什么？**

A：三种：`expect` 为空（`"" in x` 恒真）、`expect` 太短（成功失败都命中）、用例根本没跑（`summary["total"]` 小于用例数却没人看）。对应的三道闸是：加载期校验非空、mutation check、对 `total` 做断言。

**Q：一批跑到一半崩了，怎么保证报告完整？**

A：把「结果条数 == 用例条数」当契约：异常在 `run_case` 里收进 `Result`，未知 action 在批前预检（本章没做，靠 `total` 对比发现）。报告层再加一条断言，缺条就报错，而不是当成功。

## 延伸知识

- 本章的 `run_all` 不提供 `--only` 这类过滤开关（`labs/ch28-data-driven/app_runner.py:100`）：想只跑几条，自己把 `cases` 切片再传给 `run_all`——它只遍历收到的列表，不认 id。
- 结果对象序列化成 JSON，后面接 CI 就能直接解析。
- 用例 `id` 用「场景-变体」命名，报告里一眼能看出覆盖了哪些分支。
- 数据驱动天然适合做「同一流程多组数据」的冒烟集。

### 延伸知识（补充 4 条，均可在代码里指到行）

- **`params` 用 `field(default_factory=dict)` 而不是 `{}`**（`labs/ch28-data-driven/app_runner.py:21`）：dataclass 对可变默认值是硬拒绝的：写成 `params: dict = {}` 连类都建不起来，实测抛 `ValueError: mutable default <class 'dict'> for field x is not allowed: use default_factory`（复现时字段叫 x，换成 params 消息里的名字跟着变）。`default_factory=dict` 让每条用例拿到独立的 dict。
- **`as_dict()` 只导三个键**（`labs/ch28-data-driven/app_runner.py:31`）：`id` / `ok` / `detail`。机读报告要稳定字段，`title` 会随文案改，所以不进去。接 CI 时按这三个键解析，别按 `title`。
- **`yaml.safe_load` + 显式 `encoding="utf-8"`**（`labs/ch28-data-driven/app_runner.py:40`）：`safe_load` 不构造任意对象（用例文件常从别人手里拷来）；`read_text` 不传 encoding 时用 locale（简体中文 Windows 是 cp936），中文标题会乱码或直接 `UnicodeDecodeError`。
- **`table or handlers(page)` 把空字典当没传**（`labs/ch28-data-driven/app_runner.py:101`）：传 `table={}` 想禁用所有动作，会静默回退到真实 handlers。要区分「没传」和「传了空表」，得用 `if table is None`。

## 附：本章命令清单

前三条命令各证明一件事，第四条（数行数）在最后单独说：

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe labs\ch28-data-driven\ch28_extras.py
.\.venv\Scripts\python.exe -m pytest labs\ch28-data-driven -q
.\.venv\Scripts\python.exe scripts\_check_notes_links.py
```

- 第一条 `exit 0` → 7 段离线检查全过，不连设备、不装 PyYAML 也能跑前六段。
- 第二条 `7 passed, 1 skipped` → 7 条离线用例全过，真机用例因无设备跳过（跳过的原因会打在 `-rs` 里）。
- 第三条 `问题 0` → 笔记里每个 `labs/...py:行号` 都指向真实存在的行。它只查文件存在与行号越界，**不查行号指向的那行是不是你以为的那行**，所以引用还得自己 `grep` 核对。

数行数别用 `(Get-Content x.md).Count`：PowerShell 5.1 按 ANSI 解码会把中文行算少。用 Python 按 UTF-8 读：

```powershell
$env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -c "from pathlib import Path; print(len(Path('notes/ch28-data-driven.md').read_text(encoding='utf-8').splitlines()))"
```

为什么要单列这一条：笔记的验收门槛是按行数卡的，量错了会白改一轮。行数达标、用例全绿、链接零问题，三条都拿到，才算这一章真的跑过。
