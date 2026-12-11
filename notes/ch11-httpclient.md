# 第 11 章 · 封装 HttpClient

上一章的代码如果直接复制到二十个用例里，改一个超时就要改二十处。封装要解决的只有一件事：**让变化只发生在一个地方**。

## 1. 分四层，各管一件事

```
config     环境、超时、重试、日志级别      ← 改配置不改代码
client     HTTP 细节（会话、重试、异常）    ← 改传输不改用例
api        业务语义（login/create_order）  ← 改接口不改断言
case       断言与流程                      ← 改期望不改实现
```

四层的输入输出要能一眼说清，否则只是把代码换了几个文件名：

| 层 | 输入 | 输出 | 不该做的事 |
| --- | --- | --- | --- |
| config | 环境名、超时秒数、重试次数 | 一个装配好的 client | 不写业务路径 |
| client | method + path + 参数 | `Response` 或 `ApiError` | 不认识 `login`、`order` |
| api | 业务参数（用户名、商品列表） | 业务字段（token、订单号） | 不拼 URL、不管重试 |
| case | 前置数据、期望值 | 断言结果 | 不直接发 HTTP |

判断分层对不对，用一个问题：**接口加了一个必填字段，要改几个文件？** 答案应该是「api 层一个，用例里补数据的地方若干」。

再补一个反向问题：**换掉 HTTP 库（比如从 `requests` 换成标准库 `urllib`），要改几个文件？** 答案应该是「client 的传输函数一个」。如果需要改到 api 层，说明传输细节漏上去了。`labs/ch11-httpclient/ch11_extras.py:127` 就是按这个标准写的：`urllib_transport` 之上，业务层完全看不到 `urllib`。

把一次真实改动拆开看：

| 改动 | 要动的层 | 不该动的层 |
| --- | --- | --- |
| 接口新增必填字段 `email` | api 层补参数，用例补数据 | client、config |
| 超时从 5s 改成 3s | config 默认值，或单次调用覆盖 | api、case |
| 登录改成 OAuth | api 层换实现 | case（只要还返回 token） |
| 服务换成 HTTPS | config 的 base_url | 其余三层 |

这张表就是「变化只发生在一个地方」的验收标准。任何一格出现「要改 client 才能加字段」，都说明分层漏了。

三个可以当场做的自检：

- 把 client 的 `transport` 换成假函数，api 层和用例层还能不能跑？
- 把 base_url 从 `http://a` 换成 `http://b`，要改几行？
- 接口多返回一个字段，断言层要不要改？

## 2. client 该暴露什么

```python
class HttpClient:
    def request(self, method, path, **kw) -> Response
    def get(self, path, **kw) -> Response
    def post(self, path, json=None, **kw) -> Response
```

关键设计：

| 点 | 做法 | 为什么 |
| --- | --- | --- |
| 基址 | `base_url` 拼在 client 里 | 用例里只写 `/api/users` |
| 超时 | 默认值 + 单次可覆盖 | 避免「忘记写」 |
| 重试 | 只对幂等方法与 5xx/连接错误 | 否则会重复下单 |
| 异常 | 统一抛 `ApiError(status, body)` | 用例只处理一种异常 |
| 日志 | 记方法/路径/状态/耗时，脱敏 token | 排障靠它 |
| 返回 | 包装 `Response`（含 json/text/elapsed） | 断言时不用记 requests 细节 |

三个「不该暴露」同样重要：

- 不暴露 `session`：用例一旦拿到 session，就会自己发请求，超时和重试立刻绕开封装。
- 不暴露原始 `requests.Response`：它的 `.json()` 在坏响应上会抛 `JSONDecodeError`，用例又得多记一种异常。
- 不暴露重试次数之外的策略对象：需要精细控制时加参数，不要把内部循环拆给调用方。

用例侧的调用应该短到能一眼看完：

```python
client = HttpClient(base, timeout=3, retries=2)
users = UserApi(client)
users.with_token(users.login())
print(users.list()["total"])
```

