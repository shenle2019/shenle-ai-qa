# 第 8 章 · 接口与接口测试基础

接口测试不是「把请求发出去看有没有 200」。它测的是一份**契约**：调用方按约定发什么，服务端就必须按约定回什么，出错时也要按约定报错。

这一章先把契约拆开看清楚，后面的 AI 生成用例、封装、报告都建立在这上面。

## 1. 一份接口契约包含什么

| 要素 | 说明 | 测试时关心什么 |
| --- | --- | --- |
| 方法与路径 | `POST /api/users` | 路径参数拼错、方法不支持（405） |
| 参数位置 | query / path / header / body / form / cookie | 放错位置服务端收不到 |
| 参数约束 | 必填、类型、长度、范围、枚举 | 缺失、越界、类型错（422） |
| 鉴权 | Bearer / Cookie / 签名 | 无 token、过期 token、越权（401 / 403） |
| 成功响应 | 状态码 + 结构 + 字段类型 | 结构变了前端就崩 |
| 失败响应 | 状态码 + 错误码 + message | 报错要说清是哪一项错了 |
| 副作用 | 创建、扣款、发消息 | 重复提交会不会重复扣（幂等） |

一份能测的文档，至少要有上表全部内容。缺哪一项，就在用例里标「待澄清」——这和需求分析时的「待澄清项」是同一件事。

### 1.1 为什么「副作用」是七要素里最后才被想起的

前六条都能在「一次请求对应一次响应」里看到结果：路径错了立刻 404，参数错了立刻 422，结构不对立刻 `KeyError`。副作用看不到。响应可能一模一样，数据库里却多了一条记录。

典型的例子是下单：不带幂等键连发两次，两次都是 `201 Created`，body 只有 `id` 不同。只断言状态码和字段的用例两条都绿，账上却扣了两笔。`labs/ch08-http-basics/ch08_extras.py:261` 的补测 A 就是把「响应相同」和「资源只建了一个」分开验：比两次返回的 `id`，再调列表接口看 `total`。

所以副作用这一条永远要单独设计断言：**调一次查询接口，看总数；或者直连数据库数行数**。光看写请求的响应，测不出来。

### 1.2 七次破坏：一次只改错一层（实测）

同一份契约，如果一次改两个地方，就分不清是哪个错导致的。这一节按「从外往里」的顺序，每次只破坏一层，看服务端真实回什么。

实验脚本是 `labs/ch08-http-basics/ch08_extras.py`，纯标准库（`urllib`，不用 `requests`），进程内起 `mini_api`，跑完自动关。`:36` 的 `call()` 把 4xx/5xx 也当正常结果返回，所以能逐条打印状态码和报文：

```python
# labs/ch08-http-basics/ch08_extras.py:36
def call(base, method, path, *, body=None, raw=None, headers=None):
    ...
    except HTTPError as exc:                       # 4xx/5xx 也读得到 body
        return exc.code, exc.reason, dict(exc.headers), exc.read().decode("utf-8", "replace")
```

七层与实测结果一览：

| 层 | 改错什么 | 真实响应 | 这一层在告诉你 |
| --- | --- | --- | --- |
| 路径 | `POST /api/user`（少 s） | 404 `not_found` | 路由没匹配 |
| 方法 | `PUT /api/orders` | 405 `method_not_allowed` | 路径在、方法不允许 |
| 头 | 表单 Content-Type 发 JSON | **201（缺陷）** | 实现没校验 Content-Type |
| 鉴权 | 无 token / 乱写 / 过期 | 全是 401 | 同一个码，四种原因 |
| 体与参数 | name 放 query、`size=101`、`qty="abc"` | 全是 422 | 字段、范围、类型 |
| 状态码 | 创建断言 200；重放；删除 | 201 / 200 / 204 | 断言写错了层 |
| 返回结构 | 以为外面包了 `data` | 200 但 `KeyError` | 结构没对齐 |

**第 1 层 · 路径。** 把 `/api/users` 写成 `/api/user`：

```text
POST /api/user  ->  404 Not Found
{"error": "not_found", "path": "/api/user"}
```

