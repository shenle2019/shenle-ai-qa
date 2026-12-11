# 第 10 章 · 用 requests 发请求

`requests` 只有五个东西需要记：**方法、URL、参数放哪、头、超时**。剩下的坑都在「看起来成功了，其实是错的」这一类里。

## 1. 最小可用集

```python
import requests

r = requests.get("http://127.0.0.1:8010/api/health", timeout=5)
r = requests.post(url, json={"name": "dave"}, headers={"X-Trace": "1"}, timeout=5)
r = requests.post(url, data={"user": "a"}, timeout=5)          # 表单
r = requests.post(url, files={"file": ("a.txt", b"hi")}, timeout=5)  # multipart
```

四条准则：

1. **永远带 `timeout`**。不写就是无限等，CI 上会挂到天荒地老。
2. **JSON 用 `json=`，表单用 `data=`**。用错服务端收不到，且不报错。
3. **状态码不会自己抛异常**。要 `raise_for_status()` 或自己判。
4. **`r.text` 的编码可能猜错**。中文乱码时先看 `r.encoding`，或直接用 `r.content.decode("utf-8")`。

发完不要只看 `status_code`，把实际发出去的东西打出来，后面排查全靠它：

```python
resp = requests.post(url, json={"name": "dave"}, timeout=5)
print(resp.request.method)                 # POST
print(resp.request.url)                    # 参数编码后的真实地址
print(resp.request.headers["Content-Type"])  # application/json
```

`resp.request` 是 requests 保存的「已发出请求」副本。服务端说没收到字段时，先看这里，而不是猜服务端。

把最小请求跑起来，不用先起外网服务：

```python
import sys
sys.path.insert(0, "labs/_shared")
import requests
from mini_api import serve

with serve() as base:            # 同进程起一个本地 SUT
    r = requests.get(f"{base}/api/health", timeout=5)
    print(r.status_code, r.json())
```

```text
200 {'status': 'ok', 'time': '15:20:10'}
```

`serve()` 退出 `with` 时自动 `shutdown()`，端口不会残留。后面所有例子都可以用这个方式起服务。

## 2. Session：别每次请求都重新握手

```python
s = requests.Session()
s.headers.update({"Authorization": f"Bearer {token}"})
s.get(url, timeout=5)   # 复用 TCP 连接与 cookie
```

三个好处：连接复用（快）、cookie 自动带、默认头只写一次。接口自动化里**一个用户一个 Session**，别全局共用一个——否则越权用例会互相污染。

Session 也能当上下文管理器用，退出时自动关连接池：

```python
with requests.Session() as s:
    s.headers.update({"X-Client": "qa-lab"})
    s.get("http://127.0.0.1:8010/api/health", timeout=5)
```

### 2.1 为什么 Session 更快：连接复用的真实成本

结论：同一 host 上连续发请求，`Session` 把用完的 TCP 连接留在池里，下一次直接拿；`requests.get()` 每次新建并关闭一个 Session，TCP 连接也跟着关。

服务端只数 TCP 连接，不数请求。`labs/ch10-requests/ch10_extras.py:79` 在 `setup()` 里给每条新连接加一，`:283` 把计数打出来。同样 20 次 GET，两种写法：

```python
# labs/ch10-requests/ch10_extras.py:269
STATE.reset()
for _ in range(20):
    requests.get(f"{base}/tiny", timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
fresh_ms = (time.perf_counter() - start) * 1000
fresh_conn = STATE.connections
# 再 reset 一次，换成同一个 session 重跑 20 次
```

本机一次运行的输出：

```text
[2] Session 复用
  每次新建 Session：20 条 TCP 连接，65ms
  复用同一个 Session：1 条 TCP 连接，29ms
```

连接数 20 比 1 是确定的；毫秒数每次会跳，别把它当基准。本机回环 RTT 很小，所以只差几十毫秒；跨机房或 HTTPS 时，省下的是每一次握手，差距会更大（经验判断，未在本仓库测量跨机房）。

什么时候反而不能复用：一个用户一个 Session。`labs/ch10-requests/session_demo.py:21` 的 `new_session()` 登录后把 token 挂在 Session 头上；如果全局共用一个，A 用户的 cookie 和 Authorization 会带到 B 用户的用例里，越权用例互相污染。

