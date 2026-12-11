# 第 20 章 · 数据驱动与多用例管理

本章目标：把「一条用例一个函数」改成「一张表管一批用例」。做完你能说清什么该参数化、什么不该。

## 1. 什么该参数化

同一个动作、不同输入、不同期望——这是参数化的典型场景：

```yaml
- id: login-ok
  title: 正确账号能登录
  action: login
  params: { username: alice, password: secret }
  expect: { path: /todos, user: alice }
- id: login-bad-password
  title: 密码错误停在登录页
  action: login
  params: { username: alice, password: nope }
  expect: { path: /login, error: 用户名或密码错误 }
```

相反的，**流程不同、断言不同、前置不同**的用例不要硬塞进一张表，塞进去的结果是一堆 if/else。

判断标准：**处理器（action）能不能复用**。能复用就参数化，不能就单独写。

### 1.1 为什么先算「动作复用率」

参数化不是免费的。一条用例从 Python 函数变成 YAML 字典，你失去的是 IDE 补全、断点调试、重命名重构，换来的是「加用例不改代码」。这笔交易只在**同一个处理器被多条用例复用**时划算，所以动手前先数两个数：这批用例用到几个 action、每个 action 被几条用例使用。

从 `cases.yaml` 摘登录那两条（`labs/ch20-data-driven/cases.yaml:3`）：

```yaml
- id: login-ok
  title: 正确账号登录后进入待办页
  action: login
  params: { username: alice, password: secret }
  expect: { path: /todos, current_user: alice }

- id: login-bad-password
  title: 密码错误时留在登录页并提示
  action: login
  params: { username: alice, password: wrong }
  expect: { path: /login, error: 用户名或密码错误 }
```

两条用例的动作、参数形状、断言键完全同构，只有取值不同——这是参数化最干净的形态。再看真实分布，`ch20_extras.py` 第 1 段（`labs/ch20-data-driven/ch20_extras.py:29`）直接 `load_cases()` 后做 `Counter`：

```
cases = 8, handlers = 6
  add_todo        1
  login           2
  open_anonymous  1
  open_profile    1
  pick_row        1
  search          2
被两条以上用例复用的动作：['login', 'search']
一条动作只有一条用例：['add_todo', 'open_anonymous', 'open_profile', 'pick_row']
```

这里有个反直觉的结论：8 条用例只覆盖 6 个动作，真正被复用的只有 `login` 和 `search`，各 2 条；`add_todo`、`pick_row`、`open_profile`、`open_anonymous` 都是「一个动作一条用例」。也就是说这批数据里有一半条目，参数化省下的代码是 0。

**判断标准**：一个 action 被 ≥2 条用例共享、且这些用例只有 `params`/`expect` 不同 → 参数化划算。独占 action 占比过半时，表驱动的收益不在省代码，而在「用例清单一眼看完 + 报告按 id 分组」。把这两件事分开讲，才不会把「用了 YAML」误当成「做了数据驱动」。

## 2. 表驱动的三个部件

| 部件 | 职责 | 出错时给什么 |
| --- | --- | --- |
| 数据（YAML） | id / 标题 / 动作 / 参数 / 期望 | 哪条用例、哪个字段缺 |
| 执行器（runner） | 按 action 分派，收集结果 | 哪条用例、哪一步、什么异常 |
| 报告 | total / passed / failed + 明细 | 失败的完整信息 |

关键设计：**执行器不认识业务，只认识 action 名**。加一条用例不需要改 Python，加一种新动作才需要。

```python
HANDLERS = {"login": do_login, "add_todo": do_add_todo, "search": do_search,
            "open_anonymous": do_open_anonymous}

def run_case(page, site, case):
    try:
        detail = HANDLERS[case["action"]](page, site, case.get("params") or {}, case.get("expect") or {})
        return Result(case["id"], case["title"], True, detail)
    except Exception as exc:
        return Result(case["id"], case["title"], False, f"{type(exc).__name__}: {exc}")
```

