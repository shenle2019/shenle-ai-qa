# 第 46 章 · AI 测试 Skills 与工具链落地

到第 45 章为止，平台是「自己写的」。这一章换一种做法：把一整套**现成的 AI 测试工具链**装到本机、接到项目里，并逐个验证它真的能跑——**能装、能注册、能跑出一条真实结果**，三件事缺一不可。

## 0. 先把边界说清：这不是「一整套 agent」

这一章最容易讲错的一句话是「装了一套 AI 测试 agent」。准确说法是：**一个确定性的执行器，加一组能被 agent 调用的命令行工具，再加一批写给 agent 看的规约**。三样东西混着叫，验收时就会出问题——你会拿「模型回答得像」当通过，而真正的判据是「进程退出码是几、报告有没有落盘」。

拆开看，四个角色的分工是这样的：

| 角色 | 是谁 | 负责什么 | 不负责什么 |
| --- | --- | --- | --- |
| 规约 | `SKILL.md` + `references/` | 规定计划长什么样、变量怎么解析、失败怎么算 | 自己不会动 |
| 执行器 | `ch46_runner.py` | 读计划、串行跑任务、断言、落报告、给退出码 | 不判断「下一步该测什么」 |
| 单步工具 | 六个 `shenle-*-cli` 命令 | 一次点击、一次请求、一次截图 | 不知道整条流程 |
| agent | 读规约的模型 | 选计划、补用例、看失败决定下一步 | 不保证同输入同输出 |

判断一个东西是不是 agent，只看一条：**同一份输入跑两遍，结果是否只由代码决定**。`ch46_runner.py` 是——除了被测服务的网络响应，流程里没有随机分支；agent 不是，它每次都可能换一种做法。

这条边界是写进代码的，不是写在文档里的口号：

- 模块 docstring 第一句就否掉「一整套 agent」的说法，并说明 web/app 交给谁（`labs/ch46-toolchain/ch46_runner.py:4`）；
- 支持范围只有两个常量：`SUPPORTED_TYPES = ("api", "dynamic-function")` 和 `DEFERRED_TYPES = ("web", "app")`（`labs/ch46-toolchain/ch46_runner.py:43`）；
- 真遇到 web/app 任务时直接报错，并在错误里点名该换哪个 CLI（`labs/ch46-toolchain/ch46_runner.py:415`）；
- `--help` 的 epilog 把变量优先级、中止规则、报告位置一次说清（`labs/ch46-toolchain/ch46_runner.py:488`）。

**为什么把边界写进 `--help`，而不是只写进讲义？** 因为 agent 真正读得到的是命令的自我描述。模型看不到你的课堂 PPT，但它会执行 `python ch46_runner.py --help`，也会在任务失败时读 stderr。把「只做 api 与 dynamic-function」写进 epilog 和报错文案，agent 就不会反复拿 web 任务来试，人也能一眼判断这条命令能不能接进流水线。

一句话：**规约负责「怎么想」，runner 负责「怎么跑」，CLI 负责「跑一步」**。agent 可替换，runner 和退出码不随模型变。

## 1. 一条工具链由四层组成

| 层 | 是什么 | 本次落地的东西 |
| --- | --- | --- |
| 技能层 | 给 AI 看的说明书（`SKILL.md`） | 22 个技能，覆盖录制、执行、报告、计划编排、用例与测试点生成 |
| 命令层 | 能敲的命令（`console_scripts`） | 6 个已注册命令 |
| 脚本层 | 跟着技能走的辅助脚本 | 动态函数生成、HTML 报告渲染、测试计划生成 |
| 数据层 | 录制产物、用例编排、执行结果 | `snapshots/`、`plans/`、`result/*.json` |

技能层和执行层分开，是这套工具的关键设计：**技能只描述「怎么想」，命令负责「怎么做」**。换一个模型、换一个 Agent，技能文件照样能用。

四层里只有命令层和脚本层是「可执行」的，技能层和数据层都是文件。这个划分决定了替换成本：换模型只动技能层，换语言只动命令层，换被测系统只动数据层。真出问题时也按层排查——命令敲不动是安装问题，命令能跑但结果不对是用例/数据问题，别一上来就怀疑模型。

## 2. 技能清单与注册位置

技能装到项目根的 `.claude/skills/`，一个技能一个目录，入口都是 `SKILL.md`：

