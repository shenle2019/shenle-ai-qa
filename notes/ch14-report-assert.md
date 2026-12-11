# 第 14 章 · 报告与智能断言

用例跑完只有一行 `23 passed`，对团队没用。这一章解决两件事：**结果怎么给人看**，**断言怎么既严格又不脆**。

`labs/ch14-report-assert/` 里有四个文件：`assertkit.py` 是断言工具，`report.py` 把 XML 渲染成 HTML，`ch14_extras.py` 负责真跑、真解析、打印数字，`test_assertkit.py` 是前两者的回归测试。本章每个数字都来自真跑输出，引用处标了代码行。

## 1. 报告的三层

| 层 | 给谁看 | 内容 |
| --- | --- | --- |
| 终端摘要 | 写代码的人 | `-q` 的点和 F，`--tb=short` 的栈 |
| JUnit XML | CI / 平台 | 机器可读的用例、耗时、失败原因 |
| HTML | 团队 / 汇报 | 通过率、耗时分布、失败详情、环境信息 |

pytest 自带前两层（`--junitxml=report.xml`），HTML 用插件或自己渲染。本章用 stdlib 写一个 40 行的渲染器，不引依赖也能出报告。

三层不是三份文档，是同一份数据的三种投影：XML 是源头，终端和 HTML 都是它的视图。视图可以换，源头字段不能丢。

## 2. JUnit XML 里有什么

```xml
<testsuite name="pytest" tests="23" failures="1" errors="0" time="0.57">
  <testcase classname="labs.ch12.test_users" name="test_crud_roundtrip" time="0.05">
    <failure message="期望 200，实际 422">...栈...</failure>
  </testcase>
</testsuite>
```

真实 pytest 写出来的文件比上面多一层包装：最外层是 `<testsuites>`，合计属性在里面的 `<testsuite>` 上。`ch14_extras.py:108-110` 就是为这个坑写的——先判断根节点是不是 `testsuite`，不是就 `find("testsuite")`。

每个 `<testcase>` 只留四样东西就够报告用：`classname`（哪个文件/类）、`name`（哪个用例）、`time`（秒，浮点）、以及子节点 `<failure>` / `<error>` / `<skipped>`。失败原因分两处放：

- `failure.get("message")`：一行摘要，pytest 自己生成的断言解释；
- `failure.text`：完整 traceback，含源码行和变量。

`ch14_extras.py:133-134` 两个都读，因为报告的「说明」列要短的，定位问题要长的。

渲染时最该突出的是 **`failures` 与 `time`**，不是用例总数。

## 为什么「报告可被机器读」比「报告好看」更重要

先真跑一次（`.\.venv\Scripts\python.exe labs\ch14-report-assert\ch14_extras.py`）。`ch14_extras.py:81-102` 在临时目录里写一个样本文件，用 `--junitxml` 跑一次，再解析。样本里 8 条用例：3 条通过、4 条失败、1 条跳过。XML 里读出来是这样：

```text
suite 属性: tests=8 failures=4 errors=0 skipped=1 time=0.181

状态       classname         name                       time  消息
passed   test_sample       test_ok_id                0.001
passed   test_sample       test_ok_name              0.001
passed   test_sample       test_slow_ok              0.051
failed   test_sample       test_bad_bare_assert      0.001  assert 5 == 3
failed   test_sample       test_bad_full_dict        0.001  AssertionError: assert {'active':
failed   test_sample       test_good_subset          0.001  AssertionError: total 期望 3，实际 5
failed   test_sample       test_error_missing_key    0.001  KeyError: 'email'
skipped  test_sample       test_skipped              0.000

机器读取: 用例 8，不合格 4（失败 4 + 错误 0），跳过 1。
```

「机器读」不是形容词，是四个动作：

1. **读得到总数**：`tests=8`。规模只能说明这次跑了多少，不能说明好坏。
2. **读得到不合格数**：`failures=4`。注意 `test_error_missing_key` 抛的是 `KeyError`，在本次 XML 里仍然落在 `<failure>`，`errors=0`。pytest 的 junitxml 把用例执行期的异常记成 failure，`<error>` 留给收集阶段或 teardown 的故障。所以「不合格」要按 `failures + errors` 算，`ch14_extras.py:219` 就是这么加的。
3. **读得到每条的名字和耗时**：`test_sample::test_slow_ok` 是 51ms，其余是 1ms。没有这两个字段，报告只能写「4 条失败」，说不出是哪 4 条。
4. **读得到跳过**：`skipped=1`。跳过不是通过，算通过率时口径要写清楚。