四行分别对应「装配 client」「选业务域」「处理鉴权」「读业务字段」。如果用例里出现 `urlopen`、`session.request`、`resp.status_code`，说明有一层漏了。

## 3. 为什么传输层和协议层要分开

先说结论：传输层只回答「请求有没有发出去、对方回没回字节」，协议层只回答「这些字节是什么意思」。混在一起，超时和业务错误就会长成同一种异常，用例层无法分流。

看 `labs/ch11-httpclient/ch11_extras.py:127` 的 `urllib_transport`：它的返回类型是 `RawResponse`，只有 `status / body / headers / elapsed_ms` 四个字段，没有 `success`、没有 `data`。`urllib` 把 4xx/5xx 抛成 `HTTPError`，这里在 `:150` 把它接住，转成普通响应；只有「没拿到响应」才变成内部的 `_Timeout` / `_Refused`（`:158` 起）。

协议层只有四行（`:172`）：

```python
def parse_json(resp, method, path):
    try:
        return json.loads(resp.body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProtocolError(method, path, resp.status, resp.text(), attempts=resp.attempts) from exc
```

它不关心状态码是不是 200，也不重试——重试是客户端的策略，不是解析器的职责。真跑输出（`ch11_extras.py` 第 1、2 段）：

```text
transport 层: status=200 bytes=12 类型=bytes
protocol  层: parse_json -> {'ok': True}
...
坏JSON ProtocolError     status=200 kind=protocol   retryable=False
```

注意最后一行：HTTP 状态是 200，但负载不是 JSON。如果传输层直接 `return resp.json()`，这个错误会变成 `JSONDecodeError`，用例层拿不到 `status=200`，也没法判断「是网关返回了错误页，还是接口改了格式」。

分开之后还有两个直接好处：

- 换传输实现（`requests`、`httpx`、`urllib`）只改一个函数，协议层和业务层不动；
- 测试协议层不需要起服务，喂一个 `RawResponse(200, b"not-json", {}, 0)` 就能复现坏 JSON。

边界：流式响应、文件下载不需要走 `parse_json`，让传输层返回字节，业务层自己落盘；不要为了统一而把二进制塞进 JSON 解析。

协议层还有三条禁令：不重试、不读业务码、不落盘。它只做「字节到结构化数据」的转换，任何一条越界，都会让上层失去对错误类型和重试时机的控制。

## 4. 日志要能定位，又不能泄密

```python
def _log(self, method, path, status, ms, attempt):
    logger.info("%s %s -> %s in %.0fms (try %d)", method, path, status, ms, attempt)
```

三条规矩：

1. **不打印 `Authorization`**，只打印「有无 token」。
2. **body 超过 500 字符截断**，否则日志没人看。
3. **失败时打印响应体**，成功时不打（噪声）。

`labs/ch11-httpclient/ch11_extras.py:382` 的 `_log` 把这三条落成了代码：

```python
token = "yes" if self.headers.get("Authorization") else "no"
self.logs.append(
    f"{method} {path} -> {resp.status} in {resp.elapsed_ms:.0f}ms (try {resp.attempts}, token={token})"
)
if resp.status >= 400:
    self.logs.append("  body: " + redact(resp.text()[:200]))
```

关键在最后一行：响应体不是原样拼接，而是先过 `redact`（`:183`）。脱敏放在日志出口，而不是要求每个调用点自己记得擦。真跑输出（第 4 段）：

```text
原始: phone=13812345678&password=secret
脱敏: phone=138****5678&password=***
原始: {"token": "tok_live_9f3a", "phone": "13900001111", "password": "p@ss"}
脱敏: {"token": "***", "phone": "139****1111", "password": "***"}
客户端日志:
  POST /fail-echo -> 422 in <10ms (try 1, token=yes)
    body: {"error": "validation_error", "submitted": {"phone": "138****5678", "password": "***", "name": ""}}
泄漏的敏感串: 无
```

