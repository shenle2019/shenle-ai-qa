# 第 22 章 · 用 AI 生成 Web 用例（生成 → 校验 → 真跑）

本章目标：把「让模型写用例」做成一条能落地的流水线，而不是复制一段 prompt 试运气。做完你能说清为什么中间必须有校验层。

## 1. 三步，一步都不能少

```
页面快照  →  模型生成  →  结构校验  →  真跑  →  报告
```

| 步骤 | 不做会怎样 |
| --- | --- |
| 快照 | 模型靠猜元素名，生成一堆 `#submit-btn` 这种不存在的定位 |
| 校验 | 语法错、动作乱写、编造 testid，直接进执行器炸在奇怪的地方 |
| 真跑 | 校验通过但页面行为不符，问题留到上线 |

## 2. 快照：只给模型该看的

```python
{
  "url": "http://127.0.0.1:8000/login",
  "title": "登录",
  "headings": ["登录"],
  "controls": [
    {"tag": "input", "testid": "username", "name": "", "type": "text"},
    {"tag": "button", "testid": "login-submit", "name": "登录", "type": ""}
  ],
  "text": "用户名 密码 登录 ..."
}
```

不要把整页 HTML 丢进去：太长、噪声大、还容易让它照着 DOM 结构编造选择器。**给控件清单 + 正文摘要**，模型就能写出「人话版」的步骤。

### 2.1 为什么是「控件清单」而不是整页 HTML

快照的价值不是「少写几个字」，而是把模型的可选空间压到页面上真实存在的元素。`SNAPSHOT_JS` 只收 `input/select/textarea/button/a`，没有 `data-testid` 也没有可见文本的控件直接丢掉：

```python
# labs/ch22-ai-cases/snapshot.py:14-25
document.querySelectorAll('input, select, textarea, button, a').forEach(el => {
  const text = (el.innerText || '').trim();
  const testid = el.getAttribute('data-testid');
  if (!testid && !text) return;
  controls.push({
    tag: el.tagName.toLowerCase(),
    role: el.getAttribute('role') || (el.tagName === 'BUTTON' ? 'button' : el.tagName === 'A' ? 'link' : 'input'),
    name: text || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '',
    testid: testid || '',
    type: el.getAttribute('type') || '',
    placeholder: el.getAttribute('placeholder') || ''
  });
});
```

`render` 再把它压成十行内的文本：控件取前 20 个、正文摘要取前 400 字。实测同一张登录页：

```text
整页 HTML：620 字符
快照正文：196 字符 / 10 行
控件 3 个；带 testid 3 个：['login-submit', 'password', 'username']
```

判断标准（本章采用的经验阈值，不是行业标准）：

- 快照正文不超过整页 HTML 的 1/3：这里是 196/620，约 32%；
- 操作控件的 testid 覆盖率必须是 100%：3/3，缺一个就意味着模型只能猜；
- 快照行数控制在 15 行以内：超过不是加大上下文，而是按页面区域拆成多次生成。

注意完整提示词是 658 字符，反而比 620 字符的 HTML 长——多出来的是 `OUTPUT_SCHEMA`。所以「省 token」省的是快照正文，不是整个请求；schema 是固定成本，别把它算进快照预算。

## 3. 提示词的四段结构

| 段落 | 内容 | 少了会怎样 |
| --- | --- | --- |
| 角色 | 你是 Web 自动化工程师 | 模型开始写测试策略散文 |
| 输入 | 上面那份快照 | 它开始编元素 |
| 任务 | 一句目标 + 覆盖成功与失败 | 只给正常流，或给 10 条重复的 |
| 输出契约 | JSON schema + 硬约束 | 收到一段「综上所述」 |

硬约束里最有用的一条：**只能使用快照里出现过的 `data-testid`**。这一条把「编造」从「常见」压到「偶发」。

### 3.1 为什么硬约束要写成「可被程序复核」的句子

四段结构里，角色和任务决定方向，输出契约决定生成物能不能被程序接住。`SYSTEM` 的四条硬约束都是可枚举、可检查的：

