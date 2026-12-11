# 第 17 章 · 页面对象：把选择器关进类里

本章目标：把「散在用例里的定位」收进页面类，用例只写业务动作。做完你能说清：为什么用例里不允许出现 `page.locator(...)`，以及一个页面类到底该有哪些方法。

这一章不讨论「代码优雅」。页面对象（Page Object，简称 PO）是一笔算得清的账：同样三条用例，脚本式 35 行、用例里 18 个定位器；PO 式 14 行、用例里 0 个定位器。下面把账逐项摊开。

## 1. 没有页面对象时，坏在哪

```python
def test_add_todo(page, site):
    page.goto(f"{site}/login")
    page.get_by_test_id("username").fill("alice")
    page.get_by_test_id("password").fill("secret")
    page.get_by_test_id("login-submit").click()
    page.wait_for_url("**/todos")
    page.get_by_test_id("new-title").fill("买牛奶")
    page.get_by_test_id("add-submit").click()
    assert "买牛奶" in page.get_by_test_id("todo-list").inner_text()
```

这条用例能跑，但有三处会反复折腾：

1. 后面 20 条用例都要重复前 8 行登录；
2. 按钮改名 → 20 条用例一起改；
3. 用例读起来像在操作 DOM，看不出「它在验证什么业务」。

页面对象解决的是这三件事，不是「代码整洁」这种虚的理由。

### 1.1 先把「三处重复」数出来

`labs/ch17-po/ch17_extras.py` 用同一个「登录 → 搜索 → 断言」流程写了三遍：脚本式、函数式、PO 式。三条用例的实测数字：

| 指标 | 脚本式 | 函数式 | PO 式 |
| --- | --- | --- | --- |
| 每条用例的页面调用数 | 8 | 8 | 8 |
| 三条用例的代码行数 | 35 | 17 | 14 |
| 用例函数里的定位器个数 | 18 | 0 | 0 |
| 全文件定位器个数 | 18 | 6 | 6 |
| 登录按钮改名要改几行 | 3 | 1 | 1 |
| 搜索路径改名要改几行 | 3 | 1 | 1 |

第一行值得先看：三种写法都是 8 次调用。PO 不会让页面少跳一次、少填一个框。它改变的是这 8 次调用**写在哪、由谁知道**。

脚本式的一条例子里，`#username`、`#password`、`#login-submit`、`#search-input`、`#search-submit`、`#result-list` 全部裸露；三条用例就是 18 个定位器。前端把登录按钮从 `#login-submit` 换成 `[data-testid=login-submit]`，脚本式要改 3 行，PO 式只改 `LoginPage.login` 里的 1 行。

### 1.2 为什么「抽个常量」不够

最省事的反应是建一个 `SELECTORS = {"login_submit": "#login-submit", ...}`，用例里写 `page.click(SELECTORS["login_submit"])`。这确实把字符串收成了一处，但剩下三件事没解决：

- **顺序**仍然由用例记：先填用户名、再填密码、再点登录、再等跳转，20 条用例各记一遍；
- **导航知识**仍然散着：登录成功后要去 `/todos` 还是 `/search`，每条用例自己 `goto`；
- **等待**仍然靠人记得写：`wait_for_url` 漏一条，用例就偶发失败。

PO 把这些一起收走：`login()` 内部按顺序填、点、等，并且返回**下一个页面对象**。用例不需要知道「登录成功后该去哪」，因为方法的返回类型已经规定好了。

### 1.3 变更成本要按「改动点」算，不是按「文件数」算

「改一个选择器只改一个文件」这个说法不够准确，因为脚本式也可以全塞进一个文件。真正的差别是**改动点**：

- 脚本式：3 条用例各有一份登录按钮，改 3 处；漏一处就有一条用例悄悄测旧页面（如果旧选择器还能命中，甚至不会报错）。
- 函数式：`login()` 里 1 处。
- PO 式：`LoginPage.login` 里 1 处。

函数式和 PO 在这一项打平。PO 多出来的是流程知识：`login()` 返回 `SearchPage`，用例不可能「登录完忘了去搜索页」；而函数式的 `login(page)` 返回 `None`，下一步去哪仍然靠调用方自觉。

## 2. 一个页面类该长什么样