注意日志里 `token=yes` 只说明「有鉴权头」，不说明值是什么；手机号留前三后四，足够人工核对是不是同一个号，又不构成完整个人信息；密码和 token 整体抹掉。响应体预览截 200 字符（`http_client.py:164`），但 `ApiError.body` 保存完整响应体（`http_client.py:31`），断言和排障用后者，别从日志里抠被截断的半截 JSON。

日志级别也要分开：请求成功用 `INFO`，重试一次用 `WARNING`，最终失败用 `ERROR`。全部打成 `INFO`，线上日志会被成功请求淹没；全部打成 `ERROR`，真正的故障又会被淹没。级别是给「要不要叫人起床」用的，不是给「这条日志重不重要」用的。

## 5. 为什么异常要按「谁的责任」分类

结论：异常分类不是为了好看，是为了让上层能决定「重试、改参数、还是报障」。按状态码分三类，再加两个非 HTTP 的传输类，足够覆盖日常接口测试。

`ch11_extras.py:40` 的 `ApiError` 只保留五个字段：`method/path/status/body/attempts`，子类用类属性声明 `kind` 与 `retryable`（`:64` 起）：

| 类 | status | kind | 谁会遇到 | 默认重试 |
| --- | --- | --- | --- | --- |
| ClientError | 4xx | client | 参数错、鉴权失败、资源不存在 | 否 |
| ServerError | 5xx | server | 服务过载、依赖故障 | 是（仅幂等方法） |
| TransportTimeout | 0 | timeout | 读超时、连接超时 | 是（仅幂等方法） |
| ConnectionFailure | 0 | connection | 拒绝连接、对端断连、DNS 失败 | 是（仅幂等方法） |
| ProtocolError | 原状态 | protocol | 返回 HTML 错误页、JSON 被截断 | 否 |

真跑输出（第 2 段）：

```text
4xx   ClientError       status=422 kind=client     retryable=False
5xx   ServerError       status=503 kind=server     retryable=True
坏JSON ProtocolError     status=200 kind=protocol   retryable=False
超时    TransportTimeout  status=0   kind=timeout    retryable=True
断连    ConnectionFailure status=0   kind=connection retryable=True
```

两个容易漏的点：

1. `status=0` 不是随便写的 0，它表示「没有 HTTP 状态可读」。日志、告警、断言都靠这个值区分「服务端说失败」和「根本没连上」。
2. `retryable` 是「这类错误本身可不可以重试」，不是「这次一定重试」。POST 遇到 5xx 仍然只发一次（见下一节），因为重发可能重复下单。

分类的粒度以「上层动作不同」为准。如果两类错误在上层都只能「报障」，就没必要拆；如果一类要重试、一类要改参数、一类要人工介入，就必须拆开，否则上层只能靠解析异常文本来猜。

分类之后，日志和报表也应该按 `kind` 聚合：`timeout` 升高通常是网络或服务端排队，`server` 升高是服务端故障，`client` 升高多半是测试数据或鉴权配置变了。三者混在一个「失败率」里，看板上只剩一个没有行动价值的数字。

## 6. 异常要带上下文

```python
class ApiError(RuntimeError):
    def __init__(self, method, path, status, body):
        super().__init__(f"{method} {path} -> {status}: {body[:200]}")
        self.status = status
        self.body = body
```

只抛 `Exception("请求失败")` 的封装等于没封装：定位时还得回去读代码。

`ch11_extras.py:46` 在四个字段之外又加了 `attempts`，因为「重试了三次才失败」和「一次就失败」的排查方向完全不同。前者的日志里能看到每一次的尝试，后者要看请求本身。异常字符串里带 `method path status body[:120]`（`:56`），复制一行就能在服务端日志里搜到对应请求。

一个反例：把 4xx 的响应体丢掉，只留 `raise ApiError("bad request")`。用例层断言「name 必填」时没有字段名可用，只能重新发一次请求，或者去翻服务端日志。响应体前 120 字符通常已经包含 `error` 和 `message`，保留它成本很低。

