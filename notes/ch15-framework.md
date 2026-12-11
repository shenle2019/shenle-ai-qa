# 第 15 章 · 收口：一个能交给别人的框架

前七章是零件，这一章把它们装成一台机器：**别人 clone 下来，改一行配置就能跑**。

这句话有两个可验收点：「别人」= 不用问作者；「一行配置」= 换环境零改文件。本章末尾用五条标准把它拆成能勾选的清单，每条都给验证命令。

## 1. 目录

真实目录如下，行数是 `(Get-Content 文件).Count` 实测，不是规划：

```text
labs/ch15-framework/
├── fw_config.py              30 行  环境与开关（local / staging / ci）
├── fw_client.py              78 行  HttpClient（超时、重试、日志、异常）
├── fw_api.py                 64 行  Users / Files / Batch 三个语义对象
├── data/users.csv             3 行  用例数据
├── run.py                    38 行  CLI：选环境、选标记、出报告
├── tests/test_framework.py   85 行  7 条用例
└── ch15_extras.py           290 行  本章新增：四个可观测演示
```

四层各管一段，边界看「它不知道什么」：

| 文件 | 只做 | 不知道 |
| --- | --- | --- |
| `fw_config.py` | 读环境名、拼 `Settings` | 请求长什么样 |
| `fw_client.py` | 发请求、重试、把失败包成 `ApiError` | 用户、文件为何物 |
| `fw_api.py` | URL + 字段 → 方法 | 连的是哪台机器 |
| `run.py` | 解析参数、装配、调 pytest | 任何断言 |

分层的好处不是目录整齐，是**改动半径**：改域名只碰 `fw_config.py`，加接口只碰 `fw_api.py`，换数据集只碰 `data/`。判断结构好不好还是那个问题：**换环境要改几个文件？** 答案应该是零。

### 一次请求怎么穿过四层

把 `Users.create` 拆开看，一次调用经过四个文件，每层只加一件事：

```text
用例                 users.create("qa_fw")
fw_api.py:24-25      POST /api/users  {"name": ..., "role": ...}
fw_client.py:74-75   post() → request()
fw_client.py:48      拼 base_url：http://127.0.0.1:8000 + /api/users
fw_client.py:50-68   循环：拿响应 → 5xx 才重试（GET/PUT/DELETE），4xx 立刻抛
fw_client.py:66-67   raise ApiError("POST /api/users -> 422: {...}")
```

这条链的价值在**定位**：报错长什么样，就知道断在哪一层。

- `未知环境：nope（可选 local, staging, ci）` —— 配置层，`fw_config.py:28` 抛的，压根没发请求；
- `POST /api/users -> 422: {"error": "name is required"}` —— 客户端层，`fw_client.py:13` 拼的消息，含方法、路径、状态码、响应体前 160 字；
- `AssertionError: assert 0 == 3` —— 用例层，通路没问题，是数据或断言写错了。

`tests/test_framework.py:47-49` 演示了第三层的写法：`pytest.raises(ApiError)` 之后断言 `exc.value.status == 404`，而不是断言消息字符串——文案会改，状态码才是契约。

### 什么时候不值得抽这四层

四层不是免费的：多一层间接，调试时多跳一次文件。判断标准是重复次数——同一种「拼 URL + 判状态码 + 解 JSON」在三条以上用例里出现，才值得抽 `fw_api.py`；只有一条用例时，直接 `requests.post` 更清楚。

`fw_client.py` 同理。超时、重试、错误格式这三件事，在没有统一封装时每条用例都要重复一遍，且改一次要改 N 处；一旦重复出现，抽层立刻回本。反过来，如果项目只有五个接口、跑一次就完，把四层全搭起来是过度设计——框架的复杂度应该由「改动的次数」买单，而不是由「看起来专业」买单。

一个现状要先讲：原计划的 `README.md` 不存在。按第 9 节的标准，这是当前唯一没达标的交付项——「新人 10 分钟跑起来」不能靠口头说明。

## 2. 配置要能被覆盖

`fw_config.py` 全部 30 行，核心是 `Settings` + `load()`：

```python
@dataclass(frozen=True)
class Settings:              # fw_config.py:9-14
    name: str
    base_url: str
    timeout: float = 5.0
    retries: int = 1

ENVS = {                     # fw_config.py:17-21
    "local": Settings("local", "http://127.0.0.1:8000"),
    "staging": Settings("staging", "https://staging.example.com", retries=2),
    "ci": Settings("ci", "http://127.0.0.1:8000", retries=2),
}

def load(env: str | None = None) -> Settings:
    name = env or os.getenv("TEST_ENV") or "local"                    # :25
    base = ENVS.get(name)
    if base is None:
        raise SystemExit(f"未知环境：{name}（可选 {', '.join(ENVS)}）")   # :27-28
    override = os.getenv("TEST_BASE_URL")
    return Settings(base.name, override, base.timeout, base.retries) if override else base  # :29-30
```

`ch15_extras.py:84` 的 `demo_config()` 把五种输入各跑一遍，`ch15_extras.py:117` 打印成表。真跑输出：

```text
输入                          name      base_url                      timeout  retries
默认（什么都不给）                   local     http://127.0.0.1:8000         5.0      1
--env staging（命令行）          staging   https://staging.example.com   5.0      2
TEST_ENV=ci（环境变量）           ci        http://127.0.0.1:8000         5.0      2
再叠 TEST_BASE_URL=…:9999     staging   http://127.0.0.1:9999         5.0      2
TEST_ENV=""（空串）             local     http://127.0.0.1:8000         5.0      1
```