通过率也能从同一份数据直接算。`ch14_extras.py:237` 的算法是 `passed / total`：

```text
用例 8：通过 3，失败 4，错误 0，跳过 1
通过率 3/8 = 37.5%
```

如果跳过不算分母，就是 `3/7 ≈ 42.9%`。两个数都不错，错的是报告里只写「通过率 37.5%」却不写分母。机器读得出来，人却可能理解成另一个口径。

反过来说，只有截图和终端 ANSI 的报告，CI 无法判断「这次比上次好还是坏」：截图不能 diff，ANSI 颜色不进数据库。XML 可以进数据库、可以画趋势、可以在流水线里设阈值。好看是给人看的，可读是给机器看的，两件事都要，但顺序是先可读。

最小字段集就五个：`tests`、`failures`、`errors`、`skipped`、`time`。少一个，报告就会在某个问题上失明。

## 3. 断言为什么会脆

| 脆的写法 | 为什么脆 | 改法 |
| --- | --- | --- |
| `assert body == {...}` 全等 | 服务端加字段就挂 | 断言子集 |
| `assert ts == "2026-11-16"` | 日期一变就挂 | 断言格式/范围 |
| `assert id == 1` | 依赖自增 | 断言 `isinstance(int) and > 0` |
| `assert "成功" in text` | 文案改字就挂 | 断言 code 枚举 |
| 只断 200 | 业务错误也 200 | 断状态 + 关键字段 |

一句话：**断言契约，不断言实现**。

## 为什么断言消息决定排查成本

同一份坏数据，三种写法，pytest 给出的定位信息差一个量级。下面这张表是 `ch14_extras.py:160-190` 从真实 XML 的 traceback 里数出来的：

```text
写法                      E行     E块字符     首行字符     首行点名  首行内容
test_bad_bare_assert     1       13       13        否  assert 5 == 3
test_bad_full_dict       6      202       87        否  AssertionError: assert {'active': Tr...'tester
test_good_subset         1       31       31        是  AssertionError: total 期望 3，实际 5
```

三行对应三种写法，样本在 `ch14_extras.py:56-65`：

- `test_bad_bare_assert` 写的是 `assert BODY["total"] == 3`。表达式先求值成 `assert 5 == 3`，pytest 的断言重写只能展开两边的值，**展开不出字段名**。13 个字符，看完不知道是 `total`、`price` 还是 `amount`。
- `test_bad_full_dict` 写的是 `assert BODY == EXPECTED`。E 行有 6 行、202 个字符，真正的差异埋在 `Differing items` 里。能读，但要先过滤掉一大段相同的键值。
- `test_good_subset` 调 `assert_subset(BODY, {"total": 3})`，消息是 `total 期望 3，实际 5`，31 个字符，字段名、期望值、实际值一次给全。

差别的来源是消息模板。`assertkit.py:21` 那一行：

```python
assert got == want, f"{here} 期望 {want!r}，实际 {got!r}"
```

`here` 是路径，由 `assertkit.py:14` 拼出来：`f"{path}.{key}" if path else key`。所以嵌套字段会得到 `user.name 期望 'x'，实际 'y'`，而不是只报最外层 `user` 不对。`test_assertkit.py:48-49` 专门测了这一点：嵌套断言失败时消息里必须出现 `user.name`。

一条能定位的消息要三样东西：

| 要素 | 例子 | 缺了会怎样 |
| --- | --- | --- |
| 字段路径 | `user.name` | 不知道改哪一行断言 |
| 期望值 | `'bob'` | 不知道契约是什么 |
| 实际值 | `'alice'` | 分不清是服务端错还是断言写错 |

成本差在哪：没有字段名，排查要回看请求和响应，猜是哪个字段；有字段名，直接对着那一行改。一次失败省几分钟，一天几十次失败就是几小时。

消息也不是越长越好。202 字符的全等消息比 31 字符的 subset 消息长 6 倍，信息密度反而低。判断标准不是长度，是「读完这一条能不能直接改代码」。

## 4. 断言工具箱

```python
def assert_subset(actual, expected, path=""): ...      # 只要求包含这些键
def assert_schema(obj, schema): ...                    # 类型与必填
def assert_iso8601(value): ...                         # 时间格式而非具体值
def assert_in_range(value, low, high): ...            # 数值范围
def soft_assert(collector, cond, msg): ...             # 收集多条失败，一次报完
```