这也是为什么 `ApiError` 把字段挂成属性而不是只拼进字符串：`exc.status` 可以直接进断言，`exc.attempts` 可以直接进报表，`str(exc)` 只负责给人看。字段和文案分开，测试才不会去匹配中文句子。

## 7. 为什么重试必须和幂等绑定

结论：重试的前提不是「失败了」，而是「重复执行不会改变结果」。GET/HEAD/PUT/DELETE 天然幂等，POST 默认不是；给 POST 加重试，必须有幂等键和服务端去重。

`ch11_extras.py:345` 的重试循环只有三个入口：传输超时（`:349`）、连接失败（`:355`）、5xx（`:364`）。三处都带同一个条件 `method in IDEMPOTENT and attempt <= self.retries`；`IDEMPOTENT` 在文件开头定义，不含 POST。真跑输出（第 3 段）：

```text
GET /flaky 前两次 503，第 3 次成功: status=200 body={"ok": true, "served": 3}
POST /status/500 不重试: attempts=1 kind=server
GET /slow 超时后重试: attempts=2 kind=timeout 总耗时≈0.4s
```

三行分别说明三件事：

- 503 是暂时性错误，GET 重试到第 3 次拿到 200；
- POST 的 500 只发一次，`attempts=1`，避免重复创建；
- 超时也会重试，但每次尝试都重新计时，所以 0.15s 超时 × 2 次加 0.05s 退避约 0.4s。超时时间不是「整个请求的总预算」，要卡总预算得自己记 deadline。

退避用 `backoff * attempt`（`:337`），是线性退避；生产上常用指数退避 + 抖动，避免大量客户端同一秒重试。无论哪种，都要有最大次数：`retries=3` 意味着最多 4 次尝试（首次 + 3 次重试），这个语义要在文档里写死，别让调用方猜。

还有一个常被忽略的约束：重试只应发生在「服务端明确没执行」或「执行可重复」的情况下。连接超时无法判断服务端是否已执行，所以对 POST 的传输超时同样不能重试——这也是 `IDEMPOTENT` 同时管住超时和 5xx 的原因。

一个真实的坑：`http_client.py:109` 在重试循环里用 `kwargs.pop("headers", {})` 合并请求头。第一次尝试后 `kwargs` 里的 `headers` 就没了，第二次重试只剩默认头。如果调用方传的是 `Idempotency-Key` 或灰度标，重试请求会变成另一个请求。`ch11_extras.py:343` 把合并放在循环外，就是为了避开这个问题。

幂等键的用法也要说清：客户端生成一个 UUID 放在 `Idempotency-Key` 头里，服务端第一次见到它时执行并缓存结果，后续同键请求直接返回缓存。只在客户端重试没用——服务端不去重，重试仍然是两次下单。`ch11_extras.py` 没有实现服务端去重，所以它的 POST 连重试都不开，这是更保守也更安全的选择。

## 8. 客户端超时为什么要比服务端长

结论：客户端的 timeout 不是「服务端处理时间」的同义词，它要覆盖排队、传输、服务端处理、响应回传四段。因此客户端超时必须比服务端自己的处理超时更长，通常留 20%–50% 余量。

`ch11_extras.py:482` 的 `demo_client_timeout` 把两端的日志同时打出来：客户端 `timeout=1.0`，请求 `/slow?ms=2000`；服务端处理 2s。客户端 1s 先放弃，但服务端没有收到取消，仍然把 2s 跑完。真跑输出（第 5 段）：

```text
客户端: TransportTimeout，在 1.0s 放弃（timeout=1.0s）
放弃后立刻查服务端: ['start +0.0s']
再等 1.2s 查服务端: ['start +0.0s', 'finish +2.0s']
服务端最终完成: True
```

四行对应一条时间线：