（中文列宽随终端变，数值以你机器上的输出为准；`timeout` 全是 5.0，因为没有任何来源覆盖它。）

表里三件事值得逐行读：

1. 命令行盖住了环境变量：第二行 `--env staging` 时外面还留着 `TEST_ENV=ci`，最终是 staging；
2. `TEST_BASE_URL` 只换地址：第四行 URL 变成 9999，`retries` 仍是 staging 的 2；
3. 空串等于没给：第五行 `TEST_ENV=""` 落回 local。

### 配置层的测试怎么写

`load()` 是纯函数：只读环境变量、只返回 dataclass，不发请求。这类代码不用起服务、不用网络，毫秒级就能测完，`ch15_extras.py:84` 的 `demo_config()` 就是这组测试的可视化版。

五个用例覆盖所有分支：默认、命令行、环境变量、地址覆盖、空串。断言都很硬：

```python
assert load().name == "local"
assert load("staging").retries == 2
assert load("staging").base_url.startswith("https://")
```

现状是 `labs/ch15-framework/tests/` 下只有 `tests/test_framework.py` 一个文件，没有 `test_config.py`——这是本章第二个测试空档。配置是所有用例的入口，它坏了所有用例跟着错，却最容易被漏测，因为「看起来太简单」。

## 3. 为什么优先级是「命令行 > 环境变量 > 默认」

三个来源对应三种「变更半径」，半径小的必须赢：

- **默认值**写在 `ENVS` 里，改它要提交代码，影响所有人；
- **环境变量**改进程，CI 里按 job 注入，一行 matrix 一个环境，不动文件；
- **命令行**只改这一次运行，本地临时指向另一台机器，关掉终端就没了。

如果默认值优先，CI 想临时指向 staging 就得改代码提交；如果环境变量优先于命令行，`--env staging` 会静默失效，人以为切了环境、实际仍在打老地址——这类错误最难查，因为没有任何报错。

把顺序反过来，两种失败都能推演出来：

| 假设的优先级 | 场景 | 结果 |
| --- | --- | --- |
| 默认 > 环境变量 | CI 想指向 staging | 必须改代码提交，否则永远 local |
| 环境变量 > 命令行 | 本地想临时打 staging | `--env staging` 静默失效，实际打 local |

第二行更隐蔽：不报错、不警告，只有抓包或看服务端日志才发现地址不对。所以优先级不只是排序，还是**可观测性**问题——错的顺序会让错误无声。

`or` 链（`fw_config.py:25`）把优先级压成一行，代价是语义比 `if` 链模糊：`""`、`0`、`None` 都被当成「没给」。空串落回 local（实测第五行）在 shell 里很常见——`TEST_ENV=` 或 CI 里变量定义为空时就是这样。知道这一点，就不会把「我明明设了变量」当 bug 查半天。

第二个边界在 `fw_config.py:29-30`：覆盖只做 `base_url` 一个字段。`TEST_BASE_URL` 存在时，`timeout`/`retries` 仍取环境自带值。想改超时目前没有变量，只能扩 `load()` 或加字段——这是有意的：变量越少，组合越少，出问题时越好复现。需要临时调超时时，正确做法是在用例里构造 `HttpClient(timeout=...)`，而不是再加一个全局变量。

为什么不用 YAML？三个环境四个字段，`dataclass` 30 行就够；引入 YAML 多一个依赖、多一层解析错误面，还要处理「配置文件找不到」时的默认值。配置的复杂度该跟环境数量成正比，而不是跟「配置框架」的想象力成正比。

冲突时最怕「不知道最终用了谁」。低成本做法：入口启动时把最终 `Settings` 打一行（`ch15_extras.py:117` 的表格就是这件事的放大版），CI 日志里就能看到 name 与 base_url。别直接打印整个 dataclass 的 repr——以后加了密钥字段，会被原样写进日志。

### 为什么 Settings 是 frozen

`fw_config.py:9` 写的是 `@dataclass(frozen=True)`，`ENVS` 是模块级常量，所有用例共享同一份。可变对象在这里是隐患：某个用例顺手 `settings.base_url = "..."`，后面的用例全部跟着跑偏，而且不报错。

frozen 还解释了 `fw_config.py:30` 的写法：覆盖地址时**重新构造**一个 `Settings`，而不是改字段。多写一行构造，换来「配置在任何时刻都只有一份确定值」——这种不可变性是测试可重复的前提。

## 4. 上传下载：两个必测点

`fw_api.py:35-39` 的封装只有两行有效代码：

```python
def upload(self, name: str, payload: bytes, content_type: str = "text/plain") -> dict:
    return self.c.post("/api/upload", files={"file": (name, payload, content_type)}).json()

def download(self, name: str) -> bytes:
    return self.c.get(f"/api/files/{name}").content
```

必测的不是「能传」，而是两条失败边界与一条内容边界：

1. **非 multipart 被拒**（415）：`client.post("/api/upload", json=...)` 必须拿 415，见 `tests/test_framework.py:60-63`；
2. **下载字节与上传一致**：`tests/test_framework.py:52-57` 断言 `meta["size"] == len(payload)` 且 `files.download(...) == payload`。

415 这条为什么必须单独写？因为拒绝路径和成功路径不是同一段代码。`labs/_shared/mini_api.py:387-391` 里，非 multipart 时要先把请求体读干净再返回 415，注释写明了原因：不读干净，同一个连接上的下一个请求会错位。只测成功路径，这段分支永远不执行，等你换上 keep-alive 的压测或网关时才炸。