`soft_assert` 的价值：一个响应体有 5 个字段要验，硬断言只能看到第一个失败，软断言能一次列全。

工具箱本身也要有测试。`test_assertkit.py` 的写法是「用坏数据证明它会报错，用好数据证明它不误报」：比如 `test_assertkit.py:35-37` 断言缺字段时消息里有 `缺少字段 email`，`test_assertkit.py:31-32` 断言多一个字段时子集断言不报错。没有这两类测试，工具箱会悄悄退化成「永远通过」。

## 为什么断言粒度要「一层一断」

`ch14_extras.py:263-308` 拿一份有 3 个缺陷的响应，分别用硬断言链、整条全等、软断言跑：

```text
软断言汇总消息：total 期望 3，实际 5；status 期望属于 ['paid', 'pending', 'refunded']，实际 'shipped'；updated_at 期望 ISO8601，实际 '2026/11/16'

写法                           报出问题数  内容
A 硬断言链                           1  total 期望 3，实际 5
B 整条全等                           1  一条消息，字段差异自己找
C SoftAssert                     3  total 期望 3，实际 5；status …；updated_at …
```

三种写法的差别不在「谁更严格」——三者都判失败——而在**一次失败能带回多少信息**：

- 硬断言链在 `ch14_extras.py:278` 第一条就抛了，后面两条根本没执行。这是对的：如果第一条是「登录失败」，后面继续跑只会产生 20 条假的失败。
- 整条全等看起来只写一行，实际把三个缺陷压成一条不可读的消息。修的时候还是要逐字段比对，等于把工作推回给人。
- 软断言在 `ch14_extras.py:293-296` 各查一次，`SoftAssert.ok()` 在 `assertkit.py:53-55` 把 3 条用「；」拼起来一次抛出。

关键细节：软断言在报告里仍然是**一条** failure。`failures` 计数不会变成 3，但 `message` 里带着 3 个问题。所以「failures 少」不等于「问题少」，看报告要同时看计数和消息内容。

粒度规则可以落成一张表：

| 场景 | 用哪种 | 原因 |
| --- | --- | --- |
| 登录、建数据、服务可用性 | 硬断言 | 前置失败后继续跑没有意义 |
| 一个响应体的多个字段 | 软断言 | 一次报全，少跑几轮 |
| 整条报文的结构契约 | 子集 + schema | 既严格又允许扩展字段 |
| 性能阈值 | 范围/分位数 | 绝对值会被机器噪声打败 |

「一层一断」不是「每个字段一条用例」。用例数爆炸会让报告变长、跑得更慢；正确做法是一个用例内用软断言收集，用例之间按场景切分。

## 5. 「智能断言」到底是什么

不是让模型随口说「看起来对」，而是三步：

1. **规则先生成候选**：从响应体里抽出字段、类型、枚举，生成「可判定」的断言草稿；
2. **人审**：把 `status: paid` 这类业务语义补进断言，去掉 `elapsed < 3ms` 这种环境相关的；
3. **回归固化**：审过的断言写回测试文件，之后不再让模型介入。

模型擅长的是「从一份响应里看出该断言哪些字段」，不擅长「知道这个业务的正确值」。

`assertkit.py:58-76` 的 `suggest_assertions` 就是第一步的最小实现。拿 `assertkit.py` 里那份 `BODY` 跑一次：

```text
assert isinstance(data['id'], int)
assert isinstance(data['name'], str)
assert isinstance(data['role'], str)
assert_iso8601(data['created_at'])
assert isinstance(data['active'], bool)
```

五条草稿，四条是类型判断，一条走了时间格式（`assertkit.py:68-69` 命中 ISO8601 正则）。它们全都「可判定」，但一条业务语义都没有：`total` 该等于几、`status` 允许哪些枚举，规则抽不出来，只能人补。这就是第二步不能省的原因。

## 6. 本章实操

`labs/ch14-report-assert/`：

- `assertkit.py`：`assert_subset` / `assert_schema` / `assert_iso8601` / `assert_in_range` / `SoftAssert` / `suggest_assertions`（从响应体推断断言草稿）；
- `report.py`：读 JUnit XML → 生成自包含 HTML（通过率环、失败列表、慢用例 Top 5）；
- `test_assertkit.py`：断言工具箱自身的测试（用坏数据证明它会报错）；
- `ch14_extras.py`：本章的四个补充演示，真跑 pytest、真解析 XML。

