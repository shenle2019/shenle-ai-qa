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
| `resolve_ref()` | 只解析本地 `#/` 引用，远程与环引用报错 | `assets.py:99-112` |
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

## 3. 设计取舍

1. **选自写子集解析器，否决引 `openapi-spec-validator`。** 本章要讲清「资产库到底校验了什么」，用库会把规则藏起来；子集之外的能力用 `LIMITS` 明确写死，比假装全能诚实（`assets.py:3-6`、`assets.py:17-22`）。
2. **选 error / warning 两级，否决「有问题就拦」。** 写操作没声明 `security` 值得提醒，但不该阻断导入；CI 需要的是「哪些必须修、哪些可以带着走」（`assets.py:216-220`、`assets.py:250-253`）。
3. **选 `METHOD path` 做 key，否决用数据库自增 id 当业务键。** 自增 id 跨环境不稳定，diff 与报告都没法读；字符串 key 人眼可读，导入导出也能对齐（`assets.py:179`）。
4. **选 upsert + version 自增，否决覆盖式保存。** 覆盖会丢掉「这个接口改过几次」；自增 version 让「第 3 版和当前不一致」可查，也为后续回滚留了位置（`assets.py:280-296`）。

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

## 5. 常见坑

- **NEVER** 拿 Swagger 2.0 或远程 `$ref` 喂 `parse_openapi` —— 因为版本不是 `3.x` 直接 `AssetError`，`http://...` 形式的 `$ref` 也直接拒绝（`assets.py:103-104`、`assets.py:140-141`）。
- **NEVER** 把同一份 spec 连续导入两个项目 —— 因为主键是 `ep-<fingerprint>`，不含 `project_id`；第二次实测抛 `UNIQUE constraint failed: endpoints.id`（`assets.py:287`）。
- **NEVER** 把 warning 当阻断 —— 因为 `gate()` 只收 `level == "error"`，`WRITE_WITHOUT_AUTH` 这类提醒应当随资产入库（`assets.py:250-253`）。
- **NEVER** 在路径里写 `{id}` 却不在 `parameters` 声明 —— 因为 `validate()` 会报 `PATH_VAR_UNDECLARED` error，CI 直接拦下（`assets.py:228-233`）。
- **NEVER** 以为 `validate()` 通过就等于 schema 合法 —— 因为 `LIMITS` 明说不校验 JSON Schema 语义，`allOf/oneOf/anyOf` 只做浅合并（`assets.py:17-22`）。
- **NEVER** 把密钥写进 `summary` 之外的字段再指望 `to_markdown` 脱敏 —— 因为只有含 `token`/`secret` 的 summary 会走 `mask()`，参数与鉴权列原样输出（`assets.py:335`）。

## 6. Skill 封装

- 技能名：`shenle-platform-kit`。
- 触发词：「导入 OpenAPI」「接口资产对不上」「这两个版本改了什么接口」「校验为什么拦我」「路径参数没声明」。
- 技能片段：技能正文见 `.claude/skills/shenle-platform-kit/SKILL.md`。该文件当前不存在，正文应覆盖：先跑 `parse_openapi` 看条数，再 `validate` 看分级，`gate` 只拦 error；入库前确认 `project_id` 与 `key` 不冲突；变更对比用 `diff` 而不是自己比字符串。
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

把 `_smoke_e2e.py` 里那条 `/orders/{id}` 的 `parameters` 删掉再跑，第 2 行会从 `[]` 变成含 `PATH_VAR_UNDECLARED` 的列表，第 3 行变成 `False`——这是验证校验规则最快的办法。改完跑 `pytest labs/ch40-45-e2e -q`，`test_e2e.py:111-116` 的 `test_assets_gate_blocks_missing_2xx` 会把 `NO_2XX` 固定成阻断项。跑之前先把 `$env:PYTHONIOENCODING` 设成 `utf-8`，否则 `[OK]` 后面的中文会变乱码。

本章自己的测试是 `pytest labs/ch42-assets -q` → `12 passed in 0.3s`（解析、六条规则各自的触发与豁免、门槛、入库版本、diff）。