第二组断言为什么是「与 `payload` 相等」而不只是「大小对」？`size` 只证明服务端数对了长度；下载回来再比一次，才证明内容没被改写、没被截断、没串到别的文件。上传下载的 bug 十有八九出在编码与命名上，「长度一致但字节不同」是常见形态——文本模式换行被转换、编码被猜错，都会这样。

样本和坏数据怎么准备，见下一节——共同标准是「小到能打印、脏到能触发分支」。

### 样本与临时目录

上传用例的样本要小、要能一眼比对。`tests/test_framework.py:54` 用 `b"hello framework"`（15 字节），失败时 pytest 直接打出两边字节；用几 MB 的图片，日志里只剩一句「对象不同」。

坏数据用 `tmp_path` 现造，不往仓库塞 fixture：`tests/test_framework.py:74-75` 在临时目录写 `bad.csv`，跑完由 pytest 清理。仓库里的 `data/users.csv` 只放「应该成功」的基线数据，两类数据分开，才不会出现「为了测失败把基线改坏」。

### content_type 为什么显式传

`fw_api.py:35` 的 `content_type` 默认是 `"text/plain"`，调用方可以不传，但要意识到「不传」等于把内容类型交给库去猜。服务端如果按白名单校验，猜出来的类型可能不在名单里，报错信息还会指向「文件类型不支持」，而不是「你没传类型」。

显式传的另一个好处是可读：`files.upload("note.txt", payload, "text/csv")` 一眼能看出这条用例在测什么格式。测试代码里少一点隐式行为，失败时少一次猜测。

## 5. 批量导入导出

`fw_api.py:48-57` 的 `import_csv` 做三件事：按 `utf-8-sig` 打开、`DictReader` 逐行、单行失败不中断：

```python
with path.open(encoding="utf-8-sig", newline="") as handle:   # fw_api.py:50
    for row in csv.DictReader(handle):
        try:
            self.users.create(row["name"], row.get("role") or "tester")
            ok += 1
        except Exception as exc:                              # fw_api.py:55
            failed.append({"name": row.get("name"), "error": str(exc)[:80]})
return {"ok": ok, "failed": failed}                           # fw_api.py:57
```

对应的两条用例：`tests/test_framework.py:66-70` 断言 `ok == 3`、`failed == []`；`tests/test_framework.py:73-78` 造一行空 `name`，断言 `ok == 1`、`len(failed) == 1`。空名会在服务端拿 422，被 `except` 记进 `failed`，而不是让整个批次失败。

`utf-8-sig` 不是随手挑的：Excel「CSV UTF-8」导出的文件带 BOM，用 `utf-8` 读时第一列名会变成 `\ufeffname`，`row["name"]` 直接 `KeyError`。而这个 `KeyError` 会被宽 `except` 吞掉，变成一条 `failed`，错误信息还只截前 80 字——现场看起来像「每条数据都坏了」，实际是编码问题。

### 编码三选一

读 CSV 前先确认它从哪来，编码基本就定了：

| 来源 | 编码 | 读法 |
| --- | --- | --- |
| 程序自己写、Linux/macOS 导出 | UTF-8 无 BOM | `encoding="utf-8"` |
| Excel「CSV UTF-8」 | UTF-8 带 BOM | `encoding="utf-8-sig"` |
| 中文 Windows 的 Excel「CSV（逗号分隔）」 | 通常是 GBK | `encoding="gbk"`，或先转码 |

本章的 `data/users.csv` 是手写的 ASCII + UTF-8，`utf-8-sig` 读它不会错——对无 BOM 文件，`utf-8-sig` 就是普通 UTF-8。所以把它当统一默认值最省心，代价是「文件真有 BOM 时你察觉不到」，需要严格校验时再单独断言首字节。

判断有没有 BOM 不用装库：读前三个字节，等于 `b"\xef\xbb\xbf"` 就是有。

编码选对之后，还有「部分成功」的口径问题。这里的约定是：**单条 API 保持标准状态码**（空名 422），**批量层做聚合**（返回 `ok` 与 `failed` 明细），不把 207 塞进单条接口。这样单条接口的语义干净，批量层想怎么统计都行。

`export_csv`（`fw_api.py:59-64`）是反方向：`fieldnames` 取第一行的键，空列表时退回 `["name"]`。它没有对应的回读用例——这是当前测试的空档：导出后再 `import_csv` 一遍，才能证明导出的列名和导入的读取口径一致。

### 重复导入会怎样

`mini_api` 的创建接口没有唯一约束，同一份 CSV 导两次就有两份数据。`tests/test_framework.py:66-70` 只断言「本次导入成功 3 条」，没断言「再导一次总量还是 3」——这是第三个空档。要测幂等，得先让 `Users.create` 支持「按 name 查找或创建」，或在用例里先清空再导入。批量导入的幂等性靠接口设计，不靠测试兜底。

### 失败明细长什么样

`failed` 每条是 `{"name": ..., "error": ...}`（`fw_api.py:56`），`name` 用 `row.get("name")` 取，空值时是 `None` 而不是空串。用 `row["name"]` 会在这条上二次抛 `KeyError`；用 `.get` 才能安稳地把这条记进明细。

拿到明细后，报告层要处理 `None`：直接拼字符串会打出 `None`，看日志的人会以为文件名就叫 None。显示时统一成 `"<空>"`，并附上 CSV 行号——排查时行号比名字有用。

