# 第 12 章 · 用 pytest 组织接口用例

单条用例写对不难，难的是**一百条用例还能一起跑、失败时一眼看懂**。这一章解决组织问题。

## 1. 目录就是架构

```
labs/ch12-pytest-org/
├── conftest.py          全局夹具：起 SUT、建会话、发 token
├── api_client.py        极简 client（第 11 章的缩水版）
├── data.py              用例数据（参数化表）
├── test_users_crud.py   增删改查主流程
├── test_auth.py         鉴权与权限
└── test_orders.py       订单状态机
```

一个文件一类关注点。判断标准：**改订单逻辑时，只会打开 `test_orders.py`。**

### 1.1 为什么是「按关注点切」，不是「按接口切」

新手常按接口切：一个接口一个文件。接口一多，文件数爆炸；更麻烦的是同一条业务规则会散在几个文件里——「未登录返回 401」既属于用户接口，也属于订单接口，最后只能复制一遍断言。

按关注点切，切的是**变更的原因**：鉴权规则变了只动 `test_auth.py`；订单状态机变了只动 `test_orders.py`。这和代码里「一个模块一个职责」是同一个道理。

目录名带章号还有个副作用：pytest 的 node id 会带上路径，报告里直接显示 `labs/ch12-pytest-org/test_orders.py::test_pay_twice_conflicts`，不用猜是哪个模块。根目录 `pytest.ini:3` 的 `python_files` 只认 `test_*.py`、`*_test.py`、`ch*_cases.py`，所以本章新加的 `ch12_extras.py` 不会被误收集。

### 1.2 一个文件多大算大

没有硬阈值，但有两个信号说明该拆了：用例超过 25 条，或者文件超过 300 行。本章的三个测试文件分别是 `test_auth.py` 42 行、`test_orders.py` 41 行、`test_users_crud.py` 62 行，正好一屏能读完，改哪条都不用滚。

拆的时候按「一个问题」拆，不按行数硬切。`test_users_crud.py` 回答「用户资源能不能增删改查」，`test_auth.py` 回答「没身份和身份不够分别返回什么」，`test_orders.py` 回答「订单状态怎么流转」。三个问题互不重叠。

反过来，别为了「一个用例一个文件」拆。夹具要跨文件共享，就得往上层 `conftest.py` 搬，反而更难读。

## 2. 夹具分四层，作用域从大到小

| 夹具 | 作用域 | 干什么 |
| --- | --- | --- |
| `sut` | session | 起一次被测服务，全轮复用 |
| `client` | session | 建连接池、统一超时 |
| `token` | session | 登录一次，全轮共用 |
| `users` | function | 每条用例一份干净数据 |

```python
@pytest.fixture(scope="session")
def sut():
    with serve() as base:
        yield base

@pytest.fixture(scope="session")
def client(sut):
    return HttpClient(sut, timeout=5)

@pytest.fixture(scope="session")
def token(client):
    return client.post("/api/login", json={"username": "alice", "password": "secret"}).json()["token"]

@pytest.fixture
def auth(client, token):
    client.headers["Authorization"] = f"Bearer {token}"
    yield client
    client.headers.pop("Authorization", None)
```

`yield` 之后是清理：**清理必须放在 fixture 里**，不要写在用例末尾，否则用例失败就漏清理。

### 2.1 四层在真实 conftest 里长什么样

上面的表格和代码是教学示意，真实 `conftest.py` 只有五个夹具，名字和作用域要对得上：

| 夹具 | 作用域 | 真实位置 | 干什么 |
| --- | --- | --- | --- |
| `sut` | session | `labs/ch12-pytest-org/conftest.py:17` | `with serve()` 起一次 mini_api，退出时 shutdown |
| `session_client` | session | `labs/ch12-pytest-org/conftest.py:23` | 一个 `requests.Session`，连接复用 |
| `token` | session | `labs/ch12-pytest-org/conftest.py:28` | 登录 alice 一次，拿 token |
| `client` | function | `labs/ch12-pytest-org/conftest.py:34` | 挂 token 给用例用，用完摘掉 |
| `anon` | function | `labs/ch12-pytest-org/conftest.py:42` | 摘掉 token，专门测 401 |