```powershell
.venv\Scripts\python.exe -m pytest labs --junitxml=report.xml -q
.venv\Scripts\python.exe labs\ch14-report-assert\report.py report.xml report.html
```

### 6.1 补充演示：一次真跑

`ch14_extras.py` 自己起临时目录、写样本、跑 pytest、解析 XML，所以它同时是演示和验收：

```powershell
.\.venv\Scripts\python.exe labs\ch14-report-assert\ch14_extras.py
```

四个演示的关键输出（完整输出以本机运行为准，耗时会浮动）：

```text
pytest 摘要行: 4 failed, 3 passed, 1 skipped in 0.19s

演示 1/4：断言消息怎么写才能定位（数据来自真实 pytest 运行）
test_bad_bare_assert     1       13       13        否  assert 5 == 3
test_bad_full_dict       6      202       87        否  AssertionError: assert {'active': Tr...'tester
test_good_subset         1       31       31        是  AssertionError: total 期望 3，实际 5

演示 3/4：失败聚合与统计
用例 8：通过 3，失败 4，错误 0，跳过 1
通过率 3/8 = 37.5%
总耗时 0.181s，平均每例 7.1ms
    51.0ms  test_sample::test_slow_ok
  test_sample: 4 条 -> test_bad_bare_assert, test_bad_full_dict, test_good_subset, test_error_missing_key
三次独立运行的总耗时: 0.181s / 0.190s / 0.202s
极差 0.021s —— 绝对耗时阈值就是在这里翻车的。

演示 4/4：断言粒度（一条断言 vs 多条）
A 硬断言链                           1  total 期望 3，实际 5
B 整条全等                           1  一条消息，字段差异自己找
C SoftAssert                     3  total 期望 3，实际 5；status …；updated_at …

自检
用例数 8、失败 4、错误 0、跳过 1、通过率 37.5%、软断言报出 3 条 —— 全部符合预期。
```

三个可以直接拿去用的数字：

- 平均每例 7.1ms，最慢 51ms。平均值被那一条 `time.sleep(0.05)` 拉高，说明「平均耗时」会被长尾用例带偏，报告里要同时给 Top N。
- 三次总耗时 0.181 / 0.190 / 0.202，极差 21ms。同一台机器、同一份代码，绝对阈值定在 50ms 就会抖。
- 同一份坏数据，硬断言报 1 条、软断言报 3 条。报告里的 failures 计数一样是 1，信息量差 3 倍。

## 从 XML 到 HTML：report.py 逐段读

前面讲的是 XML 里有什么。这一节看这些字段怎么变成人看的页面，以及转换时哪些信息会被磨掉。真跑：

```powershell
New-Item -ItemType Directory -Force -Path $env:TEMP\ch14rep | Out-Null
.\.venv\Scripts\python.exe -m pytest labs\ch14-report-assert -q --junitxml=$env:TEMP\ch14rep\rep.xml -p no:cacheprovider
.\.venv\Scripts\python.exe labs\ch14-report-assert\report.py $env:TEMP\ch14rep\rep.xml $env:TEMP\ch14rep\out.html
```

```text
11 passed in 0.14s
写入 C:\Users\ADMINI~1\AppData\Local\Temp\ch14rep\out.html：11 条用例
```

XML 头部原样：

```text
<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest" errors="0" failures="0" skipped="0" tests="11" time="0.122" timestamp="2026-12-11T15:25:03.506304+08:00" hostname="...">
```

（`time`、`timestamp` 每次都不一样，下文所有耗时数字都按「某一次真跑」读；稳定的是用例数、失败数和比率。）

页面上的四张卡：

```text
用例    11
失败    0
总耗时  0.00s
通过率  100.0%
```

`time="0.122"` 明明在 XML 里，页面写 `0.00s`。这不是四舍五入，是读错了层。

`report.py:47` 用 `root.iter("testcase")` 遍历所有后代，所以 11 条用例一条不少；但 `report.py:60-61` 两行是从 `root` 直接取属性：

```python
"suite": root.get("name", "pytest"),
"time": float(root.get("time") or 0),
```

外层 `<testsuites>` 没有 `name` 和 `time`，这两个属性在内层 `<testsuite>` 上。`root.get(...)` 得到 `None`，`or 0` 把它变成 0。extras 的解析函数对同样的外层做了判断（`ch14_extras.py:108-110`：不是 `testsuite` 就 `find("testsuite")`），所以它打印的 suite 属性有 `time=0.181`；`report.py` 在这份 11 条的 XML 上读出 `time=0`。同一个 XML 形态，两份代码两种结果。