## 6. 为什么「用例数」要以收集器为准

人眼数 `def test_` 会错，原因有三个：参数化把一个函数展开成 N 个节点；`skip`/`xfail` 的用例仍被收集；文件名不匹配的模块根本不进来。所以用例数只有一个可信来源——pytest 自己的收集器：

```powershell
.\.venv\Scripts\python.exe -m pytest labs\ch15-framework -q --collect-only
```

真跑（`ch15_extras.py:126` 对同一目录执行）：

```text
7 tests collected in 0.56s
```

末行给总数，`-q` 模式下每个节点一行、格式是 `路径::函数[参数]`。`ch15_extras.py:123` 的 `demo_collect()` 数的就是「含 `::` 的行」，得到 7；按文件分组只剩 `labs/ch15-framework/tests/test_framework.py` 一个文件。

命名规则也在收集阶段生效。`pytest.ini:3` 写的是 `python_files = test_*.py *_test.py ch*_cases.py`，于是：

- `ch15_extras.py` 不被收集（名字不匹配），这也是它敢放在 `labs/ch15-framework/` 里的原因；
- 临时目录里 3 个文件、4 个 `test_` 函数，只收集到 3 条（`ch15_extras.py:136-148` 实测）：`helper_one.py` 里的 `test_hidden` 因文件名不匹配被跳过，`ch99_cases.py` 因 `ch*_cases.py` 被收进来；
- 1 个函数配 3 组参数，收集到 3 条（`ch15_extras.py:150-160` 实测），节点名是 `test_p[1]`、`test_p[2]`、`test_p[3]`。

最后一条是关键：**函数数 ≠ 用例数**。报告里的分母、CI 的预算、`-k` 过滤的命中数，全按节点算。用「代码里几个 def」估工期，参数化一多就估错。

要不要在 CI 里核对这个数？值得。`--collect-only -q` 不跑用例、几百毫秒，适合当冒烟的第一道闸：如果某次改动让收集数从 7 掉到 0（文件名改了、`conftest.py` 导入失败），后面所有「通过」都不可信。

核对只要一条命令，看末行数字：

```powershell
.\.venv\Scripts\python.exe -m pytest labs\ch15-framework -q --collect-only
```

数字对不上预期时，先看完整输出里哪个文件消失了：`-q` 只给结果，`-v` 才给原因（为什么某个模块导入失败、被跳过）。把这一步放在 smoke 之前，日志里「用例被改名」和「用例真失败」就长得不一样了。

## 7. 为什么报告要落盘成文件

终端输出是最不可靠的证据：CI 日志会滚动、会截断、会过期，本地关掉窗口就没了。所以一次运行要留三份，各有各的读者：

| 产物 | 给谁看 | 本章怎么产生 |
| --- | --- | --- |
| stdout 末行 | 人，扫一眼红绿 | `pytest -q` 的 `7 passed in 1.13s` |
| junit XML | 机器、历史趋势 | `--junitxml=...`，`ch15_extras.py:172` |
| 退出码 | CI 的 if | 0 全过、1 有失败、2 配置问题 |

`ch15_extras.py:166` 的 `demo_run()` 真跑一遍，再从 XML 读聚合值（`tests`/`failures`/`errors`/`skipped`，`ch15_extras.py:177`），遍历每个 `<testcase>`（`ch15_extras.py:183`），再写一份 HTML（`ch15_extras.py:202`）和一份 `summary.json`（`ch15_extras.py:211`）。真跑输出：

```text
stdout 末行：7 passed in 1.13s
junitxml：tests=7 failures=0 errors=0 skipped=0
退出码=0；墙钟=2.08s
落盘：report.html 1259 字节；summary.json 196 字节
三份证据对账：stdout passed=7，junit 通过=7，退出码=0 -> 一致
```

为什么要对账？三份产物由三个环节产生：stdout 由终端插件写，junit 由 `--junitxml` 插件写，退出码由 `Session` 汇总。任何一环掉链子都会让它们不一致：`--junitxml` 没传进去、报告脚本读错文件、插件冲突、xdist 丢结果。对账一行代码，能在报告出错时立刻分清「是跑挂了」还是「是报告坏了」。

### junit 里有什么

`--junitxml` 产出标准 JUnit 格式，两层结构够用：

- `<testsuite tests= failures= errors= skipped=>`：聚合值，`ch15_extras.py:177` 读的就是这四个属性；
- `<testcase classname= name= time=>`：单个节点，子元素 `<failure>`/`<error>`/`<skipped>` 表示结果，`ch15_extras.py:183` 起遍历它取名字和耗时。

读聚合值而不是自己数 `<testcase>`，是因为 skip 和 xfail 在两种口径下含义不同；读属性等于跟 pytest 用同一套统计。`labs/ch14-report-assert/report.py` 也是这个思路，所以 `run.py:30-33` 直接把 XML 交给它，不再自己解析。

### 报告脚本只做三件事

`report.py` 的接口就两个参数：XML 路径、HTML 输出路径。读 XML → 渲染 → 写文件，不跑用例、不读配置、不发请求。单向设计的好处是可复用：历史 XML 随时能重新生成报告，不必重跑。

本章不重复实现报告，`run.py:30-33` 直接 `subprocess.call` 调它。自研报告最容易走偏的地方是「顺便统计一下耗时分布」「顺便画个趋势」，最后长成第二个框架——报告只回答「哪条挂了、为什么」，其余交给专门的工具。