`except Exception` 在这里是正确的：一条用例炸了不能中断整批，但必须把异常**收进结果**，不能吞掉。

### 2.1 为什么校验要放在导入期

`CASES = load_cases()` 写在模块顶层（`labs/ch20-data-driven/test_data_driven.py:16`），pytest 收集到这个模块时就会执行它。数据一坏，报的是 collection error，一条用例都不跑；如果把校验推迟到每条用例执行时，你得跑完前 5 条才发现第 6 条 id 重复，而且这个错误会被 `run_case` 的 `except Exception` 收成一条 FAIL——报告上看起来像页面挂了，实际是 YAML 写错了。

校验本体只有 8 行（`labs/ch20-data-driven/runner.py:34`）：

```python
def load_cases(path: Path | str = DEFAULT_CASES) -> list[dict[str, Any]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("用例文件最外层必须是列表")
    ids = [case.get("id") for case in data]
    if len(ids) != len(set(ids)):
        raise ValueError("用例 id 不能重复")
    return data
```

两个检查都发生在 `safe_load` 之后、返回之前，没有一行浏览器操作。拿它去喂坏文件（`labs/ch20-data-driven/ch20_extras.py:65` 用 `tempfile` 造文件，调的是真实的 `load_cases`）：

```
  顶层是 dict -> ValueError: 用例文件最外层必须是列表
  id 重复     -> ValueError: 用例 id 不能重复
```

代价要说清：一个坏 YAML 会挡住整批用例，包括本来能跑的那些。这是故意的——数据文件的错误是系统性的，放它过去只会污染报告。

**判断标准**：数据文件的错应该在「收集阶段」暴露，业务失败才在「执行阶段」暴露。两者混在同一个 ERROR/FAIL 里，看报告的人分不清该修 YAML 还是修页面。

### 2.2 为什么失败要收进 Result 而不是抛出去

`run_all` 是一个裸 for 循环（`labs/ch20-data-driven/runner.py:144`），try 不在它里面，而在 `run_case`（`labs/ch20-data-driven/runner.py:137`）。这个位置决定了失败的爆炸半径：异常在 handler 调用处被截住，转成 `Result(ok=False)` 放回列表，循环继续跑下一条。

```python
def run_case(page: Page, site: str, case: dict[str, Any]) -> Result:
    action = case.get("action")
    handler = HANDLERS.get(action)
    if handler is None:
        raise ValueError(f"用例 {case.get('id')!r} 的 action={action!r} 没有对应处理器，可选：{sorted(HANDLERS)}")
    try:
        detail = handler(page, site, case.get("params") or {}, case.get("expect") or {})
    except Exception as exc:  # noqa: BLE001 - 批量执行要把失败收进结果
        return Result(case["id"], case.get("title", ""), False, f"{type(exc).__name__}: {exc}")
    return Result(case["id"], case.get("title", ""), True, detail)
```

extras 第 5 段（`labs/ch20-data-driven/ch20_extras.py:85`）把两个假处理器注册进真实的 `runner.HANDLERS`，再用真实的 `run_all` 跑三条，中间那条是 `1/0`：

```
  [PASS] demo-ok 第一条正常 收到 params={'n': 1}
  [FAIL] demo-boom 第二条炸 ZeroDivisionError: division by zero
  [PASS] demo-tail 第三条照跑 收到 params={'n': 3}
  结果条数 3 / 用例条数 3
  summary = {'total': 3, 'passed': 2, 'failed': 1}
```

三行结果、条数 3/3、`summary` 三个数字——这就是契约：**一批 N 条跑完，结果列表长度必须恒等于 N**。第 136 行的 `raise` 在 try 外面也不是漏网：未知 action 属于「数据/代码契约错」，该整批停；handler 内部的断言失败才是「业务失败」，才该降级成一条 FAIL。