```python
# labs/ch22-ai-cases/web_prompt.py:10-17
SYSTEM = """你是一名 Web 自动化测试工程师，负责把一个页面上能做的操作写成可执行的步骤。

硬约束：
1. 只能使用下面「控件清单」里出现过的 data-testid，不要编造；
2. 步骤动作只允许：goto / fill / click / expect_text / expect_visible；
3. 每一步都要能落到具体元素或具体文本，不接受「验证功能正常」这类描述；
4. 只输出 JSON，不要解释、不要 Markdown 围栏以外的内容。
"""
```

实测这套提示词的构成：

```text
SYSTEM：7 行 / 225 字符；白名单动作 5 个
SYSTEM 含「data-testid」：True；用户提示词含「testid=」：True
完整提示词：658 字符 / 30 行
```

判断标准：

- 每条硬约束都能对应到代码里的一个检查：动作 → `ACTIONS`，testid → `known_testids`，JSON → `"cases"`；
- 只靠人读才能判断的句子（「请注意准确性」）不算约束，删掉；
- 规则和数据分家：`SYSTEM` 里写 `data-testid` 这个词，用户消息里只给 `testid=username` 这样的值。两者都为 True，才说明分工没混。

反例是「请确保生成的用例正确」。这句话无法被 `validate.py` 检查，模型也无法据此调整输出；它只会让提示词变长。

## 4. 校验：宽松解析，严格校验

```python
data = extract_json(reply)              # 容忍 ```json 围栏、前后客套话
cases = validate_cases(reply, snap)     # 动作白名单 + 字段必填 + testid 存在
```

两条规则值得单独说：

- **操作类动作（fill/click）要求 testid 在快照里出现过**——编造的元素点不到；
- **断言类动作（expect_*）允许指向「操作之后才出现的元素」**——否则「密码错误后出现提示条」这种用例全被判非法。

这就是校验层的价值：**它知道哪些约束是硬约束，哪些是「看起来严格但会误杀」**。

### 4.1 为什么 fill/click 严、expect 宽

`validate_steps` 把五个动作分成三档：操作类必须命中快照，断言类允许指向「操作后才出现」的元素，`goto` 只校验路径。

```python
# labs/ch22-ai-cases/validate.py:67-79
        if action in NEEDS_TESTID:
            testid = raw.get("testid")
            if not isinstance(testid, str) or not testid:
                raise CaseError(f"{where} 缺少 testid")
            if testid not in allowed_testids:
                raise CaseError(f"{where} 的 testid {testid!r} 没在页面快照里出现过")
            step["testid"] = testid
        if action in EXPECT_TESTID:
            testid = raw.get("testid")
            if not isinstance(testid, str) or not testid:
                raise CaseError(f"{where} 缺少 testid")
            step["testid"] = testid
            step["unverified"] = testid not in allowed_testids