两处和示意不一样，值得记：

1. **`client` 是 function 作用域，不是 session。** 它每次把 `Authorization` 写进 `session_client.headers`，用完 `pop`。作用域选 session 的话，`test_auth.py` 里 `anon` 一摘 header，后面的用例就全变匿名了。
2. **没有 `users` 夹具。** 要干净用户就自己 POST：`labs/ch12-pytest-org/test_users_crud.py:41` 的 `test_crud_roundtrip` 建了 `ivy`，查、改、删都在同一条用例里走完，不跨用例共享。

### 2.2 为什么清理必须写在 `yield` 之后

因为 assert 失败会抛异常，写在用例末尾的 `client.headers.pop(...)` 根本不会执行。fixture 的 teardown 是 pytest 在 finalizer 阶段调的，用例失败、跳过、报错都会跑。

看真实实现：`labs/ch12-pytest-org/conftest.py:34-39` 的 `client` 先 `yield`，后 `pop`；`labs/ch12-pytest-org/conftest.py:17-20` 的 `sut` 先 `yield base`，后关服务。

反例在 `labs/ch12-pytest-org/test_auth.py:24-31`：`test_bad_token_is_401` 手动 `try/finally` 还原 header。能工作，但这是用例级的补丁；每条用例都这么写，迟早漏一条。更好的做法是 `client`/`anon` 两个夹具，把还原交给 pytest。

### 2.3 依赖链的建立与销毁顺序

夹具的依赖写在签名里，pytest 按依赖拓扑建，按反序销毁。`--setup-show` 能把这套顺序打出来（真跑 `-k crud_roundtrip`）：

```text
SETUP    S sut
SETUP    S session_client (fixtures used: sut)
SETUP    S token (fixtures used: session_client)
        SETUP    F client (fixtures used: session_client, token)
        ...test_crud_roundtrip (fixtures used: client, session_client, sut, token)
        TEARDOWN F client
TEARDOWN S token
TEARDOWN S session_client
TEARDOWN S sut
```

两个细节：

- `client` 是 function 级，所以它夹在用例前后；`sut`、`session_client`、`token` 是 session 级，只在整轮开始和结束时各一次。
- 任何一环建失败（比如登录接口 500），依赖它的夹具和用例都不会执行，pytest 报的是 fixture error，不是测试失败。看到 `ERROR at setup of ...` 先查夹具，不要先改断言。

`client` 依赖 `session_client` 和 `token`，而 `token` 已经依赖 `session_client`；pytest 会缓存同一轮里的夹具实例，不会建两个 Session。

## 3. 参数化：一张表测一组边界

```python
@pytest.mark.parametrize(
    "size, expected",
    [(1, 200), (100, 200), (101, 422), (0, 422), (-1, 422)],
    ids=["min", "max", "over", "zero", "negative"],
)
def test_page_size_bounds(auth, size, expected):
    ...
```

`ids` 一定要写：失败时报告里显示 `test_page_size_bounds[over]`，比 `[payload1]` 这种自动编号有用得多。

### 3.1 为什么表要单独放 `data.py`

边界表是**数据**，不是**逻辑**。`labs/ch12-pytest-org/data.py:5` 定义 `PAGE_SIZE_CASES`，`labs/ch12-pytest-org/data.py:14` 定义 `PAGE_SIZE_IDS`，测试文件只负责 import 和断言。好处是改边界只改一处，笔记、测试、报告引用的是同一份数字。

代价是 ids 和 cases 靠**下标对齐**：两个列表长度必须一致。少写一个 id，pytest 在收集阶段就报 `ValueError: Size of ids (5) does not match number of cases (6)`，不会等到运行。