第二处被磨掉的是用例耗时。`report.py:54` 已经转成 float，`report.py:77` 又按两位小数输出：

```python
f'<tr><td><code>{html.escape(c["name"])}</code></td><td>{c["time"]:.2f}s</td>'
```

0.001s 渲染成 `0.00s`：这份 XML 里 11 条耗时是 10 个 `0.001` 加 1 个 `0.011`，页面显示 10 条 `0.00s`、1 条 `0.01s`。低于 5ms 的用例全部被抹平。耗时列要么按量级换单位（毫秒级用 `{:.0f}ms`），要么原始秒数另存一列。

第三处是跳过。`report.py:70` 用 `passed = total - failed`，把 `skipped` 算成了通过：

```python
failed = sum(1 for c in cases if c["status"] == "failed")
passed = total - failed
```

验证方法是给临时用例加一条 `@pytest.mark.skip`，pytest 报 `1 failed, 1 passed, 1 skipped in 0.11s`，同一份 XML 渲染出来：

```text
用例    3
失败    1
总耗时  0.00s
通过率  66.7%
```

66.7% 是 2/3，把跳过那条当成了通过。按「跳过不算通过」应是 1/3 ≈ 33.3%。`ch14_extras.py:237` 的分子只数 `passed`，所以 extras 的 37.5% 是对的。同一个概念，两处实现口径不同——报告里必须写清用哪个。

字段到页面的映射，读代码就能对出来：

| XML 字段 | 读它的位置 | 页面位置 | 备注 |
| --- | --- | --- | --- |
| `testcase/@classname` + `@name` | `report.py:53` | 用例列 | 用 `::` 拼接 |
| `testcase/@time` | `report.py:54` | 耗时列 | 两位小数，毫秒级归零 |
| `failure` / `error` 子节点 | `report.py:48-50` | 结果列 | 有任一即为 failed |
| `failure/text` | `report.py:56` | 说明列 | `html.escape` 且截 400 字（`report.py:75`） |
| `failure/@message` | 未读 | — | extras 两个都读（`ch14_extras.py:133-134`） |
| `testsuite/@time` | `report.py:61` | 总耗时 | 读错层，恒为 0 |
| 用例总数 | `report.py:68` | 用例卡 | `len(cases)`，不读 `@tests` |

最后一行值得单独记：页面上的「用例 11」不是从 `tests="11"` 读的，是数出来的；「失败 0」同样是数出来的（`report.py:69`），和属性 `failures="0"` 恰好一致而已。数出来更抗「属性与实际条目对不上」的情况，代价是多遍历一遍。

## 一次失败从报告到代码

报告的价值在失败那一刻才体现。用一个最小例子走完整条路：从 `1 failed` 到具体行号。

测试文件放在临时目录，用 `sys.path` 引仓库里的 `assertkit`，只写一条会失败的：

```python
def test_total_wrong():
    payload = {"id": 7, "total": 5, "status": "ok"}
    assert_subset(payload, {"total": 3})
```

pytest 的终端输出（`--tb=short`）：

```text
test_demo.py:12: in test_total_wrong
    assert_subset(payload, {"total": 3})
E:\ailearning\shenle-ai-qa\labs\ch14-report-assert\assertkit.py:21: in assert_subset
    assert got == want, f"{here} 期望 {want!r}，实际 {got!r}"
E   AssertionError: total 期望 3，实际 5
```

同一份 XML 交给 `report.py`，失败那一行原样：

```text
<tr><td><code>test_demo::test_total_wrong</code></td><td>0.00s</td><td class="fail">failed</td><td><code>test_demo.py:12: in test_total_wrong
```

一行里同时有：哪条用例、跑了多久、什么结果、从哪读起。这就是「能定位的报告」的最小形态。

信息够不够，用一条标准检验：**拿到这条失败，能不能不重跑就回答「哪个字段、期望什么、实际什么」**。`assertkit.py:21` 回答了这三个；「谁改的」要报告带上 commit 和请求 id，`report.py` 没有这两个字段，这是下一步该补的。