```

同一份快照下的实测结果：

```text
fill 未知 testid           拒绝  「t」第 1 步 的 testid 'login-btn' 没在页面快照里出现过
expect_text 未知 testid    放行  unverified=True
expect_visible 已知 testid 放行  unverified=False
fill 缺 value             拒绝  「t」第 1 步 缺少 value
动作 hover                 拒绝  「t」第 1 步 动作 'hover' 不在白名单 ['click', 'expect_text', 'expect_visible', 'fill', 'goto']
goto 缺前导 /               拒绝  「t」第 1 步 goto 需要以 / 开头的 path
```

判断标准：

- 操作类：未知 testid 放行数必须是 0，因为点在不存在元素上一定失败，属于可静态判定的错误；
- 断言类：允许放行，但必须带 `unverified=True`，并且这个标记要进报告，不能当成功；
- 报错必须能定位：每条 `CaseError` 都带「第 N 步」和具体字段，否则 20 条用例里找一个错要重跑整批。

如果两边都严，会把「密码错误后出现提示条」这类正确用例误杀；如果两边都宽，编造的 `click` 会在执行器里炸在超时上，而不是在校验层给出人话错误。

### 4.2 一次真跑复盘：`unverified` 断言的代价

把成功用例的断言目标从 `current-user` 改成快照里没有的 `error-banner`，校验层仍然放行（这正是设计），但真跑会失败：

```text
正常用例：[('登录后能看到当前用户', True), ('密码错误时停在登录页', True)]
把断言目标改成快照里没有的 error-banner：校验依旧放行，unverified=[True]
真跑结果：ok=False
report detail：AssertionError: Locator expected to contain text 'alice'
Actual value: None
Error: element(s) not found
```

这不是校验层写错了，而是它把「未知」标成了「待验证」。`unverified=True` 的正确用法是：允许进执行器，但必须在报告里单独计数；如果一批生成里 unverified 占比很高，说明快照没覆盖到操作后的页面，应该补快照或把断言改到当前页面上。

复现命令：

```powershell
.\.venv\Scripts\python.exe labs\ch22-ai-cases\ch22_extras.py --live
```

## 5. 本章实操

`labs/ch22-ai-cases/`：

| 文件 | 作用 |
| --- | --- |
| `snapshot.py` | `snapshot(page)` + `render(snap)`，把页面压成十几行 |
| `web_prompt.py` | `SYSTEM` / `OUTPUT_SCHEMA` / `build_messages` |
| `llm.py` | `DeepSeekClient`（读 `DEEPSEEK_API_KEY`）+ `FakeClient`（离线可测） |
| `validate.py` | `extract_json` / `validate_steps` / `validate_cases` |
| `execute.py` | `execute` / `run_cases`，五个动作落到真浏览器 |
| `test_ai_web_cases.py` | 10 条：快照含真实 testid、提示词含契约、围栏解析、拒绝未知动作、拒绝编造 testid、缺 value 报错、假客户端端到端真跑通过、失败被记录而非抛出、无 key 时报错 |
| `ch22_extras.py` | 离线：快照预算、围栏解析、校验矩阵、重复审计；加 `--live` 才启动浏览器 |

先跑离线实验（不联网、不开浏览器）：

```powershell
.\.venv\Scripts\python.exe labs\ch22-ai-cases\ch22_extras.py
```

它会打印五段：快照体积、解析容错、校验矩阵、离线流水线、重复审计。默认模式不碰 Playwright；加 `--live` 才会启动 Chromium 跑第 6 段。

跑法：

```powershell
.\.venv\Scripts\python.exe -m pytest labs/ch22-ai-cases -q
```

实测：

```text
10 passed in 9.79s
```

联网跑真模型（可选）：

```powershell
$env:DEEPSEEK_API_KEY="sk-..."
.\.venv\Scripts\python.exe -c "from llm import DeepSeekClient; print(DeepSeekClient().complete([{'role':'user','content':'ping'}]))"
```

### 5.1 离线跑完的输出（默认模式）

```text
整页 HTML：620 字符
快照正文：196 字符 / 10 行
完整提示词：658 字符 / 30 行
控件 3 个；带 testid 3 个：['login-submit', 'password', 'username']
SYSTEM 含「data-testid」：True；用户提示词含「testid=」：True
提示词含「cases」：True
SYSTEM：7 行 / 225 字符；白名单动作 5 个

裸 JSON             通过  cases=1
围栏 + 客套            通过  cases=1
无围栏 + 前后话          通过  cases=1
JSON 后又出现花括号       拒绝  JSON 解析失败：Extra data: line 2 column 1 (char 100)

fill 未知 testid           拒绝  「t」第 1 步 的 testid 'login-btn' 没在页面快照里出现过
expect_text 未知 testid    放行  unverified=True
expect_visible 已知 testid 放行  unverified=False
fill 缺 value             拒绝  「t」第 1 步 缺少 value
动作 hover                 拒绝  「t」第 1 步 动作 'hover' 不在白名单 ['click', 'expect_text', 'expect_visible', 'fill', 'goto']
goto 缺前导 /               拒绝  「t」第 1 步 goto 需要以 / 开头的 path

请求 883 字符 → 回复 871 字符
用例 2 条：登录后能看到当前用户 / 密码错误时停在登录页
动作分布：{'click': 2, 'expect_text': 1, 'expect_visible': 1, 'fill': 4, 'goto': 2}
断言 2 条；unverified 2 条
失败路径用例：1 条