| 技能 | 干什么 |
| --- | --- |
| `shenle-web-record` | 网页端录制：点 SNAP 抓视口 + 元素结构，落盘成快照批次 |
| `shenle-device-record` | 设备端采集：截当前屏幕 + 抓界面层级 |
| `shenle-api-record` | 接口录制：本地代理抓请求，装 CA 后可解 HTTPS |
| `shenle-web-cli` | Web 端视觉定位执行：截图 → 找元素 → 点击/输入/断言 |
| `shenle-android-cli` | 安卓端执行：adb 截图 + 视觉定位 + 点击输入滑动 |
| `shenle-api-cli` | 接口调用：send / extract / call / assert 四个子命令 |
| `shenle-test-flow-builder` | 把录制产物编排成可执行流程 |
| `shenle-test-plan-generator` | 生成测试计划（含环境选择、编排扫描） |
| `shenle-test-runner` | 执行计划的**规约**（无独立命令）；本仓库自带最小实现 `ch46_runner.py` |
| `shenle-report-generate-html` | 把结果渲染成 HTML 报告（`SKILL.md` 在包内 `skill/` 子目录，注册时拷内层目录） |
| `shenle-dynamic-function-generator` | 按需生成临时函数，补工具缺口 |
| `playwright-cli` | 通用浏览器操作（配套参考文档三篇） |

注册动作只有一步：把技能目录复制到项目的 `.claude/skills/`。**注册成功的判据不是「文件在」，而是每个目录都能被解析出 `SKILL.md` 且 frontmatter 有 `name`**——这一点写进了自检。

## 3. 六个命令的安装与验证

六个工具都是标准 Python 包（`pyproject.toml` + `src/` 布局），用可编辑安装注册成命令：

```bash
cd labs/ch46-toolchain/apps
for d in shenle-android-cli shenle-api-cli shenle-api-record \
         shenle-device-record shenle-web-cli shenle-web-record; do
  .venv/Scripts/python.exe -m pip install -e "$d" --no-deps
done
```

装完在 `.venv/Scripts/` 下多出六个 `.exe`。逐个验证：

| 命令 | 版本 | 跑出来的第一行 |
| --- | --- | --- |
| `shenle-android-cli` | 0.1.0 | `usage: shenle-android-cli [-h] [-s SERIAL] ...` |
| `shenle-api-cli` | 0.2.0 | `命令行驱动的接口调用工具（requests），替代 curl 给 AI 跑 API 任务` |
| `shenle-api-record` | 0.1.0 | `{record,install-ca,check,stop}` |
| `shenle-device-record` | 0.1.0 | `设备端界面采集：截当前屏幕 + 抓界面结构` |
| `shenle-web-cli` | 0.1.0 | `[-h] [--port PORT] [--headless] ...` |
| `shenle-web-record` | 0.1.0 | `Record a web page interactively: click the SNAP button ...` |

「能打印 usage」只是第一关。真正的验证是跑出一条业务结果：

```bash
# 起一个本地静态服务当被测站
python -m http.server 8732 --directory site/public

# 用 api-cli 发一次真实请求（请求描述走 stdin）
echo '{"method":"GET","url":"http://127.0.0.1:8732/logo.svg"}' | shenle-api-cli send
```

```
[OK] send: 200 GET http://127.0.0.1:8732/logo.svg elapsed=62ms
     result_file=C:\Users\...\Temp\shenle-api-results\20261123-101803-f46ce053.json
```

它把 `{request, response, meta}` 三段落成 JSON——这正是「录制 → 断言 → 报告」链条里的最小一环。

## 4. 本章实操

`labs/ch46-toolchain/`：

| 内容 | 说明 |
| --- | --- |
| `apps/` | 6 个可安装工具 + 3 个技能内置脚本，源码原样保留 |
| `.claude/skills/` | 22 个技能的原始定义 |
| `test_toolchain.py` | 7 条自检：技能目录与 SKILL.md 一一对应、每个 `SKILL.md` 有 frontmatter、命令已注册、`--version` 可用、源码在位、命名已净化 |
| `ch46_runner.py` | 执行计划的最小实现：读 `meta.yaml` → 串行跑 flows → 按 type 分发 → 变量池传值 → 落报告 |
| `ch46_extras.py` | 本章新增的演示脚本（纯标准库）：目录链路、变量优先级、401 失败演练 |
| `examples/project_data/` | 一套能跑的 AIQE 目录结构（计划 / 编排 / 用例 / 动态函数 / 环境变量） |
| `test_ch46_runner.py` | 16 条：变量优先级、`$.` 抽取、失败即中止、退出码、dry-run 不联网 |
| `conftest.py` | 把 `apps/` 排除出测试收集 |