对照 `ch14_extras.py:160-190` 的三条演示：裸断言只剩 `assert 5 == 3`，13 个字符；`assert_subset` 的消息带「字段名 + 期望 + 实际」，31 个字符；全等字典断言 202 个字符，最大的那条反而最难读。同一份坏数据，三种写法各产生 1 条失败，报告里的失败计数没区别，信息量差一个量级：一条要重跑加打印才能定位，另一条直接读。

补齐失败信息按投入从低到高三步：

1. 消息模板统一成「路径 + 期望 + 实际」。`assertkit.py:15` 的「缺少字段 X」和 `assertkit.py:21` 的值比较共用 `assertkit.py:14` 的 `here` 拼接。
2. 失败时把请求和响应截 400 字放进 XML，`report.py:75` 已经做了截断和转义，排查不用回放。
3. 报告关联 commit、CI 任务号、请求 id，把「谁改的」补上。

`report.py:73` 的排序也服务这件事：失败排最前，失败内部按耗时降序（`-x["time"]`），慢的失败先看。`test_assertkit.py:104-111` 固化了这个顺序，改坏了会红。

## 常见坑

### 坑 1：只解析根节点，tests 全是 0

**现象**：明明跑了 8 条，打印出来 `tests=0 failures=0`。

**根因**：pytest 的外层是 `<testsuites>`，合计属性在内层 `<testsuite>` 上。直接 `root.get("tests")` 读的是外层，当然是空。

**处理**：`ch14_extras.py:108-110` 先判断 `root.tag`，不是 `testsuite` 就 `root.find("testsuite")`；找不到就报错，不要静默返回 0。

### 坑 2：以为异常会进 errors

**现象**：`test_error_missing_key` 抛 `KeyError`，但 XML 里 `errors=0`、`failures=4`，这条用例挂在 `<failure>` 下。

**根因**：pytest 的 junitxml 把用例执行期的异常记成 failure；`<error>` 用于收集阶段或 teardown 的故障。名字叫 error 的用例不一定进 errors。

**处理**：统计「不合格」用 `failures + errors`，见 `ch14_extras.py:219`。只统计 failures 会漏掉收集中断。

### 坑 3：断言消息里没有字段名

**现象**：报告只写 `assert 5 == 3`，不知道是哪个字段。

**根因**：`assert BODY["total"] == 3` 先求值成 `5 == 3`，pytest 的断言重写只能展开值，展不开下标表达式（`ch14_extras.py:56-57`）。

**处理**：用 `assert_subset`，消息模板带路径（`assertkit.py:21`）。自写断言时至少带上字段名。

### 坑 4：全等断言把新增字段判红

**现象**：服务端加了一个 `trace_id`，20 条用例一起红，业务其实没坏。

**根因**：`assert body == {...}` 对键集合敏感，多一个键就不等（`ch14_extras.py:60-61`）。

**处理**：改子集断言，`assertkit.py:11-21` 只检查 expected 里的键；`test_assertkit.py:31-32` 就是「多字段不报错」的回归测试。

### 坑 5：用绝对耗时阈值

**现象**：`elapsed_ms < 50` 在 CI 上偶发失败，本地永远过。

**根因**：同一份代码三次总耗时 0.181 / 0.190 / 0.202，极差 21ms；单例耗时精度只到 1ms。机器噪声比阈值还大。

**处理**：改成相对基线（本次 / 近 7 天中位数）或分位数；绝对阈值只用于「明显卡死」这种大范围，且留足裕量。

### 坑 6：全用软断言，前置失败还在跑

**现象**：登录接口挂了，后面 20 条用例继续跑，日志刷屏，每条都报「未授权」。

**根因**：`SoftAssert.check` 只收集不中断（`assertkit.py:46-55`），适合字段校验，不适合前置条件。

**处理**：前置用硬断言立即停，`ch14_extras.py:277-282` 的硬断言链就是示范；字段校验再用软断言。

### 坑 7：只读 failure.text，不读 message

**现象**：报告的「说明」列前 400 字全是源码片段，看不到一句人话。

**根因**：pytest 把一行摘要放在 `failure` 的 `message` 属性，把完整 traceback 放在 `text`。`report.py:56` 优先取 `text`，截断后正好截在代码上。

**处理**：列表页用 `message`，详情页再展开 `text`；`ch14_extras.py:133-134` 两个字段都留，用的时候分开。

### 坑 8：通过率只报整体

**现象**：整体 95%，某个接口其实 0%，被其他接口的平均数盖住。

**根因**：聚合维度只有总数时，失败分布看不见。`ch14_extras.py:243-251` 按 `classname` 分组后才看得出 4 条不合格集中在同一个文件。

