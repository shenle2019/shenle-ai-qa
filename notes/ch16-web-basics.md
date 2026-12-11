# 第 16 章 · 浏览器自动化基础与选择器

本章目标：能把浏览器用起来，能用稳定的方式找到页面元素，能在元素还没出现时正确地等它，而不是 `sleep(3)` 之后祈祷它已经在了。

## 1. 三个对象：浏览器、上下文、页面

Playwright 的模型是三层，先把这个记牢，后面所有坑都和它有关：

| 对象 | 是什么 | 生命周期 | 什么时候新建 |
| --- | --- | --- | --- |
| `Browser` | 一个浏览器进程 | 整个测试会话 | 会话开头起一次 |
| `BrowserContext` | 一套隔离的「浏览器身份」：cookie、localStorage、缓存、权限 | 一个用户 / 一组用例 | 每个测试用户起一个 |
| `Page` | 一个标签页 | 一条用例 | 每条用例新建 |

```python
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.goto("https://example.com")
    print(page.title())
    context.close()      # 关上下文会连带关掉它下面的页面
    browser.close()
```

三条实践：

1. **context 就是「一个新用户」**。两条用例要互相隔离（比如各自登录成不同账号），就各开一个 context；要复用登录态，就在同一个 context 里开第二个 page。
2. **page 用完就关**。一个 context 下开三十个 page 不关，内存会一路涨，跑到后半程浏览器会变慢甚至崩。
3. **不要在用例里 `browser.close()`**。浏览器是会话级资源，关一次整个套件都废了；只在 fixture 的 `yield` 之后关。

### 1.1 为什么隔离的粒度是 context，而不是 page

如果只有「浏览器 + 页面」两层，想清掉上一个用户的状态，就得在 page 上逐个删 cookie、清 localStorage、清 IndexedDB、重置权限——漏一个，下一条用例就带着上一条的残留跑。而且这些清理动作要发好几轮 CDP 命令，慢且容易漏。

context 把「一份浏览器身份」做成了浏览器进程内的一个廉价对象：新建是毫秒级，销毁时它名下的 cookie、storage、缓存、权限一起消失。所以「每条用例一个新 context」在 Playwright 里是常规操作；同样的事在 Selenium 里要靠手动清 cookie，绝大多数团队干脆不清，于是用例之间互相污染。

一句话：**page 是「看哪个标签页」，context 是「以谁的身份看」**。要换身份就换 context，要开新标签页才换 page。

### 1.2 共享登录态：一个 context，两个 page

登录一次、后续页面复用，是 context 最常见的第二种用法：

```python
with serve() as base, sync_playwright() as pw:
    browser = pw.chromium.launch()
    context = browser.new_context(viewport={"width": 1280, "height": 800})

    login = context.new_page()
    login.goto(f"{base}/login")
    login.get_by_label("用户名").fill("alice")
    login.get_by_label("密码").fill("secret")
    login.get_by_role("button", name="登录").click()
    login.wait_for_url("**/todos")

    second = context.new_page()          # 同一个 context，cookie 自动带过去
    second.goto(f"{base}/todos")
    print(second.get_by_test_id("current-user").inner_text())   # alice
```

第二个 page 不需要再登录：服务端种的 `sid` cookie 存在 context 里，不在 page 里。这是「context 才是一个用户」最直接的证据。`demo_basics.py:26` 起的也是同一套顺序，只是它只开了一个 page。

要跨进程复用登录态时，用 `context.storage_state(path="auth.json")` 导出，再用 `browser.new_context(storage_state="auth.json")` 导入；不要在每个用例里重新走一遍登录表单——那是把 UI 用例的时间花在登录上。

## 2. 定位：按稳定性排序，不要按「能跑就行」排序

同一个按钮，能写出五六种定位。它们的稳定性差别很大，按下面的顺序选：

| 优先级 | 写法 | 命中依据 | 什么时候用 |
| --- | --- | --- | --- |
| 1 | `page.get_by_test_id("login-submit")` | `data-testid` 属性 | 自己能加属性时，永远首选 |
| 2 | `page.get_by_role("button", name="登录")` | 无障碍角色 + 可访问名 | 按钮、链接、输入框、标题 |
| 3 | `page.get_by_label("用户名")` | `<label for>` 关联 | 表单项 |
| 4 | `page.get_by_placeholder("请输入用户名")` | placeholder 文本 | 没有 label 的输入框 |
| 5 | `page.get_by_text("登录", exact=True)` | 可见文本 | 纯文案元素 |
| 6 | `page.locator("div > form > button:nth-child(3)")` | CSS / XPath 结构 | 前五种都不可用时 |

