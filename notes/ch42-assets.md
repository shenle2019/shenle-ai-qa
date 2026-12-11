# 第 42 章 · 接口资产与一致性校验

接口资产不是「一份给人看的文档」，而是「能被程序消费的数据」：能生成清单、能校验、能给执行器提供 key、能算出两次导入之间改了什么。本章把 OpenAPI 3 的一个子集落到 `endpoints` 表。

## 0. 在这台平台上的位置

平台左侧栏的「接口自动化 · 接口资产」就是这一章的能力。

- **它负责**：把一份 OpenAPI 文档变成「能入库、能校验、能 diff」的接口清单。
- **它不负责**：不负责发请求（ch43），也不负责把错误翻译成人话（ch47 的归因）。
- **在平台上看到的**：平台里「接口自动化 → 接口资产」的导入按钮，跑的就是本章的 `parse_openapi + validate + gate + save_endpoints`。

## 1. 知识地图

- 上游：ch41 的 `base_url` 与 `headers` 决定请求发到哪、带什么；资产只描述「有哪些接口」，不描述「怎么鉴权」。
- 落点：解析结果写 ch40 的 `endpoints` 表（`store.py:40-51`），`UNIQUE(project_id, key)` 保证一个项目里接口 key 不重复。
- 下游：ch43 执行器按 `METHOD path` 找接口、拼 URL；ch44 的计划按用例选接口；ch45 报告按接口 key 反查失败。
- 本章只做四件事：解析、校验、diff、入库；JSON Schema 的语义合法性交给被测服务，不在本地重复实现。
- 边界：本章不生成用例、不发请求；执行器怎么用这些 key 是 ch43 的事。

## 2. 核心概念

| 概念 | 一句话定义 | 平台里的落点（文件:行号） |
| --- | --- | --- |
| `Endpoint` | 一个接口的内部模型：key/method/path/params/body/responses | `assets.py:64-93` |
| `Param` | 参数：名字、位置、是否必填、类型、枚举、上下界 | `assets.py:43-61` |
| `parse_openapi()` | 把 spec 的 paths 摊平成 Endpoint 列表 | `assets.py:135-196` |
| `resolve_ref()` | 只解析本地 `#/` 引用，远程引用与超过 8 层的链报错 | `assets.py:99-112` |
| `HTTP_METHODS` | 解析时遍历的七种方法，`trace` 不在其中 | `assets.py:24` |
| `LIMITS` | 明写「不支持什么」，四条 | `assets.py:17-22` |
| `Issue` | 一条校验问题：level/code/key/message | `assets.py:32-40` |
| `LEVELS` | level 到严重度的映射：error=2 / warning=1 / info=0 | `assets.py:25` |
| `validate()` | 六条规则，分 error / warning 两级 | `assets.py:215-247` |
| `gate()` | 有 error 就不放行，返回值可直接当 CI 依据 | `assets.py:250-253` |
| `diff()` | 按 key 集合算新增/删除，按指纹算改动 | `assets.py:259-266` |
| `save_endpoints()` | 按 `(project_id, key)` upsert，version 自增 | `assets.py:272-297` |
| `to_markdown()` | 生成可贴进评审单的接口清单 | `assets.py:329-337` |

`key` 的形态是 `GET /orders/{id}`：方法大写 + 空格 + 原始路径模板。它同时是数据库里的业务键、diff 的比较键、执行器查接口的索引（`assets.py:179`）。`HTTP_METHODS` 固定七种（get/post/put/patch/delete/head/options），`trace` 不在其中，遇到会被静默跳过（`assets.py:24`、`assets.py:151-154`）。

`LEVELS` 给的是展示权重（error=2 / warning=1 / info=0），`gate()` 并不用它排序，而是直接过滤 `level == "error"`（`assets.py:25`、`assets.py:252`）。

### 2.1 为什么 `$ref` 只解本地链，还要卡 8 层

`resolve_ref()` 只做三件事：校验前缀、按键逐层取节点、节点自身还是 `$ref` 就递归（`assets.py:99-112`）。所以它支持 `A -> B -> C` 的链，但链长超过 8 就抛 `AssetError`；`_depth` 从 0 起算，10 级链在解析 `s9` 时触发上限。

为什么不做完整的环检测？因为环没有终点，教学版只需要一个「一定会停」的出口。代价要说清楚：合法的 9 级链会被误杀，而真正的环引用报的是「层数超过 8，疑似循环引用」，不是「检测到循环」。生产实现若想精确报环，得在递归时维护 `visited` 集合；本章选了 8 层这个便宜办法，换的是实现只有 14 行、没有状态要维护。

为什么远程 `$ref` 直接拒（`assets.py:103-104`）？导入过程一旦允许发网络请求，就要同时处理超时、鉴权、缓存、失败重试四套失败模式，而解析器本来只该做纯函数式的文档变换。把「取不到」变成 `AssetError`，比在导入中途卡 30 秒诚实。