**处理**：报告至少给两级——整体通过率 + 按文件/接口分组的通过率；分组维度选「出问题时能定位到人」的那一级。

## 报告检查清单

交付一份测试报告前逐条过。每条都对应本章真跑过的证据。

**数据完整性**

- 四个数能读出来且与 pytest 摘要一致：`tests` / `failures` / `errors` / `skipped`。不合格按 `failures + errors` 算（`ch14_extras.py:219`）。
- 通过率写清分子分母口径：跳过算不算通过。`report.py:70` 把跳过算成通过（66.7%），`ch14_extras.py:237` 不算（37.5%），两种都行，必须声明。
- 总耗时不是 0：若用 `report.py`，先确认 XML 外层是不是 `<testsuites>`（`report.py:60-61`）。

**可定位性**

- 每条失败带用例 id、文件名:行号、断言消息。`report.py:53` 拼 id，`assertkit.py:21` 管消息。
- 消息含「路径 + 期望 + 实际」，裸 `assert` 的条数为 0。计数方式见 `ch14_extras.py:174-177`。
- 消息已转义且截断，报文里的 `<` 不会冲掉页面结构（`report.py:75`）。

**口径与趋势**

- 至少两级通过率：整体 + 按文件分组（`ch14_extras.py:246-251`）。
- 耗时同时给平均值和 Top N，长尾不被平均掩盖（`ch14_extras.py:238-244`）。
- 同一份数据跑三次，极差写进报告，绝对阈值才有依据（0.181 / 0.190 / 0.202，极差 21ms）。

## 7. 自测

1. 为什么「全等断言」在接口测试里几乎总是错的？
2. `soft_assert` 适合什么场景？什么时候反而该用硬断言立即中断？
3. JUnit XML 里哪两个字段最能反映质量趋势？
4. 「智能断言」的三步里，哪一步不能交给模型？
5. 一个 `elapsed_ms < 50` 的断言，为什么在 CI 上会随机失败？
6. pytest 的 JUnit XML 最外层节点是什么？合计属性在哪一层？
7. 用例抛 `KeyError` 时，它会进 `<failure>` 还是 `<error>`？统计不合格时怎么算？
8. 断言消息里必须包含哪三样东西？各举一个 `assertkit.py` 里的实现位置。
9. 软断言一次报 3 个问题，为什么报告里的 `failures` 还是 1？

## 附：自测答案

1. 响应里几乎总有时间戳、自增 id、随机串、字段顺序，全等断言必然失败；而且字段一多，任何无关的新增字段都会让用例红。正确做法是断言关键字段与结构。`assertkit.py:11-21` 的子集断言就是按这个思路写的，`test_assertkit.py:31-32` 用「多字段仍通过」把行为固定下来。

2. 软断言适合一次收集多个字段的错误（表单校验、多个必填项），让报告一次给出全部问题；硬断言适合前置条件（登录失败、服务没起），继续跑没有意义还浪费时间和日志。`ch14_extras.py:277-282` 的硬断言链遇到第一个坏字段就停，`293-296` 的软断言把三个字段全查完。

3. `failures`（含 `errors`）与 `time`：看失败率变化和耗时漂移；`tests` 只说明规模，单看通过数没意义。本次真跑里 `tests=8`、`failures=4`、`time=0.181`，趋势要看后两个。

4. 第二步「人审」不能交给模型——模型只能基于证据给候选原因，补业务语义、剔除受环境影响的断言必须人来做，否则会把「断言写错」误判成「服务端 bug」。`suggest_assertions` 生成的 5 条草稿全是类型判断，一条业务值都没有，就是证据。

5. CI 机器有噪声：容器冷启动、GC、并发争抢、时钟精度，50ms 这种绝对阈值必然抖动。本次三次运行总耗时 0.181 / 0.190 / 0.202，极差 21ms；改成相对阈值（相对基线倍数）或看分位数，并留出裕量。

6. 最外层是 `<testsuites>`，合计属性（`tests` / `failures` / `errors` / `skipped` / `time`）在内层 `<testsuite>`。`ch14_extras.py:108-110` 处理了这个差异；只读根节点会得到一串 0。

7. 进 `<failure>`。pytest 的 junitxml 把用例执行期异常记为 failure，`<error>` 留给收集阶段或 teardown 故障。所以「不合格」要按 `failures + errors` 算，见 `ch14_extras.py:219`；本次运行里 `KeyError` 那条就在 `failures=4` 里面。