- 0s：服务端收到请求，记 `start`；
- 1.0s：客户端读超时，抛 `TransportTimeout`（`ch11_extras.py:349` 的分支），连接关闭；
- 1.0s：客户端立刻查 `/events`，只看到 `start`——服务端还在 `time.sleep`；
- 2.0s：服务端跑完，记 `finish`；客户端再查就能看到完成。

如果客户端 timeout 比服务端短，会发生什么？客户端认为失败，服务端认为成功。用户看到报错，数据库里却已经写入了数据；如果这个请求还被重试，就可能重复写。反过来，客户端 timeout 略长于服务端，最坏只是多等一会儿，不会制造「两边状态不一致」。

`/slow` 的实现（`ch11_extras.py:222` 起）在 sleep 前后各记一条事件，就是为了让「服务端还在干活」这件事可见。没有这个观测，你只能看到客户端超时，误以为请求没到服务端。

余量留多少？先量服务端 P99，再加网络与排队。例：服务端处理超时 2s，客户端可以设 3s；如果客户端还有重试，总预算要覆盖「每次 timeout + 退避」× 次数，不能只看单次。`ch11_extras.py:482` 的 1.0s 是故意设短的失败演示，不是推荐值。

边界：客户端断开后，服务端是否继续执行取决于框架和业务，不能假设「客户端超时 = 服务端回滚」。要真正取消，需要服务端支持取消信号或幂等键，这已经超出 HTTP 客户端封装的范围。

## 9. 让封装自己可测

HttpClient 也要有测试：给它一个假的 transport（函数），断言它「重试了几次」「异常信息是否包含状态码」。这样改封装时不会误伤用例。

```python
def fake(method, url, **kw):
    return Response(503, {"error": "x"})
client = HttpClient("http://x", transport=fake, retries=2)
```

`test_http_client.py` 用这个方法覆盖了四类封装 bug：

- `:25` 的 `test_retries_on_5xx_for_get` 断言 `len(seen) == 3`，测重试次数；
- `:39` 的 `test_post_is_not_retried_by_default` 断言 `seen == ["POST"]`，测非幂等方法不重试；
- `:52` 的 `test_4xx_raises_immediately_with_body` 断言 `status == 422` 且响应体含字段名，测异常上下文；
- `:63` 的 `test_connection_error_is_wrapped` 断言 `status == 0`，测传输异常归一化。

同样的思路在 `ch11_extras.py:435` 又用了一次：`demo_layers` 里注入一个只返回 `RawResponse(201, b'{"id": 9, "amount": 30}', {}, 0.0)` 的假 transport，业务层不用起服务就能跑通。真跑输出里对应这一行：

```text
注入假 transport: {'id': 9, 'amount': 30}
```

假 transport 的边界也要写清：它测的是「封装怎么处理响应」，不测「服务端真的会返回这个响应」。后者必须用真 SUT 或契约测试补，两者不能互相替代。

超时分支也要单独测，因为它最容易写错重试次数：

```python
def fake_timeout(method, url, **kw):
    raise requests.Timeout("read timeout")

client = HttpClient("http://x", transport=fake_timeout, retries=1)
with pytest.raises(ApiError) as exc:
    client.get("/api/x")
assert exc.value.status == 0 and exc.value.attempts == 2
```

只测成功路径的封装测试没有意义：假 transport 永远返回 200，重试、异常、头合并三条分支都跑不到。`test_http_client.py` 的 10 个用例里，6 个用假 transport、4 个用真服务，这个比例可以作为起点。

## 10. 本章实操

`labs/ch11-httpclient/`：

- `http_client.py`：`HttpClient`（base_url、默认头、超时、重试、日志、`ApiError`）+ `Response` 包装；
- `api.py`：`UserApi` / `OrderApi`，把路径与参数收敛成语义方法；
- `test_http_client.py`：用 `transport` 假函数测重试与异常，用真 SUT 测端到端；
- `ch11_extras.py`：只用标准库（`urllib` + `http.server`）重写一遍四层，起本地服务注入 4xx/5xx、超时、慢响应、坏 JSON 和断连，跑完自动关闭。