落盘位置也要选。`run.py:25-26` 把 `report.xml` 写成 `HERE / "report.xml"`（绝对路径），从哪个目录调用都能找到；`ch15_extras.py` 则全部写进临时目录（`ch15_extras.py:136` 的 `tempfile.mkdtemp`），退出前不清理也不污染仓库。CI 里两者都要：仓库内不落产物，产物以 artifact 上传。

## 8. CI 要跑什么

```yaml
jobs:
  test:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install -r requirements.txt
      - name: smoke
        run: pytest labs/ch15-framework -q -m "not slow" --junitxml=report.xml
      - name: report
        if: always()
        run: python labs/ch14-report-assert/report.py report.xml report.html
      - uses: actions/upload-artifact@v4
        if: always()
        with: { name: report, path: report.html }
```

四条原则，每条都能在本仓库找到依据：

- **只跑不依赖外网的用例**：本目录 7 条全打在进程内的 `serve()`（`tests/test_framework.py:19-23`），不需要任何外部服务，所以结果稳定、可并行；
- **报告必须留档**：`if: always()`，失败时也要上传——最该看的报告恰好产生在失败时；
- **失败要能一眼看出哪条**：`-q` 只留结果行，junit 有节点名，HTML 有耗时，三层递进；
- **给超时**：`timeout-minutes`，卡死时不要等六小时。

时间预算：本地 7 条约 1.1 秒（`ch15_extras.py` 真跑 1.13s），CI 首跑含装依赖约 1–3 分钟，PR 门禁控制在 3–5 分钟。提交级 smoke 一旦超过 5 分钟，大家就会开始绕过它。

### flaky 怎么处理

失败重跑一次，能过就记「不稳定」并单独统计，不要把 `retries` 塞进断言逻辑。重跑只解决「偶发」，不解决「真失败」；连续三次都挂的用例，要么是产品 bug，要么断言写死了环境相关值（比如写死 local 的端口）。

更稳的做法是把外部依赖换成进程内假服务——本章 7 条用例能在 CI 上稳，就是因为 `serve()` 起在同一个进程里（`tests/test_framework.py:21`）。

退出码怎么用：CI 的 step 天然按退出码判红绿，所以**不需要**在 yaml 里再写「解析报告找 failed」。0 过、1 失败、2 配置问题——第 10 节有实测。

## 9. 怎么判断「框架成了」

五条标准，每条配一个验证动作，避免「感觉可以了」：

| 标准 | 怎么验证 | 现状 |
| --- | --- | --- |
| 新人 10 分钟能跑起来 | 只读 README 执行三条命令 | 未达标：README 不存在 |
| 加接口只动 `fw_api.py` + 一个 test | 看 diff 的文件数 | 结构支持，本章未新增接口实测 |
| 换环境只改 `--env` | 跑完看实际请求的地址 | 部分达标，见下 |
| 失败信息有状态码、响应体、期望值 | 看 `ApiError` 文案 | 达标：`fw_client.py:11-15` |
| CI 比本地慢不超过 2 倍 | 对比两处耗时 | 未验证：仓库还没接 CI |

第三行要展开。`run.py:17` 解析了 `--env`，但 `run.py:22-28` 组命令时没把它传进子进程环境；`tests/test_framework.py:26-27` 的 `client` fixture 也是直接用 `serve()` 的地址、没调 `load()`。也就是说，`run.py --env staging` 目前只影响它自己打印的「环境: staging」，用例仍然打本地。这是真实的装配缺口，修法：`subprocess.call(cmd, env={**os.environ, "TEST_ENV": args.env})`，fixture 改成 `load()` 拿 `base_url`。

这条比「框架看起来很完整」有用：五条里有一条只能部分勾选，说明「收口」还没收完。判断框架成熟度，看的就是这种「文档说支持、代码没接上」的缝。

### 收口之后先做哪三件

按上面的核对表，剩下的事只有三件，优先级从高到低：

1. **补 README**：三行命令 + 环境变量表（`TEST_ENV`/`TEST_BASE_URL`）+ 退出码语义。验证方式：找没看过仓库的人，只给他 README，看能不能跑通。
2. **把 `--env` 接上**：`run.py:28` 传 `env={**os.environ, "TEST_ENV": args.env}`，`tests/test_framework.py:26-27` 的 fixture 改成 `load()` 拿 `base_url`。验证方式：`--env staging` 后断言请求打到 staging，或至少断言 `load()` 返回的 name 是 staging。
3. **补三个空档**：`test_config.py`、导出回读、重复导入。验证方式：每个空档一条会失败的用例先写出来（红），再补实现（绿）。

三件都不大，但顺序不能反：README 先写，因为写的过程会逼你把「到底有哪些配置项、怎么退出」想清楚；想清楚之后，第 2、3 件才有明确的验收口径。

另外两条「未验证」也要诚实：加接口的改动半径是设计意图，没实际加过就不能算证据；CI 慢几倍要在真 CI 上量，本地量不出来。

### 交付前清单

一次「框架收口」的提交，diff 应该只包含这些：

```text
新增  labs/ch15-framework/fw_config.py / fw_client.py / fw_api.py
新增  labs/ch15-framework/data/users.csv
新增  labs/ch15-framework/tests/test_framework.py
新增  labs/ch15-framework/run.py
修改  README.md（三行命令）
```

不该出现的：`report.xml`、`report.html`、`.pytest_cache/`、`__pycache__/`。前三样是运行产物，最后一样是本机缓存；提交上去，下一次 diff 就被噪音淹没。`ch15_extras.py` 的做法是全部写临时目录（`ch15_extras.py:136`），跑完不留痕，可以直接抄。