判断有没有复用，不看代码看服务端：连接数涨得和请求数一样快，就是没复用。

Session 还会把 cookie 和默认头一起带下去：`labs/ch10-requests/session_demo.py:27` 设置一次 Authorization，后续每个请求都带。cookie 同理，登录响应里的 `Set-Cookie` 会被 Session 存下来。Session 关闭（`close()` 或退出 `with`）时，池里的连接一起关；复用的收益只在同一个 Session 的生命周期内有效，跨函数每次新建 Session 等于没复用。

### 2.2 为什么连接池不是并发上限：pool_maxsize 管的是「留多少条」

结论：`HTTPAdapter(pool_connections, pool_maxsize)` 管的是每个 host 保留多少条**可复用**连接，不是「同时最多发几个请求」。池子满了，urllib3 会再开一条，用完丢掉。

脚本把 `pool_maxsize` 压到 2，然后开 4 个线程：

```python
# labs/ch10-requests/ch10_extras.py:300
adapter = HTTPAdapter(pool_connections=2, pool_maxsize=2)
session.mount("http://", adapter)
```

服务端同时记 `in_flight`（`labs/ch10-requests/ch10_extras.py:62`）和连接数（`:79`），一次输出：

```text
[3] 连接池与并发
  串行 4 次（每次 120ms）：488ms
  4 并发（pool_maxsize=2）：128ms，服务端连接 4 条，max_in_flight=4
```

`max_in_flight=4` 说明 4 个请求真的同时在服务端处理，`pool_maxsize=2` 没拦住。它拦的是「处理完以后最多留 2 条在池里下次用」，多出来的 2 条会被关掉。

要限制并发，用 `ThreadPoolExecutor(max_workers=N)` 或信号量，卡在发请求之前；不要指望 `pool_maxsize`。反过来，`pool_maxsize` 太小会让连接反复建/关，太大则长期占着空闲 socket。

`pool_connections` 和 `pool_maxsize` 也不是一回事：前者是「缓存多少个不同 host 的连接池」，后者是「每个池最多留几条连接」。只访问一个 host 时，`pool_connections` 给 1 都够；决定热连接数量的是 `pool_maxsize`。

## 3. 参数放错位置，是最常见的手工 bug

| 想传 | 写法 | 结果 |
| --- | --- | --- |
| query | `params={"page": 1}` | `?page=1` |
| JSON body | `json={"name": "a"}` | `Content-Type: application/json` |
| 表单 | `data={"name": "a"}` | `application/x-www-form-urlencoded` |
| 头 | `headers={...}` | 原样发送 |
| 文件 | `files={...}` | `multipart/form-data` |

`params` 里的中文会被 requests 自动 URL 编码；如果服务端收到乱码，先打印 `r.request.url` 看实际发出去的地址。

`params` 和 `json=` 可以同时用：前者进 URL，后者进 body。真正容易错的是 `data=` 与 `json=` 二选一——两个都传时 requests 只发 `data`，`json` 被忽略，服务端只会收到表单。

## 4. 超时、重试与幂等

```python
timeout=(3.05, 10)          # (连接超时, 读超时)
```

重试只对**幂等**请求安全。GET/PUT/DELETE 可以重试；POST 要看有没有 `Idempotency-Key`。

```python
for attempt in range(3):
    r = s.get(url, timeout=5)
    if r.status_code < 500:
        break
    time.sleep(0.2 * (attempt + 1))
```

生产里用 `urllib3.util.Retry` 配 `HTTPAdapter`，但要记得：**重试会把失败藏起来**，日志里必须记 `attempt`。

重试循环有三个必须写对的点：

1. 只对 5xx 和连接/超时重试，4xx 立刻返回；
2. 重试之间退避，不要打满服务端；
3. 把每次的状态码记下来，否则「最后成功了」看不出中间失败过几次。

`labs/ch10-requests/ch10_extras.py:206` 的 `get_with_retry()` 把每次状态码收进 `trail`，因此能打出 `[503, 503, 200]` 这种痕迹；`labs/ch10-requests/session_demo.py:40` 的版本更短，只返回最后一次响应。