```powershell
.venv\Scripts\python.exe labs\ch11-httpclient\demo.py
.venv\Scripts\python.exe labs\ch11-httpclient\ch11_extras.py
.venv\Scripts\python.exe -m pytest labs\ch11-httpclient -q
```

`ch11_extras.py` 的输出分五段：分层、错误分类、重试、脱敏、超时余量。第 1 段确认「换传输层不影响业务层」，第 2 段确认五类错误各有独立类型，第 3 段确认 GET 重试而 POST 不重试，第 4 段确认日志里搜不到原始 token/手机号/密码，第 5 段确认客户端 1s 放弃时服务端仍在 2s 后完成。五段都跑完会打印 `服务已关闭`，本地端口是随机分配的，不会和已有服务冲突。

通过标准有四条：

- 退出码为 0，最后一行是 `服务已关闭`；
- 第 2 段出现 `ClientError`、`ServerError`、`ProtocolError`、`TransportTimeout`、`ConnectionFailure` 五个类名，且超时与断连两行的 `status=0`；
- 第 4 段最后一行是 `泄漏的敏感串: 无`；
- 第 5 段出现 `服务端最终完成: True`，且「再等 1.2s 查服务端」一行含 `finish`。

如果第 2 段的「断连」显示成 `TransportTimeout`，先检查传输层有没有单独接住 `ConnectionError`；如果第 3 段的 POST 显示 `attempts=3`，说明重试条件漏了幂等判断。

## 11. 常见坑

**坑 1：重试时丢掉调用方的请求头。**
现象：第一次请求带了 `Idempotency-Key`，重试的请求没带，服务端把它当成新请求。
根因：在重试循环里 `pop` 或就地修改 `kwargs`，第一次尝试后参数就没了。`http_client.py:109` 就是这种写法。
处理：循环外合并一次，循环内只读（`ch11_extras.py:343`）；或者每次尝试都从不可变副本重新构造。

**坑 2：给 POST 也开重试。**
现象：一次下单变成两笔订单，一次支付扣两次款。
根因：只判断「失败了就重试」，没判断「重复执行会不会改变状态」。`http_client.py:126` 的重试条件里带了 `method in ("GET", "PUT", "DELETE", "HEAD")`，POST 不在其中。
处理：默认只重试幂等方法；POST 要重试就带幂等键，并确认服务端按键去重。`ch11_extras.py` 第 3 段的 `attempts=1` 就是这条规则的实测结果。

**坑 3：把 4xx 当网络抖动重试。**
现象：参数写错时连续发三次请求，日志里三条 422，接口压力变大，问题还在。
根因：重试条件只看「非 2xx」，没排除客户端错误。`ch11_extras.py:369` 对 4xx 直接抛 `ClientError`，不进入重试分支。
处理：4xx 不重试，只重试 5xx、超时、连接失败；重试前先确认错误类型。

**坑 4：传输层直接 `resp.json()`。**
现象：接口返回 HTML 错误页时，异常变成 `JSONDecodeError`，日志里没有状态码，用例层也不知道该断言 502 还是 200。
根因：解析和传输揉在一起，解析失败时丢了 HTTP 上下文。`ch11_extras.py:172` 的 `parse_json` 把 `status` 和 `attempts` 一起带进 `ProtocolError`。
处理：传输层只返回字节，协议层单独解析；解析失败抛带状态码的协议异常。

**坑 5：base_url 和 path 各带一个斜杠。**
现象：请求地址变成 `http://host//api/users`，网关返回 404 或 301。
根因：`base_url` 末尾没去掉 `/`，`path` 又以 `/` 开头。`http_client.py:85` 用 `rstrip("/")` 去掉尾部斜杠，`:97` 再拼相对路径。
处理：构造时统一 `rstrip("/")`，约定 path 必须以 `/` 开头；或者用 `urljoin` 并写测试锁住结果（`test_http_client.py:76` 就是这条测试）。

