# 第 19 章 · 前后置与浏览器复用

本章目标：让登录只做一次、浏览器只起一次，同时保证用例之间互不污染。做完你能说清 `storage_state` 到底存了什么，以及为什么「清理写在 yield 后面」还不够。

补充示例在 `labs/ch19-fixtures/ch19_extras.py`：四个演示都通过 `subprocess` 起真实 pytest 跑临时用例，下面引用的数字都是它当场打印的，不是估的。

## 1. 为什么「每条用例都登录」不能接受

10 条用例、每条登录 1.5 秒，就是 15 秒纯等待；100 条就是 2.5 分钟。更麻烦的是**不稳定**：登录接口抖一下，全线飘红，看起来像「测试挂了」。

这两个成本要分开算：等待时间是**线性叠加**的，失败放大是**非线性**的——一条登录失败会让后面所有用例一起 error。

实测这套用例（7 条）的耗时分布：

```powershell
.\.venv\Scripts\python.exe -m pytest labs\ch19-fixtures -q --durations=0
```

```text
7 passed in 2.66s
1.49s setup    labs/ch19-fixtures/test_reuse.py::test_state_file_has_session_cookie
0.63s teardown labs/ch19-fixtures/test_reuse.py::test_login_only_happened_once
0.13s call     labs/ch19-fixtures/test_reuse.py::test_todo_written_here_does_not_leak
0.06s setup    labs/ch19-fixtures/test_reuse.py::test_next_case_starts_clean
0.05s setup    labs/ch19-fixtures/test_reuse.py::test_anonymous_context_is_redirected
0.05s setup    labs/ch19-fixtures/test_reuse.py::test_page_starts_logged_in
0.05s setup    labs/ch19-fixtures/test_reuse.py::test_todo_written_here_does_not_leak
```

读法：`1.49s` 那条 setup 就是 `auth_state` 第一次构造，走完了打开登录页、填表、点登录、等跳转、存盘的全过程；其余用例的 setup 只有 `0.05–0.06s`，做的是「新建 context + 套 state」。按 1.49s 的量级估算，7 条用例若各自登录一次，要多付约 9 秒；现在整套 2.66 秒跑完。

### 两个成本不是一回事

等待时间是加法：多登录一次就多一段时间，用例越多越明显。

失败放大是乘法：登录夹具是**会话级**的，它一挂，所有依赖它的用例都拿不到 `page`，pytest 把它们记成 error 而不是 failed，用例正文一行都没跑。演示 3 的汇总就是这个形态——`1 failed, 1 passed, 2 errors`（本轮 0.11s，耗时随机器波动；`labs/ch19-fixtures/ch19_extras.py:279`）：4 条用例里只有 1 条正常跑完，1 条断言失败，另外 2 条因为夹具 setup 抛异常直接 error。

所以「少登录」不只是省时间，还是把 100 条用例的失败面从「100 条都可能挂」收敛到「1 个夹具挂不挂」。

所以要复用两样东西：

| 复用对象 | 生命周期 | 手段 |
| --- | --- | --- |
| 浏览器进程 | 整个会话 | session 级夹具 |
| 登录态 | 整个会话 | `context.storage_state()` |

注意表里没有「页面」：`page` 必须每条用例一个，它承载的是会变的 DOM 与导航状态。复用浏览器不等于复用页面，这条边界后面第 3 节还会讲。

## 2. storage_state 存了什么

先看真实文件。用 `--basetemp` 把 pytest 的临时目录固定下来，跑本章那条只读 state 的用例，就能把 `auth_state` 落盘的文件留下来：

```powershell
.\.venv\Scripts\python.exe -m pytest labs\ch19-fixtures -q -k state_file_has_session_cookie --basetemp=.tmp_state
```

文件长这样（`value` 换成了占位符，真实值是 32 位十六进制）：

```json
{
  "cookies": [
    {
      "name": "sid",
      "value": "<32 位十六进制>",
      "domain": "127.0.0.1",
      "path": "/",
      "expires": -1,
      "httpOnly": true,
      "secure": false,
      "sameSite": "Lax"
    }
  ],
  "origins": []
}
```