### 4.1 为什么超时要拆两段：连接超时和读超时在等不同的东西

`timeout=(3.05, 10)` 的两个数不是「总超时 13 秒」，而是两段独立的等待：

- 连接超时：TCP 三次握手最多等多久。端口没开、路由不通会卡在这里。
- 读超时：连接建立后，等服务端吐出下一批字节最多等多久。

脚本让服务端睡 350ms，客户端读超时只给 0.10s：

```python
# labs/ch10-requests/ch10_extras.py:240
session.get(f"{base}/slow?ms=350", timeout=(CONNECT_TIMEOUT, 0.10))
```

输出：

```text
读超时：ReadTimeout，客户端 104ms 放弃（服务端要 350ms）
```

客户端约 100ms 就抛 `ReadTimeout` 走了，服务端还在睡——它不会因为客户端断开而自动停。所以超时值要按「服务端处理时间 + 排队 + 网络余量」设，客户端先放弃只会制造失败日志，不保证请求没执行。

更关键的是：读超时不是整个响应的总时长，而是两次收到数据之间的最大间隔。脚本的 `/drip` 每 50ms 写 1 字节、共 5 字节（服务端代码 `labs/ch10-requests/ch10_extras.py:114`），客户端读超时 80ms：

```python
# labs/ch10-requests/ch10_extras.py:248
with session.get(f"{base}/drip?chunks=5&gap=0.05", timeout=(CONNECT_TIMEOUT, 0.08), stream=True) as resp:
    body = b"".join(resp.iter_content(chunk_size=1))
```

```text
慢速分块：总耗时 204ms > 读超时 80ms，仍收完 5 字节
```

总耗时 204ms 超过 80ms 仍然成功，因为每次间隔只有 50ms。反过来，服务端如果先回 1 字节、然后 200ms 不说话，80ms 的读超时就会触发。这个差别决定了大文件下载：只要数据持续在流，读超时不该按「整个文件下完要多久」来设。换句话说，`timeout=(3.05, 10)` 不是「10 秒内必须下完」，而是「任何一次 10 秒收不到数据就放弃」；测大文件时，别用总耗时去反推读超时。

### 4.2 为什么重试要算总尝试次数：客户端 4 次，服务端就收到 4 次 POST

`attempts=4` 不是「失败后再试 4 次」，而是「总共试 4 次」：1 次原始请求 + 3 次重试。`get_with_retry()` 的循环写的是 `range(1, attempts + 1)`（`labs/ch10-requests/ch10_extras.py:217`），第 4 次失败后直接返回或抛出，不会再进第 5 次。

这个差别在 GET 上只是多点流量，在 POST 上就是多写几次数据。脚本的 `/pay` 每收到一次请求就把 `payments` 加一，然后固定返回 503（`labs/ch10-requests/ch10_extras.py:152`），模拟「钱已经扣了，但回包经过网关时变成 503」：

```python
# labs/ch10-requests/ch10_extras.py:384
resp, trail = get_with_retry(
    session, f"{base}/pay", attempts=4, backoff=0.05, method="post"
)
```

本机一次运行的输出：

```text
  不带幂等键：状态 [503, 503, 503, 503]，服务端收到 4 次 POST，payments=4，总耗时 432ms，最终 503
  带幂等键：  状态 [503, 503, 503, 503]，服务端收到 4 次 POST，payments=1，总耗时 430ms，最终 503
```

不带幂等键时，客户端只看到「最终 503」，服务端却已经记了 4 笔。432ms 也不是白等的：三次退避是 0.05 + 0.10 + 0.15 = 0.30s，四次服务端各睡 0.03s 共 0.12s，加起来约 0.42s，剩下是请求开销。

带 `Idempotency-Key` 时，服务端仍然收到 4 次 POST（`labs/ch10-requests/ch10_extras.py:159` 读 key，`:165` 只在没有见过这个 key 时加钱），但 `payments=1`。注意它没有把 503 变成 200：幂等键保证的是「副作用只发生一次」，不是「这次调用成功」。客户端还是会重试到次数用完，只是不会重复扣款。