```bash
python -m pytest labs/ch46-toolchain -q
# 23 passed（7 条工具链自检 + 16 条 runner）
```

自检里有一条专门查命名：整个工具链（文件名 + 文件内容）不允许残留旧厂牌字样。这条测试是**先失败后通过**——第一次跑出 131 个文件、37 个路径要改，改完才绿。

## 4.1 让 runner 真跑一遍

规约落到代码只需要三个文件：计划、编排、用例各一份，外加一个动态函数和一份环境变量。
`labs/ch46-toolchain/examples/project_data/` 就是这套最小样本：

```
AI-自动化测试计划/plan-api-demo/meta.yaml      # environmentKey、flows[]
AI-自动化测试编排/flow-login.yaml              # case_flows[].tasks[]：动态函数 → 登录 → 改昵称
AI-自动化测试用例/api/user/正常登录.yaml        # case_id、request、input_datas、output_datas、expected
AI-动态函数管理/通用工具/generate_nickname.py   # 首行 META + execute(**kwargs)
AI-环境变量/示例-测试/env_var.yaml              # 扁平 key，供 {{var}} 解析
```

起一个本地被测服务，然后跑：

```bash
python scripts/ch46_demo_server.py          # 另一个窗口，监听 127.0.0.1:8765
python labs/ch46-toolchain/ch46_runner.py \
  --project labs/ch46-toolchain/examples/project_data --plan plan-api-demo
```

2026-12-11 在本机实跑的完整输出（未删改，行尾是实际耗时）：

```text
[flow] 登录并改昵称 -> pass
  [PASS] 生成昵称 (14ms)
  [PASS] 正常登录 (0ms)
  [PASS] 更新昵称 (15ms)
结论：pass
报告：E:\ailearning\shenle-ai-qa\labs\ch46-toolchain\examples\project_data\AI-自动化测试计划\plan-api-demo\result-20261211-161828.yaml
```

三条任务为什么能串起来：第一任务把 `new_nickname` 写进变量池的「新昵称」，第二任务从响应里按 `$.data.token` 抽出「登录Token」，第三任务的 <code v-pre>Authorization: Bearer <span v-pre>{{登录Token}}</span></code> 和 <code v-pre>nickname: <span v-pre>{{新昵称}}</span></code> 才渲染得出来。变量优先级是**池 > task.input_datas > case.input_datas > env**（`labs/ch46-toolchain/ch46_runner.py:294`），所以用例里写的 `stale-token` 会被前一步的真实 token 覆盖——这条有测试盯着（`test_variable_priority_*`）。

报告里 `variables` 段落就是链路留下的证据：

```yaml
status: pass
environment: 示例-测试
variables:
  新昵称: user_2189
  登录Token: demo-token-123
```

「正常登录 (0ms)」不是测出来的 0，是这次请求在本机回环上快到不足 1 毫秒，取整成了 0。真实耗时以服务端日志或压测为准，别拿这个数字做性能结论。

## 4.2 五类目录怎么组织：计划不写用例，编排不写请求

`examples/project_data/` 下五个目录名不是随手起的，它们和 runner 里的五个常量一一对应（`labs/ch46-toolchain/ch46_runner.py:33`）：

| 目录 | 放什么 | 谁引用它 | 不写什么 |
| --- | --- | --- | --- |
| `AI-自动化测试计划/` | 一个子目录 = 一份计划，`meta.yaml` 声明环境与编排列表 | `find_plan` 按目录名找（`labs/ch46-toolchain/ch46_runner.py:158`） | 不写请求细节 |
| `AI-自动化测试编排/` | `case_flows[].tasks[]`，任务顺序与 `source_id` | `meta.yaml` 的 `sourceFlowFile` | 不写 URL、不写断言 |
| `AI-自动化测试用例/` | 按 `api/` 等类型分目录，一份 YAML 一个 `case_id` | 编排里的 `source_id`，`find_case` 按 `case_id` 匹配（`labs/ch46-toolchain/ch46_runner.py:173`） | 不写「先跑哪个」 |
| `AI-动态函数管理/` | 首行 META + `execute(**kwargs)` 的 Python 文件 | 编排里的 `source_id`，按 `function_code` 匹配（`labs/ch46-toolchain/ch46_runner.py:186`） | 不写业务流程 |
| `AI-环境变量/` | `<environmentKey>/env_var.yaml`，扁平 key | `meta.yaml` 的 `environmentKey`（`labs/ch46-toolchain/ch46_runner.py:165`） | 不写用例专属数据 |