## 10. 本章实操

```powershell
.\.venv\Scripts\python.exe labs\ch15-framework\ch15_extras.py
.\.venv\Scripts\python.exe -m pytest labs\ch15-framework -q
.\.venv\Scripts\python.exe labs\ch15-framework\run.py --env local
```

第一条跑四个演示，关键输出（完整输出随机器波动，结构不变）：

```text
[2/4] --collect-only 退出码=0，末行：7 tests collected in 0.56s
      参数化：1 个函数 × 3 组参数 -> 收集 3 条
[3/4] junitxml：tests=7 failures=0 errors=0 skipped=0
      退出码=0；三份证据对账：stdout passed=7，junit 通过=7，退出码=0 -> 一致
[4/4] 本目录真跑=0；造一条断言失败=1；未知环境（未捕获 SystemExit）=1
      pytest 用法错误=4；一条用例都没收集到=5
```

第二条是验收命令，实测 `7 passed in 1.13s`，退出码 0。（不同次运行在 1.06–1.14s 之间波动，秒数本身不是断言对象，退出码才是。）

第三条会写 `labs/ch15-framework/report.xml`——本章不贴它的输出，因为跑完要删产物，贴出来反而误导人以为仓库里该有这份文件。`--report` 还要 `labs/ch14-report-assert/report.py` 在，跨章依赖，单独跑容易缺文件。

跑完记得 `Remove-Item labs\ch15-framework\report.xml`。这类文件一旦被提交，之后每改一行代码，diff 里都会跟一份几百行的 XML，评审会很快失去耐心。

### 为什么用 subprocess 而不是 pytest.main()

`run.py:28` 起的是子进程，不调 `pytest.main()`。三个理由：进程隔离，避免插件与导入状态互相污染；子进程的退出码就是 pytest 的退出码，不用自己映射；调用方式与 CI 一致，本地能复现 CI 的行为。

代价也真实：启动多几百毫秒，且环境变量必须显式传——`run.py` 现在没传，才有第 9 节那个缺口。用 `pytest.main()` 时环境变量是继承的，缺口会被掩盖；用子进程反而把「装配没接上」暴露出来，这是好事。

### 四个演示各证明什么

四个演示里最值得反复看的是 `[4/4]`：退出码是 CI 唯一读得懂的语言，而「未知环境」这种配置错误如果直接 `SystemExit("文字")`，进程退出码是 1——和「用例失败」撞车，第 11 节第 3 条展开。

| 段 | 演示 | 证明的事 | 对应小节 |
| --- | --- | --- | --- |
| `[1/4]` | `demo_config` | 五种输入得到五种结果，优先级可观测 | §2、§3 |
| `[2/4]` | `demo_collect` | 7 条怎么数出来、命名规则、参数化展开 | §6 |
| `[3/4]` | `demo_run` | junit 聚合、报告落盘、三份对账 | §7 |
| `[4/4]` | `demo_exit_codes` | 0/1/2 与 pytest 枚举的差别 | §8、§11 |

`[4/4]` 里有两个「1」：断言失败是 1，未捕获的 `SystemExit("文字")` 也是 1。这不是巧合，是 Python 的约定——`SystemExit` 参数不是 int 时按 1 处理。框架能做的只有在入口把「配置错」翻译成 2，让 CI 上两种红长得不一样。

## 11. 常见坑

**1. 配了 `TEST_ENV=""`，以为关掉了环境变量，结果还是默认值。**

现象：CI 里想「清空环境变量、回退 local」，设了空串，实际跑的还是 local——看起来对了，但如果默认值改成 staging，就会静默跑错环境。根因：`fw_config.py:25` 的 `or` 链把空串当「没给」。处理：要禁用就用 `TEST_ENV=local` 显式写；或用 `os.getenv("TEST_ENV")` 的 `is not None` 判断，把「空」和「未设置」区分开。

**2. 改 `TEST_BASE_URL` 想连另一台机器，发现超时还是 5 秒、重试还是 2 次。**

现象：以为环境变量能覆盖整个 `Settings`，实际只换了 URL，连到慢机器上 5 秒就断、重试次数也不对。根因：`fw_config.py:29-30` 只替换 `base_url`，`timeout`/`retries` 原样保留。处理：临时调参在 `HttpClient(timeout=...)` 构造处做，不要指望环境变量；要长期支持就扩 `load()`，并补一条用例。

**3. 未知环境时 `SystemExit("未知环境：…")`，CI 报「用例失败」。**

现象：配置写错，CI 日志里是一行中文，退出码 1，和断言失败无法区分；值班的人先去查用例，查半天发现根本没跑。根因：Python 里 `SystemExit` 的参数不是 int 时，退出码按 1 处理（`ch15_extras.py:250` 实测）。处理：入口脚本显式 `SystemExit(2)`，并把「2 = 配置/装配失败」写进 README 和 CI 注释；`ch15_extras.py:32-36` 的 `EXIT_MEANING` 就是这个约定。

**4. 重试第二次，自定义请求头丢了。**

现象：给某个请求加了 `Authorization` 或 `X-Trace-Id`，第一次能过，遇到 5xx 重试的那一次请求头消失，服务端回 401，看起来像「重试把登录态弄丢了」。根因：`fw_client.py:57` 的 `kw.pop("headers", {})` 写在 `fw_client.py:50` 的重试循环内，第一次就 pop 掉了，第二次只剩 `self.headers`。处理：循环外先合并好 headers，循环内只用；或改成 `kw.get("headers")`。