**判断标准**：结果条数 < 用例条数，说明有异常从批处理里漏出去了，先查 `run_case` 的 try 边界有没有被人挪到 `run_all` 外层。

## 3. 失败要能定位

三条硬要求：

1. **id 唯一且短**：`login-bad-password` 比 `test_3` 有用；
2. **失败不中断**：一条挂了继续跑，最后汇总；
3. **详情带类型**：`TimeoutError: Locator.click: Timeout 30000ms exceeded` 比 `失败` 有用。

## 常见坑（8 条）

以下 8 条都能在 `labs/ch20-data-driven/` 里找到对应的代码位置或复现输出，不是经验之谈。

**坑 1：`expect` 写成空字典，用例 PASS 但一个断言都没跑**

- 症状：把页面改坏，用例照样绿；报告里 detail 是「登录流程符合预期」。
- 原因：`run_case` 取期望用的是 `case.get("expect") or {}`（`labs/ch20-data-driven/runner.py:138`），而 `do_login` 的三段断言各自挂在 `if "path" in expect_spec` 这类守卫下（`labs/ch20-data-driven/runner.py:61`）。三个键一个都没有，三个 if 全跳过，直接 return 成功字符串。
- 怎么查：extras 第 6 段（`labs/ch20-data-driven/ch20_extras.py:141`）用一个只记录调用、不做真断言的 `FakePage` 跑真实的 `do_login`，传 `{}`：

```
  do_login 返回：'登录流程符合预期'
  page 实际调用：['goto:http://stub/login', 'fill:用户名=alice', 'fill:密码=secret', 'click:button/登录', 'wait:load']
  path / error / current_user 三个 if 全部没命中 -> 没有任何断言
```

看到「只有 goto/fill/click，没有 expect_text」就说明断言一次没执行。根治办法是在 `load_cases` 里补一句空期望检查。

**坑 2：id 前缀和 action 对不上，报告按 id 排序后同一动作散成三处**

- 症状：`pick_row` 的用例夹在 `login-*` 与 `search-*` 中间，扫一遍看不出「这个动作挂了几条」。
- 原因：约定是「动作-场景」，但 `table-pick-first` 的前缀是 `table` 不是 `pick`，`profile-name` 的前缀是 `profile` 不是 `open`，`logout-guard` 的前缀是 `logout` 不是 `open`（`labs/ch20-data-driven/cases.yaml:33`、`:39`、`:45`）。
- 怎么查：extras 第 2 段（`labs/ch20-data-driven/ch20_extras.py:41`）直接比 `action.split("_")[0]` 与 `id.split("-")[0]`：

```
  table-pick-first     action=pick_row        前缀=table    -> MISMATCH
  profile-name         action=open_profile    前缀=profile  -> MISMATCH
  logout-guard         action=open_anonymous  前缀=logout   -> MISMATCH
不一致 3 条：['table-pick-first', 'profile-name', 'logout-guard']
```

这不是「必须改」的错——`logout-guard` 确实比 `open-anonymous` 好读。要的是**统一**：要么全部按 action 前缀，要么承认 id 是给人读的、报告里另加一列 action。

**坑 3：新增处理器签名不一致，TypeError 被收成「业务失败」**

- 症状：新 handler 单独调用能跑，一进 `run_all` 就 FAIL，detail 是 `TypeError: do_xxx() missing 1 required positional argument`。
- 原因：`run_case` 只有一种调用式 `handler(page, site, params, expect)`（`labs/ch20-data-driven/runner.py:138`）。签名不一致不会在注册时报错——`HANDLERS` 只是个字典，不校验签名——只会在跑到那条时炸，而炸出来的 TypeError 又被 `except Exception` 收进 Result，看起来跟断言失败没区别。
- 怎么查：extras 第 3 段（`labs/ch20-data-driven/ch20_extras.py:54`）用 `inspect.signature` 把 6 个处理器摊开比较：