哪些请求不能盲目重试：

- GET、PUT、DELETE 按 HTTP 语义是幂等的，重复执行的结果和执行一次一样，可以重试（仍要防超时后服务端其实已执行）。
- POST 默认不幂等：创建订单、支付、发短信、加积分，重试一次就多一条。要么别自动重试，要么让服务端支持 `Idempotency-Key` / 业务去重键。
- 同一个逻辑操作的所有重试必须复用同一个 key（`labs/ch10-requests/ch10_extras.py:401`），每次重试新生成 key 等于没做幂等。

所以重试策略要同时写清三件事：哪些状态码重试、总共试几次、非幂等请求用什么键去重。只写「重试 3 次」，服务端听到的是「最多可能来 4 次」。

## 5. 异常分三类，处理方式不同

| 异常 | 含义 | 处理 |
| --- | --- | --- |
| `ConnectionError` | 连不上（服务没起、端口错、DNS） | 检查环境，不要重试到死 |
| `Timeout` | 连上了但没按时回 | 可重试，记指标 |
| `HTTPError`（`raise_for_status`） | 4xx/5xx | 4xx 是用例失败，5xx 可能是环境抖动 |

写用例时，**不要让异常直接冒到 pytest 外面**：它会把「服务没起」和「断言失败」混在一起，排查成本翻倍。

异常还有继承关系，`except` 顺序写反会漏掉具体类型。在 venv 里查 MRO：

```text
ConnectTimeout -> ConnectionError -> Timeout -> RequestException
ReadTimeout    -> Timeout -> RequestException
```

`ConnectTimeout` 同时是 `ConnectionError` 和 `Timeout`，`ReadTimeout` 只是 `Timeout`。所以要先捕 `ConnectTimeout`/`ReadTimeout`，再捕 `ConnectionError`/`Timeout`，最后才是兜底的 `RequestException`。`labs/ch10-requests/ch10_extras.py:322` 的 `classify()` 就是按「具体到宽泛」的顺序写的。

捕获顺序落成代码是这样：

```python
try:
    resp = session.get(url, timeout=(3.05, 10))
    resp.raise_for_status()
except requests.ConnectTimeout:
    ...                      # 握手没完成
except requests.ReadTimeout:
    ...                      # 连上了，等响应超时
except requests.ConnectionError:
    ...                      # DNS/拒绝连接/连接被重置
except requests.Timeout:
    ...                      # 兜底的其他超时
except requests.HTTPError as exc:
    ...                      # 4xx/5xx
```

`HTTPError` 不在 `ConnectionError` 的继承链上，必须单独捕；把它写在 `Exception` 后面就永远轮不到。

`labs/ch10-requests/session_demo.py:72` 的 `safe_call()` 把异常收敛成 `(ok, payload, error)`：HTTP 错误带上状态码，超时返回 `timeout`，连接错误返回 `connection_error`。用例只关心业务，环境问题单独报。

## 6. 下载大文件用流式

```python
with s.get(url, stream=True, timeout=30) as r:
    for chunk in r.iter_content(8192):
        f.write(chunk)
```

`r.content` 会一次性读进内存，几百 MB 的导出文件会直接把进程撑爆。

| 写法 | 内存 | 适合 |
| --- | --- | --- |
| `r.content` | 整个响应 | 小 JSON、几 KB 的配置 |
| `iter_content(8192)` | 一个 chunk | 几十 MB 以上的文件、导出流 |
| `r.raw.read(n)` | 一个 chunk | 需要自己控制解码/解压的底层场景 |

`stream=True` 只是「先不读 body」，后面必须把流读完或显式关闭，否则连接不会还给连接池。`labs/ch10-requests/session_demo.py:64` 用 `with ... as resp` 包住，再 `iter_content(chunk_size=7)` 逐块拼；测试 `labs/ch10-requests/test_session_demo.py:81` 校验下载字节和上传字节完全一致。

分块大小没有统一答案：太小系统调用多，太大接近一次性读。本地文件 8KB 是常见起点，按实际吞吐调。

## 7. 本章实操