```python
class TodoPage:
    path = "/todos"

    def __init__(self, page, base_url):
        self.page = page
        self.base_url = base_url.rstrip("/")

    def open(self):
        self.page.goto(self.base_url + self.path)
        return self

    @property
    def current_user(self):
        return self.page.get_by_test_id("current-user")

    def add(self, title):
        self.page.get_by_test_id("new-title").fill(title)
        self.page.get_by_test_id("add-submit").click()
        return self

    def titles(self):
        return [item.inner_text().strip() for item in self.page.get_by_test_id("todo-item").all()]
```

三条约定：

- **定位只在类里出现**，而且只出现在 `@property` 或方法的内部；
- **方法返回 `self`**，用例可以链式写 `TodoPage(page, site).open().add("买牛奶")`；
- **断言可以收进页面类**（如 `expect_user`），但要克制：业务断言留在用例里，页面类只做「结构断言」。

### 2.1 逐行拆：哪些是「页面知识」

| 代码 | 它封装的知识 | 用例还需要知道吗 |
| --- | --- | --- |
| `path = "/todos"` | 这个页面的地址 | 不需要 |
| `__init__` 存 `page` / `base_url` | 用哪个浏览器、哪个环境 | 不需要，夹具传进来 |
| `open()` | 怎么到达这个页面 | 不需要，调方法即可 |
| `current_user` property | 当前用户元素怎么定位 | 只在断言时用，不碰选择器 |
| `add(title)` | 新增待办的操作顺序 | 不需要 |
| `titles()` | 列表怎么读、怎么转成字符串 | 不需要 |

一张表看下来，页面类里没有任何一行在表达「测试意图」。测试意图（加一条待办、验证计数加一）全在用例里，这才是分工。

### 2.2 方法分三类，别混

1. **动作**：`login()`、`add()`、`go_todos()`。改变页面状态，通常返回 `self` 或下一个页面对象。
2. **查询**：`titles()`、`count()`、`url()`。只读，返回数据，不改变状态。
3. **结构断言**：`expect_path()`、`expect_heading()`。判断「页面是否处于某个状态」，用 `expect` 自带重试。

不属于这三类的，基本都不该出现在页面类里：造测试数据、连数据库、校验金额、发消息通知，各自有更合适的位置。

### 2.3 返回 `self` 还是返回下一个页面

判据很简单：**这个方法会不会让浏览器离开当前页面？**

- 留在本页：返回 `self`，例如 `add()`、`search()`；
- 跳到另一个页面：返回新页面的实例，例如 `LoginPage.login()` 返回 `TodoPage`。

`labs/ch17-po/po_pages.py:61-65` 就是这么写的：

```python
def login(self, username: str, password: str) -> "TodoPage":
    self.username.fill(username)
    self.password.fill(password)
    self.submit.click()
    return TodoPage(self.page, self.base_url)
```

返回类型写出来以后，类型检查器和读代码的人都能看出「登录之后是待办页」。这比在注释里写「登录成功后跳转到 /todos」可靠。

### 2.4 真实文件里长什么样

`labs/ch17-po/po_pages.py` 里有三个页面类，定位器全部以 property 暴露：

- `LoginPage.username` / `password` / `submit` / `error`：`labs/ch17-po/po_pages.py:45-59`
- `TodoPage.add()`：先填标题再点按钮，最后等加载；`labs/ch17-po/po_pages.py:93-97`
- `TodoPage.titles()`：把 `todo-item` 全部读成字符串列表；`labs/ch17-po/po_pages.py:99-100`
- `ProfilePage.go_todos()`：导航并返回 `TodoPage`；`labs/ch17-po/po_pages.py:127-130`

注意 `TodoPage.add()` 里的 `wait_for_load_state("load")`。这个等待属于「新增待办」这个动作的一部分，所以收在方法里；如果留给用例，20 条用例就有 20 次忘记等待的机会。

## 3. 继承能省什么

`BasePage` 放三样东西：`base_url`、`open()`、`expect_path()`。

```python
class BasePage:
    path = "/"

    def __init__(self, page, base_url):
        self.page = page
        self.base_url = base_url.rstrip("/")

    def open(self):
        self.page.goto(self.base_url + self.path)
        return self

    def expect_path(self, suffix=None):
        expect(self.page).to_have_url(re.compile(re.escape(suffix or self.path) + r"$"))
```

`expect_path` 里为什么要 `re.escape`：`?`、`.`、`+`、`(` 是正则元字符（中文不是），URL 的查询串最常带 `?`；不转义会把它当正则语法，匹配到别的路径。

### 3.1 模板方法：`open()` 只写一次

每个页面都要「拼 base_url + path，然后 goto」。`BasePage.open()` 把这段固定流程写死，子类只声明 `path`：