顶层只有两块：**cookies** 和 **origins**。`origins` 里按站点放 `localStorage` 的键值对。所以它既能恢复「服务端会话」，也能恢复「前端自己存的 token」。

字段逐个说：

| 字段 | 本次实测值 | 含义 |
| --- | --- | --- |
| `domain` / `path` | `127.0.0.1` / `/` | cookie 生效的主机与路径，匹配不上就不会被带上 |
| `expires` | `-1` | 会话 cookie，浏览器关闭即失效；服务端 TTL 另算 |
| `httpOnly` | `true` | JS 的 `document.cookie` 读不到，只能由浏览器自动携带 |
| `secure` | `false` | 因为站点是 http；上 https 后应为 `true` |
| `sameSite` | `Lax` | 跨站请求是否携带的限制 |

`origins` 是空数组，不是文件写漏了：本章 SUT 把登录态整个放在 `sid` cookie 里（`labs/_shared/mini_site.py:260` 把 session 记在服务端内存，`:261` 用 `Set-Cookie: sid=...; HttpOnly` 下发），页面脚本没有往 localStorage 写东西。换成把 token 放 localStorage 的站点，`origins` 就会有内容。

### 文件写到哪、什么时候写

本章的 `auth_state` 没有写死路径：`conftest.py:25` 用 `tmp_path_factory.mktemp("auth")` 建一个临时目录，文件名 `state.json`。于是每次跑 pytest 都落在新的临时根目录下：

- 不会污染仓库，也不存在「忘了加 .gitignore」的问题；
- 上一次的 state 不会残留，避免「昨天的 cookie 今天还在用」这种假通过；
- 想留下来排查，就用 `--basetemp=某个目录` 固定根目录，跑完直接打开看——第 7 节讲验证命令时用的就是这个办法。

写入只发生在 `context.storage_state(path=...)` 那一行（`conftest.py:33`）；之后夹具结束、context 关闭，都不会再写第二次。所以你在磁盘上看到的，永远只是「存盘那一刻」的快照。

用法就两步：

```python
# 存：登录一次
context.storage_state(path="auth.json")

# 用：每条用例新建 context 时套上
context = browser.new_context(storage_state="auth.json")
```

两步之间没有「引用关系」：`storage_state` 写文件是**序列化当时的 cookie jar**，之后再登录、再改 context，文件不会跟着变。这条在第 6 节用实测数据展开。

## 3. 三条隔离原则

1. **context 每条用例一个**，browser 会话级共享。context 相当于一个独立浏览器配置，cookie / localStorage / 缓存都隔离。本章 `page` 夹具在 `labs/ch19-fixtures/conftest.py:39-44`：建 context、建 page、`yield`，结束后 `close()`。
2. **写操作要能被感知**：某条用例改了自己的待办，不能影响下一条——靠 context 隔离，不靠「跑的时候小心点」。`test_reuse.py:38-45` 专门造了一条待办，下一条用例（`:48-53`）仍然从干净页面开始。
3. **匿名场景单独开 context**：测「未登录被拦截」时不能复用带 cookie 的 context，否则永远测不出问题。`anon_page`（`conftest.py:47-52`）就是不带 `storage_state` 的干净上下文。
4. **清理必须写在 `finally` 里**：`yield` 之后的代码只在「夹具已经走到 yield」时才由 pytest 推进；如果准备阶段就抛异常，后面的 close 不会执行。这条是第 5 节的主题。

这四条其实是一件事的两面：**该共享的共享（browser、登录态），该独立的独立（context、page、造出来的数据）**。判断标准只有一句——「这条用例改了它，下一条会不会受影响？」会，就不能放会话级。

反例：为了省事把 `page` 提成 session 级。第一条用例 `goto` 到待办页，第二条用例拿到的是同一个 page，它已经在待办页了，于是「打开首页应看到登录表单」「列表里应该只有 0 条」这类断言全部失真，而且失真是静默的——没有报错，只是结论错了。