实测（`labs/ch42-assets/ch42_extras.py` 的 `demo_ref()`）：

```text
参数组件 $ref 解析： [('page_size', 'query', 'integer', 1), ('id', 'query', 'string', None)]
schema 链式 $ref 解析： string
缺失节点：AssetError: $ref 指向了不存在的节点：#/components/schemas/Bad
远程引用：AssetError: 不支持远程或相对 $ref：https://example.com/openapi.json#/components/schemas/Uuid（本实现只认 #/components/...）
相对文件：AssetError: 不支持远程或相对 $ref：./common.yaml#/components/schemas/Uuid（本实现只认 #/components/...）
10 级链：AssetError: $ref 层数超过 8，疑似循环引用：#/components/schemas/s9
环引用：AssetError: $ref 层数超过 8，疑似循环引用：#/components/schemas/b
```

三个容易看漏的点：

- 引用不存在时不能悄悄返回 `{}`，否则后面所有字段都取默认值，错误被推迟到执行期（`assets.py:107-108`）；
- `parameters` 里的 `$ref`、`schema` 的 `$ref`、`requestBody` 的 `$ref` 各走一次解析（`assets.py:120`、`assets.py:122-123`、`assets.py:160`、`assets.py:164-165`）；
- 只解 schema 根节点这一层，不遍历 `properties` 里嵌套的 `$ref`——`LIMITS` 第 4 条说的「浅合并」就是这个边界（`assets.py:17-22`）。

### 2.2 `parameters` 合并：path 级在前，重名不覆盖

`parse_openapi` 把 path item 的 `parameters` 和 operation 的 `parameters` 直接拼成一个列表再解析（`assets.py:150`、`assets.py:155`），没有按 `(in, name)` 去重，也没有「operation 覆盖 path」的语义。OpenAPI 规范要求 operation 级同名参数覆盖 path 级；这里做不到，它只保证两件事：path 参数自动 `required=True`（`assets.py:127`），以及重名会被 `DUP_PARAM` 抓出来（`assets.py:244-246`）。

实测（`demo_params_merge()`）：

```text
合并后顺序： [('id', 'path', True, None), ('page_size', 'query', False, None), ('page_size', 'query', False, 1), ('status', 'query', False, None)]
path 参数自动 required： True
重复项不被覆盖： 2
validate 的告警： [('warning', 'DUP_PARAM')]
```

为什么选「报重复」而不是「后者覆盖前者」？因为静默覆盖会让「spec 里写了什么」和「资产里存了什么」出现无法审计的差异；一旦执行器按错误的 `minimum` 生成边界值，排查会从资产层跳到执行层。代价是真实项目里「path 级给默认值、operation 级覆盖」的常见写法会吃一条 warning，导入前要先规整文档——这是把隐式语义换成显式告警。

### 2.3 没有 `operationId` 时，`summary` 退到空串

取值优先级写死在一行里：`str(op.get("summary") or op.get("operationId") or "")`（`assets.py:185`）。三档依次是：人工 `summary`、`operationId`、空串。空串不会让解析失败，`to_markdown` 会把它渲染成 `-`（`assets.py:336`）。

实测（`demo_summary_fallback()`）：

```text
GET /a       summary='手写摘要'
GET /b       summary='op_b'
GET /c       summary=''
```

为什么不用 `path` 当兜底？因为 `key` 已经是 `METHOD path`，`summary` 再重复一遍路径没有新增信息，还会让人误以为文档写过说明。留空是一个诚实的信号：这条接口没有描述，评审时该补。

### 2.4 报错顺序：一次只抛第一个错

`parse_openapi` 是 fail-fast，不是收集所有问题：非映射 → 版本 → `paths` → path item → 空结果，五道检查顺序执行（`assets.py:137-144`、`assets.py:147-149`、`assets.py:194-195`）。所以一次只能看到第一个错，修完再跑才看到下一个。

实测（`python -c` 逐个喂坏 spec，异常文本原样）：

```text
非映射: spec 必须是 JSON/YAML 映射
版本缺失: 只支持 OpenAPI 3.x，收到 openapi=(缺失)
Swagger 2.0: 只支持 OpenAPI 3.x，收到 openapi=(缺失)
paths 缺失: spec.paths 缺失或不是映射
path item 非映射: paths./x 必须是映射
没有方法: spec 里没有解析出任何接口（paths 下没有 method）
```

注意 Swagger 2.0 也会报「收到 openapi=(缺失)」，因为 2.0 用 `swagger` 键、`openapi` 根本不存在；报错信息没有单独识别 Swagger，只按 `3.` 前缀判（`assets.py:139-141`）。看到这句别以为是版本号写错，先看文档是不是 2.0。