body 里带回了服务端解析出的 `path`，这是最省事的一类线索：连路由都没进，别去查参数。路径参数写错形状也一样：`GET /api/users/abc` 返回 404，因为 `abc` 不是合法 id，被当成不存在的资源（`labs/_shared/mini_api.py:297-301`）。

**第 2 层 · 方法。** `PUT /api/orders` 返回 405，因为订单只支持 GET/POST。但 `DELETE /api/users` 返回的是 404 而不是 405——集合级删除根本没注册路由（`labs/_shared/mini_api.py:207-210`）。405 的前提是「路径匹配上了，方法不在允许集」，这两者的区别决定了你该改 URL 还是改方法。

**第 3 层 · 头。** 这一层最容易出现「测试没覆盖到的缺陷」。用 `application/x-www-form-urlencoded` 发一段合法 JSON：

```text
POST /api/users  (Content-Type: application/x-www-form-urlencoded, body: {"name":"frank"})
-> 201 Created
{"id": 5, "name": "frank", "role": "tester", ...}
```

居然成功了。原因在 `labs/_shared/mini_api.py:130-141` 的 `_json_body()`：它只读 `Content-Length`，然后 `json.loads`，**从不看 `Content-Type`**。契约写的是 `application/json`，实现少了一道检查——这是缺陷，靠「故意发错头」的用例才抓得到。如果头对、体是表单串，才会 422：

```text
POST /api/users  (Content-Type: application/json, body: name=gina&role=tester)
-> 422 {"error": "validation_error", "message": "body 不是合法 JSON"}
```

上传接口是另一层拦截：只要不是 `multipart/form-data`，在解析 body 之前就返回 415（`labs/_shared/mini_api.py:387-391`）。

**第 4 层 · 鉴权。** 无 token、`Bearer not-a-real-token`、漏掉 `Bearer` 前缀、token 过期，四种情况都返回 401 `unauthorized`。同码不同因，日志里必须能区分，否则线上只能猜。过期 token 不用等一小时：登录后把服务端内存里的 `expires_at` 改到过去（`labs/ch08-http-basics/ch08_extras.py:193`），立刻复现。

**第 5 层 · 体与参数。** 四条 422，分别对应四种坏法：

```text
name 放 query、body 里没有        -> 422 {"message": "name 必填"}
GET /api/users?size=101           -> 422 {"message": "page>=1 且 1<=size<=100"}
下单 qty="abc"                     -> 422 {"message": "invalid literal for int() with base 10: 'abc'"}
下单 items=[]                      -> 422 {"message": "items 不能为空"}
```

第三条要单独记一笔：`message` 直接把 Python 的 `int()` 报错原文吐了出来（`labs/_shared/mini_api.py:330`），泄漏实现细节，属于错误信息质量缺陷。第四条说明「空集合」和「字段缺失」都走 422，但提示要能指到具体字段。

**第 6 层 · 状态码。** 创建用户返回 201，客户端却断言 200：

```text
实际: 201 Created，Location=/api/users/6
断言: 期望 200，实际 201
```

这不是接口错，是断言写错层。创建资源按约定就是 201，改断言，别改服务端。同名再建一次是 409 `duplicate_name`（`labs/_shared/mini_api.py:293-295`）；删除成功是 204 且 body 长度为 0，对它调 `.json()` 会直接抛异常。

**第 7 层 · 返回结构。** 列表接口顶层是 `total/page/size/items`，客户端却以为外面包了一层 `data`：

```text
顶层字段: ['items', 'page', 'size', 'total']
KeyError: 'data'
```

结构对不上时先对齐包裹层，再谈字段名和类型。单条记录的 `created_at` 实测是 `'2026-12-11T16:28:08'`——naive，没有时区偏移（`labs/_shared/mini_api.py:94`）。时间格式也是契约的一部分，跨时区比较时才暴露。

七层走完，排查顺序也就出来了：**从外往里查，协议层没通就别猜业务字段。**

```text
404            路径层          路由没匹配：先对 URL、复数、路径参数格式
405            方法层          路径对、方法不在允许集：对文档里的 methods
415            头/媒体类型层    Content-Type 不被接受：上传要 multipart，JSON 要 application/json
401            鉴权层          没带 / 前缀错 / 值不认识 / 过期，四种分开记日志
422            体与参数层      字段缺失、类型错、范围越界、参数放错位置
409            状态层          和现有资源冲突：重名、已支付、已删除
201/200/204    状态码层        先确认契约要哪个，再改断言；204 不许有 body
200 但结构不对  返回结构层      包裹层、字段名、字段类型、时间格式、空值约定
```