正例就是本章：`browser` 共享、`page` 每例一个，两个夹具在 `conftest.py:34-44` 挨着定义，改的时候一眼能看出边界在哪。

## 4. 为什么 session 级夹具只构造一次

pytest 的夹具不是「每次用到就调一次函数」，而是按**作用域缓存求值结果**：同一个夹具在同一作用域内只求值一次，结果放进该作用域的缓存，后续用例直接取缓存。`session` 作用域的缓存在整场测试结束时才清；`function` 作用域的缓存每条用例结束就清。

所以构造次数只由两件事决定：**夹具的 scope**，以及**这一轮实际跑了多少条用例**。跟「被测函数里调用了几次」无关。

`labs/ch19-fixtures/ch19_extras.py:224-246` 的演示 1 把这两个变量都跑了一遍：临时用例集里 `db` 是 session 级、`conn` 是 function 级，3 条用例都依赖 `conn`。

```text
跑全部 3 条用例：db 构造 1 次，conn 构造 3 次
只跑 2 条用例（-k 过滤）：db 构造 1 次，conn 构造 2 次
```

第一次运行打印的事件顺序（`ch19_extras.py:242-243` 对次数做了断言）：

```text
[setup] db 构造（session 级）
[setup] conn 构造（function 级）
[case] test_one
[teardown] conn 销毁（function 级）
[setup] conn 构造（function 级）
[case] test_two
[teardown] conn 销毁（function 级）
[setup] conn 构造（function 级）
[case] test_three
[teardown] conn 销毁（function 级）
[teardown] db 销毁（session 级）
```

三个结论都能从这段输出直接读出来：

- `db` 只出现一次 setup，说明 session 级缓存跨用例生效；
- `conn` 出现三次，且每次都在下一条用例之前销毁，说明 function 级缓存按用例清；
- 销毁顺序是 `conn` 先、`db` 后，也就是**后构造的先销毁**（LIFO）。这不难理解：`conn` 依赖 `db`，`db` 必须活到最后一个用它的夹具结束。

`-k` 只筛选用例，不改变作用域：筛到 2 条时 `db` 仍是 1 次，`conn` 变成 2 次。这一点常被误解成「`-k` 会让夹具也跟着少建」，实测否定了。

### 为什么不干脆都用 session 级

能省构造次数，但省错了地方。scope 的选择跟「贵不贵」有关，更跟「能不能被改」有关：

| 夹具内容 | 建议 scope | 理由 |
| --- | --- | --- |
| 浏览器进程、登录态、只读配置 | session | 构造贵，而且用例本来就不该改它 |
| 数据库连接池 | session | 建连慢；但每条用例要用事务回滚兜底 |
| page / context / 临时目录 | function | 承载可变状态，必须每例一份 |
| 用例自己造的业务数据 | function | 用例之间不能互相看见 |

判断顺序是：先问「构造一次贵不贵」，再问「用例会不会改它」。只有「贵」且「不改」才用 session；只要用例会改，就降到 function。本章 `auth_state` 两条都满足（登录要 1.49s、state 只读），`page` 两条都不满足（建 context 只要几十毫秒、每条用例都在上面点来点去）。

对照本章的真实夹具：`auth_state` 声明为 `scope="session"`（`conftest.py:22`），所以 7 条用例共用一次登录；`page` 没写 scope，默认 function（`conftest.py:39`），所以每条用例新建 context。这正是第 1 节耗时表里 1.49s 只出现一次、0.05s 出现多次的原因。

## 5. 为什么 yield 之后的清理一定会执行

`yield` 夹具本质是一个**生成器**。pytest 在准备阶段调用 `next()`，生成器跑到 `yield` 停住，把值交给用例；用例结束后，pytest 在终结器里再 `next()` 一次，生成器从 `yield` 继续往下跑——这就是「清理」的执行时机。

关键点：这个「再推一次」是 pytest 做的，不是用例做的，所以**用例断言失败也照推**。演示 2（`ch19_extras.py:251-266`）只放了一条用例，夹具在 `yield` 前后各打一行：