### 3.2 `ids` 不写，真实报告长什么样

旧教材常说「不写 `ids` 会显示 `[2]`」。这句话在本机 pytest 8.3.4 上不成立。真跑 `ch12_extras.py` 的边界 2（`labs/ch12-pytest-org/ch12_extras.py:160`），同一组 dict 数据：

```text
FAILED test_ids.py::test_create_user[payload1] - AssertionError: payload={'na...
FAILED test_ids.py::test_create_user_with_ids[empty] - AssertionError: payloa...
```

单参数、值是 dict 或对象时，pytest 用 `payload1` 这种「参数名 + 下标」；多参数且值可读时用 `101-200` 拼起来。两种都比你写的 `empty` 难读。

结论：`ids=` 不是锦上添花，是把「第 2 组数据」翻译成「空 name 那条」。命名用业务语言：`min/normal/max/over/zero/negative`，别用 `case1/case2`。

### 3.3 单条数据要额外标记，用 `pytest.param`

`ids=` 管整张表的命名，`pytest.param` 管单条数据的名字和标记：

```python
import pytest

CASES = [
    pytest.param(1, 200, id="min"),
    pytest.param(100, 200, id="max"),
    pytest.param(101, 422, id="over", marks=pytest.mark.slow),
]

@pytest.mark.parametrize("size, expected", CASES)
def test_page_size_bounds(client, size, expected):
    ...
```

好处是「哪条数据慢、哪条要真机」跟着数据走，不用在函数上整体打标。代价是可读性差一点：表短用 `ids=`，表长且要逐条标记才用 `pytest.param`。

`marks=` 可以给单个 marker，也可以给列表；`pytest.param` 的 id 会覆盖这一条的自动命名。两种命名可以混用：`ids=["x", "y"]` 加第一条 `pytest.param(id="one")`，实测收集到 `[one]` 和 `[y]`——`pytest.param` 的 id 优先，`ids` 按下标补位。能跑，但很容易看错，团队里统一一种。

## 4. 标记：让「想跑哪些」变成参数

```python
@pytest.mark.smoke
@pytest.mark.parametrize(...)
def test_list_users(...): ...

@pytest.mark.skipif(not HAS_UPLOAD, reason="环境不支持上传")
def test_upload(...): ...
```

`pytest.ini` 里注册标记，避免 `PytestUnknownMarkWarning`：

```ini
[pytest]
markers =
    smoke: 冒烟用例
    slow: 慢用例（>2s）
```

跑法：`pytest -m smoke`、`pytest -m "not slow"`。

### 4.1 标记分三层用

不是三个装饰器随便贴，而是对应三种执行场景：

- **提交前**：`-m smoke`，只跑最关键的 3 条。`labs/ch12-pytest-org/ch12_extras.py:64` 实测：`3 passed, 20 deselected`。
- **本地全量**：`-m "not slow"`，22 条，跳过重复名冲突那条（`labs/ch12-pytest-org/test_users_crud.py:57`）。
- **CI 夜间**：全量 23 条，再叠加多环境、失败重试。

注册在 `pytest.ini:4`。加上 `--strict-markers` 后，拼错 `@pytest.mark.somke` 会直接报错，而不是给一条容易被忽略的警告。

标记不要当业务分类用。`@pytest.mark.orders` 这种「按业务分」应该交给文件名或 `-k`；marker 只表达**执行策略**——快慢、环境、是否要真机。

### 4.2 `skip`、`skipif`、`xfail` 别混用

三个标记语义不同，报告里的状态也不同：

- `@pytest.mark.skip(reason=...)`：无条件跳过。用于「这个功能还没上线」。
- `@pytest.mark.skipif(条件, reason=...)`：条件成立才跳。用于「没装 ffmpeg、不是 Linux、没有真机」。
- `@pytest.mark.xfail(reason=..., strict=True)`：预期失败。跑挂了是 `xfailed`（不算失败），跑过了是 `xpass`；`strict=True` 时 `xpass` 直接算失败。