为什么不做错误聚合？因为后面的解析依赖前面的结构：spec 不是映射时连 `.get` 都不能安全调用，`paths` 不是映射时无法遍历。这跟 `validate()` 不同——`validate()` 拿到的是已经成形的 `Endpoint` 列表，才能一次报六条。分清「结构错误」（解析期，抛异常）与「内容问题」（校验期，返回 `Issue`），是读这两个函数的关键。

## 3. 设计取舍

1. **选自写子集解析器，否决引 `openapi-spec-validator`。** 本章要讲清「资产库到底校验了什么」，用库会把规则藏起来；子集之外的能力用 `LIMITS` 明确写死，比假装全能诚实（`assets.py:3-6`、`assets.py:17-22`）。
2. **选 error / warning 两级，否决「有问题就拦」。** 写操作没声明 `security` 值得提醒，但不该阻断导入；CI 需要的是「哪些必须修、哪些可以带着走」（`assets.py:216-220`、`assets.py:250-253`）。
3. **选 `METHOD path` 做 key，否决用数据库自增 id 当业务键。** 自增 id 跨环境不稳定，diff 与报告都没法读；字符串 key 人眼可读，导入导出也能对齐（`assets.py:179`）。
4. **选 upsert + version 自增，否决覆盖式保存。** 覆盖会丢掉「这个接口改过几次」；自增 version 让「第 3 版和当前不一致」可查，也为后续回滚留了位置（`assets.py:280-296`）。
5. **选显式 `prefix`，否决自动命名空间。** 自动拼项目名会让 key 变长且不可预测，导出给别人、和别的环境比对时对不上；显式 prefix 由导入方决定，代价是要记得传（`assets.py:135`、`assets.py:179`）。它解决的是「同一项目内多份 spec 路径重叠」，不是主键冲突——主键本来就含 `project_id`。

四条取舍指向同一个目标：**资产要能被机器稳定比较**。解析可以少支持一些语法，但 key、指纹、version 这三个比较锚点不能含糊。

## 4. 契约

| 函数 / 方法 | 参数 | 返回 | 抛什么 |
| --- | --- | --- | --- |
| `parse_openapi(spec, prefix="")` | spec 映射、key 前缀 | `list[Endpoint]` | `AssetError`：非映射、`openapi` 非 3.x、`paths` 缺失、path item 非映射、解析不出接口 |
| `resolve_ref(spec, ref, _depth=0)` | 根、`#/...` | 节点 | `AssetError`：远程 ref、节点不存在、层数 > 8 |
| `validate(endpoints)` | 可迭代 Endpoint | `list[Issue]` | 无 |
| `gate(issues)` | 可迭代 Issue | `(bool, list[Issue])` | 无 |
| `diff(old, new)` | 两组 Endpoint | `{"added": [...], "removed": [...], "changed": [...]}` | 无 |
| `save_endpoints(store, project_id, endpoints, now)` | `now` 为空则取 `utcnow()` | `{"created": n, "updated": n}` | `sqlite3.Error`（主键/唯一约束） |
| `load_endpoints(store, project_id)` | — | `list[Endpoint]` | `json.JSONDecodeError`（`spec_json` 损坏时） |
| `to_markdown(endpoints, title="接口清单")` | — | `str` | 无 |
| `Endpoint.fingerprint()` | — | 10 位十六进制 | 无 |
| `Param.as_dict()` / `Endpoint.as_dict()` | — | `dict` | 无 |
| `Issue.as_dict()` | — | `dict` | 无 |

一次完整的导入链路：

```python
endpoints = assets.parse_openapi(spec, prefix="")
issues = assets.validate(endpoints)
ok, blocking = assets.gate(issues)      # 有 error 就 False
if not ok:
    raise SystemExit([i.as_dict() for i in blocking])
assets.save_endpoints(store, "p1", endpoints, store.utcnow())
print(assets.diff(assets.load_endpoints(store, "p1"), endpoints))
```

`parse_openapi` 里三处容错值得记住：path 级 `parameters` 会与 operation 级合并（`assets.py:150-155`）；`responses` 同时接受 `{"description": ...}` 和裸字符串（`assets.py:167-174`）；`requestBody` 只取 `application/json`，其它 content-type 忽略（`assets.py:158-166`）。

最小可解析的 spec 只需要两个键，`info` 不参与解析但真实 spec 都带。`openapi` 用前缀匹配 `3.`，写 `3.0` 可以，只写 `3` 会被拒：

```json
{
  "openapi": "3.0.3",
  "info": {"title": "demo", "version": "1"},
  "paths": {
    "/orders": {
      "get": {
        "responses": {"200": {"description": "ok"}},
        "security": [{"bearer": []}]
      }
    }
  }
}
```

### 4.1 六条规则各拦什么错（真实坏样例）

六条规则不是「六种风格建议」，每条都对应一种会让资产不可执行、互相覆盖或质量失控的具体坏数据。用一份故意做坏的 spec 各触发一次（`demo_six_rules()`）：