8. 字段路径、期望值、实际值。路径由 `assertkit.py:14` 拼（嵌套时是 `user.name`），值和模板在 `assertkit.py:21`；缺路径就不知道改哪一行，缺期望/实际就分不清是服务端错还是断言写错。

9. `SoftAssert.ok()` 把 3 条消息用「；」拼成一个 `AssertionError` 抛出（`assertkit.py:53-55`），pytest 只看到一条用例失败，所以 `failures` 加 1、`message` 里带 3 个问题。报告要同时看计数和消息，不能只看计数。

## 学生常问

**Q：报告里最该看什么？**

A：先看失败的用例名和断言消息（是否可判定），再看失败分布（集中在哪个接口/哪个维度），最后看耗时趋势。通过率是结论，不是线索。本次真跑里 4 条不合格全在 `test_sample` 一个 classname 下，这种「集中」比「4 条分散在 4 个文件」好定位。

**Q：JUnit XML 和 Allure 怎么选？**

A：JUnit XML 是通用格式，Jenkins/GitLab 原生认，够用；Allure 好在步骤树、附件（请求/响应/截图）、历史趋势，团队要看「为什么失败」时值得上。

**Q：软断言会不会掩盖严重问题？**

A：会，如果全部用软断言，前置失败后后面还在跑，日志会很长。规则：前置用硬断言，字段校验用软断言，最后统一汇总。`ch14_extras.py:275-282` 和 `293-296` 是两种写法的对照。

## 面试题

**Q：接口断言你分几层？**

A：协议层（状态码、Content-Type、响应时间）、结构层（字段存在、类型、数组长度）、业务层（关键字段值、状态流转）、数据层（落库/查询接口一致性）。层数按风险加，不是越多越好。

**Q：「智能断言」你怎么落地？**

A：三步：采集失败上下文（请求、响应、断言、历史同类结果）→ 与契约比对找出差异（字段缺失、类型变化、值越界）→ 给出候选归因与修复建议。模型负责第 1、2 步的加速和候选归因，结论由人下，固化成回归用例也要人确认。

**Q：CI 上的偶发失败怎么治理？**

A：先分类：环境（连接超时、端口未就绪）、数据（唯一性冲突、清理失败）、时序（异步未完成）、真 bug。分别用重试、等待策略、数据隔离解决；给用例打 `flaky` 标记并限期修复，不要长期靠重试掩盖。

**Q：JUnit XML 里 `failures` 和 `errors` 有什么区别？统计时怎么用？**

A：`<failure>` 是用例执行期的断言失败或异常，`<error>` 更多见收集阶段、fixture、teardown 的故障。`test_error_missing_key` 抛 `KeyError`，名字像 error，实际落在 `<failure>`，那次 XML 里 `errors=0`（`ch14_extras.py:219` 按 `failures + errors` 求和）。只看 failures 会漏掉收集中断。

**Q：报告里的总耗时为什么可能是 0？**

A：读错层。pytest 这次写出的外层是 `<testsuites>`，`name` / `time` 在内层 `<testsuite>`。`report.py:60-61` 从 `root` 取，得到 `None`，`or 0` 变成 0；正确写法是先 `find("testsuite")`（`ch14_extras.py:108-110`）。同一次渲染里还有第二处：`report.py:70` 的 `passed = total - failed` 把跳过算成通过，3 条用例 1 失败 1 跳过时显示 66.7%（真实通过率 33.3%）。

## 延伸知识

- 断言消息里带「期望 / 实际 / 上下文」三样，失败时不用重跑就能判断。实现见 `assertkit.py:21`，验证见 `test_assertkit.py:40-42`。
- 报告里保留请求和响应片段（截断 500 字符），排查效率提升最明显。`report.py:75` 对消息做 400 字截断并 `html.escape`，防止报文里的 `<` 把页面结构冲掉。
- 给用例加 `--junitxml=report.xml`，CI 直接出趋势图，不用额外服务；`ch14_extras.py:89` 就是这么起 pytest 的。
- 通过率要按「接口 / 维度」拆开看，整体 95% 可能掩盖某个接口 0%。分组见 `ch14_extras.py:246-251`，按 `classname` 聚合；跳过要单列，不能算进分子，`ch14_extras.py:233-240` 把四类分开数、分母写 `total=8`，`report.py:70` 的 `passed = total - failed` 就是反面例子（66.7% 对 33.3%）。