```text
实际输出顺序：
    1. [1] yield 之前：准备资源
    2. [test] 用例正文
    3. [2] yield 之后：清理（用例结束后才执行）
```

顺序断言在 `ch19_extras.py:261-264`：必须恰好三行，且第 1 行是准备、第 2 行是正文、第 3 行是清理。清理排在正文后面，不依赖用例自己写 `finally`。

那「用例失败」呢？演示 3（`ch19_extras.py:272-295`）里有一条故意 `assert 1 == 2` 的用例、一条正常用例、两条夹具 setup 就失败的用例。夹具把每个动作追加进日志文件，跑完再读回来：

```text
pytest 退出码 1（有一条用例故意失败）；汇总：1 failed, 1 passed, 2 errors in 0.11s
夹具与用例写下的日志：
     1. setup:tracked
     2. body:test_fails_on_purpose
     3. teardown:tracked
     4. setup:tracked
     5. body:test_second_passes
     6. teardown:tracked
     7. setup:boom
     8. teardown:boom
     9. setup:boom_unsafe
```

第 2、3 行是重点：正文失败之后，`teardown:tracked` 仍然被写下来了。第 7、8 行是第二个重点：`setup:boom` 这个夹具在 `yield` **之前**就 `raise`，但它把 `yield` 包在 `try/finally` 里（`ch19_extras.py:106-112`），所以 `teardown:boom` 照样执行。

第 9 行之后什么都没有：`setup:boom_unsafe`（`ch19_extras.py:115-119`）同样在 `yield` 之前失败，但**没写** `try/finally`，于是清理代码一次也没跑。统计断言在 `ch19_extras.py:290-294`：

```text
统计：tracked 清理 2 次（2 条用例各 1 次），boom 清理 1 次，unsafe 清理 0 次
```

所以准确的说法是两句话，不是一句：

1. 只要夹具**走到了 `yield`**，pytest 就会在用例结束后推进它，用例失败也推进；
2. 如果夹具在 `yield` **之前**失败，生成器根本没停在 `yield`，pytest 没有「后半段」可推——准备阶段拿到的资源必须在 `try/finally` 里释放。

第 2 条对应到真实夹具就是 `auth_state`：它在 `conftest.py:26-34` 建了 context，中间任何一步（打开登录页、点登录、等跳转）抛异常，`context.close()` 都不会执行。稳妥写法是把 `new_context()` 之后的所有代码包进 `try/finally`，或者用 `with` 管理。

## 6. 为什么 storage_state 能跨 context 复用

分三步看：

1. **存**：登录后 `context.storage_state(path=...)` 把 context 的 cookie jar（含 `httpOnly` 的 cookie）和各 origin 的 localStorage 序列化成 JSON。写文件是「当时的拷贝」，不是活引用（`ch19_extras.py:320-334` 的模型用 `json.loads(json.dumps(...))` 做了同样的深拷贝）。
2. **恢复**：`browser.new_context(storage_state=...)` 把这个 JSON 读回去，cookie 塞进新 context 的 cookie jar，localStorage 的键值按 origin 写回。所以新 context 第一次打开站点就是已登录状态。
3. **使用**：后续请求由浏览器自动带上 `sid`。它是 `httpOnly`，页面脚本读不到，但浏览器会带——这正是「用 JS 检查登录态」不可靠的原因。

第 2 步有直接证据：`test_reuse.py:26-29` 只做了 `page.goto(f"{site}/todos")`，没有填表、没有点登录，就断言页面上的当前用户是 `alice`。这个 `page` 来自 `conftest.py:39-44`，context 是 `browser.new_context(storage_state=str(auth_state))` 建的。

演示 4 先把本章真实用例跑一遍，把 `auth_state` 落盘的 state 文件留下来（`ch19_extras.py:353-370`），再打印它的结构：

```text
真实用例：1 passed, 6 deselected in 4.70s
顶层键：['cookies', 'origins']
    cookie sid=4124e7d0… domain=127.0.0.1 path=/ httpOnly=True
    origins=[]（本章 SUT 只把登录态放 cookie）
```