| code | level | 坏样例长什么样 | 不拦会怎样 |
| --- | --- | --- | --- |
| `DUP_KEY` | error | 同一批端点里出现两个 `GET /dup` | 入库按 `(project_id, key)` upsert，后者静默覆盖前者（`assets.py:280-296`） |
| `PATH_VAR_UNDECLARED` | error | 路径写 `/orders/{id}`，`parameters` 里没有 `id` | 执行器不知道 `{id}` 该填什么，只能拼出带花括号的 URL |
| `NO_2XX` | error | `responses` 为空，或只有 `4xx` | 执行时无法判定成功，断言没有基准 |
| `GET_WITH_BODY` | warning | `GET` 带 `requestBody.required=true` | 部分网关直接丢弃 body，测试结果与服务端行为对不上 |
| `WRITE_WITHOUT_AUTH` | warning | `POST`/`PUT`/`PATCH`/`DELETE` 没有 `security` | 资产能跑，但鉴权缺失被藏到执行期才暴露 |
| `DUP_PARAM` | warning | 同一 `(in, name)` 出现两次 | 参数数量、边界值生成、文档表格都会重复 |

命令：

```powershell
cd E:\ailearning\shenle-ai-qa; $env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe labs\ch42-assets\ch42_extras.py
```

规则段的真实输出（同码只打印首次，完整条数看末尾汇总）：

```text
== 六条规则：一份坏 spec 各触发一次 ==
[warning] DUP_PARAM             GET /dup                   同一位置的参数名重复
[error  ] PATH_VAR_UNDECLARED   GET /orders/{id}           路径变量 {id} 没有在 parameters 里声明
[error  ] NO_2XX                GET /empty                 没有 2xx 响应，只有 空
[warning] GET_WITH_BODY         GET /search                GET 声明了必填 requestBody，部分网关会丢弃
[warning] WRITE_WITHOUT_AUTH    POST /orders               写操作没有声明 security，建议显式标注
[error  ] DUP_KEY               GET /dup                   接口 key 重复，导入会互相覆盖
覆盖规则数： 6 ['DUP_KEY', 'DUP_PARAM', 'GET_WITH_BODY', 'NO_2XX', 'PATH_VAR_UNDECLARED', 'WRITE_WITHOUT_AUTH']
issue 总数 15；gate：False，阻塞 9 条，告警 6 条
```

两个细节值得停一下：

- 单份 spec 产生不了 `DUP_KEY`，因为 `paths` 是字典，同一个 path 只能有一个 `get`。把同一批端点拼两遍才复现——真实场景是两份 spec 合并后一起校验，或者调用方把 `parse_openapi` 的结果重复 append。`validate()` 不假设输入来自单次解析，所以这条规则必须存在。
- `gate()` 的 9 条阻塞来自两遍校验的叠加：第一遍 2 条（`PATH_VAR_UNDECLARED`、`NO_2XX`），第二遍 7 条（5 个端点各一条 `DUP_KEY`，加上重复命中的那 2 条 error）。不是 9 种不同错误。看 `blocking` 时要按 `code` 去重，否则会把「重复导入」误读成「九个问题」（`assets.py:250-253`）。

### 4.2 `diff()` 只回答「哪几个 key 变了」，破坏性要自己判

`diff()` 的实现只做三组集合运算（`assets.py:259-266`）：`added` 是新有旧无，`removed` 是旧有新无，`changed` 是两边都有但 `fingerprint()` 不同。它不告诉你改了几个字段，也不告诉你老调用方会不会挂。

所以「破坏性变更」不是 `diff()` 的返回值，而是调用方在 `changed` 列表上再跑一遍语义比较。`ch42_extras.py` 的 `breaking_reasons()` 用的口径是「老调用方会不会失败」：

| 变化 | 判定 | 理由 |
| --- | --- | --- |
| 端点被删除 | 破坏性 | 老用例按 key 找不到接口 |
| 删除参数 | 破坏性 | 服务端不再接受该入参，客户端逻辑要改 |
| 新增必填参数 | 破坏性 | 老请求缺这个参数会被拒 |
| 参数从可选变必填 | 破坏性 | 同上，只是变化藏在 required 位 |
| 所有 2xx 响应消失 | 破坏性 | 成功判据没了 |
| `requestBody` 从可选变必填 | 破坏性 | 老请求不带 body 会被拒 |
| 新增 `security` 要求 | 破坏性 | 老调用方没有凭证，直接 401 |
| 新增可选参数 | 兼容 | 不传也能走 |
| 只改 `summary` / `tags` | 兼容 | 不影响请求与断言 |

实测（`demo_diff()`）：