本章没有 skip 的用例，因为 mini_api 是纯标准库、在哪都能起。真实项目里 `skipif` 的条件要写成模块级常量（`HAS_UPLOAD = shutil.which("ffmpeg") is not None`），别在装饰器里写会抛异常的表达式——收集阶段就会炸，一条都跑不了。

`xfail` 只用于「已知 bug，等修」，不要拿来掩盖没写完的用例。修好后 `strict=True` 会提醒你把标记删掉。

## 5. 断言要给人看，不是给机器看

```python
# 差
assert resp.status_code == 200 and resp.json()["items"]

# 好
assert resp.status_code == 200, f"期望 200，实际 {resp.status_code}: {resp.text[:200]}"
data = resp.json()
assert isinstance(data["items"], list)
assert len(data["items"]) <= 10, f"分页失效，返回 {len(data['items'])} 条"
```

三条经验：

1. **每个 assert 只断言一件事**，失败信息才准确。
2. **先断言状态码再解析 JSON**，否则 500 会让 `json()` 抛解析错，掩盖真因。
3. **把响应体截断后带进消息**，CI 里不用重新跑就能定位。

### 5.1 断言消息的模板

一行就够：

```python
assert 条件, f"期望 {expected}，实际 {actual}；输入={payload!r}；响应={resp.text[:200]}"
```

四件事：期望、实际、输入、现场（响应体）。`!r` 让字符串带引号，空字符串和纯空格才看得出来。

真实例子在 `labs/ch12-pytest-org/test_users_crud.py:27`：`f"size={size} 期望 {expected}，实际 {actual}"`——失败时不用回看参数表就知道是哪组数据。

也不要反过来，把所有东西塞进一条 assert。`labs/ch12-pytest-org/test_users_crud.py:14-17` 拆成三步：状态码、`items` 是 list、条数 ≤ 2。哪步挂了一眼看出，而不是只看到 `False is not true`。

### 5.2 失败时先看哪三行

pytest 的输出很长，但定位只需要三处：

1. 最后的 `FAILED ...` 汇总行：告诉你哪个 node id 挂了。
2. 用例正文里 `>` 指向的那行，以及紧跟的 `E   assert ...`：告诉你实际值。
3. 如果有 `ERROR at setup of ...`，先看夹具，不要看断言——那是环境没搭起来。

`ch12_extras.py` 边界 1 的真实输出就是典型：

```text
>       assert bucket == ["b"]
E       AssertionError: assert ['a', 'b'] == ['b']
...
FAILED test_bucket.py::test_b_writes - AssertionError: assert ['a', 'b'] == [...]
```

第一行说明断言写在哪，第二行给出实际 `['a', 'b']`，第三行是汇总。看到实际值里多了一个 `'a'`，就该想到「上一条用例往共享夹具里塞了东西」，而不是去改断言。

## 6. 顺序与隔离

pytest 默认按文件名字母序跑，**不要依赖顺序**。需要「先建后查」的，就在一条用例里走完；需要跨用例共享的数据，用 fixture 造。

```python
def test_create_then_get(auth):
    created = auth.post("/api/users", json={"name": "ivy"}).json()
    got = auth.get(f"/api/users/{created['id']}").json()
    assert got["name"] == "ivy"
```

### 6.1 隔离分三层做

出「单跑绿、全量红」的时候，按这三层查，基本跑不掉：

1. **数据隔离**：每条用例自己造数据（`labs/ch12-pytest-org/test_users_crud.py:41`），或用 function 夹具新建。别指望上一条留下的 id。
2. **连接隔离**：`session_client` 共享 TCP 连接没问题，但 header 必须还原（`labs/ch12-pytest-org/conftest.py:34`）。共享的是连接，不是身份。
3. **时间与随机隔离**：订单号、token 不要写死。本章 mini_api 的用户 id 自增，写死 `1` 会撞上 `_seed()` 里的 alice。