然后用一个 40 行的模型验证「快照」语义（`ch19_extras.py:373-412`）：存盘 → 再登录一次换 token → 旧文件是否变化：

```text
模型：存盘之后再次登录，旧文件是否变化 = False
    旧文件 token=token-1，新文件 token=token-2（快照停在存盘那一刻）
模型：新 context 只拿 state 文件恢复 → whoami = alice
模型：只恢复 cookie、丢掉 localStorage → whoami = None
```

最后一行说明的是边界：如果应用靠 localStorage 里的 token 判断登录，而恢复时只塞了 cookie，页面会显示未登录。这不是 `storage_state` 的缺陷，是「恢复不全」——所以要么整体用 state 文件恢复，要么手动补齐 localStorage，不能只补一半。

再看真实文件里的 `expires: -1`：这是**会话 cookie**，浏览器关掉就没了；而服务端 session 什么时候失效，由服务端自己决定，跟这个字段无关。本章 SUT 把 session 存在进程内存、脚本里没有过期逻辑（`labs/_shared/mini_site.py:260`），所以只要服务不重启，state 文件就还有效。真实服务端通常会设 TTL，判断依据应该是服务端返回 401，而不是本地文件的 `expires`。

### 恢复之后先查三件事

state 恢复失败时，按这个顺序查，比盯着页面猜快得多：

1. **cookie 在不在**：打印 `len(context.cookies())`，确认 `sid` 存在，且 `domain` 与当前站点的 host 一致（`127.0.0.1` 和 `localhost` 是两个域，互相不认）；
2. **localStorage 有没有**：`page.evaluate("localStorage.length")`。前端如果靠 token 判断登录，这里不能是 0；
3. **服务端认不认**：直接 `page.goto` 一个需要登录的页面，看是 200 还是被 302 回登录页。302 说明 cookie 带了但服务端 session 已失效，该重新登录，而不是改脚本。

本章 `test_state_file_has_session_cookie`（`test_reuse.py:18-23`）做的是第 1 步的文件版：读 state 文件、断言 cookie 名里有 `sid`。第 3 步则被 `test_anonymous_context_is_redirected`（`test_reuse.py:32-35`）从反面覆盖：不带 state 的 context 必须被跳回 `/login`，说明服务端确实在检查会话。

## 7. 本章实操

`labs/ch19-fixtures/`：

| 文件 | 作用 |
| --- | --- |
| `conftest.py` | `auth_state`（会话级、只登录一次）、`page`（恢复登录态）、`anon_page`（干净上下文） |
| `test_reuse.py` | 7 条：state 里有 `sid`、page 直接进待办、匿名被跳登录、写入不串台、下一条用例干净、browser 复用、只登录一次 |
| `ch19_extras.py` | 4 个演示：作用域与构造次数、yield 清理顺序、失败也清理、state 快照 |

跑法：

```powershell
# 主线用例
.\.venv\Scripts\python.exe -m pytest labs\ch19-fixtures -q

# 补充演示（会再起几个临时 pytest 进程，约 8 秒）
.\.venv\Scripts\python.exe labs\ch19-fixtures\ch19_extras.py
```

通过标准：

- 主线输出 `7 passed`（本轮 2.66s，随机器波动）；
- 演示脚本最后打印「四个演示全部通过」，退出码 0；中途任何一条断言不符会直接 `AssertionError`；
- `test_login_only_happened_once`（`test_reuse.py:64-69`）校验 state 文件存在且非空，配合会话级夹具的构造次数，说明登录没有重复做。

演示脚本的输出集中在四段：`1/3`（构造次数）、`准备 → 正文 → 清理`（顺序）、`1 failed, 1 passed, 2 errors` 与 9 行日志（失败清理）、`['cookies', 'origins']` 与 `whoami`（快照）。写笔记、回答别人时，直接引这四段，不要凭印象说「应该是」。

本轮四个演示的关键输出（原样摘录；耗时随机器变化）：