对应的 pytest 在 `test_e2e.py:104-122`：解析后 key 正确、缺 2xx 被 `gate` 拦、入库再读出仍是同一个 key。

## 8. 自测问答

**Q1：为什么不直接用 `openapi-spec-validator`，要自己写解析器？**
A：完整校验器会把「哪些规则在起作用」藏在库里，本章要讲的是平台自己的资产规则；自写子集还能把不支持的能力写进 `LIMITS`，让使用者知道边界在哪（`assets.py:3-6`、`assets.py:17-22`）。

**Q2：`key` 为什么用 `METHOD path`，不用数据库自增 id？**
A：自增 id 在不同环境、不同次导入之间不稳定，diff 与报告都读不懂；`GET /orders/{id}` 人眼可读，跨库比对、导出 Markdown、执行器查接口都用同一个字符串（`assets.py:179`）。改路径就等于改 key，历史 `results` 里存的是旧 key，报告会把它们算成两条不同接口——路径变了本来就是破坏性变更。

**Q3：`validate()` 的六条规则怎么分级，为什么这样分？**
A：error 三条：key 重复、路径变量未声明、没有任何 2xx；warning 三条：GET 带必填 body、写操作没声明 security、同位置参数名重复（`assets.py:215-247`）。前三条会让资产无法执行或互相覆盖，后三条只是质量提醒，所以 `gate()` 只拦 error（`assets.py:250-253`）。`DUP_PARAM` 按 `(location, name)` 判重，path 里的 `id` 与 query 里的 `id` 可以共存。

**Q4：`endpoints.version` 有什么用？**
A：每次 upsert 同一 `(project_id, key)` 就 `version+1`，用来回答「这个接口被改过几次」；它不替代 `fingerprint`，指纹判断内容是否相同，version 记录改动次数（`assets.py:292-296`）。

**Q5：`$ref` 为什么只认本地 `#/`？**
A：远程引用要处理网络、鉴权、缓存与失败重试，教学版没有这些基础设施；环引用则会让解析无限递归。现在用层数上限 8 直接报错，比悄悄截断安全（`assets.py:99-112`）。

## 9. 延伸知识

- `assets.py:91-93` 的 `fingerprint()` 对 `as_dict()` 的排序 JSON 取 sha256 前 10 位，`diff()` 就是靠它判断「同一个 key 的内容有没有变」（`assets.py:265`）。
- `assets.py:300-326` 的 `load_endpoints()` 对缺字段全部给默认值（`params` 空表、`responses` 空字典），所以旧版本写入的 `spec_json` 仍能读出来；`assets.py:167-174` 又允许 `responses` 的值是裸字符串，手写 spec 与机器生成的 spec 都能进 `Endpoint.responses`。
- 多项目共用一份 spec 时给 `parse_openapi` 传 `prefix`（例如 `"p2:"`），key 变成 `p2:GET /orders`，既避免与别的项目撞 key，也顺带避开 `ep-<fingerprint>` 主键冲突（`assets.py:135`、`assets.py:179`）。
- 实跑输出里 `校验问题: []` 不代表资产完美：`_smoke_e2e.py:24-42` 的 spec 没有 `info.version` 之外的元数据，`LIMITS` 也不会去校验 schema 语义，能过的只是本章这六条规则。

## 10. 学生常问

**Q：OpenAPI 导入一定要校验吗？不能直接信文档？**
A：不能。真实项目里最常见的三种脏数据：路径不带 `/` 前缀、`parameters` 里 `in` 写成 `query`/`queries` 混用、`responses` 缺 `200`。`validate()` 的六条规则（`assets.py` 里 `Issue` 的 code）就是为了在导入时就地把它们拦下来。

**Q：为什么要区分 blocking 和 warning？**
A：blocking 是「导进来也跑不了」（缺 method、缺 path、路径重复）；warning 是「能跑但不规范」（缺 description、缺 tags）。只报错会让人关掉校验，只警告会让人无视校验。

**Q：资产变更后，已生成的用例怎么办？**
A：用 `diff()` 比两版端点，按 `method + path` 对齐，分出 added / removed / changed 三类；removed 的端点要把对应用例标成失效，而不是删掉——删了就丢了历史。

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