`labs/ch10-requests/` 里有两个可跑文件：

- `session_demo.py`：登录一次复用 token、量耗时、对 503 做有限重试、流式下载、把异常收敛成 `(ok, payload, error)`；
- `ch10_extras.py`：自带 `http.server` 本地服务，四个演示分别覆盖超时与重试、Session 复用、连接池与并发、异常分类。

```powershell
.venv\Scripts\python.exe labs\ch10-requests\session_demo.py
.venv\Scripts\python.exe labs\ch10-requests\ch10_extras.py
```

`ch10_extras.py` 的关键输出（本机一次运行）：

```text
[1] 超时与重试
  读超时：ReadTimeout，客户端 104ms 放弃（服务端要 350ms）
  慢速分块：总耗时 204ms > 读超时 80ms，仍收完 5 字节
  503 重试：状态序列 [503, 503, 200]，最终 200，body={'ok': True, 'key': 'demo-retry'}
  404：状态序列 [404]，最终 404（不再重试）

[2] Session 复用
  每次新建 Session：20 条 TCP 连接，65ms
  复用同一个 Session：1 条 TCP 连接，29ms

[3] 连接池与并发
  串行 4 次（每次 120ms）：488ms
  4 并发（pool_maxsize=2）：128ms，服务端连接 4 条，max_in_flight=4

[4] 异常分类
  连接失败(DNS)：ConnectionError      32.4ms  <- 域名解析不了
  连接超时：    ConnectTimeout      210.9ms  <- 端口 1 没有服务
  读超时：      ReadTimeout         103.6ms  <- 服务端要 350ms
  404：          HTTPError(404)        2.2ms  <- raise_for_status()
  503：          HTTPError(503)        1.3ms  <- raise_for_status()
```

测试：

```powershell
.venv\Scripts\python.exe -m pytest labs\ch10-requests -q
# ........... [100%]
# 11 passed in 1.02s
```

SUT 里有个 `/api/flaky?key=xxx`：前两次返回 503，第三次 200，专门用来练重试。`ch10_extras.py` 自带的 `/flaky` 行为相同，每个 key 独立计数。

## 8. 自测

1. `json=` 和 `data=` 在请求里分别变成什么 `Content-Type`？
2. 为什么「重试」对 POST 是危险的？什么条件下可以安全重试？
3. `r.status_code == 200` 能不能说明接口没问题？还应该看什么？
4. 中文返回值乱码，你会按什么顺序排查？
5. 服务没启动时，`requests.get` 抛的是哪个异常？和断言失败怎么区分？
6. `timeout=(1, 0.1)` 下，服务端睡 350ms，客户端为什么约 100ms 就抛 `ReadTimeout`？如果服务端每 50ms 发 1 字节、总共发 204ms，还会超时吗？
7. 同样 20 次请求，每次新建 Session 与复用同一个 Session，服务端看到的 TCP 连接数大约差多少？为什么？
8. `pool_maxsize=2` 时开 4 个并发请求，服务端最多同时处理几个？`pool_maxsize` 到底管什么？
9. 连接失败、连接超时、读超时、4xx、5xx 分别抛什么异常？`except` 顺序要注意什么？

## 附：自测答案