判断有没有隔离漏洞，最省事的是乱序跑：装 `pytest-random-order` 后 `pytest --random-order`；没装就手动倒着跑文件，或把每条用例单独跑一遍。本章没装随机插件，用这两种土办法也能暴露大部分顺序依赖。

### 6.2 文件和进程也要隔离

数据隔离之外，碰文件的用例要用 pytest 内置的 `tmp_path`：

```python
def test_write_csv(tmp_path):
    target = tmp_path / "users.csv"
    target.write_text("id,name\n1,alice\n", encoding="utf-8")
    assert target.read_text(encoding="utf-8").startswith("id,name")
    # 目录由 pytest 管理，只保留最近几轮，不用自己清理
```

`tmp_path` 是 function 级、每个用例一个全新目录；要跨用例共享一个目录用 `tmp_path_factory`（session 级）。不要写死 `C:\temp\test.csv`：并行跑会互相覆盖，失败后还会留垃圾。

本章的测试不落盘，所以没用 `tmp_path`；第 13 章的链路用例会用到。

## 7. 本章实操

`labs/ch12-pytest-org/`：三个测试文件，覆盖 CRUD、鉴权、参数化边界、状态机，共 23 条。

```powershell
.venv\Scripts\python.exe -m pytest labs\ch12-pytest-org -q
.venv\Scripts\python.exe -m pytest labs\ch12-pytest-org -q -m smoke
```

补充实验（本章新增，不会被 pytest 收集）：

```powershell
.venv\Scripts\python.exe labs\ch12-pytest-org\ch12_extras.py
```

它真跑五个实验、共十二次 pytest 子进程，验证标记筛选与四个边界：session 夹具污染、`ids=` 缺失、未注册 marker、`--count` 缺失。

分工：`test_users_crud.py` 管 CRUD 与分页边界；`test_auth.py` 管 401；`test_orders.py` 管状态机与幂等；`ch12_extras.py` 管「pytest 本身的行为」，所以它不叫 `test_`。

### 7.1 23 条是怎么算出来的

参数化会把一条函数展开成多条，数函数会数错：

| 文件 | 用例函数 | 展开后 | marker |
| --- | --- | --- | --- |
| `test_users_crud.py` | 5 | 14 | smoke ×2、slow ×1 |
| `test_auth.py` | 4 | 4 | 无 |
| `test_orders.py` | 5 | 5 | smoke ×1 |
| 合计 | 14 | 23 | smoke 3、slow 1 |

`test_users_crud.py` 的 14 条 = 1 条列表 + 6 条分页边界 + 5 条建用户校验 + 1 条 CRUD 回环 + 1 条重名冲突。三个测试文件都是 `test_` 开头，`ch12_extras.py` 不匹配 `python_files`，所以不参与统计。

### 7.2 一条命令看清收集了什么

改完目录结构、怀疑有文件没被收到，先 `--collect-only`：

```text
$ .venv\Scripts\python.exe -m pytest labs\ch12-pytest-org --collect-only -q
labs/ch12-pytest-org/test_auth.py::test_missing_token_is_401
...
labs/ch12-pytest-org/test_users_crud.py::test_page_size_bounds[over]
...
23 tests collected in 0.08s
```

`-q` 下每个 node id 一行，参数化的 `[over]` 会原样出现——这也是检查 `ids=` 有没有生效最快的方式。收集数是 23 而不是 14，说明参数化展开了。

## 常见坑：这八处最容易翻车

1. **在 session 夹具里放可变容器。** 实测（`labs/ch12-pytest-org/ch12_extras.py:118`）：`1 failed, 2 passed`，失败信息是 `assert ['a', 'b'] == ['b']`。session 夹具只建一次，list/dict 会被下一条用例看见。只放连接、配置、只读 token。