```text
原始结果： {"added": ["GET /health"], "removed": ["DELETE /orders/{id}"], "changed": ["GET /orders", "POST /orders"]}
新增： [('GET /health', '兼容')]
删除： [('DELETE /orders/{id}', '破坏性')]
变更：GET /orders -> 破坏性；原因：['删除参数 query:page_size', '新增必填参数 query:status']
变更：POST /orders -> 破坏性；原因：['requestBody 由可选变为必填']
```

注意 `changed` 的判定比「破坏性」宽：`fingerprint()` 把 `summary`、`tags`、`security` 全算进哈希（`assets.py:91-93`、`assets.py:77-89`），所以只改一句说明也会进 `changed`。这是有意的分层——`diff()` 负责「有没有变」，`breaking_reasons()` 负责「变了要不要拦」。把两者混成一个函数，结果要么漏报（只看字段名），要么误报（任何改动都阻断）。

判定顺序也有讲究：先看 `removed`（一定破坏），再看 `changed` 里的参数与 body（最常见的破坏），最后才看 `added`（默认兼容，除非新端点与老端点同 key——那会进 `changed`）。`GET /health` 这种纯新增不该阻断发布，但要在变更单里列出来，方便人确认「是不是漏了鉴权」。

### 4.3 这套判定的盲区：类型、枚举、2xx 语义

`breaking_reasons()` 只读「参数增删 / required / body 必填 / 2xx 有无 / security 有无」这几个字段，虽然 `Param` 里其实存了 `type` 和 `enum`（`assets.py:43-61`），判定函数没有用它们。它看不见的变化至少有三类：

1. **参数类型变化**：`string -> integer` 会让老客户端传 `"abc"` 被拒，但分类器不读 `Param.type`，返回空原因；
2. **枚举收缩**：`["new","paid","done"] -> ["new","paid"]` 删掉了一个合法值，分类器不读 `Param.enum`，同样返回空；
3. **2xx 语义变化**：`200 -> 201` 两类都算成功，但客户端可能只认 200，分类器只看「有没有 2xx」。

实测（`demo_diff_blindspot()`）：

```text
changed： ['GET /t']
类型 string->integer，reasons： []（漏判）
枚举 3 值->2 值，reasons： []（漏判）
200->201，reasons： []（都是 2xx，被判兼容）
参数类型： string -> integer
参数枚举： ['new', 'paid', 'done'] -> ['new', 'paid']
```

这不是实现 bug，而是口径边界：要覆盖类型和枚举，分类器得逐字段比较 `Param`，规则会迅速膨胀；教学版只把「结构变化」判出来，把「语义变化」留给评审。写变更单时要标注「`changed` 里可能有兼容误判」，别把空原因当成安全证明。

## 5. 常见坑

- **NEVER** 拿 Swagger 2.0 或远程 `$ref` 喂 `parse_openapi` —— 因为版本不是 `3.x` 直接 `AssetError`，`http://...` 形式的 `$ref` 也直接拒绝（`assets.py:103-104`、`assets.py:140-141`）。
- **NEVER** 用不存在的 `project_id` 调 `save_endpoints` —— 因为 `endpoints.project_id` 带外键（`store.py:42`），实测抛 `sqlite3.IntegrityError: FOREIGN KEY constraint failed`；同一项目重复导入同一 key 不报错，而是 `created=0, updated=1`、version 加一（`assets.py:280-296`）。
- **NEVER** 把 warning 当阻断 —— 因为 `gate()` 只收 `level == "error"`，`WRITE_WITHOUT_AUTH` 这类提醒应当随资产入库（`assets.py:250-253`）。
- **NEVER** 在路径里写 `{id}` 却不在 `parameters` 声明 —— 因为 `validate()` 会报 `PATH_VAR_UNDECLARED` error，CI 直接拦下（`assets.py:228-233`）。
- **NEVER** 把两份 spec 的解析结果直接拼起来就校验 —— 因为 `paths` 是字典、单份 spec 内部不会重复，但两份合并后很容易出现同一个 `GET /orders`；`validate()` 会报 `DUP_KEY` error，而 `save_endpoints()` 按 `(project_id, key)` upsert，只会静默覆盖（`assets.py:223-226`、`assets.py:280-296`）。合并前先按 key 去重，或给第二份加 `prefix`。
- **NEVER** 指望 operation 级 `parameters` 覆盖 path 级的同名参数 —— 因为实现是直接拼接（`assets.py:155`），不覆盖、不查重；结果是一个 `DUP_PARAM` warning 加两条同参记录，规则只提醒不合并，执行器按名字取值时总有一条的 `minimum`/`enum` 会被丢掉。
- **NEVER** 以为 `validate()` 通过就等于 schema 合法 —— 因为 `LIMITS` 明说不校验 JSON Schema 语义，`allOf/oneOf/anyOf` 只做浅合并（`assets.py:17-22`）。
- **NEVER** 把密钥写进 `summary` 之外的字段再指望 `to_markdown` 脱敏 —— 因为只有含 `token`/`secret` 的 summary 会走 `mask()`，参数与鉴权列原样输出（`assets.py:335`）。