## 2. 一次请求长什么样

```
POST /api/orders HTTP/1.1
Host: 127.0.0.1:8010
Authorization: Bearer 2f9c...
Content-Type: application/json
Idempotency-Key: order-20261116-001

{"items":[{"sku":"A-1","qty":2}]}
```

响应：

```
HTTP/1.1 201 Created
Content-Type: application/json
Location: /api/orders/1

{"id":1,"user":"alice","amount":20,"status":"created"}
```

`requests` 把这些细节都封装了，但**测试时必须知道每个字段落在哪**——尤其是 `Authorization`、`Content-Type`、`Idempotency-Key` 这类决定行为的头。

中间那个空行不是排版：`\r\n\r\n` 之后才是 body。手搓报文时（第 5.1 节）漏一个 `\r\n`，服务端会把 body 当头部继续读，表现是请求挂住直到超时，而不是报个语法错。`Content-Length` 同理，写大了服务端会一直等剩下的字节，`keep-alive` 连接上后一个请求直接错位。

## 3. 方法与幂等性

| 方法 | 语义 | 幂等 | 常见误用 |
| --- | --- | --- | --- |
| GET | 查询 | 是 | 用 GET 做删除，被浏览器预取 |
| POST | 创建 / 动作 | **否** | 重复点击生成两笔订单 |
| PUT | 整体替换 | 是 | 只传部分字段，把其余字段清空 |
| PATCH | 局部更新 | 通常否 | 并发下互相覆盖 |
| DELETE | 删除 | 是 | 删除不存在的资源返回 500 |

「幂等」是可测的：同一个请求发两次，资源数量不应变化。第 13 章会用 `Idempotency-Key` 专门验它。

### 3.1 为什么幂等键要放 header，而不是 body

三个理由，都是工程上的：

1. **判重不该依赖解析 body。** 网关、重试中间件、负载均衡都可能要先判重再转发，它们不解析业务报文；键放 header，看一眼就能查表（`labs/_shared/mini_api.py:333-335` 就是 `self.headers.get("Idempotency-Key")`）。
2. **body 可能不是明文。** 压缩、加密、流式上传的 body 无法先解析出键；header 一直在。
3. **签名与键要解耦。** 如果键在 body 里，而 body 参与签名，那么「换一个键重试」就会改签名，两件事绑死。

键由客户端生成，服务端只维护「key → 资源 id」的映射。作用域就是 key 本身：换 key 就是新请求（实测换 key 后 `201`、新 id），同 key 就是同一次提交。

### 3.2 幂等要断言三处，不是一处

1. **响应**：两次返回同一个 `id`、同一份 body。状态码按契约走：本 SUT 第一次 201（真创建）、第二次 200（重放），`labs/ch08-http-basics/test_explore.py:107-114` 把这两个码都写进了断言。
2. **资源数量**：`GET /api/orders` 的 `total` 只加了一次。只看响应会漏掉「响应正确但库里写了两条」的实现。
3. **副作用**：扣款、发券、发短信只能发生一次。这一条通常要查流水或计数，靠响应断言不出来。

### 3.3 一个真实缺陷：同 key 换 body 被静默吞掉

补测 B2 干的事：拿已经用过的 `ch08-demo-001`，换一份 items 再提交。

```text
状态 200，id=1，items=[{'sku': 'A-1', 'qty': 2}]
```

返回的是**上一单**，新的 `B-9` 根本没下单。实现只按 key 查表（`labs/_shared/mini_api.py:334-335`），没比对请求体指纹。正确的做法是把 key 和 body 的哈希一起存，同 key 不同 body 返回 409。这类缺陷只有「同 key 换 body」的用例能抓到——正常重放用例永远是绿的。

## 4. 状态码：先看分组，再看具体