把这五层串起来的实际链路（`ch46_extras.py` 的 `structure` 段真读出来的）：

```text
项目根：labs\ch46-toolchain\examples\project_data
[计划]   ...\AI-自动化测试计划\plan-api-demo\meta.yaml
         environmentKey=示例-测试  sourceFlowFile=flow-login.yaml
[编排]   ...\AI-自动化测试编排\flow-login.yaml
         case_flow=登录并改昵称，任务按顺序执行：
  -> 生成昵称  [dynamic-function]  ...\AI-动态函数管理\通用工具\generate_nickname.py  function_code=generate_nickname enabled=true
  -> 正常登录  [api]  ...\AI-自动化测试用例\api\user\正常登录.yaml
  -> 更新昵称  [api]  ...\AI-自动化测试用例\api\user\更新昵称.yaml
[环境]   ...\AI-环境变量\示例-测试\env_var.yaml  keys=api_project_url,test_username,test_password
```

**为什么拆五层，而不是一份大 YAML？** 因为改动的频率不一样：环境（地址、账号）按部署换，用例（请求、断言）按需求换，编排（顺序）按场景换，计划（跑哪些编排）按发版节奏换。拆开之后，切环境只动 `env_var.yaml`，同一批用例能被三条编排复用；合成一份大文件，改一个地址要动全量文件，diff 里全是噪音，也做不了「同一用例多场景复用」。

代价也要说清楚：五层意味着四跳引用，任何一跳写错都表现为「找不到」，所以 runner 的报错必须带路径。`find_case` 找不到时会把整个用例目录打出来（`labs/ch46-toolchain/ch46_runner.py:183`），`find_plan` 会打出拼出来的绝对路径（`labs/ch46-toolchain/ch46_runner.py:161`），就是为了让人不用猜。

还有一个容易误会的地方：**用例文件名不参与匹配**。`find_case` 遍历目录、读 YAML、比 `case_id`（`labs/ch46-toolchain/ch46_runner.py:178`），所以 `正常登录.yaml` 改名叫 `login.yaml` 不影响执行；反过来，两份文件写同一个 `case_id`，谁排在前面谁生效。测试 `test_case_lookup_by_case_id_not_filename` 锁的就是这一点。

## 4.3 变量解析：四级优先级，谁覆盖谁

`resolve_factory` 里的顺序就是全部规则（`labs/ch46-toolchain/ch46_runner.py:294`）：

1. 变量池 `pool`——前序任务写进来的运行时值；
2. `task.input_datas`——编排里这一条任务显式传的；
3. `case.input_datas`——用例自带的默认值；
4. `env`——环境文件里的扁平 key。

四层都没有，直接抛「变量未绑定」，并且把占位符名字原样打出来（`labs/ch46-toolchain/ch46_runner.py:305`），不会静默变成空串。这一点很关键：空串会让请求「看起来发出去了」，断言却查不出根因。

值的写入只有两个口子：

- 动态函数：META 里 `outputs` 的 `key` → `name` 映射，执行完把 `produced[key]` 写进池（`labs/ch46-toolchain/ch46_runner.py:430`）；
- 接口任务：`output_datas[].value` 以 `$` 开头就按 JSONPath 抽，否则当模板渲染（`labs/ch46-toolchain/ch46_runner.py:455`）。

`ch46_extras.py` 的 `priority` 段造了四个最小项目，同一层里同时给 `probe` 赋值，用真 runner 的 `--dry-run` 把渲染结果打出来：

```text
[OK ] 四层都给值（池里有前一步的产出）
      [DRY] 读变量 -> GET pool-value  => pool-value（期望 pool-value）
[OK ] 没有池变量，task 与 case/env 都给
      [DRY] 读变量 -> GET task-value  => task-value（期望 task-value）
[OK ] task 不再注入，case 与 env 都给
      [DRY] 读变量 -> GET case-value  => case-value（期望 case-value）
[OK ] 只留 env
      [DRY] 读变量 -> GET env-value  => env-value（期望 env-value）
```