```python
page.get_by_role("button", name="登录").click()
page.get_by_label("用户名").fill("alice")
page.get_by_test_id("password").fill("secret")
page.get_by_text("任务清单", exact=False).first.is_visible()
```

**反例，以及为什么错：**

```python
# 错：按钮文字一改（「登录」→「立即登录」），用例全挂
page.locator("button").nth(2).click()

# 错：class 是样式名，前端重构一次就变
page.locator(".btn.btn-primary").click()

# 错：绝对 XPath 把整棵 DOM 结构写死，加个 div 就失效
page.locator("/html/body/div[2]/form/button").click()
```

**`name=` 默认是「包含」还是「相等」？** `get_by_role(name="登录")` 默认是**不区分大小写的子串匹配**，所以页面同时有「登录」和「登录帮助」时会把两个都命中。要精确匹配就加 `exact=True`。

**多个元素命中怎么办？** Playwright 遇到多个匹配时，`.click()` 会直接报 `strict mode violation`，不会自己挑第一个。要么把定位写精确，要么显式 `.first` / `.nth(i)`。这条设计是好事：它逼你在写的时候就确认「我到底要点哪个」。

### 2.1 同一元素，六种定位的实测对照

优先级表是结论，不是证据。为了看清「每种定位到底会被什么改动打掉」，`labs/ch16-web-basics/ch16_extras.py` 做了一组单变量实验：同一段 DOM，每次只改一处，然后数每一种定位还剩几个命中。

基准 DOM（`ch16_extras.py:29`）：

```html
<form id="edit-form" class="form">
  <label for="title">标题</label>
  <input id="title" name="title" data-testid="title-input">
  <button id="save" class="btn btn-primary" type="button"
          data-testid="save-btn">保存</button>
</form>
```

六种写法（`ch16_extras.py:64` 起）：

```python
page.locator("#save")                                    # id
page.locator("button.btn-primary")                       # css
page.locator("xpath=//form/button[1]")                   # xpath
page.get_by_text("保存", exact=True)                      # text
page.get_by_role("button", name="保存", exact=True)       # role
page.get_by_test_id("save-btn")                          # testid
```

脚本用 `page.set_content()` 把片段塞进真实 Chromium（`ch16_extras.py:88`），逐轮 `count()`，实测结果：

| 改版方式 | id | css | xpath | text | role(exact) | testid | role(子串) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 原始 DOM | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| 改文案（保存→保存并提交） | 1 | 1 | 1 | 0 | 0 | 1 | 1 |
| 改 class（btn-primary→btn-main） | 1 | 0 | 1 | 1 | 1 | 1 | 1 |
| 加一层 div + 前置「取消」按钮 | 1 | 1 | 0 | 1 | 1 | 1 | 1 |
| 改 id（save→save-v2） | 0 | 1 | 1 | 1 | 1 | 1 | 1 |
| 四处一起改 | 0 | 0 | 0 | 0 | 0 | 1 | 1 |

怎么读这张表：

- **改文案**：精确 `text` 与精确 `role` 同时归零。但「role(子串)」那一列仍然是 1——因为默认的 `name=` 是子串匹配，「保存并提交」里含「保存」。这意味着**你以为在保护文案的 role 定位，其实文案改了它照样命中**，只是点到了另一个语义。
- **改 class**：只有 css 归零。css 绑定的是样式名，前端重构样式时最常改的就是它。
- **加一层 div 并前置按钮**：xpath 归零，因为 `//form/button[1]` 要求 button 是 form 的直接子节点；套了 div 之后路径断了。**更危险的是只前置按钮、不套 div 的情况**：`//form/button[1]` 仍然 `count()==1`，但命中的是「取消」。`ch16_extras.py:189` 单独验证了这一点，打印 `命中数：1 实际文本：取消`。报错还能查，点错按钮往往查半天。
- **改 id**：只有 id 归零。id 看着稳，但它常被前端当锚点、样式钩子或埋点标记，改版时并不安全。
- **四处一起改**：只剩 testid（以及靠子串侥幸活着的 role 子串列）。