| 分组 | 含义 | 测试里怎么用 |
| --- | --- | --- |
| 2xx | 成功 | 201 要带 `Location`；204 不能有 body |
| 3xx | 重定向 | 接口一般不跟随，`allow_redirects=False` 看真实响应 |
| 4xx | 调用方问题 | 400 参数格式错、401 未认证、403 无权限、404 不存在、409 冲突、422 语义校验失败、429 限流 |
| 5xx | 服务端问题 | 500 未捕获异常、502 上游错、503 过载、504 超时 |

三个最容易混的：

- **401 vs 403**：401 是「你是谁我不知道」，403 是「知道你是谁，但你不能做」。
- **400 vs 422**：400 通常指报文本身坏了（不是 JSON），422 指报文能解析但字段不合法。
- **409 vs 422**：409 是「和现有状态冲突」（重名、已支付），422 是「这一条数据本身不合法」。

断言时**不要只断言 `status_code == 200`**，要断言到「哪个字段、哪种错误」。

### 4.1 为什么排查要从最外层往里走

因为每一层拦截的位置不同，能给出的信息也不同：

- 404 / 405 / 415 发生在**路由与报文解析阶段**，业务代码一行都没执行。看到这三个码，别去看数据库。
- 401 发生在**鉴权中间件**，比参数校验更早。token 不对时，参数错没错根本轮不到判断。
- 422 才进到**字段校验**，这时 URL、方法、头、身份都已经对了。
- 2xx 之后的 `KeyError` / 类型错，才是**返回结构**的问题。

所以「接口报错」的正确问法是「它停在哪一层」，而不是「它为什么不对」。按 404 → 405 → 415 → 401 → 422 → 2xx 的顺序排除，每一步只需要看一个东西。

### 4.2 201 与 200 的实测差别

同一个创建接口，第一次 `201 Created` 带 `Location`，同 key 重放 `200 OK` 不带 `Location`。两个都符合契约，但含义不同：201 是「这次真的创建了」，200 是「重放上一次的结果」。

如果用例只写 `assert resp.status_code == 201`，重放用例会假红；只写 `== 200`，首次创建会假红。写断言前先确认契约要哪个，再决定是否允许两个都通过。

## 5. 参数该放哪

| 位置 | 适合放 | 例子 |
| --- | --- | --- |
| query | 筛选、分页、排序 | `?page=1&size=20` |
| path | 资源标识 | `/api/users/42` |
| body(JSON) | 结构化数据 | `{"name":"dave"}` |
| form | 表单提交、文件上传 | `multipart/form-data` |
| header | 鉴权、幂等键、追踪号 | `Authorization`、`Idempotency-Key`、`X-Request-Id` |
| cookie | 会话 | `SESSIONID=...` |

同一个值放错位置，服务端就收不到；这类 bug 在手工测试里极常见，所以用例要覆盖「必填参数缺失」和「参数放错位置」。

### 5.1 multipart 到底长什么样（实测）

`multipart/form-data` 不是「特殊编码」，就是一段按边界串拼接的文本。`labs/ch08-http-basics/ch08_extras.py:93` 的 `multipart()` 手搓了一个最小报文，打印出来是这样（`\r\n` 显示为字面量）：

```text
Content-Type: multipart/form-data; boundary=----ch08f5ee3d90

------ch08f5ee3d90\r\n
Content-Disposition: form-data; name="file"; filename="note.txt"\r\n
Content-Type: text/plain\r\n
\r\n
hello sut\r\n
------ch08f5ee3d90--\r\n
```

五个要点，少一个服务端就解析不出来：

1. **boundary 出现在两处，必须完全一致**：`Content-Type` 里一次，body 的分隔行里一次。多一个 `-` 或少一个字符就匹配不上。
2. **分隔行是 `--` + boundary**，结束行是 `--` + boundary + `--`。
3. **每个 part 先有头、再空行、再有内容**。`Content-Disposition` 里的 `name="file"` 才是字段名，`filename` 只是文件名。
4. **每段内容后面跟 `\r\n`**，不是 `\n`。
5. **服务端认的是 `name="file"`**（`labs/_shared/mini_api.py:395`），字段名写成 `other` 会 422「缺少 file 字段」，哪怕报文结构完全合法。

三组对照：正确报文 201 并回 `{"name": "note.txt", "size": 9}`；用 JSON 发文件元信息 415；字段名写错 422。下载回来是 `application/octet-stream` + `Content-Disposition`，别对二进制响应调 `.json()`。