## 6. Skill 封装

- 技能名：`shenle-platform-kit`。
- 触发词：「导入 OpenAPI」「接口资产对不上」「这两个版本改了什么接口」「校验为什么拦我」「路径参数没声明」。
- 技能片段：技能正文见 `.claude/skills/shenle-platform-kit/SKILL.md`（已存在），它把 platform_kit 拆成 `store` / `config` / `assets` / `executor` / `plans` / `report` 六个模块并规定执行顺序；资产这一步的要求就是「解析 → 六条规则 → `gate`」。技能里「先跑 `parse_openapi` 看条数，再 `validate` 看分级，`gate` 只拦 error」的顺序与本章代码一致。
- 关系：技能规定「先解析、再校验、后入库、最后 diff」的顺序，代码是每一步的执行面（`assets.parse_openapi`、`assets.validate`、`assets.gate`、`assets.save_endpoints`）。技能里「先看条数」对应 `parse_openapi` 末尾的空结果检查（`assets.py:194-195`）；参数以函数签名为准，技能不另造一套参数名。

## 7. 本章实操

命令：

```powershell
cd E:\ailearning\shenle-ai-qa; .\.venv\Scripts\python.exe labs\_shared\platform_kit\_smoke_e2e.py
```

真实输出（只摘资产相关的 4 行，前后还有配置与执行段）：

```text
[OK] 资产解析条数: 2
[OK] 校验问题: []
[OK] 门槛放行: True
[OK] 接口入库: {'created': 2, 'updated': 0}
```

四行证明：`_smoke_e2e.py:24-42` 的 spec 解析出 `GET /orders` 与 `GET /orders/{id}` 两条；六条规则一条都没触发（path 参数已声明、都有 200、GET 没有 body）；`gate` 放行；首次入库是两条 `created`，不是 `updated`。

把 `_smoke_e2e.py` 里那条 `/orders/{id}` 的 `parameters` 删掉再跑，第 2 行会从 `[]` 变成含 `PATH_VAR_UNDECLARED` 的列表，第 3 行变成 `False`——这是验证校验规则最快的办法。另外 `test_e2e.py:111-116` 的 `test_assets_gate_blocks_missing_2xx` 把 `NO_2XX` 固定成阻断项，可以拿它和上面的手工实验互相印证。跑之前先把 `$env:PYTHONIOENCODING` 设成 `utf-8`，否则 `[OK]` 后面的中文会变乱码。

本章自己的测试是 `pytest labs/ch42-assets -q` → `12 passed`（解析、六条规则各自的触发与豁免、门槛、入库版本、diff）。

### 7.1 extras：把边界跑成可复现输出

`labs/ch42-assets/ch42_extras.py` 是本章新增的演示脚本，只用标准库加本章 kit，一次跑完七组行为：`$ref`、`parameters` 合并、`summary` 兜底、六条规则、`diff` 判定、判定盲区、入库与前缀。命令与本章测试同一条解释器：

```powershell
cd E:\ailearning\shenle-ai-qa; $env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe labs\ch42-assets\ch42_extras.py
```

前四组输出已分别贴在 §2.1、§2.2、§2.3、§4.1，盲区贴在 §4.3；这里补脚本最后打印的两组（`diff` 的逐条解读见 §4.2）：

```text
== diff：added / removed / changed 与破坏性判定 ==
原始结果： {"added": ["GET /health"], "removed": ["DELETE /orders/{id}"], "changed": ["GET /orders", "POST /orders"]}
新增： [('GET /health', '兼容')]
删除： [('DELETE /orders/{id}', '破坏性')]
变更：GET /orders -> 破坏性；原因：['删除参数 query:page_size', '新增必填参数 query:status']
变更：POST /orders -> 破坏性；原因：['requestBody 由可选变为必填']

== 入库：外键、upsert、prefix ==
项目不存在：IntegrityError: FOREIGN KEY constraint failed
首次入库： {'created': 1, 'updated': 0}
再次入库： {'created': 0, 'updated': 1}
版本： 2
prefix 后的 key： ['p2:GET /ping']
入库到 p2： {'created': 1, 'updated': 0}
p2 的主键： ep-p2-p2:GET /ping
```

这段输出把三个容易讲错的事实钉死了：

1. 同一项目重复导入不是报错，是 `created=0, updated=1`，version 从 1 变 2（`assets.py:280-296`）；想验证「新增」必须换 `project_id` 或换 key。
2. 主键是 `ep-{project_id}-{key}`（`assets.py:287`）。脚本里 `project_id` 取 `p2`、`prefix` 也取 `"p2:"`，key 因此是 `p2:GET /ping`，拼出来的主键就是 `ep-p2-p2:GET /ping`；两个项目可以安全地存同名接口。
3. 外键在 `store.py:42`，项目行不存在时 SQLite 直接拒绝，错误发生在第一条 INSERT，不会留下半批数据（`store.tx()` 整体回滚，`store.py:178-184`）。