存活轮次（含原始 DOM 共 6 轮）：`id 4/6`、`css 4/6`、`xpath 4/6`、`text 4/6`、`role 4/6`、`testid 6/6`。

### 2.2 为什么 testid 最抗改版，但它不是免费的

testid 唯一存活，不是因为它「更聪明」，而是因为它**没有别的用途**：前端不会拿 `data-testid` 做样式、做逻辑、做埋点，改版时没有动机动它。它存在的唯一理由就是给测试当锚点，所以它是一份**显式契约**。

代价有三条，讲课时要说清：

1. **要有人维护**。加新组件时忘了加 testid，测试就退回 css/xpath。
2. **生产 DOM 会多属性**。可接受，但别把手机号、内部 ID 之类敏感信息塞进去。
3. **它不是万能的**。列表项这种「结构相同、语义靠内容区分」的元素，光有 testid 只能定位到「某一行的按钮」，还得配合 `filter(has_text=...)` 才能定位到「写测试那一行的按钮」。

另外，这一轮里除 testid 外五种都是 4/6，**打平**。所以不要背「id 一定比 css 稳」这种结论；要背的是「哪种改动会打掉哪种定位」，以及「失效时是报错还是静默点错」。后者才是真正的分水岭。

### 2.3 文本定位的歧义：两个「删除」

列表里每行一个「删除」，是最常见的翻车现场：

```html
<ul data-testid="rows">
  <li data-testid="row">写测试 <button data-testid="del">删除</button></li>
  <li data-testid="row">跑通构建 <button data-testid="del">删除</button></li>
</ul>
```

```python
page.get_by_role("button", name="删除").count()   # 2
page.get_by_text("删除", exact=True).count()      # 2
page.get_by_role("button", name="删除").click()   # 直接炸
```

报错原文（`ch16_extras.py:167` 打印的第一行）：

```text
Locator.click: Error: strict mode violation: get_by_role("button", name="删除") resolved to 2 elements:
```

两种修法（`ch16_extras.py:173` 与 `ch16_extras.py:180`）：

```python
# 好：先限定行，再在行内找按钮；语义清楚，列表加一行也不会点错
row = page.get_by_test_id("row").filter(has_text="写测试")
row.get_by_role("button", name="删除").click()

# 能跑但语义模糊：点哪一行由 DOM 顺序决定
page.get_by_test_id("row").first.get_by_role("button", name="删除").click()
```

`filter(has_text="写测试")` 是在**已经命中的集合里再筛**，不是在整页里重新找。它比 `nth(1)` 稳：列表顺序变了，它仍然指向「写测试」那一行；而 `nth(1)` 会跟着顺序漂移。

如果连行文本也会变（比如标题是用户输入的），就给每行一个稳定的业务 id：`data-testid="row-42"`，用 `page.get_by_test_id("row-42")` 定位，再在行内找按钮。文本只用来给人看，不用来当锚点。

### 2.4 七个高频坑

1. **`get_by_text("登录")` 命中了「登录帮助」。** 默认是子串匹配，`exact=False`。要精确就 `exact=True`；更根本的办法是换 role/testid。
2. **role 的子串匹配让文案断言形同虚设。** 文案从「保存」改成「保存并提交」，`get_by_role("button", name="保存")` 仍然命中。要断言文案就用 `expect(locator).to_have_text("保存")`，它会精确比较；别拿 role 的 name 当文案断言。
3. **用 `.first` 把 strict mode 压下去。** 今天页面只有一行，明天加了一行，`.first` 静默点错。`.first` 只适合「我确实不关心是哪一个」的场景，比如关闭所有弹窗里的任意一个。
4. **iframe 里的元素用 `page.locator` 永远找不到。** 必须先 `frame = page.frame_locator("iframe#pay")`，再在 frame 里定位。`frame_locator` 自身会重试，不用 sleep。
5. **`page.wait_for_timeout(300)` 当同步用。** 本机够、CI 不够，于是「本机过、CI 挂」。它只能用于调试观察，不能替代断言。
6. **断言失败后才想起来截图，页面已经跳走了。** 截图要挂在 fixture 的 teardown 或 pytest 的失败钩子里（见 5.1），不要在断言后面手写。
7. **在用例里写了 `browser.close()`。** 第一条用例跑完浏览器就没了，后面全报 `Target page, context or browser has been closed`。浏览器只在会话级 fixture 里关。