**5. 上传只测「能传成功」，两个必测点都漏。**

现象：上线后网关换成非 multipart 上传，接口返回 415 没人发现；或者下载回来的文件大了 1 字节（BOM/换行转换），也没人发现。根因：只写了 happy path，没有照 `tests/test_framework.py:52-63` 补那两条断言。处理：成功路径断言字节相等，拒绝路径断言 415，两条都要。

**6. 用 `utf-8` 读带 BOM 的 CSV，每条数据都「失败」。**

现象：`import_csv` 返回 `ok=0`、`failed` 全是同一类错误，错误信息只显示前 80 字，看不出是编码问题。根因：BOM 让第一个列名变成 `\ufeffname`，`row["name"]` 抛 `KeyError`，被 `fw_api.py:55` 的宽 `except` 吞成一条 failed。处理：`utf-8-sig`（`fw_api.py:50` 已经是），并在失败信息里带 `repr(row)` 或行号，别只截异常字符串。

**7. 批量导入 `except Exception` 吞掉了 401 和断网。**

现象：token 过期或服务挂了，结果不是整批报错，而是每行一条「失败」，看起来像数据问题，实际是环境问题。根因：`fw_api.py:55` 捕获 `Exception`，把 `ApiError(401)` 和 `ConnectionError` 一视同仁。处理：只吞 4xx 的 `ApiError`，5xx 与连接错误往上抛；或在 `failed` 里带 `status` 字段，让调用方能区分「数据错」与「环境错」。

**8. 报告路径写相对 cwd，CI 里找不到文件。**

现象：本地 `pytest --junitxml=report.xml` 跑得好好的，CI 的 report step 报 `FileNotFoundError`。根因：相对路径按进程 cwd 解析，CI 每个 step 的 cwd 不一定是你以为的目录。处理：用 `Path(__file__).resolve().parent / "report.xml"` 拼绝对路径——`run.py:25-26` 就是这么写的，照抄即可。

## 12. 出错时先看哪

排障的顺序比排障的工具重要。下面这张表按「第一现场」排，不按严重程度排：

| 现象 | 先去哪看 | 依据 |
| --- | --- | --- |
| 一条用例都没跑 | `--collect-only` 的完整输出 | §6：文件名、导入错误 |
| 全绿但报告是空的 | `--junitxml` 的路径与生成时机 | §7、`run.py:25-26` |
| 报告里 passed 数和终端对不上 | 三份证据对账 | §7、`ch15_extras.py:229` |
| 退出码 1，日志里却没有 failed | 是不是 `SystemExit("文字")` | §11 第 3 条 |
| 本地过、CI 挂 | 环境变量与地址 | §3、§9 第三行 |
| 每个用例都 401 | fixture 的登录态、token 过期 | `tests/test_framework.py:30-35` |
| 上传一律 415 | 请求是不是 multipart | §4、`labs/_shared/mini_api.py:387-391` |
| `-m smoke` 后一条不剩 | 标记拼错，或用例根本没打标 | §8、`pytest.ini` 的 markers 只注册不贴标 |

最后一行值得单独说：`pytest.ini` 里的 `markers` 只是「声明这个标记合法」，不会给任何用例自动打标。写了 `-m smoke` 却处处 0 条，先搜用例文件里有没有 `@pytest.mark.smoke`，而不是去查 pytest 版本。

为什么「先看哪」比「怎么修」更值钱？因为框架层的 bug 大多表现为「下游症状、上游原因」：报告空是路径问题，用例全挂是配置问题，401 是 fixture 顺序问题。先定位到层，再动手；直接改断言，往往是把症状按下去、根因留着。

这张表也是交接文档的一部分。新人遇到第一个问题时，README 里如果有这张表，他不用来问人——这比多写十页设计文档有用。

## 13. 自测

1. 配置优先级为什么是「命令行 > 环境变量 > 默认」？
2. `TEST_ENV=""` 会发生什么，为什么？
3. 上传接口只测「能传成功」，会漏掉哪两类 bug？
4. 415 的用例为什么必须写？它和 400 的区别是什么？
5. 批量导入的「部分成功」，断言应该看什么？
6. `pytest --collect-only -q` 的末行和 `::` 行分别说明什么？为什么参数化后函数数不等于用例数？
7. `ch15_extras.py` 为什么不会被 pytest 收集？把名字改成 `test_extras.py` 会发生什么？
8. 报告为什么要留三份（stdout / junit / 退出码）？只留一份行不行？
9. CI 为什么不该跑依赖外网的用例？
10. 你现在的项目，换环境要改几个文件？如果大于 0，先抽哪个？

## 附：自测答案