### 5.2 参数放错位置的三种表现

| 错法 | 服务端表现 | 危险程度 |
| --- | --- | --- |
| body 字段放进 query | 422 必填（服务端不读 query） | 低，立刻报错 |
| query 参数放进 body | 200，但筛选/分页没生效，返回全量 | **高**，看着成功 |
| JSON 改成表单串 | 422「body 不是合法 JSON」 | 低 |
| 表单改成 JSON（头没改） | 201，静默通过（实现不校验头） | **高**，缺陷被掩盖 |

第二行最值得警惕：参数放错位置有时不报错，只是「没起作用」。分页参数放进 body，接口返回全部 1000 条，用例照样绿。所以断言要包含「结果确实被筛选了」，而不只是状态码。

## 6. 鉴权：四种形态与测试点

| 形态 | 长什么样 | 测试点 |
| --- | --- | --- |
| Basic | `Authorization: Basic base64(user:pass)` | 口令错、未编码 |
| Bearer | `Authorization: Bearer <token>` | 无 token、过期、签名被改 |
| Cookie | `Cookie: SESSIONID=...` | 会话固定、退出后是否失效 |
| 签名 | `X-Sign: md5(params+secret)` | 参数改一个字节签名是否失效 |

本章的 SUT 用 Bearer，token 有 1 小时有效期。写用例时，**「无 token 返回 401」和「过期 token 返回 401」要分开测**——实现里经常只判了前者。

### 6.1 为什么「没带」「写错」「过期」要分三条用例

它们返回同一个 401，但走的是不同分支。看实现（`labs/_shared/mini_api.py:146-153`）：

```python
auth = self.headers.get("Authorization") or ""
if not auth.startswith("Bearer "):
    return None                      # 分支一：没有头，或前缀不对
info = TOKENS.get(auth[7:])
if not info or info["expires_at"] < time.time():
    return None                      # 分支二：token 不认识，或已过期
```

两个 `return None` 合并成一个 401。如果只测「不带 token」，分支二整段没被执行过；等 token 过期逻辑写错（比如 `expires_at` 比较方向反了），没有任何用例会红。

分开测的成本很低：登录一次，把内存里的 `expires_at` 改到过去（`labs/ch08-http-basics/ch08_extras.py:193`），不用真等一小时。

还有一条容易被忽略：**403 在本 SUT 里不存在**。所有用户都能读 `/api/users`，没有角色校验。这不是「不用测」，而是要在测试报告的「未覆盖项」里写清楚：越权场景缺 SUT 支持，需要环境或 mock。

## 7. 没有文档怎么办：抓包

1. 打开开发者工具 → Network → 勾选 `Preserve log`（防跳转丢失）。
2. 触发一次操作，找到目标请求（按 URL 关键词过滤）。
3. 看四处：`Request Method` + `Request URL`、`Request Headers`（尤其 `Authorization`、`Content-Type`）、`Payload`、`Response`。
4. 右键 → `Copy as cURL`，可以直接改成 `requests` 代码。

Fiddler / Charles 的用处是「浏览器抓不到的请求」（App、HTTPS 双向认证场景）。

抓包时多看一眼原始报文（Chrome 的 `View source`）：`Content-Length` 和实际字节数对不对、上传请求的 `boundary` 和 body 里的是否一致。这两处错了，界面上的「请求失败」看不出原因，但原始报文一眼就能看出来。

## 8. 接口测试的九个检查维度

拿到一个接口，按这张表过一遍，用例就不会漏：

1. **正常流**：合法参数 → 期望状态码 + 关键字段。
2. **必填缺失**：逐个删必填字段。
3. **类型/格式**：数字传字符串、日期格式错、超长字符串。
4. **边界**：分页 `size=0/1/100/101`，金额 0 / 0.01 / 上限。
5. **业务规则**：重名、状态机非法流转（已支付再支付）。
6. **鉴权与越权**：无 token、他人资源、低权限角色。
7. **幂等与并发**：重复提交、同一秒两次请求。
8. **错误信息质量**：报错是否指明字段，是否泄漏堆栈。
9. **兼容与性能**：字段新增是否破坏老客户端、P95 延迟。