## 3. 等待：三种超时，各管一段

Playwright 有自动等待：点击前会等元素「可见、稳定、能接收事件」，输入前会等元素「可编辑」。但**它不会等你自己的业务逻辑**（比如接口返回后列表才刷新）。所以要知道三个数：

| 超时 | 默认值 | 管什么 | 怎么改 |
| --- | --- | --- | --- |
| action timeout | 30 s | 单次 `click` / `fill` / `wait_for` 等操作 | `browser.new_context(...)` 里没有，用 `page.set_default_timeout(8000)` |
| navigation timeout | 30 s | `goto` / `wait_for_url` / 点击引发的跳转 | `page.set_default_navigation_timeout(15000)` |
| expect timeout | 5 s | `expect(...)` 断言的轮询上限 | `expect(locator).to_have_text(..., timeout=3000)` |

```python
page.set_default_timeout(8000)          # 操作类
page.set_default_navigation_timeout(15000)
page.get_by_test_id("start").click()
expect(page.get_by_test_id("done")).to_have_text("异步结果已返回", timeout=3000)
```

### 3.1 自动等待到底在等什么

自动等待等的是 **actionability**：元素可见、位置稳定、没有被遮挡、能接收指针事件、输入框可编辑。它**不等业务状态**。

`mini_site` 的异步按钮就是例子（`labs/_shared/mini_site.py:65`）：点下去之后用 `setTimeout(..., 600)` 才往 `#slow-zone` 里插一个 `<p data-testid="done">`。`click()` 在按钮可点的那一瞬间就返回了，600 ms 的等待不在它的职责里；真正等这 600 ms 的是 `expect(...).to_have_text(...)` 的轮询（`test_web_basics.py:116`）。

所以三种超时其实是三道不同的闸门：

- **action timeout** 管「这个元素什么时候能操作」；
- **navigation timeout** 管「这次跳转什么时候加载完」；
- **expect timeout** 管「这个业务状态什么时候变成我要的样子」。

调参的顺序也应该是这个顺序：先确认元素能操作（action），再确认页面到了（navigation），最后才是业务断言（expect）。把 expect 调到 30 秒去掩盖 action 超时，只会让失败来得更晚。

**为什么禁止 `time.sleep()`。** 三种情况它都错：

- 元素 200 ms 就出来了 → 白等 2.8 s，一百条用例多花五分钟；
- 元素 3.5 s 才出来 → 照样挂，而且是随机挂；
- CI 机器比本机慢 → 本机过、CI 挂，最难查。

正确做法只有一条：**断言「最终状态」**，让框架去轮询。`expect(locator).to_have_text()` / `to_have_count()` / `to_be_visible()` 都是轮询的，超时才失败。

## 4. 断言：用 expect，不要用 if

```python
from playwright.sync_api import expect

# 好：失败信息里有「期望 vs 实际」，而且会重试
expect(page.get_by_test_id("current-user")).to_have_text("alice")
expect(page.get_by_test_id("todo-item")).to_have_count(3)
expect(page.get_by_test_id("login-submit")).to_be_enabled()
expect(page.get_by_test_id("error")).to_contain_text("密码错误")

# 差：等价于「取一次快照再比较」，元素还没渲染完就判死
assert page.get_by_test_id("current-user").inner_text() == "alice"
```

`expect` 失败时会打印定位器、期望值、实际值和调用栈，`assert` 只给你一行 `AssertionError`——排查成本差一个数量级。

### 4.1 为什么 expect 能重试，assert 不能

`assert` 在 Python 里就是一个布尔判断，执行一次就结束；`inner_text()` 也只取一次快照。两者组合起来，等于「在某个瞬间拍张照，然后断言照片里有什么」。

`expect` 不是「更漂亮的 assert」。它拿到 locator 之后，会在超时窗口内**反复求值**，直到通过或超时；失败信息里带的是最后一次求值的期望、实际和定位器。所以 `expect(...).to_have_count(3)` 能等列表从 2 条变成 3 条，而 `assert count() == 3` 只能等到一次 2。