```
  login           do_login(page: 'Page', site: 'str', params: 'dict', expect_spec: 'dict') -> 'str'
  add_todo        do_add_todo(page: 'Page', site: 'str', params: 'dict', expect_spec: 'dict') -> 'str'
  search          do_search(page: 'Page', site: 'str', params: 'dict', expect_spec: 'dict') -> 'str'
  pick_row        do_pick_row(page: 'Page', site: 'str', params: 'dict', expect_spec: 'dict') -> 'str'
  open_profile    do_open_profile(page: 'Page', site: 'str', params: 'dict', expect_spec: 'dict') -> 'str'
  open_anonymous  do_open_anonymous(page: 'Page', site: 'str', params: 'dict', expect_spec: 'dict') -> 'str'
不同签名 1 种 -> 一致
```

加处理器后先跑这一段，签名一致再谈业务。

**坑 4：`open_anonymous` 整批跑挂、单跑却过——cookie 残留**

- 症状：`pytest -k logout-guard` 绿，整目录跑红。
- 原因：`page` fixture 确实每条用例新建 context（`labs/conftest.py:45`），但那是 pytest 的用例边界；`run_all` 是在同一个 page 上顺序跑 8 条（`labs/ch20-data-driven/runner.py:144`），批内共享 context。前面 login 用例留下的 session cookie 会让 `/todos` 不再跳登录页。
- 怎么查：在 handler 里打印 `page.url` 与 `page.context.cookies()`；或直接看 `do_open_anonymous` 第一行有没有 `page.context.clear_cookies()`（`labs/ch20-data-driven/runner.py:115`）。这条坑的结论比修法重要：**「未登录」是需要主动构造的状态，不是默认状态**。

**坑 5：路径断言用 `endswith`，带上 query string 就红**

- 症状：`期望路径 /todos，实际 http://127.0.0.1:PORT/todos?page=2`。
- 原因：`labs/ch20-data-driven/runner.py:62` 是 `page.url.endswith(expect_spec["path"])`，`/todos?page=2` 不以 `/todos` 结尾。
- 怎么查：失败信息里已经打了实际 URL（第 62 行的 f-string），先看有没有 `?` 或 `#`。要宽松就换成 `urlparse(page.url).path == expect_spec["path"]`。

**坑 6：数据里写了没人读的字段，改了不生效**

- 症状：把 `add-todo` 的 `pre_login: true` 改成 `false`，跑起来照样先登录。
- 原因：`do_add_todo` 只读 `params["title"]`（`labs/ch20-data-driven/runner.py:74`），`_ensure_login` 是无条件调用的（`labs/ch20-data-driven/runner.py:71`）；`pre_login` 这个字段（`labs/ch20-data-driven/cases.yaml:18`）从来没被消费。字段存在不等于字段生效。
- 怎么查：`Select-String -Path labs\ch20-data-driven\*.py -Pattern 'pre_login'` 零命中就是证据。更彻底的做法是给 `params` 加白名单，出现未知键直接报错，别靠记忆。

**坑 7：action 名拼错，批处理中途抛异常**

- 症状：走 `run_all` 时整批中断、结果条数少于用例数；走参数化单条时只有那一条 traceback，而且不是 `[FAIL] ...` 的格式。
- 原因：`HANDLERS.get(action)` 返回 None 时，代码在 try **之前**就 `raise ValueError`（`labs/ch20-data-driven/runner.py:136`）。这是刻意分层：未知 action 是配置错，不是某条业务失败。
- 怎么查：读错误信息末尾的 `可选：[...]`，它把已注册的 6 个 action 全列出来了；`test_unknown_action_is_rejected`（`labs/ch20-data-driven/test_data_driven.py:31`）钉的就是这个行为。

**坑 8：YAML 里混进全角冒号或 Tab，整个模块 collected 0 items**