`prefix` 的用途也因此清楚了：同一项目先后导入两份都含 `/ping` 的 spec 时，第二次会按同一个 `(project_id, key)` upsert，后一份静默覆盖前一份（`assets.py:280-296`）；给第二份传 `"v2:"` 后 key 变成 `v2:GET /ping`，两份可以共存，主键相应变成 `ep-p1-v2:GET /ping`。它不是用来绕主键冲突的——主键本来就带 `project_id`。

对应的 pytest 在 `test_e2e.py:104-122`：解析后 key 正确、缺 2xx 被 `gate` 拦、入库再读出仍是同一个 key。

## 8. 自测问答

**Q1：为什么不直接用 `openapi-spec-validator`，要自己写解析器？**
A：完整校验器会把「哪些规则在起作用」藏在库里，本章要讲的是平台自己的资产规则；自写子集还能把不支持的能力写进 `LIMITS`，让使用者知道边界在哪（`assets.py:3-6`、`assets.py:17-22`）。

**Q2：`key` 为什么用 `METHOD path`，不用数据库自增 id？**
A：自增 id 在不同环境、不同次导入之间不稳定，diff 与报告都读不懂；`GET /orders/{id}` 人眼可读，跨库比对、导出 Markdown、执行器查接口都用同一个字符串（`assets.py:179`）。改路径就等于改 key：旧用例和旧报告还按旧 key 对齐，`diff()` 会把这次改动算成「删一条、加一条」——路径变了本来就是破坏性变更。

**Q3：`validate()` 的六条规则怎么分级，为什么这样分？**
A：error 三条：key 重复、路径变量未声明、没有任何 2xx；warning 三条：GET 带必填 body、写操作没声明 security、同位置参数名重复（`assets.py:215-247`）。前三条会让资产无法执行或互相覆盖，后三条只是质量提醒，所以 `gate()` 只拦 error（`assets.py:250-253`）。`DUP_PARAM` 按 `(location, name)` 判重，path 里的 `id` 与 query 里的 `id` 可以共存。

**Q4：`endpoints.version` 有什么用？**
A：每次 upsert 同一 `(project_id, key)` 就 `version+1`，用来回答「这个接口被改过几次」；它不替代 `fingerprint`，指纹判断内容是否相同，version 记录改动次数（`assets.py:292-296`）。

**Q5：`$ref` 为什么只认本地 `#/`？**
A：远程引用要处理网络、鉴权、缓存与失败重试，教学版没有这些基础设施；环引用则会让解析无限递归。现在用层数上限 8 直接报错，比悄悄截断安全（`assets.py:99-112`）。

**Q6：既然是防环引用，为什么报错说「层数超过 8」而不是「检测到循环」？**
A：因为实现里没有 `visited` 集合，只有 `_depth` 计数器（`assets.py:99-102`）。环和「合法但很长」的链在计数器眼里没有区别，走到第 9 层都抛同一个 `AssetError`。这是用精确性换实现规模：14 行、无状态、一定停。要精确报环，就在递归时把已访问的 `ref` 放进集合，命中即抛「循环引用：a -> b -> a」；代价是每次解析多一份集合，还要处理同一 `ref` 被不同分支合法复用的误报。

**Q7：两份 spec 合并后 `validate()` 报了 `DUP_KEY`，可为什么 `save_endpoints()` 没报错？**
A：因为 `validate()` 接收的是一个可迭代对象，它不知道端点的来源，只按 `key` 判重（`assets.py:223-226`）；`save_endpoints()` 则按 `(project_id, key)` 先查后写，查到就 UPDATE、version+1（`assets.py:280-296`）。前者是「入库前把重复拦下来」，后者是「重复时保证幂等」。如果跳过 `validate()` 直接入库，重复项不会报错，只会后者覆盖前者——这正是 `DUP_KEY` 必须是 error 的原因。

**Q8：`diff()` 报了 `changed`，就一定得按破坏性变更处理吗？**
A：不一定。`fingerprint()` 把 `summary`、`tags`、`security`、`body_schema` 全算进哈希（`assets.py:77-93`），改一句说明也会进 `changed`。`diff()` 只回答「内容变没变」，破坏性要再用 §4.2 那张表判：删参数、新增必填、2xx 消失、body 变必填、新增鉴权才算破坏；只改文案算兼容。把判定塞进 `diff()` 会让它既当比较器又当策略器，规则一多变就没人敢改。

**Q9：给同一份 spec 加 `prefix` 再和原版 diff，会报 `changed` 吗？**
A：不会，会报一条 added 加一条 removed。因为 `key` 参与 `as_dict()`、进而参与指纹，`GET /ping` 与 `v2:GET /ping` 是两个不同的 key，集合运算先按 key 对齐，根本走不到「同 key 比指纹」那一步。实测：