第 1.2 节的七次破坏覆盖了其中六项：2（必填）、3（类型）、4（边界）、6（鉴权）、7（幂等）、8（错误信息）。剩下正常流、业务规则、兼容与性能在第 9 章的实操和后续章节里补。

## 9. 本章实操

`labs/ch08-http-basics/` 里有两个可跑文件：

- `explore_api.py`：用 `requests` 走一遍登录、分页、创建、409、404、幂等、状态机、上传下载，建立「接口画像」。
- `ch08_extras.py`：纯标准库，把契约七要素逐层破坏一次，打印真实状态码与报文，最后给出排查阶梯。

```powershell
.venv\Scripts\python.exe labs\ch08-http-basics\explore_api.py
.venv\Scripts\python.exe labs\ch08-http-basics\ch08_extras.py
.venv\Scripts\python.exe -m pytest labs\ch08-http-basics -q
```

`explore_api.py` 会看到：401、404、409、422 分别长什么样，`Location` 头怎么用，以及「同一个 POST 发两次」为什么必须靠 `Idempotency-Key` 才安全。

`ch08_extras.py` 的关键输出（本机一次运行）：

```text
## 【破坏 1/7｜路径】POST /api/user（少一个 s）
  404 Not Found
  body: {"error": "not_found", "path": "/api/user"}

## 【破坏 2/7｜方法】PUT /api/orders（订单不支持整体替换）
  405 Method Not Allowed
  body: {"error": "method_not_allowed"}

## 【破坏 3/7｜头】用表单的 Content-Type 发一段合法 JSON
  201 Created
  body: {"id": 5, "name": "frank", ...}

## 【破坏 5c｜参数类型】下单 qty="abc"
  422 Unprocessable Entity
  body: {"error": "validation_error", "message": "invalid literal for int() with base 10: 'abc'"}

## 【破坏 6/7｜状态码】创建接口返回 201，客户端却断言 200
  实际: 201 Created，Location=/api/users/6
  断言: 期望 200，实际 201

## 补测 A：幂等键——同一个 key 发两次
  第一次: 201 id=1
  第二次: 200 id=1
  同一个订单: True

## 补测 B2：同一个 key、换一个 body
  状态 200，id=1，items=[{'sku': 'A-1', 'qty': 2}]
```

测试：

```powershell
.venv\Scripts\python.exe -m pytest labs\ch08-http-basics -q
# ...............                                                          [100%]
# 15 passed in 1.29s
```

断言写在 `labs/ch08-http-basics/test_explore.py`：204 无 body（`:100-104`）、幂等 201 转 200（`:107-114`）、非 multipart 415（`:136-138`）。跑通这三个，说明「契约」不只是文档上的字。

## 10. 自测

1. 401 和 403 的区别是什么？各举一个真实场景。
2. 为什么 `PUT` 只传部分字段是危险操作？
3. 一个创建接口返回 200 而不是 201，算 bug 吗？怎么判断？
4. 接口返回 `{"code":0,"msg":"ok","data":null}`，`data` 为空时前端崩了——这算接口问题还是前端问题？
5. 用 F12 抓一个带 token 的请求，说明 token 放在哪、怎么拼进 `requests`。
6. 同一个接口，`POST /api/user`、`PUT /api/orders`、`GET /api/users?size=101` 分别停在哪一层？看到状态码后下一步该查什么？
7. 幂等键为什么放在 header 而不是 body？放 body 会带来哪两个具体麻烦？
8. 「同 key 不同 body」应该返回什么？如果实现返回了上一单，属于哪类缺陷、用哪条用例能抓到？
9. 上传接口返回 415 和 422 分别意味着什么？字段名写错会返回哪个？
10. 幂等要断言三处，分别是哪三处？只断言响应会漏掉什么？

## 附：自测答案