```text
跑全部 3 条用例：db 构造 1 次，conn 构造 3 次
只跑 2 条用例（-k 过滤）：db 构造 1 次，conn 构造 2 次
1. [1] yield 之前：准备资源
   2. [test] 用例正文
   3. [2] yield 之后：清理（用例结束后才执行）
pytest 退出码 1（有一条用例故意失败）；汇总：1 failed, 1 passed, 2 errors in 0.11s
统计：tracked 清理 2 次（2 条用例各 1 次），boom 清理 1 次，unsafe 清理 0 次
真实用例：1 passed, 6 deselected in 4.70s
顶层键：['cookies', 'origins']；模型：存盘之后再次登录，旧文件是否变化 = False
```

## 8. 常见坑

**坑 1：以为存完 state，后续登录会把文件更新。**

- 现象：换了账号或 token 重新登录，再用 `page` 跑，身份还是旧的。
- 根因：`storage_state` 是序列化快照，写文件那一刻就固定了；之后再登录只改内存里的 context。
- 处理：需要新身份就重新 `storage_state(path=...)` 覆盖，或删文件让会话级夹具重跑。实测见 `ch19_extras.py:390-397`：存盘后换 token，旧文件内容不变。

**坑 2：session 级夹具返回可变对象，被用例改了。**

- 现象：单条跑过，一起跑挂；后一条用例看到前一条造的数据。
- 根因：session 级夹具只构造一次，所有用例拿到同一个对象（演示 1 里 `db` 构造 1 次就是这个意思）。
- 处理：会话级夹具只放只读配置；可变数据要么每条用例新建，要么用 `copy.deepcopy()` 发副本。

**坑 3：`anon_page` 图省事写成复用 `page`。**

- 现象：「未登录会被拦截」永远通过，或反过来一直跳登录页。
- 根因：`page` 的 context 套了 `storage_state`，请求自动带 `sid`，服务端认为已登录。
- 处理：匿名场景必须新建不带 state 的 context，本章 `conftest.py:47-52` 就是这么写的；对应断言在 `test_reuse.py:32-35`。

**坑 4：清理写在 `yield` 之后，却没包 `try/finally`。**

- 现象：夹具准备阶段报错时，临时文件、浏览器 context、端口都没释放，下一轮跑出「地址已被占用」。
- 根因：生成器没走到 `yield`，pytest 不会推进后半段。
- 处理：`new_context()` 之后立刻进 `try`，`finally` 里 `close()`；实测 `unsafe` 夹具清理 0 次（`ch19_extras.py:115-119`、`:293`）。

**坑 5：存的时候用 `localhost`，跑的时候用 `127.0.0.1`。**

- 现象：明明刚登录，换个地址就跳登录页。
- 根因：cookie 按 `domain` 匹配，两个主机名是不同的域；本章 SUT 只监听 `127.0.0.1`（`labs/_shared/mini_site.py:285`），state 里的 `domain` 也是它。
- 处理：全链路统一 host，别在一个用例里混用两种写法。

**坑 6：只恢复 cookie，没恢复 localStorage。**

- 现象：接口返回 200，页面仍显示未登录或按钮不可用。
- 根因：前端从 localStorage 取 token 判断登录，cookie 只用于服务端会话。
- 处理：用 `storage_state` 整体恢复；确实要手动塞时，cookie 和 localStorage 一起补。模型复现见 `ch19_extras.py:409-412`（丢掉 localStorage 后 `whoami` 变 `None`）。

**坑 7：把 state 文件放到仓库里还提交了。**

- 现象：同事拉到代码后跑出「已登录成别人」；token 出现在提交历史里。
- 根因：state 里是活会话 cookie，等价于账号凭据。
- 处理：本章 state 落在 pytest 的临时目录（`conftest.py:25` 的 `tmp_path_factory`），天然不入库；一旦改成固定路径如 `auth.json`，要同步加进 `.gitignore`（当前 49 行的 `.gitignore` 里没有这类条目）。

**坑 8：会话级夹具依赖函数级夹具，直接报 `ScopeMismatch`。**