```text
key: GET /ping -> v2:GET /ping
fingerprint: 66a01eb21f 845cbf8afb
diff: {'added': ['v2:GET /ping'], 'removed': ['GET /ping'], 'changed': []}
```

所以 prefix 一旦上线就不要随便改，否则一次「改名」会变成全量删加；确实要改，就在发布说明里显式写「key 前缀迁移」，别让报告把 40 条接口读成 40 条删除。

## 9. 延伸知识

- `assets.py:91-93` 的 `fingerprint()` 对 `as_dict()` 的排序 JSON 取 sha256 前 10 位，`diff()` 就是靠它判断「同一个 key 的内容有没有变」（`assets.py:265`）。
- `assets.py:300-326` 的 `load_endpoints()` 对缺字段全部给默认值（`params` 空表、`responses` 空字典），所以旧版本写入的 `spec_json` 仍能读出来；`assets.py:167-174` 又允许 `responses` 的值是裸字符串，手写 spec 与机器生成的 spec 都能进 `Endpoint.responses`。
- 同一项目要导入两份路径重叠的 spec 时给第二份传 `prefix`（例如 `"v2:"`），key 变成 `v2:GET /orders`，避免两份资产按同一 `(project_id, key)` 互相覆盖；主键是 `ep-{project_id}-{key}`（`assets.py:287`），本来就带项目隔离，所以 `prefix` 解决的是「同项目内多来源」而不是主键冲突（`assets.py:135`、`assets.py:179`）。
- 实跑输出里 `校验问题: []` 不代表资产完美：`_smoke_e2e.py:24-42` 的 spec 只带了最小元数据，`LIMITS` 也不校验 schema 语义，能过的只是本章这六条规则。

## 10. 学生常问

**Q：OpenAPI 导入一定要校验吗？不能直接信文档？**
A：不能。真实项目里最常见的脏数据不是「文档写错字」，而是「写漏了」：路径里写了 `{id}` 却没在 `parameters` 声明（`PATH_VAR_UNDECLARED`）、`responses` 留空或只写 `4xx`（`NO_2XX`）、`POST` 没写 `security`（`WRITE_WITHOUT_AUTH`）、同一位置参数写了两遍（`DUP_PARAM`）。这些在 parser 眼里都是合法 JSON，只有 `validate()` 的六条规则会拦（`assets.py:215-247`）。更外层的 Swagger 2.0、远程 `$ref` 在解析阶段就 `AssetError`，连端点都产不出来（`assets.py:140-141`、`assets.py:103-104`）。

**Q：为什么要区分 blocking 和 warning？**
A：blocking 是「导进来也跑不了，或者会互相覆盖」：`DUP_KEY`、`PATH_VAR_UNDECLARED`、`NO_2XX`；warning 是「能跑但质量有问题」：`GET_WITH_BODY`、`WRITE_WITHOUT_AUTH`、`DUP_PARAM`（`assets.py:216-220`）。`gate()` 只过滤 `level == "error"`（`assets.py:250-253`），所以写接口没声明鉴权不会阻断发布，但会留在 issue 列表里。只报错会让人关掉校验，只警告会让人无视校验；两级是让 CI 有「必须修」和「可以带着走」两档。

**Q：资产变更后，已生成的用例怎么办？**
A：用 `diff()` 比两版端点，按 `key`（即 `METHOD path`）对齐，分出 added / removed / changed（`assets.py:259-266`）。`removed` 的端点要把对应用例标成失效，而不是删掉——删了就丢了历史；`changed` 再用 §4.2 的口径判破坏性，破坏性的那几条要在发布前人工确认；`added` 默认兼容，进变更单备查。注意 `changed` 包含只改 `summary` 的情况，不能一律当破坏性处理。

## 11. 面试题

**Q1：接口资产和「接口文档」有什么区别？**
A：文档给人看，资产给机器用。资产必须能直接生成请求：method、path、参数位置、示例值、期望状态码，少一样就得多一次人工补全。

**Q2：`$ref` 怎么处理？**
A：只解本地 `#/components/...` 的引用，且限深度（防循环引用）。外部 URL 引用一律不跟——导入过程不该发网络请求。

**Q3：导入 1000 个端点，性能瓶颈在哪？**
A：在重复检测，不在解析。用 `(method, path)` 建索引做 O(1) 判重，别用列表 `in`。

**Q4：为什么导入要留「来源」字段？**
A：出了问题要能回答「这条端点是谁导进来的、哪一版文档」。没有来源，就只能全量重导，一重导就把人工改过的字段冲掉。

**Q5：一致性校验做到什么程度算够？**
A：够用的标准是：同一个文档导两次，结果完全一致（幂等）；不同版本的同一端点，diff 能指出改了哪几个参数。