代价是：`expect` 只认识它内置的那些断言（文本、数量、可见性、属性、URL、标题……）。业务规则比如「三条待办按创建时间倒序」它表达不了，这时要么自己写轮询，要么把规则拆成能表达的断言（先断数量，再逐条断文本）。不要为了用 `assert` 而放弃轮询，也不要为了用 `expect` 把业务规则硬塞进不合适的断言里。

## 5. 失败留证：截图、页面源码、trace

断言失败时最想知道的是「当时页面长什么样」。三个层次的证据，按需要选：

```python
page.screenshot(path="artifacts/login-failed.png", full_page=True)   # 一眼能看
print(page.content()[:2000])                                          # 看 DOM
# trace 最全：录下每一步的 DOM 快照、网络、控制台
context.tracing.start(screenshots=True, snapshots=True, sources=True)
# ... 跑用例 ...
context.tracing.stop(path="artifacts/trace.zip")
```

trace 用 `playwright show-trace artifacts/trace.zip` 打开，能像录像一样回放每一步，是排查「CI 挂、本机过」的终极手段。

### 5.1 失败留证的最小闭环

三样证据要落在同一个目录、文件名带用例名，并且**自动触发**——靠人记得在失败后截图，等于没有：

```python
# conftest.py：失败时自动留证，需要配合 pytest_runtest_makereport 钩子
@pytest.fixture()
def page(browser, site, request):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.goto(f"{site}/login")
    yield page
    if getattr(request.node, "rep_call", None) and request.node.rep_call.failed:
        stem = request.node.name.replace("/", "_")
        page.screenshot(path=f"artifacts/{stem}.png", full_page=True)
        Path(f"artifacts/{stem}.html").write_text(page.content(), encoding="utf-8")
    context.close()
```

为什么三样都要：

- **截图**回答「用户看到什么」，最快，但它不告诉你 DOM 为什么长这样；
- **HTML** 回答「当时的 DOM 是什么」，能 grep 到 testid、class、文本，适合事后比对；
- **trace** 回答「怎么一步步走到这里的」，带网络和控制台，最适合复现时序问题，但文件大，通常只在失败时保留。

`demo_basics.py:69` 是成功路径下的截图写法（用来产出文档图）；失败路径不要复用它的位置，要放在 teardown 里。

## 6. 本章实操

`labs/ch16-web-basics/` 里有四个文件：

- `labs/_shared/mini_site.py`：一个纯标准库的迷你网站（登录、待办列表、搜索、表格、异步按钮），测试跑在本机回环地址，断网也能过；
- `demo_basics.py`：把四种定位、登录、异步等待、加待办、截图走一遍，打印每步结果；
- `test_web_basics.py`：12 条用例，覆盖标题、四种定位、错误密码、未登录跳转、自动等待、超时负向、列表追加、截图落盘；
- `ch16_extras.py`：本章补充实验，六种定位的稳定性对照 + 同名文案的歧义（见 6.1）。

```powershell
# 演示：打印每一步的真实输出
.\.venv\Scripts\python.exe labs\ch16-web-basics\demo_basics.py

# 补充实验：六种定位对照 + 文本歧义
.\.venv\Scripts\python.exe labs\ch16-web-basics\ch16_extras.py

# 测试：12 条
.\.venv\Scripts\python.exe -m pytest labs/ch16-web-basics -q
```

通过标准：`12 passed`，且 `docs/shots/ch16-todos.png` 能打开看到三行待办。

浏览器只装一次（约 150 MB，装到仓库目录，不进 Git）：

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = "E:\ailearning\shenle-ai-qa\.pw-browsers"
$env:PLAYWRIGHT_DOWNLOAD_HOST = "https://npmmirror.com/mirrors/playwright"
.\.venv\Scripts\python.exe -m playwright install chromium
```

### 6.1 补充实验的真实输出

本机确实装了 Chromium（仓库里的 `.pw-browsers`），所以 `ch16_extras.py` 跑的是**真实浏览器**，不是静态解析。完整输出（2026-12-11 本机实跑）：

```text
== 实验一：同一元素，六种定位，逐个改版 ==
阶段                           id        css      xpath       text       role     testid role(子串)
---------------------------------------------------------------------------------------------------
原始 DOM                        1          1          1          1          1          1          1
改文案                          1          1          1          0          0          1          1
改 class                        1          0          1          1          1          1          1
加 div + 前置按钮               1          1          0          1          1          1          1
改 id                           0          1          1          1          1          1          1
四处一起改                      0          0          0          0          0          1          1