1. 401 是「没认证」：没带 token、token 过期、签名错误；403 是「认证过了但没权限」：普通用户访问管理接口。真实场景：token 过期返回 401，普通账号调 `/admin/users` 返回 403。
2. `PUT` 语义是「整体替换」，只传部分字段意味着其他字段被置空或删除——这是数据丢失级别的操作。只想改一两个字段用 `PATCH`。
3. 不一定算 bug，先看契约：按 REST 惯例创建资源应返回 201 并带 `Location`；如果接口文档就写 200，那按文档断言，但要在评审里提出来，因为这会影响客户端缓存和幂等设计。
4. 算接口契约问题，前端也有责任。接口应明确「空集合返回 `[]`、无对象返回 `null`」，并在文档写死；前端不能假设 `data` 一定有内容。两边都要修，接口先定契约。
5. token 通常在请求头 `Authorization: Bearer <token>`。抓包看 Request Headers，复制到代码里：`headers = {"Authorization": f"Bearer {token}"}`，别把 token 写死在代码里，从登录响应或环境变量取。
6. 分别是路径层（404，路由没匹配）、方法层（405，路径在但方法不允许）、体与参数层（422，字段/范围不合法）。看到 404 对 URL，405 对方法，415 看 Content-Type，401 看鉴权头，422 才去查字段。
7. 放 header 判重不用解析 body，网关和重试中间件也能用；body 可能是压缩/加密/流式的，取不出键。放 body 的两个麻烦：解析成本高，且键若参与签名会与 body 绑定，换 key 就改签名。
8. 应该返回 409（key 相同但请求体指纹不同，属于冲突）。实测 `labs/ch08-http-basics/ch08_extras.py:277` 返回 200 加旧订单，属于「幂等键未与请求体绑定」的契约缺陷；只有「同 key 换 body」的用例能抓到，正常重放用例永远绿。
9. 415 是媒体类型不被接受（不是 multipart）；422 是报文能解析但字段不合法。字段名写错（`other` 而不是 `file`）返回 422「缺少 file 字段」，因为报文结构合法，只是服务端找不到约定字段。
10. 响应（同 id、同 body、状态码按契约）、资源数量（列表 `total` 只加一次）、副作用（扣款/发券只发生一次）。只断言响应会漏掉「响应正确但库里写了两条」的实现。

## 常见坑

1. **现象**：用例全绿，线上同一笔订单扣了两次。
   **根因**：只断言了响应，没验副作用；POST 本身不幂等，重试或重复点击就多一笔。
   **处理**：加幂等键并断言「两次同 id」+「列表 total 只加一」。`labs/ch08-http-basics/ch08_extras.py:261` 的两条断言就是这个组合。

2. **现象**：断言 `status_code == 200`，创建接口一上线就红。
   **根因**：创建资源按契约返回 201，断言写的是「成功就是 200」。
   **处理**：按契约断言 201，并检查 `Location`。`labs/_shared/mini_api.py:295` 是 201 + `Location` 的实现。

3. **现象**：接口返回 422，message 是 `invalid literal for int() with base 10: 'abc'`。
   **根因**：校验代码直接对用户输入做 `int()`，异常没被包成业务错误（`labs/_shared/mini_api.py:330`）。
   **处理**：这类要当缺陷提——错误信息泄漏实现细节，且客户端拿到的是 Python 异常文本。断言时既要断 422，也要断 message 可读。

4. **现象**：分页参数放进 JSON body，接口 200，但返回了全量数据。
   **根因**：服务端只从 query 读 `page/size`，body 里的被忽略，也不报错。
   **处理**：用例断言「返回条数 ≤ size」而不只是状态码。`labs/ch08-http-basics/ch08_extras.py:202` 是参数位置错的对照实验。

5. **现象**：上传接口一直 415，前端说「我明明传了文件」。
   **根因**：`Content-Type` 不是 `multipart/form-data`（手写了 JSON，或代理改写了头）。
   **处理**：抓原始报文看头与 boundary；`labs/_shared/mini_api.py:387-391` 在解析 body 前就返回 415，所以 body 内容根本没人看。

6. **现象**：token 过期后接口仍返回 200，或过期了却报 500。
   **根因**：只判了「有没有 token」，没判过期；或过期判断抛异常没兜住。
   **处理**：把「没带 / 前缀错 / 值不认识 / 过期」拆成四条用例。`labs/ch08-http-basics/ch08_extras.py:193` 用改 `expires_at` 的方式秒造过期 token。

7. **现象**：删除接口 204，客户端解析响应体时崩了。
   **根因**：204 按约定不能有 body，客户端却无条件 `.json()`。
   **处理**：204 断言 `resp.content == b""`（`labs/ch08-http-basics/test_explore.py:100-104`），客户端按状态码分支处理。