- 症状：`ERROR collecting labs/ch20-data-driven/test_data_driven.py`，traceback 最后是 `yaml.scanner.ScannerError`，一条用例都没跑。
- 原因：`load_cases` 在模块顶层执行（`labs/ch20-data-driven/test_data_driven.py:16`），其中的 `yaml.safe_load`（`labs/ch20-data-driven/runner.py:35`）解析失败，import 阶段就炸。常见触发是把 `title: 登录成功` 写成 `title：登录成功`（全角冒号），或粘贴时混进 Tab。
- 怎么查：单独解析一次，报的行号是 YAML 的行号，不是 Python 的：

```powershell
.\.venv\Scripts\python.exe -c "import yaml,pathlib; d=yaml.safe_load(pathlib.Path('labs/ch20-data-driven/cases.yaml').read_text(encoding='utf-8')); print(type(d).__name__, len(d))"
```

正常时输出 `list 8`；坏文件会在这里就抛 `ScannerError`，比看 pytest 的 ERROR 栈快。

## 4. 本章实操

`labs/ch20-data-driven/`：

| 文件 | 作用 |
| --- | --- |
| `cases.yaml` | 8 条：登录成功/失败、加待办、搜索命中/未命中、表格选中、看资料、未登录拦截 |
| `runner.py` | `load_cases`（校验 list + id 唯一）、`HANDLERS`、`run_case`、`run_all`、`summary` |
| `test_data_driven.py` | 13 条：8 条参数化 + schema 校验 + 未知 action + 失败捕获 + 批量不中断 + 汇总数字 |

跑法：

```powershell
.\.venv\Scripts\python.exe -m pytest labs/ch20-data-driven -q
```

我这次跑出来的尾巴是：

```
.............                                                            [100%]
13 passed in 15.80s
```

13 个点对应 13 个测试项：8 个参数化业务用例，5 个只验证契约的测试。

### 4.1 跟着 `search-miss` 走完整条链路

挑一条**失败形态最完整**的用例（有 `count == 0` 分支、有中文断言文本）从 YAML 跟到报告，比看架构图有用。

**第 1 步，数据行**（`labs/ch20-data-driven/cases.yaml:27`）：

```yaml
- id: search-miss
  title: 搜索不存在的词显示空态
  action: search
  params: { query: 完全不存在的词 }
  expect: { count: 0, empty_text: 没有匹配结果 }
```

**第 2 步，加载**：`CASES = load_cases()`（`labs/ch20-data-driven/test_data_driven.py:16`）→ `safe_load` 得到 list → 长度 8 → id 去重通过。这一步不碰浏览器，坏数据在这里就该死。

**第 3 步，参数化**：pytest 按 `ids=`（`labs/ch20-data-driven/test_data_driven.py:19`）生成 `test_case_from_yaml[search-miss]`，一条数据一个测试项，互不影响。

**第 4 步，分派**：`run_case`（`labs/ch20-data-driven/runner.py:132`）取出 `HANDLERS["search"]`，调用 `do_search`（`labs/ch20-data-driven/runner.py:82`）。

**第 5 步，动作**：`_ensure_login` 确认登录态 → `goto /search` → 填关键词 → 点搜索 → `wait_for_load_state("load")`。

**第 6 步，断言**：先断言 `result-count` 的文本是 `共 0 条`（`labs/ch20-data-driven/runner.py:88`），再因为 `count == 0` 走 `empty` 的空态文本断言（`labs/ch20-data-driven/runner.py:90`）；`count > 0` 时才断言 `result-item` 的数量（`:92`）。

**第 7 步，结果**：`do_search` 返回 `f"命中 {expect_spec['count']} 条"`（`labs/ch20-data-driven/runner.py:93`），`run_case` 包成 `Result(ok=True, detail="命中 0 条")`。

**第 8 步，报告**：13 个测试项里 8 个来自 YAML，失败时打印的是 `str(Result)`，即 `[FAIL] search-miss 搜索不存在的词显示空态 AssertionError: ...`。