```python
class LoginPage(BasePage):
    path = "/login"
```

`labs/ch17-po/po_pages.py:41-43` 就是这三行。子类不需要重写 `open()`，也就不会有人把 `base_url.rstrip("/")` 漏掉，拼出 `http://host//login`。

`labs/ch17-po/po_pages.py:24-26` 是父类的 `open()`，返回 `"BasePage"`；子类调用时实际拿到的是子类实例，链式调用不受影响。

### 3.2 继承的边界：什么时候别继承

三种情况不要硬继承：

1. **页面之间没有共同行为**，只有「都叫页面」。这时抽 `BasePage` 只会得到一个空类；
2. **子类要重写父类大部分方法**。说明父类的抽象不成立，应该拆开；
3. **想复用的是「一块区域」而不是「一个页面」**，例如导航栏、弹窗。这应该用组合，不是继承。

第 3 条在本章的文件里有现成例子：`ProfilePage.go_todos()` 直接返回一个新的 `TodoPage`，而不是让 `ProfilePage` 继承 `TodoPage`。页面之间是「跳转关系」，不是「is-a 关系」。

### 3.3 组合优于继承

假设导航栏在三个页面都有。继承的写法会变成 `class TodoPage(NavBar, BasePage)`，方法来源很难查；组合的写法是：

```python
class TodoPage(BasePage):
    def __init__(self, page, base_url):
        super().__init__(page, base_url)
        self.nav = NavBar(page)

    def go_profile(self):
        self.nav.profile.click()
        return ProfilePage(self.page, self.base_url)
```

`self.nav` 是一个明确的零件，测试可以单独构造 `NavBar(page)` 验证它，不需要先造一个完整页面。代价是多一层对象，页面很少时值得省掉。

## 4. 页面类不该做的事

| 不该做 | 为什么 | 该放哪 |
| --- | --- | --- |
| 连数据库、造数据 | 页面类只负责「页面」 | 用例前置 / 工厂函数 |
| 断言业务规则（金额对不对） | 这不是页面的职责 | 用例里 |
| 保存全局状态 | 一个类实例对应一个页面 | 夹具 |
| 直接 `time.sleep` | 会拖慢且不稳 | `expect` / `wait_for_url` |

### 4.1 四条边界的判据

- **能只靠页面结构判断吗？** 能 → 可以放页面类（元素可见、URL 到了、标题正确）；不能（要查数据库、要比金额）→ 用例。
- **换一个页面还需要它吗？** 不需要 → 属于当前页面；需要 → 夹具或工具函数。
- **它会改变浏览器状态吗？** 会 → 动作方法；不会 → 查询方法。两者不要混在一个方法里。
- **它依赖时间吗？** 依赖 → 用 `expect` 的轮询，不要 `sleep`。

### 4.2 一个反例

```python
class OrderPage(BasePage):
    def pay_and_check(self, order_id):
        self.page.get_by_role("button", name="支付").click()
        time.sleep(2)
        order = db.query("select status from orders where id = ?", order_id)
        assert order.status == "paid"
```

这段代码一次性踩了四条：`sleep`、连数据库、业务断言、把「支付」和「校验」揉成一个方法。改法是拆成 `pay()`（页面动作）和用例里的「查订单状态并断言」。

## 常见坑（7 条）

**坑 1：页面类方法返回 locator。**
`def title_input(self): return self.page.get_by_test_id("new-title")` 看似封装，实际把选择器又交给了用例，用例继续 `page.fill(...)`。方法应该返回 `self` 或数据，不返回元素。

**坑 2：把 `click()` 写进 property。**
property 的语义是「读一个值」，读属性时触发点击，调用方完全预料不到。`@property` 只包定位，动作写成方法。

**坑 3：在类定义时创建 locator。**
`class TodoPage: title = page.get_by_test_id(...)` 在导入模块时就要求 `page` 存在，而 `page` 是用例运行时才有的。locator 必须延迟到实例方法里取。

**坑 4：`base_url` 不 `rstrip("/")`。**
夹具传 `http://host/`，页面类拼出 `http://host//login`，有的服务器直接 404。统一在 `__init__` 里 `rstrip("/")`，只做一次。

**坑 5：`expect_path` 用 `endswith`。**
`/todos?page=2` 不以 `/todos` 结尾，中文路径还可能被编码成 `%E4%B8%AD`。用 `re.escape` + `to_have_url`，让 Playwright 自己等。