**坑 6：日志里打印完整 `Authorization` 或原始响应体。**
现象：日志平台能搜到 token、手机号、密码，排查包一转发就泄漏。
根因：日志在调用点手写，每个人都要记得擦，漏一次就出事。`http_client.py:153` 只打印 `token=yes/no`，`ch11_extras.py:382` 在统一出口调用 `redact`。
处理：脱敏函数只放在日志出口，token 整体替换、手机号留前三后四、密码只留键；加一条测试断言原始串不出现在日志里。

**坑 7：以为 `timeout=0.15` 是整次调用的总预算。**
现象：以为 0.15s 会失败，实际 0.4s 才返回；或者重试三次后总耗时是单次的三倍。
根因：每次尝试都重新计时，`retries` 只控制次数，不控制总时长。`ch11_extras.py:349` 的超时分支每次 `continue` 都会重新发一次请求。
处理：要卡总预算就自己记 `deadline = time.monotonic() + budget`，每轮检查剩余时间；或者在文档里写明「超时是单次尝试的超时」。

**坑 8：把断言写进封装。**
现象：封装里看到 200 就 `assert data["code"] == 0`，某个用例期望 400 时没法用，失败信息也只剩一行 `AssertionError`。
根因：把「HTTP 成功」和「业务成功」混成一件事，封装替用例做了决定。
处理：封装只负责传输、解析、分类；业务码的判断留在 api 层或用例层，需要统一校验时做成显式开关，默认关闭。

## 12. 自测

1. 为什么重试只对幂等方法开放？POST 想重试需要什么前提？
2. `ApiError` 里为什么一定要带 `status` 与 `body`？
3. 日志里不打印 token，那排查鉴权问题靠什么？
4. 如果业务方要求「5xx 也当成功」（比如异步任务受理），封装该怎么改而不影响已有用例？
5. 用 `transport` 注入假响应，能测出封装的哪三类 bug？
6. 传输层为什么要接住 `urllib` 的 `HTTPError`，而不是让它冒泡到用例层？
7. `ProtocolError` 的 `status` 为什么可能是 200？
8. 重试循环里把请求头合并在循环外和循环内，行为差在哪？
9. 日志脱敏应该放在哪一层？为什么不在每个调用点手写？
10. 超时 0.15s、重试 1 次，总耗时一定等于 0.30s 吗？

## 附：自测答案

1. 非幂等方法重试会产生重复副作用（重复下单、重复扣款）。POST 要重试必须有两个前提：请求带幂等键，且服务端按键去重。
2. `status` 划分问题类型（4xx 请求错、5xx 服务错、0 连接错），`body` 指出具体字段和规则。只带 message 的异常，到了用例层还得重新请求一遍才能定位。
3. 靠三样东西：响应码与业务码、请求 id（`X-Request-Id`）、token 的指纹（前 6 位 + 长度，或者解析出的 user_id/scope）。必要时在测试环境临时打开详细日志，但绝不进主干。
4. 加一个策略参数，比如 `status_policy="any"` 或 `expect_status={200, 202}`，默认行为保持不变；只有显式传入时才把 5xx 当成功，这样老用例一行都不用改。
5. 三类：重试策略错（次数、条件、退避）、异常包装错（该抛的吞了、类型不对、丢了上下文）、请求拼装错（base_url 拼接、路径重复斜杠、头合并覆盖）。
6. `urllib` 把 4xx/5xx 抛成 `HTTPError`，如果直接冒泡，用例层要同时处理「HTTP 状态」和「网络异常」两套 API，而且拿不到统一的 `Response`。传输层在 `ch11_extras.py:150` 把它转成普通响应，上层才能只按 `status` 分支。
7. HTTP 层成功只代表「收到了响应」，不代表「负载是约定的格式」。`/bad-json` 返回 200 和 `not-json`，解析失败时 `ProtocolError` 仍保留 `status=200`，用来区分「网关错误页」和「接口改格式」。
8. 合并在循环外，每次重试都用同一份完整头；在循环内 `pop` 或就地修改，第一次尝试后调用方头就丢了。`http_client.py:109` 是后者，`ch11_extras.py:343` 是前者。
9. 放在日志出口（`_log` / 日志 formatter）这一层。调用点手写迟早漏一处，而且新增日志时没人会记得；出口统一处理只需要一条测试：原始敏感串不出现在日志里。
10. 不一定。0.15s 是单次尝试的超时，重试 1 次至少两段等待，再加退避和连接建立时间；实测 `0.4s`（`ch11_extras.py` 第 3 段），不是 `0.30s`。要总预算就自己记 deadline。