这条链路上有 4 个可注入错误的点，而且落在 4 个不同阶段：YAML 缩进错在第 2 步炸（collection error）、id 重复也在第 2 步炸、action 拼错在第 4 步炸且整批停、断言键写错在第 6 步被收成一条 FAIL。报告形态完全不同——这正是 §2.1 要把校验放在导入期的原因。

**踩坑**：`open_anonymous` 在同一个 page 上跑时，前面用例已经登录过，不会被拦截。修法是处理器里先 `page.context.clear_cookies()` 再 `goto`——这也说明「未登录」是一个需要主动构造的状态，不是默认状态。

## 5. YAML 写用例的边界

| 适合 | 不适合 |
| --- | --- |
| 单动作 + 参数 + 期望 | 多步流程（改写 Python） |
| 同一动作的边界值批量 | 需要造数据的场景（工厂函数） |
| 冒烟与回归的分级（`smoke: true`） | 依赖上一条用例结果的链路 |

## 6. 自测

1. 为什么 `run_case` 要 `except Exception` 而不是让它冒出去？
2. 参数化时 `id` 重复会怎样？
3. 什么情况下不该用 YAML 驱动？
4. `summary` 里除了 total/passed/failed，还该有什么？

## 附：自测答案

1. 因为要「跑完整批再汇总」。异常冒出去会让后面的用例全被跳过，CI 只看到第一条失败，实际可能有五条要修。收进结果不等于吞掉——详情要写进报告。
2. `load_cases` 会直接报错（本章实现里校验了唯一性）。不校验的话，报告里两条同名结果，定位时不知道是哪条挂的。
3. 多步业务流、需要构造前置数据、断言依赖上一步返回值。这些放 YAML 会变成「用字符串描述逻辑」，比直接写 Python 更难维护。
4. 耗时分部（哪条最慢）与环境信息（base_url）。只看通过率看不出「这批变慢了 3 倍」，也可能把 staging 的失败当成 local 的问题。

### 自测补充（第 5–10 题，含答案）

前 4 题的答案在上面；这 6 题都要求你指出代码位置或贴出输出，答不出位置就是没读代码。

5. `test_case_from_yaml` 的 `parametrize` 为什么要显式传 `ids=`？
   A：`labs/ch20-data-driven/test_data_driven.py:19` 传的是 `[case["id"] for case in CASES]`，报告里就是 `test_case_from_yaml[login-bad-password]`；不传的话 pytest 用 `case0..case7`，失败时还得回 YAML 数第几条。id 是「人和报告之间的索引」，不是给机器看的。

6. `load_cases` 已经校验了 id 唯一，为什么 `test_yaml_schema` 还要再校验字段和 action？
   A：两层管的事不同。`load_cases`（`labs/ch20-data-driven/runner.py:34`）只管「最外层是 list」和「id 不重复」，字段齐不齐、action 有没有注册，它一律不管；`test_yaml_schema`（`labs/ch20-data-driven/test_data_driven.py:25`）用 `{"id","title","action","expect"} <= set(case)` 与 `case["action"] in HANDLERS` 补上。加载器门槛低是故意的——它不该知道业务字段。

7. 未知 action 抛 `ValueError`，为什么不让它也变成一条 `ok=False` 的 Result？
   A：因为 `raise` 在 try 外面（`labs/ch20-data-driven/runner.py:135`）。语义上「action 拼错」不是这条用例的业务结果，而是整批用例的配置错误；把它降级成 FAIL，等于告诉 CI「页面挂了」，实际要改的是 YAML。handler 内部的断言失败才是业务失败，才该进 Result。

8. `do_add_todo` 为什么用 `before = count()` 再断言 `before + 1`，而不是直接断言「列表有 3 条」？
   A：列表初始条数不是这条用例能保证的（前面用例加过、站点种子数据变过都会动）。`labs/ch20-data-driven/runner.py:73` 先取当前条数，77 行断言 `to_have_count(before + 1)`，断言的是「这次操作 +1」这个因果，不是某个绝对数字。绝对数字会让用例依赖执行顺序。