1. `json=` 会序列化并设 `Content-Type: application/json`；`data=` 传字典时会编码成表单并设 `application/x-www-form-urlencoded`。传 `files=` 则是 `multipart/form-data`。
2. POST 非幂等，失败重试可能造成重复下单、重复扣款。只有两种前提可以安全重试：请求带幂等键且服务端按幂等处理，或服务端明确保证同一请求重复提交结果一致。
3. 不能。200 只说明 HTTP 层通了，业务可能返回 `code=500`。还要看业务码、关键字段、数组长度，必要时看响应时间。`labs/ch10-requests/test_session_demo.py:88` 专门测了「HTTP 422 被 `safe_call` 收敛成失败」这条路径。
4. 顺序：先看响应头 `Content-Type` 的 charset → 检查 `resp.encoding` → 用 `resp.apparent_encoding` 探测 → 手动 `resp.content.decode("utf-8")` → 最后才怀疑服务端返回的就是错的。
5. 抛 `requests.exceptions.ConnectionError`（底层是 `NewConnectionError`/`MaxRetryError`）。断言失败是 `AssertionError`。两者要分开报：前者是环境问题，后者是业务不符合预期。DNS 解析失败会得到 `ConnectionError`，`labs/ch10-requests/ch10_extras.py:345` 用 `.invalid` 域名复现了这一点。
6. 读超时卡的是「两次收到数据之间」的间隔，不是整个响应时长。服务端 350ms 才回第一个字节，客户端只等 100ms，所以在约 104ms 抛 `ReadTimeout`（`labs/ch10-requests/ch10_extras.py:240`）。如果服务端每 50ms 发 1 字节、总共 204ms，每次间隔都小于 80ms，不超时；实测输出是 `总耗时 204ms > 读超时 80ms，仍收完 5 字节`（`:248`）。
7. 每次新建 Session 是 20 条 TCP 连接，复用是 1 条（`labs/ch10-requests/ch10_extras.py:269` 起的两段循环，输出在 `:283`）。因为 `requests.get()` 每次创建一个新 Session 并在请求后关闭，连接跟着关；复用 Session 会把连接留在池里给下一次请求。
8. 服务端最多同时处理 4 个，`max_in_flight=4`（`labs/ch10-requests/ch10_extras.py:300` 把 `pool_maxsize` 设成 2，`:317` 打印计数）。`pool_maxsize` 限制的是每个 host 保留多少条可复用连接，不是并发请求数；池满时 urllib3 会新开连接，用完丢弃。要限并发，卡线程池或信号量。
9. DNS 失败/拒绝连接抛 `ConnectionError`；握手超时抛 `ConnectTimeout`；等待响应超时抛 `ReadTimeout`；4xx/5xx 在调用 `raise_for_status()` 后抛 `HTTPError`。顺序要先具体后宽泛：`ConnectTimeout` 同时继承 `ConnectionError` 和 `Timeout`，先捕它；再捕 `ReadTimeout`，最后捕 `ConnectionError`/`Timeout`。`labs/ch10-requests/ch10_extras.py:322` 的 `classify()` 就是这个顺序。

## 常见坑

1. **现象**：本地跑得好好的，CI 卡住几十分钟不结束。
   **根因**：请求没写 `timeout`，socket 默认一直等。
   **处理**：每个请求都带 `timeout=(3.05, 10)`；连接超时短、读超时按接口 P99 放宽。`labs/ch10-requests/session_demo.py:18` 把默认值提成了一个常量。

2. **现象**：断言只看 `status_code == 200`，用例全绿，线上业务却报错。
   **根因**：HTTP 层成功不等于业务成功，响应体里可能还有 `code`、`success` 字段。
   **处理**：`raise_for_status()` 管 4xx/5xx，再单独断言业务码和关键字段。`labs/ch10-requests/test_session_demo.py:88` 的 422 用例说明 HTTP 错误必须能被识别出来。

3. **现象**：循环里调 `requests.get()`，服务端连接数跟请求数一样多。
   **根因**：顶层 `requests.get()` 每次新建并关闭 Session，TCP 连接不复用。
   **处理**：同一用户/同一 host 复用一个 `Session`。`labs/ch10-requests/ch10_extras.py:269` 的对比是 20 条连接对 1 条。

4. **现象**：给 404 也加了重试，日志里同一个错误刷 4 次，耗时翻倍。
   **根因**：4xx 是请求本身有问题，重试不会改变结果。
   **处理**：只对 5xx 和连接/超时重试。`labs/ch10-requests/ch10_extras.py:227` 在 `status_code < 500` 时直接返回；`labs/ch10-requests/test_session_demo.py:65` 断言 404 不重试。

5. **现象**：以为 `pool_maxsize=2` 能把并发压到 2，压测时服务端仍在同时处理 4 个请求。
   **根因**：`pool_maxsize` 是「池里最多留几条空闲连接」，不是并发信号量。
   **处理**：并发上限放在线程池/信号量上；`pool_maxsize` 按「要保留多少条热连接」调。`labs/ch10-requests/ch10_extras.py:300` 到 `:317` 是这次实测。