2. **`ids` 和 cases 长度不一致。** 收集阶段直接报 `ValueError: Size of ids (5) does not match number of cases (6)`，一条用例都不跑。

3. **marker 没注册。** 真实告警：`PytestUnknownMarkWarning: Unknown pytest.mark.smoke - is this a typo? ...`（`labs/ch12-pytest-org/ch12_extras.py:192` 实测）。加 `--strict-markers` 会从警告升级为错误。

4. **先 `resp.json()` 再断言状态码。** 502 返回 HTML 时 `json()` 抛 `JSONDecodeError`，真正的 502 被藏起来。先看 `status_code`，再解析。

5. **清理写在用例末尾。** 失败就跳过清理，下一条用例带着脏 header 跑。放 fixture 的 `yield` 之后（`labs/ch12-pytest-org/conftest.py:34`）。

6. **直接改 `session_client.headers` 不还原。** `labs/ch12-pytest-org/test_auth.py:24-31` 用 `try/finally` 兜底；更好的写法是 `client`/`anon` 两个夹具，让 pytest 负责还原。

7. **依赖文件名字母序。** 今天恰好是 `test_auth.py` → `test_orders.py` → `test_users_crud.py`，看起来没问题；一旦你把某条用例改成「读上一条用例建的 ivy」，单独跑 `pytest labs/ch12-pytest-org/test_users_crud.py::test_crud_roundtrip` 就 404，全量却绿。前置数据用 fixture 造，不靠顺序。

8. **想 `--count` 但没装 pytest-repeat。** 真实报错 `unrecognized arguments: --count=3`，退出码 4（`labs/ch12-pytest-org/ch12_extras.py:236`）。绕过：`@pytest.mark.parametrize("_run", range(3))`（`labs/ch12-pytest-org/ch12_extras.py:230`），或外层循环调三次 pytest。

## 8. 自测

1. `scope="session"` 的夹具里能放可变状态吗？为什么？
2. 参数化的 `ids` 不写会怎样？
3. 为什么「先断言状态码，再解析 JSON」？
4. 两条用例都要「一个已存在的用户」，应该用 fixture 还是复制代码？
5. 加了 `-m smoke` 之后发现有依赖顺序的用例挂了，怎么定位？
6. `ids` 列表长度和用例表不一致，pytest 在什么阶段报什么错？
7. pytest 8.3.4 里不写 `ids`、参数是 dict，失败节点 id 长什么样？
8. 没装 pytest-repeat，怎么让一条用例连跑三遍？
9. `-m "not slow"` 和 `-k "not slow"` 有什么区别？

## 附：自测答案

1. 能放，但只能是只读或幂等的状态（连接、配置、只读 token）。可变共享状态会在用例之间串味：前一条改了数据，后一条就时绿时红，最后变成「必须按顺序跑」。
2. 报告里显示的是自动编号，参数是 dict 时是 `payload1`，多参数可读时是 `101-200`；失败时看不出是哪组业务数据，写了 `ids` 才能一眼看出「是 size=101 这条挂了」。
3. 状态码不对时响应体很可能不是 JSON（HTML 错误页、空 body），先 `resp.json()` 会抛 `JSONDecodeError`，把真正的原因（比如 502）盖掉。
4. 用 fixture（最好是工厂 fixture），返回一个新用户。复制代码会导致两处数据不一致，改一处漏一处；fixture 还能统一做清理。
5. 先单独跑挂掉的那条（`pytest path::test_name`），它能过就说明依赖了别的用例造的数据；把那份数据改成 fixture 或显式造数，顺序依赖就消失了。
6. 收集阶段，报 `ValueError: Size of ids (5) does not match number of cases (6)`，整个文件不执行。
7. `test_create_user[payload1]`：参数名 + 下标；多参数且值可读时是 `[101-200]`。旧文里的 `[2]` 不是这个版本的行为。
8. 参数化 `range(3)` 生成三条独立用例（`labs/ch12-pytest-org/ch12_extras.py:230`）；或写循环调用 pytest 三次。装 pytest-repeat 才有 `--count`。
9. `-m` 按 marker 筛，marker 要先注册；`-k` 按用例名和父节点名做子串匹配，不需要注册。`-k "not slow"` 匹配的是名字里含 `slow`，不是 marker。