**坑 6：页面类里 `time.sleep`。**
固定睡 2 秒，机器快时白等、机器慢时不够。所有等待都换成 `expect(...)` 或 `wait_for_url`，它们会轮询到条件成立或超时。

**坑 7：一个页面类包办登录、下单、支付。**
类名还叫 `OrderPage`，实际有 40 个方法。按「用户看到的一个页面」拆，跨页流程放到用例或更上层的流程类里。

## 5. 本章实操

`labs/ch17-po/`：

| 文件 | 作用 |
| --- | --- |
| `po_pages.py` | `BasePage` + `LoginPage` / `TodoPage` / `ProfilePage` |
| `test_po.py` | 7 条真浏览器用例：登录成功/失败、加待办、计数、页面跳转、类里没有裸 locator |
| `ch17_extras.py` | 同一个流程的三种写法（脚本式/函数式/PO 式），用假 Page 记录调用序列并算结构指标 |
| `test_extras.py` | 6 条纯标准库用例，锁住三种写法的调用序列与定位器位置 |

跑法：

```powershell
.\.venv\Scripts\python.exe labs\ch17-po\ch17_extras.py
.\.venv\Scripts\python.exe -m pytest labs/ch17-po -q
```

当前结果：`ch17_extras.py` 输出三种写法各 8 次调用与 6 项指标；`pytest` 为 `13 passed`（7 条真浏览器 + 6 条假 Page）。

### 5.1 三种写法，同一件事

脚本式（每条用例自己登录，`labs/ch17-po/ch17_extras.py:68-78`）：

```python
def script_case_notebook() -> FakePage:
    page = FakePage()
    page.goto(BASE + "/login")
    page.fill("#username", "alice")
    page.fill("#password", "secret")
    page.click("#login-submit")
    page.goto(BASE + "/search")
    page.fill("#search-input", "笔记本")
    page.click("#search-submit")
    assert "笔记本" in page.inner_text("#result-list")
    return page
```

函数式（重复动作提成函数，`labs/ch17-po/ch17_extras.py:110-121`）：

```python
def login(page, username="alice", password="secret"):
    page.goto(BASE + "/login")
    page.fill("#username", username)
    page.fill("#password", password)
    page.click("#login-submit")

def search(page, keyword):
    page.goto(BASE + "/search")
    page.fill("#search-input", keyword)
    page.click("#search-submit")
    return page.inner_text("#result-list")
```

PO 式（页面类知道自己是谁、下一步是谁，`labs/ch17-po/ch17_extras.py:148-182`）：

```python
class LoginPage:
    path = "/login"

    def login(self, username, password):
        self.open()
        self.page.fill("#username", username)
        self.page.fill("#password", password)
        self.page.click("#login-submit")
        return SearchPage(self.page, self.base_url)

class SearchPage:
    path = "/search"

    def search(self, keyword):
        self.open()
        self.page.fill("#search-input", keyword)
        self.page.click("#search-submit")
        return self.page.inner_text("#result-list")
```

三种写法的用例函数本身：

```python
# 脚本式：12 行
page = FakePage()
page.goto(BASE + "/login")
page.fill("#username", "alice")
...

# 函数式：3 行
page = FakePage()
login(page)
assert "笔记本" in search(page, "笔记本")

# PO 式：2 行
page = FakePage()
assert "笔记本" in LoginPage(page).login("alice", "secret").search("笔记本")
```

### 5.2 实测输出

```text
=== 结构指标（三条用例合计）===
指标             脚本式      函数式      PO 式
每例调用数          8        8        8
三例代码行          35       17       14
用例内定位器         18       0        0
全文件定位器         18       6        6
改登录按钮          3        1        1
改搜索路径          3        1        1
```

调用序列三家完全一致，都是 8 步：

```text
goto /login → fill #username → fill #password → click #login-submit
→ goto /search → fill #search-input → click #search-submit → inner_text #result-list
```

这张表不是「PO 全面获胜」的宣传。它诚实地显示：函数式在「定位器集中」和「改一处选择器」上已经和 PO 打平。PO 的增量在另外两处——用例行数（17 → 14，且用例里没有 URL）和流程知识（`login()` 直接返回 `SearchPage`）。如果团队只有两三个页面、流程线性，函数式完全够用；页面一多、跳转一复杂，PO 的返回类型才开始还债。

### 5.3 真浏览器与假 Page 的分工