两个细节值得单独记：

- 整个字符串就是一个占位符时，`render` 返回原值而不是 `str()`（`labs/ch46-toolchain/ch46_runner.py:97`），所以数字、布尔、列表能原样进 JSON body；写成 <code v-pre>id-<span v-pre>{{n}}</span></code> 才会拼成字符串。
- `--dry-run` 只渲染请求就返回 pass（`labs/ch46-toolchain/ch46_runner.py:443`），既不联网也不写报告。它验的是「变量能不能解析、URL 拼得对不对」，验不了「接口通不通、断言过不过」——别拿 dry-run 绿了当发布依据。

## 4.4 失败即中止与退出码 0 / 1 / 2

串行策略下，一条任务失败就 `break`，同一条 `case_flow` 里后面的任务不再执行，后面的编排也不再跑（`labs/ch46-toolchain/ch46_runner.py:369`、`labs/ch46-toolchain/ch46_runner.py:385`）。失败的那条任务会以 `status: fail` 落进报告，`error` 是异常原文；未预期异常还会带三行栈（`labs/ch46-toolchain/ch46_runner.py:378`），避免「报告全绿但其实没跑」。

退出码只有三个，和「失败」不是一回事（`labs/ch46-toolchain/ch46_runner.py:39`）：

| 退出码 | 含义 | 谁产生 | 典型场景 |
| --- | --- | --- | --- |
| `0` | 全通过 | `main` 末尾按 `report["status"]` 返回（`labs/ch46-toolchain/ch46_runner.py:518`） | 计划跑完，所有断言过 |
| `1` | 有用例失败 | 同上；`TaskError` / 断言失败 | 接口 401、字段为空、期望值不符 |
| `2` | 计划或配置本身有问题 | `RunnerError` 被 `main` 捕获（`labs/ch46-toolchain/ch46_runner.py:505`） | 计划目录不存在、`environmentKey` 缺失、YAML 写坏 |

`2` 单独留出来的意义：CI 里「配置错」要人改文件，「用例失败」要找开发，两者的值班对象不同。都返回 1 的话，流水线只能报「红了」，分不清该找谁。

失败演练不是嘴上说说。`ch46_extras.py` 的 `fail401` 段起一个只回 401 的替身登录服务，把临时副本的 `api_project_url` 指过去，再用真 runner 跑（`labs/ch46-toolchain/ch46_extras.py:304`）。2026-12-11 的实跑输出（按原始行摘录，略去一次性的临时报告路径）：

```text
[flow] 登录并改昵称 -> fail
  [PASS] 生成昵称 (31ms)
  [FAIL] 正常登录 (0ms)
         用例 a1b2c3d4e5f647899aabbccddeeff001：expected status 200, got 401
结论：fail
退出码：1（1 = 有用例失败）

报告里的任务数：2（应为 2：第三条不该执行）
报告 error：error: 用例 a1b2c3d4e5f647899aabbccddeeff001：expected status 200, got 401
```

`error` 的格式由 `_assert` 拼出来：`用例 <case_id>：expected status <期望>, got <实际>`（`labs/ch46-toolchain/ch46_runner.py:472`）。带 `case_id` 而不是文件名，是因为同一份用例可能被多条编排引用，报文件名会指错地方。

**为什么失败要立即中止，而不是「跑完再汇总」？** 因为串行链路里的后一条任务依赖前一条的产物：登录没拿到 token，改昵称必然拿 `stale-token` 去撞 401，再跑只会多两条假失败，把真正的第一个错误埋掉。立即中止 + 只留两条任务，是让报告的第一条失败就是根因。代价是看不到「全量失败面」，所以真实平台常见做法是「同一 plan 内 fail-fast，plan 之间并行汇总」。

## 4.5 报告是接口：一份 YAML 里有什么

runner 的产物不是给人看的日志，而是给 CI、给下一轮 agent 读的结构化接口。全通过那次跑出来的报告原文（`result-20261211-161828.yaml`）：