## 学生常问

**Q：`conftest.py` 要放几层？**

A：按作用域放：仓库根放全局的（SUT 启动、配置）；`labs/chXX/` 放本章共享的（client、token）；具体目录放只服务那几条用例的。就近原则，别把所有东西堆在根上。

**Q：fixture 之间能互相依赖吗？**

A：能，而且推荐。`session_client` 依赖 `sut`，`token` 依赖 `session_client`，`client` 依赖 `session_client` 和 `token`——依赖关系写在签名里，pytest 自动按顺序建、按反序销毁。

**Q：参数化和循环有什么区别？**

A：参数化每条数据是独立用例，失败互不影响、报告分开统计；循环是一条用例，第一条失败后面就不跑了，报告里也看不出是哪组数据。

## 面试题

**Q：pytest 的夹具作用域有哪几种，怎么选？**

A：`function`（默认，每用例一次）、`class`、`module`、`package`、`session`。建连、启动服务用 `session`；需要干净数据用 `function`；中间态按模块用 `module`。选大了会串状态，选小了会慢。

**Q：怎么让用例可以按需筛选执行？**

A：打标记：`@pytest.mark.smoke`、`@pytest.mark.slow`，在 `pytest.ini` 注册避免 `PytestUnknownMarkWarning`，然后 `-m smoke` / `-m "not slow"`。CI 上跑全量，提交前跑 smoke。

**Q：测试之间有了顺序依赖，你怎么处理？**

A：先承认这是设计问题。做法：把前置数据抽成 fixture 或工厂，让每条用例自己造；确实需要顺序的（向导式流程）就合并成一条链路用例，而不是靠文件名排序。

## 延伸知识

- `pytest.ini:2` 的 `testpaths = labs` 限定收集范围，`pytest.ini:3` 的 `python_files` 限定文件名，两个一起用才不会把脚本、示例、归档目录当测试收进来。
- `labs/ch12-pytest-org/api_client.py:57-58` 在非 2xx 时抛 `ApiError`，所以「预期 4xx」必须用 `pytest.raises(ApiError)` 接住，直接 `client.get(...)` 会让测试以异常结束，而不是断言失败。
- `labs/ch12-pytest-org/test_users_crud.py:20` 的 `ids=` 让 `-k` 能按业务名筛：`pytest -k over` 只跑 size=101 那条，比记住参数下标快得多。
- `--lf`（上次失败）、`-x`（首个失败即停）、`-k`（按名字筛）是日常最省时间的三个开关；本章 `labs/ch12-pytest-org/ch12_extras.py:22` 的 `run_pytest` 就是把参数原样透传给 pytest，可以照着改自己的脚本。
- 用例命名 `test_<对象>_<场景>_<期望>`，报告里直接读得懂，比 `test_1`、`test_2` 强太多；`labs/ch12-pytest-org/test_orders.py:23` 的 `test_pay_twice_conflicts` 就是正面例子。

## 本章小结

- 目录按「变更原因」切，一个文件回答一个问题。
- 夹具作用域从 session 到 function 逐层收窄：连接和 token 共享，数据和 header 每条一份。
- 参数化把边界表变成独立用例，`ids=` 把下标翻译成业务语言。
- marker 只表达执行策略，注册后再用，`--strict-markers` 兜底。
- 断言一条一件事，消息带期望、实际、输入、现场。
- 顺序依赖是设计问题：能自己造的数据，不要指望上一条用例留下。