仓库自带 Chromium（`.pw-browsers/`，本次实测版本 159.0.8154.6），`labs/conftest.py` 会把它设成 `PLAYWRIGHT_BROWSERS_PATH`。所以：

- `test_po.py` 的 7 条用例**真的启动浏览器**，验证定位能命中、文字对得上、跳转发生了；
- `ch17_extras.py` 用假 Page，不启动浏览器，验证的只是「调用序列、定位器位置、改动点」这类结构问题，**不是真实渲染**。

为什么不干脆全用真浏览器：真 `Page` 不会把「这一秒发了哪些调用」暴露成一个可数的列表，而三种写法的差别恰恰在调用怎么被组织。假 Page 是量尺，不是替代品。两者各管一段，缺一段结论就不成立。

### 5.4 元测试护栏

`test_po.py` 最后一条 `test_locators_live_in_the_page_class`（`labs/ch17-po/test_po.py:64-69`）读的是源码与 property 对象，断言定位器以 property 暴露、用例里没有裸选择器。这条看着像元测试，但它是这一章唯一不会随时间失效的护栏：页面改版不会让它变红，只有人把选择器写回用例才会。

`test_extras.py` 则把实测数字钉住：脚本式用例内 18 个定位器、PO 式 0 个，登录按钮改名 3 行 vs 1 行。数字变了，说明三种写法的结构被改动了，测试会提醒你重新算账。

## 6. 自测

1. 为什么 `open()` 要返回 `self`？
2. 页面类里能不能写 `assert "买牛奶" in page.content()`？
3. `expect_path` 为什么不能直接拼字符串做 `endswith` 判断？
4. 一个页面有 30 个元素，全写成 property 有什么问题？
5. `login()` 应该返回 `self` 还是返回 `TodoPage`？判据是什么？
6. 为什么 `@property` 里不能写 `click()`？
7. 三种写法实测里，为什么每例的调用数都是 8？
8. 函数式已经复用了登录，PO 还多给了什么？
9. `test_locators_live_in_the_page_class` 为什么读源码，而不是跑一条业务用例？
10. 一个页面类写到 300 行，先拆什么？

## 附：自测答案

1. 返回 `self` 是为了链式调用，用例一行写完「打开 → 操作 → 断言」，读起来就是业务动作；不返回也能跑，但调用方要重复写变量名。
2. 不建议。`page.content()` 拿整页 HTML，断言会在无关元素里误命中；业务断言用可见文本或接口返回值，页面类只提供「拿到那个元素」的方法。
3. `endswith` 对带查询串的 URL 会误判（`/todos?page=2` 不以 `/todos` 结尾），而且中文路径容易被编码成 `%E4%B8%AD`；用 `expect(page).to_have_url(re.compile(...))` 让 Playwright 自己等、自己重试。
4. 会变成一个「元素字典」，用例仍然要自己组织顺序，等于把 locator 换了个写法。property 只留「会被多条用例反复用到的元素」，其余收进方法内部。
5. 看它是否离开当前页面。留在本页返回 `self`；跳到新页面返回新页面对象，例如 `LoginPage.login()` 返回 `TodoPage`。返回类型本身就是流程文档。
6. property 的语义是读值，读属性时触发点击会让调用方无法预料副作用，也没法在断言里安全地读。动作写成方法，名字用动词。
7. 因为三种写法组织的是同一套页面操作：登录 4 步、搜索 3 步、读结果 1 步。PO 挪走的是定位器与流程知识，不是页面操作本身；调用数相同恰好证明三种写法在「做同一件事」。
8. 两样：一是导航知识（`login()` 返回 `SearchPage`，用例不会漏掉下一步），二是用例里不再出现 URL（`path` 收进类）。定位器集中这一项，函数式已经做到了。
9. 因为要防的是「未来有人把选择器写回用例」，不是「今天这条业务能不能跑」。业务用例只能证明当前页面能用，读源码才能锁住分层约定；代价是它比较脆，重构测试文件时要同步改。
10. 先按「用户看到的页面」拆出第二个类，而不是按方法数量平均切。常见的第一刀是把导航（`go_todos`、`go_profile`）拆成组件或独立流程类；第二刀是把弹窗、下拉框拆成组件。

## 学生常问

**Q：页面类要不要按「页面」拆，还是按「组件」拆？**

A：先按页面拆，出现「同一块区域在三个页面重复」时再抽组件（导航栏、弹窗）。一上来就拆组件，通常拆出一堆只有一个方法的小类，反而更难找。

**Q：登录这种每条用例都要做的动作，放页面类还是夹具？**