- 现象：夹具定义看着没问题，一跑就 `ERROR at setup`，一条用例都没执行。
- 根因：pytest 不允许小作用域的对象被大作用域长期持有——session 级夹具要活 7 条用例，而它依赖的 function 级夹具每条用例结束就销毁。用临时文件复现（`scope="session"` 的 `login` 请求函数级 `token`），报错原文是 `ScopeMismatch: You tried to access the function scoped fixture token with a session scoped request object.`，汇总 `1 error in 0.03s`。
- 处理：把被依赖的夹具提到同等或更大的作用域（`token` 也改成 session），或者别在会话级夹具里请求函数级夹具——本章 `auth_state` 只依赖 `browser` 和 `tmp_path_factory`（都是 session 级），所以没有这个问题（`conftest.py:22-25`）。

## 9. 自测

1. `storage_state` 文件顶层有哪两块？本章实测哪一块是空的，为什么？
2. session 级夹具在 3 条用例里构造几次？只跑其中 2 条呢？
3. 为什么 `page` 是函数级、`browser` 是会话级？用实测耗时说明。
4. `yield` 之后的清理由谁推进？用例失败时还执行吗？
5. 夹具在 `yield` 之前抛异常，`yield` 之后的 `close()` 会执行吗？正确写法是什么？
6. 两个有依赖关系的夹具，销毁顺序是什么？演示 1 里谁先销毁？
7. `storage_state` 存完再登录，文件会变吗？要更新怎么办？
8. 只恢复 cookie、不恢复 localStorage，可能出现什么现象？
9. 测「未登录被拦截」时直接复用 `page` 会怎样？应该用什么？
10. state 里 `expires` 是 `-1`，是否意味着这份登录态永不过期？该用什么判断它失效了？

## 附：自测答案

1. `cookies` 和 `origins`。本章实测 `origins` 是 `[]`：SUT 把登录态放在 `sid` cookie 里（`labs/_shared/mini_site.py:260-261`），页面脚本没写 localStorage。换成 token 存前端的站点，这一块就有内容。
2. 3 条用例时构造 1 次；只跑 2 条还是 1 次。`-k` 只筛用例，不改变 session 作用域的缓存（实测 `1/3` 与 `1/2`，`ch19_extras.py:242-243`）。
3. `browser` 启动一次要 1 秒以上，会话级复用；`page`/`context` 承载会变的状态（cookie、DOM、导航），函数级才能保证互不污染。实测登录夹具首次 1.49s，之后每条用例建 context 只要 0.05–0.06s。
4. 由 pytest 的夹具终结器推进：用例结束后它再 `next()` 一次生成器。用例失败也执行——演示 3 的日志里，失败用例后面仍有 `teardown:tracked`（`ch19_extras.py:284-291`）。
5. 不会。生成器没停在 `yield`，pytest 没有后半段可推。正确写法是把 `yield` 包进 `try/finally`，在 `finally` 里释放资源；演示里 `boom` 清理 1 次、`unsafe` 清理 0 次（`ch19_extras.py:106-119`）。
6. 后构造的先销毁（LIFO）。演示 1 里 `conn` 依赖 `db`，三条用例的 `conn` 各自销毁完之后，`db` 最后销毁。
7. 不会变。文件是序列化那一刻的快照；要更新就重新调用 `storage_state(path=...)` 覆盖。模型实测：换 token 后旧文件仍是 `token-1`（`ch19_extras.py:393-397`）。
8. 服务端会话可能仍然有效（cookie 在），但前端读不到 token，页面显示未登录或功能不可用；模型里 `whoami` 从 `alice` 变成 `None`（`ch19_extras.py:405-412`）。
9. 会一直「已登录」，用例永远通过——测的是假象。必须用不带 `storage_state` 的干净 context，即本章的 `anon_page`（`conftest.py:47-52`）。
10. 不是。`-1` 只说明它是会话 cookie（浏览器关掉就丢），服务端 session 何时失效由服务端决定，跟这个字段无关；本章 SUT 把 session 放进程内存、脚本里没有过期逻辑（`labs/_shared/mini_site.py:260`）。判断依据应该是服务端返回 401 或跳登录页，不是本地文件的 `expires`。