```yaml
plan_id: plan-api-demo
started_at: '2026-12-11T16:18:28'
finished_at: '2026-12-11T16:18:28'
status: pass
environment: 示例-测试
variables:
  新昵称: user_2189
  登录Token: demo-token-123
flows:
- sourceFlowFile: flow-login.yaml
  case_flow: 登录并改昵称
  status: pass
  tasks:
  - title: 生成昵称
    type: dynamic-function
    status: pass
    duration_ms: 14
  - title: 正常登录
    type: api
    status: pass
    duration_ms: 0
    response_excerpt: '{"code": 0, "data": {"token": "demo-token-123"}}'
  - title: 更新昵称
    type: api
    status: pass
    duration_ms: 15
    response_excerpt: '{"code": 0, "data": {"nickname": "user_2189"}}'
```

字段和它们的来源：

| 字段 | 谁写 | 拿来干什么 |
| --- | --- | --- |
| `status` | 任务失败时置 `fail`（`labs/ch46-toolchain/ch46_runner.py:368`） | CI 只看这一个字段决定红绿 |
| `variables` | 结束时 `dict(pool.values)`（`labs/ch46-toolchain/ch46_runner.py:397`） | 排查「token 到底传没传进去」 |
| `flows[].sourceFlowFile` | 编排文件名（`labs/ch46-toolchain/ch46_runner.py:347`） | 从报告跳回编排 |
| `tasks[].duration_ms` | `time.monotonic()` 差值（`labs/ch46-toolchain/ch46_runner.py:411`） | 粗看哪一步慢；fail 行是 0 |
| `response_excerpt` | 响应文本前 200 字（`labs/ch46-toolchain/ch46_runner.py:465`） | 不翻原始日志也能看返回 |

注意 `response_excerpt` 是截断的（`labs/ch46-toolchain/ch46_runner.py:465` 的 `[:200]`），只够判形，不够做全量比对；要完整响应得自己加落盘。另外 `variables` 会把 token 原样写进报告——演示环境无所谓，真环境要么脱敏、要么别把报告当公开产物。

## 4.6 本章验收：四条命令

改完笔记和脚本，用这四条自证，不靠口头保证：

```powershell
cd E:\ailearning\shenle-ai-qa
.\.venv\Scripts\python.exe labs\ch46-toolchain\ch46_extras.py
.\.venv\Scripts\python.exe -m pytest labs\ch46-toolchain -q
.\.venv\Scripts\python.exe scripts\_check_notes_links.py
$env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -c "from pathlib import Path; print(len(Path('notes/ch46-toolchain.md').read_text(encoding='utf-8').splitlines()))"
```

跑一次的真实结果（耗时会浮动，下面是一次实测的快照）：

```text
三段演示结束：目录能对上、优先级能证、失败能收场。
23 passed in 3.22s
引用总数 904，问题 0
421
```

四条分别盯住：演示脚本能自证结论、lab 测试不回退、笔记里的 `文件:行号` 全部命中（越界或文件不存在都会报）、行数达标。第三条最容易漏——改了代码不更新行号，链接检查会立刻红。（上面那行的总数是全仓库 `notes/` 的合计，是本次跑到的快照；别章增减、本章增删引用都会带动它，本章是否通过只看「问题 0」。）

## 5. 常见坑

1. **直接 `python src/xxx/cli.py` 会报 `ModuleNotFoundError`**。这类包用 `src/` 布局，不安装就没有包路径，必须 `pip install -e`。
2. **vendor 源码里的 `tests/` 会被本仓库 pytest 收走**，撞模块名后直接中断收集。用 `collect_ignore_glob` 隔离，别去改别人的测试。
3. **`__pycache__` 会拖住改名**：改了源码名，旧 `.pyc` 里还是老名字，扫描会误报。先删缓存再校验。
4. **交互式录制不能进 CI**：`web-record record` 要人点 SNAP，`device-record` 要真机。自动化只能覆盖 `send`、`check`、`plan` 这类非交互子命令。
5. **失败任务的 `duration_ms` 是 0，不是真实耗时**：失败分支直接构造 `TaskResult(..., duration_ms=0, ...)`（`labs/ch46-toolchain/ch46_runner.py:364`）。拿报告做性能统计时要把 fail 的行剔掉，否则均值会被拉低。
6. **动态函数返回的 key 和 META 对不上时是静默跳过**：`if key in produced` 才写池（`labs/ch46-toolchain/ch46_runner.py:431`），写错 key 不会报错，只会在下一条任务里变成「变量未绑定」。改函数时先对一遍 META 的 `outputs`。
7. **同一秒跑两次会覆盖报告**：文件名用 `%Y%m%d-%H%M%S`（`labs/ch46-toolchain/ch46_runner.py:401`），秒级时间戳。连续重跑要么隔一秒，要么先把旧报告移走。
8. **`--dry-run` 过了不等于接口通**：它只渲染请求（`labs/ch46-toolchain/ch46_runner.py:443`），不建连接。发布前必须至少真跑一次带网络的全链路。