## 学生常问

**Q：封装到什么程度算合适？**

A：够用例写得干净就行：一个方法完成一次请求、抛统一的异常、返回结构化结果。不要为了「通用」加一堆没人用的参数和钩子，那是负债。一个粗标准：新加一个接口，用例里不超过 5 行；超过就说明还缺业务方法。

**Q：为什么不直接在用例里写 `requests.get`？**

A：三个原因：重试、日志、异常处理会散落在每个用例里；换域名/换鉴权方式要改几十处；封装本身能被单测覆盖，用例层就只关心业务。还有一个现实原因：用例里直接写完整 URL，切测试环境时要全局搜索替换，漏一处就打到旧环境。

**Q：封装要不要做「自动重试 + 自动断言」？**

A：重试可以，断言不行。断言属于用例的职责，封装里藏断言会让失败信息模糊，也让人无法选择「这个接口就该返回 400」。判断标准：失败时能不能指出「哪个接口、什么状态、第几次尝试」；指不出就说明封装藏了信息。

## 面试题

**Q：你的接口框架分几层，各层职责是什么？**

A：配置层（环境、域名、超时）、客户端层（发请求、重试、日志、异常）、接口层（按业务域封装具体接口，如 `UserApi.login`）、用例层（组织场景与断言）。分层的目的是一处改动只影响一层。

**Q：怎么让封装本身可测？**

A：依赖注入：把「真正发请求的函数」作为参数传进来（`transport`），测试时传入假实现，就能断言重试次数、异常类型、URL 拼接，不用起服务。

**Q：框架里日志应该记什么、不该记什么？**

A：记方法、路径、状态码、耗时、重试次数、请求 id；不记 Authorization、Cookie、密码、完整身份证/手机号。响应体只在失败时记，且截断长度。

**Q：接口返回 200 但业务码是 500，你怎么归类？**

A：HTTP 层是成功，业务层是失败，不能混成一个 `ApiError`。做法是先按 HTTP 状态分类，再在 api 层解析业务码，抛出带 `biz_code` 的业务异常；用例层按需捕获，日志同时记录 HTTP 状态和业务码。把业务码塞进 `status` 会让「重试 5xx」的规则误伤业务失败。

## 延伸知识

- 重试要配退避（指数或固定间隔），否则瞬间打满服务端；同时设最大次数，避免雪崩。`ch11_extras.py:352` 用 `backoff * attempt` 做线性退避，`retries` 控制上限，实测第 3 次成功（第 3 段输出）。
- 统一异常类型后，用例层可以只 `except ApiError`，再按 `status`/`kind` 分流，不用认识 `requests` 的七八种异常。五个子类的划分见 `ch11_extras.py:64` 起，实测输出见第 2 段。
- base_url 拼接用 `urljoin` 或统一去掉尾部斜杠，别用字符串相加，`//api` 这种路径会让网关 404。本仓库选择后者：`http_client.py:85` 先 `rstrip("/")`，`:97` 再拼，`test_http_client.py:76` 锁住结果。
- 把「调用记录」留在客户端上（`self.calls`），排查顺序依赖和多余请求时非常省事。`http_client.py:92` 初始化列表，`:123` 每次响应后追加；`test_http_client.py:142` 用它断言「一次调用只多一条记录」。