## 学生常问

**Q：登录态多久会过期？用例跑一半失效怎么办？**

A：看服务端 session 的 TTL，不看 state 文件的 `expires`（本章实测是 `-1`，只是会话 cookie）。本章 SUT 把 session 存在进程内存、没有过期逻辑（`labs/_shared/mini_site.py:260`），所以只有重启服务才会失效；真实服务端会设 TTL。工程做法是：夹具记录存 state 的时间，超过阈值就重登；或者用例里发现 401 就重登一次再重试当前步骤。

**Q：能不能用 API 登录拿 token，再塞进 localStorage，跳过 UI 登录？**

A：可以，而且更快更稳。前提是「登录 UI 本身不在被测范围」。如果这轮要测登录页，就必须走 UI 登录，不能抄近路。塞的时候注意别只塞 cookie——前端若从 localStorage 取 token，两处都要有。

**Q：并发跑用例时，共享一个 auth_state 会有问题吗？**

A：读没问题，写有问题：多个 worker 同时刷新同一个 state 文件会互相覆盖，可能读到半截 JSON。并发场景下让每个 worker 自己登录、自己存，文件名带上 worker id；或者只在主进程登录一次，worker 只读不写。

## 面试题

**Q：你们怎么做测试用例之间的数据隔离？**

A：三层：进程层（每 worker 独立 browser）、上下文层（每条用例新 context，套 storage_state 恢复登录）、数据层（造数据带唯一前缀，用例结束删掉自己造的）。只做其中一层都会出现「单独跑过、一起跑挂」。

**Q：浏览器复用能省多少时间？有什么风险？**

A：本章实测 7 条用例：登录夹具首次 1.49s 只付一次，之后每条用例建 context 0.05–0.06s；若每条都重新登录，按同一量级估算要多付约 9 秒。风险是状态泄漏：上一条用例改动没被清理，下一条看到脏数据。所以复用 browser 必须配 context 隔离，两者是绑定的。

**Q：session 级夹具失败了，怎么让报错更可读？**

A：在夹具里显式断言并带上上下文（接口返回码、URL、截图路径），而不是让 `AttributeError: 'NoneType'` 冒到用例里。夹具失败信息是整批用例唯一的线索，值得多写两行；本章 `conftest.py:35` 就断言了 state 里必须有 cookie。

**Q：`context.storage_state()` 和手动 `add_cookies()` 怎么选？**

A：要恢复「完整登录态」（cookie + localStorage）用 `storage_state`；只需要塞一个 token 进 cookie 时 `add_cookies` 更直接。手动塞的风险是漏掉 localStorage，出现「cookie 有但页面还是未登录」。

## 延伸知识

- **`--durations=0` 是找慢夹具的最快手段**：本章跑一次就能看到 `auth_state` 的 setup 占 1.49s、排第一，其余 setup 都在 0.06s 以下。优化前后对比也用同一条命令，别凭感觉。
- **`--basetemp` 能把夹具落盘的文件留下来**：`tmp_path_factory` 默认每次清空，排查 state 内容时用 `--basetemp=某目录` 跑一次，就能直接打开 `state.json` 看（`ch19_extras.py:353-370` 就是这么拿真实快照的）。注意别把 basetemp 指到仓库里，否则多出一堆未跟踪文件。
- **`httpOnly` 的 cookie 只能由浏览器带**：本章 state 里 `httpOnly: true`，`document.cookie` 读不到它，所以「用 JS 读 cookie 判断登录」在这类站点上必然失败；要判断登录态，看页面元素或调一个需要鉴权的接口。
- **`-k` 只筛用例，不动作用域**：筛掉一半用例后，session 级夹具仍然只构造 1 次，function 级则按剩下几条构造几次（实测 `1/3` 与 `1/2`）。写「构造次数」的断言时，要把这一点算进去。