A：动作放页面类（`LoginPage.login`），「什么时候登录」放夹具。本章的 `labs/ch17-po` 用夹具起浏览器、用例里显式调 `login()`；第 19 章会把登录态做成会话级夹具。

**Q：`base_url` 存类里还是存夹具里？**

A：存类里，但由夹具传进来。这样换环境只改一个变量，页面类不需要知道 `local` 还是 `staging`。

**Q：页面类要不要处理弹窗、广告、Cookie 横幅？**

A：要，但只在「它会挡住操作」的范围内。典型写法是在 `open()` 或动作方法里先关掉已知弹窗，再继续。不要为每个弹窗建一个页面类；弹窗是页面的一部分，不是独立页面。

**Q：一个页面类几百行，是不是 PO 模式不适合？**

A：通常是页面本身太大或职责没拆。先看方法名：如果一半是「导航到别的页面」，拆流程类；如果一半是「某个表格/弹窗的操作」，拆组件。PO 不要求一个页面一个类，它要求「一块页面职责一个类」。

## 面试题

**Q：说说你对 PO 模式的理解，它解决了什么问题？**

A：PO 把「页面结构」和「测试逻辑」分开：页面类封装定位与页面动作，用例只表达业务步骤。解决的问题是变更成本——元素变了只改页面类；以及可读性——用例读起来是业务语言。代价是多一层间接，页面少的时候会显得啰嗦。

**Q：页面类里放断言，你觉得合适吗？**

A：分两种。结构断言（这个元素可见、URL 到了某页）放页面类合适，因为它是「页面处于某状态」的定义；业务断言（金额、库存、状态机）留在用例里，因为它依赖业务规则，页面类不该知道。

**Q：PO 和 Screenplay 模式的区别？**

A：PO 以「页面」为中心，Screenplay 以「角色 + 任务」为中心（Actor 执行 Task，Task 由 Interaction 组成）。页面流程分支多、角色多时 Screenplay 更好扩展；页面数量有限、流程线性时 PO 更省事。多数团队用 PO 就够了。

**Q：怎么保证页面类不会退化成 locator 仓库？**

A：两条：一是用例里禁止出现 `page.locator/get_by_test_id`，用 lint 或一条元测试卡住；二是页面类只暴露「业务动作」（`add`、`login`），不暴露「元素」（`title_input`）——需要暴露元素说明动作没抽象到位。

**Q：PO 的缺点是什么？**

A：多一层间接，页面少时会显得绕；页面类容易越写越大，最后变成「什么都知道的上帝类」；定位器集中以后，一个错误的选择器会影响所有用例，错误传播更快。所以需要配合元测试、组件拆分和明确的断言边界。

**Q：怎么向老板证明 PO 改造值得做？**

A：别讲模式，讲数字。用本章的算法：三条用例脚本式 35 行、18 个定位器，PO 式 14 行、0 个；登录按钮改名从 3 处降到 1 处。再乘上用例数量和页面改版频率，就是可核对的工作量。前提是页面数量足够多，否则改造本身的成本收不回来。

## 延伸知识

- **`expect` 自带重试**：`expect(locator).to_contain_text()` 默认 5 秒内轮询，比 `assert locator.inner_text() == ...` 稳得多；页面类里的结构断言优先用它，`labs/ch17-po/po_pages.py:107-109` 的 `start_async` 就是等异步结果出现，而不是睡固定秒数。
- **`page.wait_for_url` 的匹配规则**：字符串走 glob（`**/todos`），正则走 `re.compile`。混用是最常见的「明明到了却超时」；`labs/ch17-po/po_pages.py:34-35` 用 `re.escape` 把路径转成正则再匹配，避免 `?` 和中文编码的坑。
- **页面类的组合优于继承**：`ProfilePage` 里持有一个 `NavBar` 组件对象，比继承 `BasePage` 再复制方法更清晰；本章为了讲继承才用 `BasePage`。文件里页面之间用返回新对象表达跳转（`labs/ch17-po/po_pages.py:127-130`），而不是继承。
- **locator 实例可以缓存**：Locator 只保存选择器与过滤链，每次动作/断言都重新解析 DOM，元素被替换后仍命中新节点（实测）。会「指向旧节点」的是 ElementHandle——那个才该换成 locator 或缓存选择器字符串；`labs/ch17-po/po_pages.py:89-91` 的 `items` 每次返回同一个选择器的新 Locator，不会抓住旧节点。