3 条用例 → 2 组唯一签名；重复 1 条
重复的两条：登录后能看到当前用户 ≡ 登录成功（重复）
覆盖维度（按 testid=error / 空输入粗判）：{'成功': 2, '失败': 1, '边界': 0}；缺口 ['边界']
```

三句话读这张表：

- 解析段 4 种回复过了 3 种，失败的是「JSON 后又有花括号」——`extract_json` 的 `rfind` 把客套话的 `}` 当成了 JSON 结尾。
- 校验段 6 种坏输入拒了 4 种、放行 2 种；放行的两条都是断言，其中一条 `unverified=True`。这不是漏网，是「待验证」。
- 审计段 3 条用例只有 2 组唯一签名，覆盖缺口是「边界」。通过率再高，这两项也不会自动变好。

## 6. 生成质量的验收标准

- **可执行**：每个 testid 都能在页面里找到；
- **可判定**：断言是「某元素包含某文本」，不是「验证功能正常」；
- **不重复**：两条用例不是同一个断言换了个标题；
- **覆盖到失败路径**：至少一条异常输入/未登录/边界。

## 常见坑

### 坑 1：把整段回复直接 `json.loads`

- 症状：`json.JSONDecodeError: Expecting value: line 1 column 1 (char 0)`，或解析出来是字符串。
- 原因：模型常用 ```json 围栏包住 JSON，还在前后加「好的，结果如下」。
- 怎么查：打印回复前 40 个字符；确认是否以 ``` 开头；单独调 `extract_json(reply)`，不要先手动 `strip` 再 `loads`。

### 坑 2：以为 `rfind("}")` 一定安全

- 症状：`Extra data: line 2 column 1`，明明 JSON 本身没写错。
- 原因：`extract_json` 从第一个 `{` 截到最后一个 `}`；如果 JSON 后面还有一句带花括号的客套话，最后那个 `}` 是客套话的。
- 怎么查：看报错里的 `Extra data` 位置；把回复原文按行打印，确认 JSON 之后是否还有 `{...}`。实测见 `ch22_extras.py` 第 2 段。

### 坑 3：编造 testid 却在执行器里才炸

- 症状：`CaseError: ... testid 'login-btn' 没在页面快照里出现过`，或校验通过但真跑超时。
- 原因：快照不是当前页面（部署变了、A/B 实验、抓错路径），或者提示词没把 `data-testid` 清单传进去。
- 怎么查：打印 `known_testids(snap)` 与实际 testid 的差集；核对 `snap["url"]` 和 `snap["title"]` 是不是你要测的那一页。

### 坑 4：把 expect 也按操作类严查

- 症状：「密码错误后显示提示条」这种正确用例被校验层判非法，报「testid 没在快照里出现过」。
- 原因：把 `NEEDS_TESTID` 套到了 `expect_text` / `expect_visible` 上；这两类断言经常指向操作后才插入 DOM 的元素。
- 怎么查：看 `validate.py:74-79`，断言类只要求 testid 非空，并用 `unverified` 标记「快照里没有」；如果 `unverified` 永远为 False，说明快照太全或断言太弱。

### 坑 5：`fill` 只校验 testid，不校验 value

- 症状：校验通过，执行到 `page.get_by_test_id(...).fill(step["value"])` 时 `KeyError: 'value'`。
- 原因：`validate_steps` 的 `NEEDS_VALUE` 没覆盖到这条动作，或手写步骤时漏了字段。
- 怎么查：看 `validate.py:80-83`；对每条 `fill` 和 `expect_text` 断言 `"value" in step`。缺 value 应在校验层报「第 N 步缺少 value」，不是执行层抛 KeyError。

### 坑 6：快照过期，本地绿、CI 红

- 症状：同一批用例本地全过，CI 报元素找不到；或反过来。
- 原因：快照在部署前抓的，CI 跑的是新版本；或者测试数据/登录态不同。
- 怎么查：把 `snap["url"]`、`snap["title"]`、`sorted(known_testids(snap))` 打进日志，和 CI 现场再抓一次对比；不要只比「通过/失败」。

### 坑 7：用例数量上去了，覆盖没变

- 症状：生成 20 条，去掉标题后步骤几乎一样；通过率很高，但新缺陷为 0。
- 原因：没有按「步骤签名」去重，模型只是在换标题和输入值。
- 怎么查：把每条用例压成 `(action, testid, value, path)` 元组，数唯一签名；实测 3 条里就能抓到 1 条重复（`ch22_extras.py` 第 5 段）。

### 坑 8：只生成成功路径

- 症状：所有用例都是「输入正确 → 看到结果」，失败/边界 0 条。
- 原因：任务段只写了「验证登录」，没要求覆盖失败路径；模型会走最省力的路。
- 怎么查：按「是否断言 error 元素 / 是否用空值或超长值」粗分三维，缺哪维就补哪维。实测两条正常用例的成功/失败是 1/1，边界是 0（`ch22_extras.py` 第 5 段）。

## 7. 自测

1. 为什么不能把整页 HTML 丢给模型？
2. 校验层为什么对 fill/click 和 expect 用不同规则？
3. 模型返回 ```json 围栏时该怎么办？
4. 生成 20 条用例，只有 12 条能跑，说明什么？
5. `extract_json` 用 `rfind("}")` 是在防什么？它又怕什么？
6. 校验结果里的 `unverified=True` 应该怎么处理？
7. 为什么 `FakeClient` 要和 `DeepSeekClient` 保持同一个接口？
8. `run_cases` 为什么捕获 `Exception`，而不是让第一条失败就中断？
9. 快照里的 `controls[:20]`、`text[:400]` 截断会带来什么风险？
10. 只看「生成用例通过率」，为什么会高估质量？