存活轮次（共 6 轮，含原始 DOM）：
  id         4/6
  css        4/6
  xpath      4/6
  text       4/6
  role       4/6
  testid     6/6
  role(子串)   6/6

== 实验二：文本定位遇到同名文案 ==
role 命中数： 2
text 命中数： 2
直接 click() 报错： Locator.click: Error: strict mode violation: get_by_role("button", name="删除") resolved to 2 elements:
限定到行后点击成功，写测试行 data-done = 1
用 .first 也能点，但点的是哪一行由 DOM 顺序决定

== 实验三：xpath 只命中 1 个，却已经不是那个按钮 ==
命中数： 1 实际文本： 取消
count=1 让人以为没事，点下去触发的是「取消」——这比报错更难查

全部断言通过：testid 6/6 存活；同名文案 2 命中并触发 strict mode。
```

脚本自带断言（`ch16_extras.py:128` 起），任何一条不成立就以非零码退出——所以上面的结论不是「跑完打印出来好看」，而是「跑不通就不给过」。

## 7. 自测

1. 为什么两条用例之间要新建 context，而不是共用一个 page？
2. `get_by_role("button", name="登录")` 和 `get_by_text("登录")` 有什么区别？
3. `expect(locator).to_have_text(...)` 失败时默认等多久？怎么改？
4. 页面同时有两个「删除」按钮，`page.get_by_role("button", name="删除").click()` 会怎样？怎么修？
5. 什么情况下可以用 `page.wait_for_timeout(300)`？
6. 文案从「保存」改成「保存并提交」，`get_by_role("button", name="保存")` 还会有几个命中？这说明它稳还是不稳？
7. 为什么 `xpath=//form/button[1]` 有时候不报错，却点到了别的按钮？举一个具体场景。
8. `filter(has_text="写测试")` 和 `get_by_text("写测试")` 有什么区别？
9. 一条用例跑完就调了 `browser.close()`，同套件的下一条用例会看到什么报错？
10. 断言失败后只留一张截图，信息够不够？为什么还要 HTML 和 trace？

## 附：自测答案

1. **一个 context 等于一个新用户，一个 page 等于一个标签页。** 共用 page 会让上一条用例留下的 cookie、localStorage、表单状态污染下一条；共用 context 也不够干净（cookie 会带过去）。要复用登录态时可以共用 context（那是有意的），但用例之间默认应该隔离。
2. **role 匹配的是无障碍角色 + 可访问名，text 匹配的是可见文本。** 同一个「登录」文字，写在 `<button>` 上是 `role=button`，写在 `<a>` 上是 `role=link`，写在 `<div>` 上就没有 role（`get_by_role` 找不到它）。role 定位天然排除了「长得像按钮但不是按钮」的元素，所以更稳。
3. **默认 5 秒**，从 `expect` 开始轮询到超时。改法有两种：单次传 `timeout=3000`；或全局 `from playwright.sync_api import expect` 之后用 `expect.set_options(timeout=10_000)` 改默认值。
4. **报错 `strict mode violation`，不会点第一个。** Playwright 认为「你以为点 A，结果点了 B」比「直接失败」更危险。三种修法：把定位写更精确（限定到某一行：`row.get_by_role(...)`）、用 `.nth(1)`、或给每个按钮加 `data-testid`。
5. **只在调试时用，且不能用它替代断言。** 例如想看清动画中间态、或者手工复现某个时序问题时可以临时加；提交前删掉，换成对最终状态的 `expect`。
6. **还是 1 个命中**（实测见 2.1 表的「role(子串)」列）。这恰恰说明它**不稳**：文案已经改了，定位却还命中，说明你在用「包含」匹配，点到的可能已经是另一个语义的按钮。role 的 `name=` 适合定位，不适合断言文案；断言文案用 `to_have_text`。
7. **按钮前面多了一个同级的「取消」按钮时。** `//form/button[1]` 按文档顺序取第一个，原来第一个是「保存」，加了「取消」之后第一个变成「取消」，但 `count()` 仍然是 1，不会触发 strict mode。实测见 `ch16_extras.py:189`：`命中数：1 实际文本：取消`。这类静默错位比直接报错难查得多。
8. **`filter(has_text=...)` 是在已命中的 locator 集合里再筛**，通常接在行定位后面（`row = page.get_by_test_id("row").filter(has_text="写测试")`），筛的是「哪些行」；**`get_by_text(...)` 是直接在全页按可见文本找元素**，返回的是文本节点对应的元素。前者用来收窄范围，后者用来找元素，别混用。
9. **`Target page, context or browser has been closed`。** 浏览器是会话级资源，`browser.close()` 之后所有 context/page 全部失效，后面的用例连 `new_context()` 都开不出来。只在会话级 fixture 的 `yield` 之后关。
10. **不够。** 截图只说明「看起来什么样」，不说明 DOM 为什么是这样，也不说明怎么走到这一步。HTML 能 grep 到 testid/文案/class，trace 带每一步快照、网络和控制台。三者合起来才能回答「是渲染错了、数据错了，还是时序错了」。