9. `search-miss`（count=0）走空态断言、`search-hit` 走列表计数——这个分支为什么写在处理器里，不拆成两个 action？
   A：因为分支依据是「期望里的 count」，不是业务流程。`labs/ch20-data-driven/runner.py:88` 先统一断言 `共 N 条`，再按 `count == 0` 选空态或列表。拆成两个 action 的话，「共 N 条」这行断言要复制两份，改文案要改两处。判断标准：分支只影响「怎么读期望」就留在处理器，影响「做什么动作」才拆 action。

10. `do_open_anonymous` 为什么要 `clear_cookies()`，而不是让 `page` fixture 每条用例给个新 context？
    A：fixture 确实每条用例新建 context（`labs/conftest.py:45`），但那是 pytest 的用例边界；`run_all` 是同一个 page 上顺序跑 8 条（`labs/ch20-data-driven/runner.py:144`），批内共享 context。所以「未登录」在批内必须先清 cookie（`labs/ch20-data-driven/runner.py:115`）。靠 fixture 的话，`run_all` 这条路径根本没有 fixture 可依。

## 学生常问

**Q：用例写在 YAML 里，IDE 没有补全，写错了要到跑的时候才知道？**

A：所以要 `load_cases` 做 schema 校验（字段、action 白名单、id 唯一），并在测试里单独校验一遍。更好的做法是给 YAML 写 JSON Schema，编辑器里就能提示。

**Q：参数化会不会让报告变得很难读？**

A：会，如果 id 起得随意。约定 `动作-场景` 命名（`login-bad-password`），报告按 id 排序后天然分组。另外失败详情要带输入值，否则「哪组参数挂了」还得回去翻 YAML。

**Q：一条 YAML 用例要不要支持「多步」？**

A：可以支持，但要限制步数（比如 ≤5）并禁止条件分支。一旦出现 `if`，就说明它该写成 Python 用例了。

### 学生常问（补充 3 条）

**Q：YAML 里能不能直接写断言表达式，比如 `expect: {count: ">0"}`？**

A：不建议。字符串 `">0"` 要么被当成字面量比较（永远不相等），要么你得在处理器里 `eval`——把数据文件变成代码执行入口。要「大于」就加一个专用键（`min_count`）在处理器里实现，或者承认这条用例本来就该写成 Python。判断标准：YAML 只存取值，判断逻辑留在 Python 里。

**Q：8 条用例跑 16 秒，数据驱动是不是更慢？**

A：慢的是浏览器，不是数据驱动。我这次实测 `13 passed in 15.80s`——13 条里 8 条是参数化业务用例，另外 5 条只做数据校验和批处理语义，16 秒几乎全花在 `goto` 加 `wait_for_load_state` 上。数据驱动的收益不在跑得快，而在「加第 9 条用例只改 YAML，不改测试文件」。

**Q：用例之间的登录态要不要共享？**

A：可以共享，但必须显式。`_ensure_login`（`labs/ch20-data-driven/runner.py:51`）就是显式共享：URL 还在登录页才重新登录，否则直接用现有 session。反过来，需要「未登录」的用例必须显式清 cookie（`labs/ch20-data-driven/runner.py:115`）。最怕的是隐式共享——靠执行顺序碰巧登录着，换个 `-k` 过滤就全红。

## 面试题

**Q：你们的数据驱动是怎么做的？**

A：三层：数据层（YAML/CSV 存输入与期望）、执行层（action → handler 分派，异常收进结果）、报告层（汇总 + 明细）。新增用例只加数据，新增动作类型才改代码。

**Q：参数化和「用例复用」有什么区别？**

A：参数化是同一逻辑换输入；复用是把公共步骤抽成函数/夹具。两者解决不同问题：前者扩覆盖面，后者降重复。混着谈会出现「为了复用把三条不同流程塞进一个函数」。