## 附：自测答案

1. 三个原因：太长（超上下文、烧钱）、噪声多（脚本、样式会干扰）、诱导编造（模型会照着 DOM 结构生成看起来合理但页面里没有的选择器）。
2. fill/click 作用在「当前页面上存在的元素」，编造就一定失败，属于可静态判断的错误；expect 常指向「操作后才出现的元素」（错误提示、toast），强制要求存在会把正确用例判错。
3. 解析时剥掉围栏（正则取 ```json 块），并允许前后有客套话。模型加围栏是常态，为此报错等于自找麻烦。
4. 说明约束不够或提示词缺信息：常见是没给控件清单、没限制动作白名单、或页面本身没有 testid。先看 8 条失败的原因分布，再决定补快照还是补约束。
5. 防的是 JSON 前后有客套话、围栏或多个段落；怕的是 JSON 后面又出现带花括号的句子——`rfind` 会把客套话的 `}` 当成结尾，`json.loads` 报 `Extra data`。更稳的写法是用 `json.JSONDecoder().raw_decode` 从第一个 `{` 解析，或要求模型只返回一个对象。
6. 它表示断言目标不在当前快照里，可能是操作后才出现的元素。不能当通过（没验证），也不能直接判失败（可能合法）。保留标记进报告，真跑兑现；`unverified` 占比高就补快照或改断言。
7. 同一个 `complete(messages) -> str` 接口让流水线在离线用 `FakeClient`、线上换 `DeepSeekClient`，校验和执行代码一行不改。`FakeClient` 还记录 `calls`，可以断言提示词里是否带了控件清单，做提示词回归。
8. 批量跑要的是完整报告：第一条失败就中断，后面的用例没跑，报告会缺一块。捕获后把异常类型和消息写进 `detail`，再用 `finally` 清 cookie，既不停批也不串状态。
9. 截断会漏掉第 21 个控件、第 401 字之后的信息，模型可能「没看到」而漏测，也可能按常识编造。大页面应按区域/步骤拆多次快照，而不是把上限调到无限大。
10. 通过率只说明生成物能跑，不说明覆盖和判定强度。还要看重复率、失败/边界覆盖、`unverified` 比例、以及这批用例发现的真实缺陷数；前三个好看、最后一个为 0，就是自欺。

## 学生常问

**Q：生成的用例要不要人工评审？**

A：要，但评审方式变了：人不再逐条写，而是「看 diff + 跑一遍 + 抽查断言」。把「写得对不对」交给执行器，「覆盖够不够」留给人的判断。

落地做法：先让执行器把失败用例分成「生成错 / 环境错 / 真缺陷」三类，
人只审第三类和被标 unverified 的断言。
评审结论要回填提示词，否则下一批还是同样的错。

**Q：没有 testid 的老项目怎么办？**

A：先补关键路径的 testid（成本低于长期维护 XPath）；补不了就用 `role + name` 定位，并在提示词里允许 `role/label` 两种方式——但要在校验里限制「只能选快照中出现过的可访问名」。

折中顺序：先补登录、下单这类高频路径的 testid，
低频页面允许 role+name，但快照里只保留可访问名，
校验时按名字查，不按选择器字符串查。

**Q：怎么防止模型每次都生成一样的用例？**

A：在提示词里给「已覆盖清单」，要求它补充未覆盖的维度（边界、异常、权限）。或者按维度分批提问：这一轮只要「权限相关」。

可操作的做法：维护一份 covered.json，记录已覆盖的 (动作, 元素, 维度)，
生成前把它连同缺口一起传给模型；
生成后再按签名去重，重复的直接打回。

## 面试题

**Q：AI 生成用例，你怎么保证质量？**

A：三道闸：结构校验（动作白名单、字段必填、testid 必须存在）、可执行校验（真跑一遍，失败率作为质量指标）、覆盖校验（对照维度矩阵看缺口）。只有第一道等于没验证，模型完全可能生成语法正确但跑不通的用例。

**Q：AI 在 Web 自动化里真正擅长什么？**

A：擅长把「页面结构」翻译成「操作步骤」，以及批量生成同一模式的变体（不同输入、不同角色）。不擅长判断「这个业务规则对不对」——那需要领域知识，模型只能猜。

**Q：生成式用例会不会让用例数量爆炸、维护不动？**

A：会，如果没有去重和分级。做法：生成时要求「与已有用例不重复」、按 `smoke/regression` 分级、定期清理长期不失败的生成用例。数量不是目标，覆盖才是。

**Q：怎么评估这套流水线的收益？**

A：三个数：生成到可执行的通过率、单条用例的人工耗时、以及「生成用例发现的真实缺陷数」。只看前两个会自欺——生成一堆跑得过但没价值的用例，指标很好看。

## 延伸知识

- **让模型输出「步骤」而不是「代码」**：步骤能被校验、能被别的执行器复用；直接生成 Python 代码就只能跑，出错了很难定位是「生成错」还是「执行错」。
- **`response_format={"type": "json_object"}`**：DeepSeek 与 OpenAI 都支持，能把「返回一段话」的概率压到很低，但仍要容错解析。
- **提示词里给反例**：附一条「错误示范」（用了不存在的 testid），比只说「不要编造」有效。
- **成本控制**：快照压到 1–2KB、只传控件清单、批量生成时复用同一次请求，单条用例成本能压到分币级。

### 延伸知识：四条落到代码行

上面四条都能在本仓库指到具体实现，不是泛泛的经验：

- **截断值是产品决策，不是随手写的常数。** `snapshot.py:32` 把正文截到 1200 字符，`snapshot.py:50` 只取前 20 个控件，`snapshot.py:61` 再截到 400 字。页面越大，越要先按区域切快照；否则第 21 个控件永远不会进入提示词。
- **`rfind` 是容错也是风险。** `validate.py:26` 的非贪婪 `FENCE` 负责剥围栏，`validate.py:33-38` 用首尾花括号截 JSON；实测「JSON 后又出现花括号」会报 `Extra data`。要更稳就用 `json.JSONDecoder().raw_decode` 从第一个 `{` 开始解析。
- **`finally` 里的 `clear_cookies` 是用例隔离。** `execute.py:36-39` 每条用例跑完都清 cookie；少了这一行，上一条用例的登录态会漏给下一条，失败会串。
- **`FakeClient.calls` 让提示词可回归。** `llm.py:45-56` 记录每次 `messages`，`test_ai_web_cases.py:103-111` 断言第一次请求里含「控件」；这样改提示词时，回归不依赖模型输出。

把这四条合成一句：快照控制输入体积，解析容忍格式，执行隔离状态，假客户端守住提示词。四件事都不需要联网，也不需要一个真模型。