## 学生常问

**Q：headless 和 headed 跑出来的结果不一样，怎么办？**

A：先确认差异是不是「视口大小」和「字体」引起的：headless 默认视口 1280×720，headed 是窗口大小，页面在两种宽度下可能换行、元素互相遮挡。固定 `viewport={"width":1440,"height":900}`，并给字体加载留出等待（`page.wait_for_load_state("networkidle")` 或显式等目标元素）。如果仍然不一致，八成是页面里有「按 UA 或按屏幕宽度分支」的逻辑，直接用 headless 复现并把它当 bug 提给前端。

**Q：元素明明在页面上，`click()` 还是超时，报 `element is not stable` / `intercepts pointer events` 是什么意思？**

A：前者是元素还在动（有动画、有轮播），Playwright 会等它停下来再点；给动画加 `prefers-reduced-motion` 或等动画结束的类名变化更稳。后者是有别的元素盖在上面（弹窗遮罩、固定头部），此时用 `page.locator(...).click(force=True)` 能绕过，但那是掩盖问题——正确做法是先把遮罩关掉，再点目标。

**Q：iframe 里的元素怎么点？**

A：先拿 frame，再在 frame 里定位。`frame = page.frame_locator("iframe#pay")`，然后 `frame.get_by_role("button", name="确认")`。注意 frame 加载是异步的，`frame_locator` 会在定位时重试，不需要 sleep。

**Q：`get_by_text` 命中了父节点怎么办？**

A：Text 引擎默认只命中「包含这段文字的最小元素」：`<div><span>登录</span></div>` 只命中 span（实测 count=1），不会命中 div；只有当文字被拆到多个子节点（`<div><span>登</span><span>录</span></div>`）时才会命中父节点。要限定到某个后代，直接 `page.get_by_text("登录").locator("span")`，能换 role/testid 就别靠文本。

**Q：`data-testid` 留在生产环境，会不会被用户看到、影响 SEO？**

A：用户正常浏览看不到（除非开开发者工具），搜索引擎也不靠它排名，所以留着没有功能风险。真正的风险是**把敏感信息写进去**（用户 ID、手机号），以及测试属性名不统一（有人写 `data-testid`、有人写 `data-qa`）。后者用 `playwright.selectors.set_test_id_attribute("data-qa")` 统一，别在代码里混着写。

**Q：并行跑用例时，context 的隔离够吗？**

A：context 隔离的是浏览器侧的状态（cookie、storage），**不隔离服务端数据**。`pytest-xdist` 每个 worker 是独立进程、各自起 browser，浏览器侧没问题；但 `mini_site` 的待办列表是进程内全局的，多个 worker 同时加待办会互相看见。并行时要让测试数据唯一（标题带 worker id / uuid），或者每个 worker 连自己的后端实例。

**Q：trace 很好用，但每次跑都录会不会太大？**

A：会。常见做法是「失败才保留」：`context.tracing.start(..., screenshots=True, snapshots=True)` 一直开着，`stop(path=...)` 只在失败时写文件；或者用 `--tracing=retain-on-failure` 这类运行器选项。成功用例的 trace 直接丢弃，CI 的产物只留失败那几个。