6. **现象**：`stream=True` 下载几个文件后，后续请求越来越慢，甚至卡住。
   **根因**：响应流没读完或没关闭，连接一直占着，连接池被耗光。
   **处理**：用 `with ... as resp` 包住，读完 `iter_content()`，异常时也让上下文管理器关闭。`labs/ch10-requests/session_demo.py:64` 是正确写法。

7. **现象**：`json=` 和 `data=` 混着传，服务端说字段缺失，但请求返回 200。
   **根因**：两个都传时 requests 只发 `data`，`json` 被忽略，Content-Type 也变成表单。
   **处理**：二选一；发完打印 `resp.request.headers["Content-Type"]` 和 `resp.request.body` 核对。

8. **现象**：本地为了跳过证书校验写了 `verify=False`，后来跟着代码进了主流程。
   **根因**：调试开关没有和业务代码隔离。
   **处理**：`verify=False` 只放在临时脚本里，并显式提示风险；主流程保留证书校验，内网自签证书用 `verify="/path/ca.pem"` 指定 CA。

## 学生常问

**Q：`Session` 和直接 `requests.get` 差别大吗？**

A：大。`Session` 复用 TCP 连接和 cookie，还能统一挂 headers、超时、重试和代理。用例里几十个请求，用 Session 快很多，也不会因为丢 cookie 导致偶发 401。`labs/ch10-requests/ch10_extras.py:269` 的 20 次请求对比是 20 条连接对 1 条。

**Q：超时该设多少？**

A：分连接超时和读超时，写元组 `timeout=(3, 10)`。连接 3 秒够用（本地可以 1 秒），读超时按接口 P99 的两三倍设。不设超时是最危险的写法——CI 会卡死。注意读超时是每次收数据的间隔，不是整个响应的总时长。

**Q：为什么只对 5xx 重试，4xx 不重试？**

A：5xx 是服务端临时故障，重试有意义；4xx 是请求本身有问题（参数错、没权限），重试一百次结果一样，只是浪费时间和日志。

## 面试题

**Q：`requests` 的常见异常有哪些，分别代表什么？**

A：`ConnectionError`（连不上/连接被重置）、`Timeout`（连接或读超时，`ConnectTimeout`/`ReadTimeout`）、`HTTPError`（`raise_for_status` 抛出）、`TooManyRedirects`（重定向过多）、`RequestException`（基类，兜底用）。注意 `ConnectTimeout` 同时是 `ConnectionError` 和 `Timeout` 的子类。

**Q：怎么处理需要登录态的接口？**

A：优先走登录接口拿 token，放在 Session 的 headers 里复用；如果系统用 cookie，Session 会自动保存。不要从浏览器复制 token 写死在代码里，也不要每次请求都重新登录。多用户场景一个用户一个 Session，避免 token 串用。

**Q：接口返回 gzip 压缩内容，requests 要特殊处理吗？**

A：不用，`requests` 默认会带 `Accept-Encoding: gzip, deflate` 并自动解压。只有在手动用 `urllib` 或拿 `raw` 流时才需要自己解压。

## 延伸知识

- 读超时按「每次收数据的间隔」算，不是整个响应的总时长。`labs/ch10-requests/ch10_extras.py:248` 的 `/drip` 总耗时 204ms、读超时 80ms 仍成功，因为每 50ms 有一块数据。
- `pool_maxsize` 不是并发上限，只是每个 host 的空闲连接保留数。`labs/ch10-requests/ch10_extras.py:300` 设成 2，4 并发时服务端仍是 `max_in_flight=4`。
- `ConnectTimeout` 同时继承 `ConnectionError` 和 `Timeout`，`ReadTimeout` 只继承 `Timeout`。`labs/ch10-requests/ch10_extras.py:322` 的 `classify()` 按具体到宽泛判断，避免被宽泛的 `except` 先接走。
- 重试要留痕。`labs/ch10-requests/ch10_extras.py:206` 的 `get_with_retry()` 把每次状态码收进 `trail`，所以能看出 `[503, 503, 200]`；只返回最后一次响应，就看不出中间失败过。