1. 越靠近「这次运行」的配置越该优先：命令行 > 环境变量 > 文件默认。这样 CI 和本地临时覆盖都不用改文件，也不会把本地改动提交上去。反过来（默认值优先）会让 CI 的临时指向失效，且不报错。
2. 落回默认 `local`。`fw_config.py:25` 用 `or` 链，空串是假值，等价于「没设置」。实测见第 2 节表第五行。
3. 漏两类：文件本身的限制（类型白名单、大小上限、空文件、超长文件名、非 multipart）和内容安全（路径穿越 `../`、可执行后缀、同名覆盖）。只测「能传成功」等于没测上传。
4. 415 是「媒体类型不支持」，服务端只认 multipart；400 是请求本身坏了。两者代码路径不同，415 还涉及「读干净 body 再拒绝」（`labs/_shared/mini_api.py:387-391`），不测就永远不执行这段。
5. 看「成功条数 + 失败条数 + 每条失败的原因」，以及幂等性（同一批数据重复导入不会重复插入）。只看整体 200 等于没看。
6. 末行是收集到的节点总数（`7 tests collected`），`::` 行是每个节点。参数化把一个函数展开成 N 个节点，所以函数数 ≤ 节点数；`-k`、报告分母、CI 预算都按节点算。
7. 因为 `pytest.ini:3` 的 `python_files` 只匹配 `test_*.py`、`*_test.py`、`ch*_cases.py`。改成 `test_extras.py` 会被当用例模块导入：模块级没有 `test_` 函数，收集 0 条，但导入期的副作用（如果有）会真的执行——所以一次性脚本别用 `test_` 开头。
8. 三份读者不同：stdout 给人快速扫，junit 给机器和趋势，退出码给 CI 判红绿。只留 stdout，失败后无法回看节点级明细；只留 junit，本地 `-q` 又太重。三份不一致本身就是「管道坏了」的信号。
9. 外网不稳定会随机失败，外部服务会变更、会限流，还可能涉及密钥；CI 必须可重复、可离线、可并行。本目录 7 条全打进程内 `serve()`，所以天然满足。
10. 理想是 0 个：只改 `--env` 或环境变量。若还要改代码，说明域名、账号、超时没抽到配置里；先抽被改次数最多的那一个（通常是 base_url），再抽超时与凭据。

## 学生常问

**Q：框架要写到多完整才算「能交付」？**

A：别人 clone 下来，按 README 三条命令能跑通；换环境只改配置；失败能定位到接口和字段；能出报告。四点做到就够交付，剩下的都是锦上添花。本章的五条标准是这四点的可验证版本——注意第 9 节里「README 缺失」和「`--env` 没接上」两条，正是这类清单的价值：能把「差不多」变成「还差两处」。

**Q：用例要不要和框架放一个仓库？**

A：小团队放一起最省事；多项目共用框架时，把框架发成内部包、用例仓库依赖它。分不分看「改动频率是否一致」：框架一周改三次、用例一天改三次，混在一起每次提交都夹带无关 diff，评审会变慢。

**Q：CI 里跑多久算合理？**

A：提交级 smoke 控制在 3–5 分钟；全量放夜间。超过 10 分钟的 PR 检查，大家就会开始绕过它。本目录 7 条 1.13 秒，离上限很远，时间基本花在装依赖和起 runner 上，所以缓存依赖比优化用例更划算。

## 面试题

**Q：从零搭一个接口自动化框架，你的步骤？**

A：先定目录与分层（config/client/api/cases）；做客户端封装（重试、日志、异常）；接第一个业务域验证通路；补测试数据工厂与清理；接 pytest 组织与标记；接报告与 CI；最后写 README 和运行脚本。顺序反过来（先写用例再补封装）会返工。

**Q：框架怎么支持多环境？**

A：配置文件按环境分（local/staging/ci），`--env` 选择，环境变量覆盖敏感项（域名、账号、密钥不入库）；断言不写死环境相关值。关键是**优先级只有一条链**，并且装配处真的读它——本章 `run.py` 的缺口就是反例：解析了 `--env` 却没传给子进程。

**Q：怎么让框架对新人友好？**

A：README 给三条命令；用例命名统一；加一个新接口只要写一个 api 类 + 一个用例文件；错误信息里带请求/响应片段；有 `make demo` 之类的一键跑通示例。再进一步：把「跑不通时先看哪里」写进 README，比多写十页设计文档有用。

## 延伸知识

- `pytest.ExitCode` 是公开枚举：`ch15_extras.py:267` 在子进程里打印出来是 `0=OK 1=TESTS_FAILED 2=INTERRUPTED 3=INTERNAL_ERROR 4=USAGE_ERROR 5=NO_TESTS_COLLECTED`。注意 pytest 自己的 2 是「被中断」，不是「配置错误」——本章约定的 2 是框架层的语义，两者不要混。
- `--collect-only` 与 `-q` 组合时，节点行是 `rootdir` 相对路径；换目录跑，前缀会变。写脚本解析时按 `::` 切，别按绝对路径匹配。
- `python_files` 可以配多个模式（`pytest.ini:3` 配了三个），这意味「文件名」也是测试契约的一部分：改文件名可能让用例静默消失。收集数掉到 0 时，先查命名，再查导入错误。
- junit 的 `<testsuite tests=...>` 是聚合口径，包含跳过与 xfail；如果你自己数 `<testcase>`，在 skip 场景下会和它差。报告脚本读 `testsuite` 的属性，不要重复造轮子。
- 配置里的密钥永远不要提交：用 `.env` + 环境变量，仓库里只放 `.env.example`。本章 `ENVS` 里只有地址，没有账号，是刻意的——地址可以公开，密钥不行。
- 临时目录里跑 pytest 时加 `-p no:cacheprovider`（`ch15_extras.py:66` 就是这么做的）：否则 pytest 会尝试在临时目录写 `.pytest_cache`，只读文件系统或受限权限下会直接报错，而错误信息看起来和用例无关。

这一章真正要带走的只有一句：**框架的价值不在「看起来完整」，在「换个人、换个环境仍然跑得动」**。五条标准、三种退出码、三份报告，都是把这句话变成能勾选、能复现、能交出去的东西。