**Q：批量跑时一条用例挂起（不是失败，是卡住）怎么办？**

A：给每个动作设显式超时（Playwright 默认 30 秒），并在执行器里加整批超时。卡住通常是等待条件写错（等一个永远不出现的元素），超时能把「卡住」变成「失败 + 明确位置」。

**Q：失败用例要不要自动重跑？**

A：只对「环境抖动」类重跑（网络、第三方）。断言失败重跑会把真实 bug 掩盖成「偶发」。重跑要在报告里标记，否则通过率会虚高。

## 延伸知识

- **`pytest.mark.parametrize` 的 `ids`**：不给 ids，报告里是 `test_case[case0]`；给了 ids 是 `test_case[login-bad-password]`，排查快一个数量级。
- **CSV 与 YAML 的分工**：CSV 适合「一张表几百行」的批量数据，YAML 适合「十几条结构化用例」。
- **用例分级**：加 `smoke: true` 字段，CI 只跑冒烟，回归放夜间——比维护两份用例列表可靠。
- **失败快照**：批量跑时给每个失败用例存一张截图 + 当前 URL，报告里带上路径，复现成本会低很多。

### 延伸知识（补充 4 条）

- **`pytest.param(..., marks=pytest.mark.smoke)` 比自定义 `smoke: true` 字段省事**：分级直接用 pytest 的 marker，`-m smoke` 就能筛，报告里也带标记。为什么值得知道：分级是 pytest 的原生能力，在 YAML 里重造一遍还要自己实现过滤。
- **`yaml.safe_load` 是唯一该用的那个**：它不构造任意 Python 对象，而 `yaml.load` 配 `FullLoader` 仍能构造部分对象。`labs/ch20-data-driven/runner.py:35` 用的就是 `safe_load`。为什么值得知道：用例文件经常是从别人手里拷来的。
- **`Path.read_text(encoding="utf-8")` 在 Windows 上不能省**：不传 encoding 时用 locale 编码（简体中文 Windows 是 cp936），YAML 里的中文标题会乱码或直接 `UnicodeDecodeError`。`labs/ch20-data-driven/runner.py:35` 显式传了 `utf-8`。为什么值得知道：这类 bug 只在你同事的机器上出现。
- **`pytest --durations=10` 能直接列出最慢的 10 条**：配合给 `Result`（`labs/ch20-data-driven/runner.py:22`）加一个耗时字段，就能回答「这批是不是变慢了」。为什么值得知道：通过率看不出性能回归，耗时可以。

## 附：本章命令清单

三条命令，各自证明一件不同的事：

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe labs\ch20-data-driven\ch20_extras.py
.\.venv\Scripts\python.exe -m pytest labs\ch20-data-driven -q
.\.venv\Scripts\python.exe scripts\_check_notes_links.py
```

- 第一条 `exit 0` → 7 段离线检查全过，不启动 Chromium，所以没装浏览器也能验证数据层。
- 第二条 `13 passed` → 8 条业务用例 + 5 条契约测试（schema、未知 action、失败捕获、批量不中断、汇总数字）。
- 第三条 `问题 0` → 笔记里每个 `labs/...py:行号` 都指向真实存在的行。它只查文件存在与行号越界，**不查行号指向的那行是不是你以为的那行**，所以引用还得自己 `grep` 核对。

数行数别用 `(Get-Content x.md).Count`：PowerShell 5.1 按 ANSI 解码会把中文行算少。用 Python 按 UTF-8 读：

```powershell
$env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -c "from pathlib import Path; print(len(Path('notes/ch20-data-driven.md').read_text(encoding='utf-8').splitlines()))"
```

为什么要单列这一条：笔记的验收门槛是按行数卡的，量错了会白改一轮。行数达标、用例全绿、链接零问题，三条都拿到，才算这一章真的跑过。