## 面试题

**Q：Playwright 和 Selenium 的核心区别是什么？**

A：三层。① 等待模型：Playwright 是自动等待 + 断言轮询，Selenium 需要显式 `WebDriverWait`，隐式等待和显式等待混用还会互相干扰；② 通信模型：Playwright 走 CDP/私有协议，一次调用可以在浏览器内执行多步，Selenium 走 WebDriver HTTP，每步一次往返，慢且容易有时序缝隙；③ 隔离模型：Playwright 的 context 是廉价的（毫秒级），可以每条用例一个新 context，Selenium 换 cookie 要手动清。

**Q：为什么说「用 text 定位不稳定」？什么情况下反而要用 text？**

A：text 不稳定是因为文案会改、会被翻译、会被 A/B 实验替换。但有两种情况它最合适：一是**测试目标本身就是文案**（比如验证提示语、错误信息）；二是**没有其他锚点**的第三方页面（改不了 DOM，加不了 testid），这时用 text 比用 nth-child 稳。

**Q：一条 UI 用例应该断言什么？**

A：断「用户能感知的结果」，不断「实现细节」。可接受的：URL 变了、某个业务字段的文案、列表条数、按钮可用状态、跳转后的页面标题。不可接受的：某个 div 的 class、某个请求被发出（那是接口测试该管的）、元素的具体像素位置。前者改样式就挂，后者和用户价值无关。

**Q：UI 自动化的用例数量应该怎么定？**

A：按金字塔：接口层覆盖 70–80% 的逻辑分支，UI 层只覆盖「接口测不到的部分」——渲染、交互、跳转、权限在界面上的表现。一个业务流写 5–8 条 UI 用例通常够了；写到 30 条说明你在用 UI 测接口。

## 延伸知识

- **多窗口与多标签**：点击 `target="_blank"` 的链接会开新页，正确写法是 `with context.expect_page() as new_page_info: page.get_by_text("打开").click()`，然后 `new_page = new_page_info.value`，再 `new_page.wait_for_load_state()`。直接 `context.pages[-1]` 有竞态。
- **上传与下载**：上传用 `page.get_by_label("文件").set_input_files("a.csv")`；下载用 `with page.expect_download() as info: page.get_by_text("导出").click()`，再 `info.value.save_as("out.csv")`。不要试图点开系统文件选择框，Playwright 直接给 input 塞文件。
- **CI 里的浏览器**：CI 机器没有图形界面，必须 `playwright install --with-deps chromium`；Windows 上要设 `PLAYWRIGHT_BROWSERS_PATH` 到固定目录，否则每次构建都重新下载 150 MB。缓存这个目录能把构建时间从 3 分钟压到 40 秒。
- **可访问性顺带就测了**：`get_by_role` 能命中的元素，屏幕阅读器也能读到；反过来，`get_by_role` 定位不到、只能靠 nth-child 的按钮，往往是真的可访问性问题（缺 `role`、缺可访问名）。写用例时遇到这种元素，顺手记一笔给前端。
- **可访问名可以直接当定位器用**：`mini_site` 的表格页给每行复选框写了 `aria-label="选择 写测试"`（`labs/_shared/mini_site.py:231`），于是 `get_by_role("checkbox", name="选择 写测试")` 能直接命中，不需要先定位行再找 input。这是「动态列表里最省事的一种定位」。
- **等列表长度用 `to_have_count`，不要先 `wait_for_selector` 再 `.count()`**：`expect(locator).to_have_count(before + 1)` 会在超时窗口内反复数（`test_web_basics.py:129`），而 `wait_for_selector` 只保证「至少有一个」，数量对不对还得自己再断一次。
- **不启服务也能做选择器实验**：`page.set_content(html)` 把一段字符串变成当前文档（`ch16_extras.py:88`），适合验证 XPath/CSS 表达式到底命中谁。它不经过 HTTP，所以测的是「选择器语义」，不是「页面加载」。
- **链式收窄比 `nth` 稳**：`page.get_by_test_id("row").filter(has_text="写测试")` 先按行筛、再在行内找按钮（`ch16_extras.py:173`）。列表顺序变化时它仍然指向同一业务对象；`nth(1)` 会跟着顺序漂移，属于「今天过、明天挂」的典型写法。