8. **现象**：同一个幂等键重试，第二次返回上一单，但这次的商品不一样。
   **根因**：实现只按 key 查表，没比对请求体指纹（`labs/_shared/mini_api.py:334-335`）。
   **处理**：契约里写明「同 key 不同 body 返回 409」；用例专门造这一条（`labs/ch08-http-basics/ch08_extras.py:277`）。

## 学生常问

**Q：接口测试要不要连真实数据库校验？**

A：看目标。验证「接口返回对不对」只看响应就够；验证「数据真的落库了」要查库或再调一次查询接口。优先用查询接口验证，直连数据库的成本高、还会把测试绑死在表结构上。

**Q：`200` 但业务失败，这种接口怎么测？**

A：看响应体里的业务码或状态字段，断言业务码而不是 HTTP 码。这类接口要在用例里明确写「HTTP 200 + code=1001」两个断言，否则只断言 200 会一直绿。

**Q：怎么测幂等？**

A：同一个幂等键连续提交两次，断言第二次响应与首次一致（同 id、同 body；状态码按你的契约——重放首次响应的实现第二次仍是 201，返回 200 的实现是另一种约定）、且数据库只有一条记录。没有幂等键的接口，测「重复提交会被拒绝（409）」。还要补一条「同 key 换 body」，否则「键没绑 body」的缺陷测不出来。

## 面试题

**Q：一个接口的测试点你会从哪几个维度拆？**

A：功能（正常/异常/边界）、参数（必填、类型、长度、枚举、位置）、鉴权（无 token、过期、越权）、状态（重复提交、并发、状态机非法流转）、数据（分页边界、大数据量、特殊字符）、协议（方法、Content-Type、状态码、响应头）、性能与兼容。

**Q：HTTP 和 HTTPS 在测试上有什么区别？**

A：HTTPS 多了 TLS 握手，测试要关注证书有效性、过期、域名不匹配、协议版本；抓包需要装证书或用代理；接口本身的行为应该和 HTTP 一致，出现差异通常是中间层（网关、WAF）造成的。

**Q：为什么说「接口测试比 UI 测试更划算」？**

A：接口层没有渲染和等待，执行快、稳定、定位准，一个 bug 在接口层暴露的成本远低于 UI 层；UI 用例只保留关键主流程，其余下沉到接口层。

## 延伸知识

- `Content-Type` 决定服务端怎么解析 body：`application/json`、`application/x-www-form-urlencoded`、`multipart/form-data` 三种最常见，传错就是 415 或参数收不到。但实现可能根本不校验它：`labs/_shared/mini_api.py:130-141` 只读 body 不看头，所以「表单头 + JSON body」实测返回 201，这类缺陷只能用「故意发错头」的用例抓。
- 状态码只是约定，真正的契约在文档里：同一个 422，有的项目表示参数错，有的表示业务规则不满足。本 SUT 把所有 `ValueError` 统一折成 422（`labs/_shared/mini_api.py:218-219`），所以 qty 类型错和 items 为空返回同一个码，只能靠 message 区分。
- 分页要测三处：第 1 页、最后一页、越界页（返回空列表而不是报错）。本 SUT 的边界是 `1<=size<=100`，超出直接 422（`labs/_shared/mini_api.py:280-281`），越界页本身返回空 `items` 而不是 404。
- 时间字段统一用 ISO 8601 带时区，跨时区比较才不会错。本 SUT 的 `created_at` 实测是 `2026-12-11T16:28:08`，没有 `+08:00` 偏移（`labs/_shared/mini_api.py:94`），是典型的「看起来规范、其实缺时区」。
- 幂等键的作用域是 key，不是「接口 + 用户」：不同 key 就是两笔订单（`labs/ch08-http-basics/ch08_extras.py:272` 实测 `201`、新 id），同 key 才是重放。设计用例时要把「换 key 应新建」也写进去，否则测不出「实现把所有请求都当重放」。
- 405 与 404 的分界是「路径是否匹配」：`PUT /api/orders` 是 405（路径存在），`DELETE /api/users` 是 404（集合级删除没注册路由，`labs/_shared/mini_api.py:207-210`）。分不清这两个，就会去改错地方。