## 6. 自测

1. 为什么技能层和命令层要分开？合成一个文件行不行？
2. 六个工具为什么用 `--no-deps` 安装？
3. 只验证「命令能打印 usage」够不够？还要验什么？
4. 为什么 vendor 目录必须排除出测试收集？
5. 用例是按文件名找还是按 `case_id` 找？这个选择带来什么好处和什么坑？
6. 变量池里的值有哪两个写入点？各举一个字段名。
7. 一条任务失败后，后面的任务还会跑吗？为什么这样设计？
8. 退出码 `1` 和 `2` 有什么区别？CI 里为什么要分开？
9. `--dry-run` 验的是什么、不验什么？

## 附：自测答案

1. 分开是因为**技能是给模型的，命令是给 shell 的**。技能要随模型/Agent 切换，命令要随依赖和环境切换；合成一个文件后，改一段提示词就得动可执行代码，两边都难维护。
2. 因为宿主项目已经有 `requests`/`playwright`/`mitmproxy` 等依赖，`--no-deps` 避免 pip 再去解析一遍可能冲突的版本；依赖统一由项目 `.venv` 管。
3. 不够。usage 只证明「入口能进」。要再验三件事：`--version` 一致、关键子命令能完成一次真实动作（如 send 返回 200）、产物落盘可读。
4. 因为 vendor 测试自带同名模块与外部依赖，混进主测试集会造成收集冲突和误报；排除后主仓库的测试仍然只覆盖自己写的代码，vendor 保持原样可追溯。
5. 按 `case_id` 找（`find_case` 遍历目录读 YAML 比对，`labs/ch46-toolchain/ch46_runner.py:178`）。好处是重命名/移动文件不影响执行，编排只认业务 id；坑是两份文件写同一个 `case_id` 时后者不报错，只有排序在前的那份生效。
6. 两个：动态函数执行完按 META `outputs` 的 `key→name` 写池（`labs/ch46-toolchain/ch46_runner.py:430`）；接口任务按 `output_datas[].value` 抽 `$.` 或渲染后写池（`labs/ch46-toolchain/ch46_runner.py:455`）。前者解决「造数据」，后者解决「传 token」。
7. 不会。串行策略下 `break` 掉当前编排，并且外层也停（`labs/ch46-toolchain/ch46_runner.py:369`、`labs/ch46-toolchain/ch46_runner.py:385`）。因为后一条任务通常依赖前一条的产物，继续跑只会把第一个真错误埋在一堆假失败下面。
8. `1` 是用例失败——测试对象有问题，找开发；`2` 是计划/配置错误——目录不存在、`environmentKey` 缺失、YAML 写坏，找写计划的人。CI 里分开才能自动路由给不同的值班对象。
9. 验变量解析和 URL 渲染，不联网、不写报告（`labs/ch46-toolchain/ch46_runner.py:443`）。不验接口连通性、状态码、业务字段，所以 dry-run 绿了只能说明「计划能读、模板能渲染」。

## 学生常问

**Q：这些工具和前面 40–45 章自己写的平台冲突吗？**

A：不冲突，是两种路径。前面是自己实现（可控、可测、能改），这一章是接现成工具链（省时间、覆盖广）。真实项目里常见组合是：**录制用现成工具，执行和报告接自己的平台**。

**Q：为什么只装了 6 个，另外 3 个不装？**

A：另外三个不是独立命令。`shenle-report-generate-html` 是技能里的渲染脚本；`shenle-ai-test-runner` / `shenle-test-runner` 更特殊——它们原本只有 `SKILL.md` 这份**执行规约**，没有任何可执行代码，所谓「跑一遍」其实是让 agent 照着规约一步步手工调命令。本章补上了最小实现 `ch46_runner.py`：规约里能自动化的那部分（读计划、按 type 分发、变量池传值、断言、落报告）变成代码，剩下判断仍留给 agent。

**Q：`shenle-test-runner` 是一整套 agent 实现的吗？**

A：不是。它先是**规约**（`SKILL.md` + `references/detail.md`），规定「计划长什么样、变量怎么解析、失败怎么算」；执行者可以是 agent，也可以是任何按规约写的程序。本仓库在 ch46 里提供了一个最小实现，边界写死在 `--help` 里：**只做 `api` 与 `dynamic-function`**，`web` / `app` 两类任务直接报错并指向 `shenle-web-cli` / `shenle-android-cli`。判断它是「规约」还是「agent」很简单——看有没有能把一条计划从头跑到尾、并且自己产出退出码的程序；只有提示词的不算。

**Q：工具都装了，但没真机、没有视觉模型，还能验什么？**

A：验不依赖外部条件的部分：命令注册、版本、参数解析、`api-cli send` 这种纯 HTTP 动作、报告渲染。设备类与视觉类留 `pytest.mark.device` / 需要 key 的跳过，和前面章节的做法保持一致。

**Q：为什么只支持串行，不能并行跑任务？**

A：`meta.yaml` 里写了 `executionStrategy`，不是 `serial` 就直接报「暂不支持」（`labs/ch46-toolchain/ch46_runner.py:334`）。不是偷懒：变量池是有顺序的，后一条任务要用前一条抽出来的 token，并行就得先做依赖图、再解决同名变量写冲突。真实平台里并行的粒度通常在 plan 之间（互不共享变量池），而不是同一编排内的 task 之间。

## 面试题

**Q：让你把一套第三方测试工具接进团队平台，你怎么评估？**

A：四个维度。① **接口**：是命令还是库，能不能非交互调用；② **产物**：落盘格式是否结构化（JSON 优于日志）；③ **依赖**：是否引入重组件（浏览器、代理、设备）；④ **可替代性**：技能与执行是否解耦，换模型要不要改代码。

**Q：为什么强调「注册」这一步，而不是把工具目录加到 PATH？**

A：注册（`pip install -e`）会生成入口脚本、写入元数据，`pip list` 和 `importlib.metadata` 都能查到，可复现、可卸载；加 PATH 只是碰巧能跑，换机器就散架。

**Q：工具链落地失败的典型原因是什么？**

A：不是「工具不好用」，而是**验证停在第一步**：装完看到 usage 就宣布成功，没有跑出一条真实业务结果。所以验收标准要写成「一条命令 + 一个真实响应 + 一份落盘产物」。

**Q：怎么证明你接进来的是一套工具链，而不是「一个会说话的模型」？**

A：拿同一份计划连跑两次，比对退出码与报告结构；再故意让一条用例失败，看它是否给出 `1`、是否只留到失败那条、报告里有没有 `error`。模型可以模仿报告文案，但模仿不了 `raise SystemExit(1)`。

## 延伸知识

- `render` 对「整串就是一个占位符」做了类型保留（`labs/ch46-toolchain/ch46_runner.py:97`）：<code v-pre>"{{n}}"</code> 返回 `3` 而不是 `"3"`，所以数字能原样进 JSON；一旦外面包了字（<code v-pre>id-<span v-pre>{{n}}</span></code>），结果必然是字符串。
- `urllib_client` 把 4xx/5xx 也当「有响应」返回（`labs/ch46-toolchain/ch46_runner.py:227`），状态码交给断言去判。客户端不替业务决定「401 算不算错」，这是分层的关键：换客户端不影响判定逻辑。
- `find_case` 每次都全目录扫描（`labs/ch46-toolchain/ch46_runner.py:178`），用例上千条时是 O(n) 的重复 IO。真要上规模，得先建 `case_id → path` 的索引，再谈并行。
- 报告文件名用秒级时间戳（`labs/ch46-toolchain/ch46_runner.py:401`），同一秒内重跑会互相覆盖；要留全量历史，就把报告改成「时间戳 + 计划名 + 序号」或直接写进结果库。
- 演示脚本 `ch46_extras.py` 本身不 import runner，而是用 `sys.executable` 起子进程（`labs/ch46-toolchain/ch46_extras.py:80`）。这样做的好处是：演示看到的是真进程的真退出码，而不是在同一进程里调用函数后自己编一个返回值。
