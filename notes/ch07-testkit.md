# 第 7 章 · 实战：测试数据工具箱

> 本章目标：把前六章的东西拼成一个真能用的包——生成不重复的测试数据、校验格式、落成文件给用例读。
> 代码在 `labs/ch07-testkit/`，测试在 `labs/ch07-testkit/tests/`。
> 扩展现场在 `labs/ch07-testkit/ch07_extras.py`：seed、顺序、locale、脏数据、生日问题，每个数字都能重跑。

## 1. 为什么需要它

接口和 UI 用例最烦的三件事：

1. **数据重复**：手机号、邮箱写死，第二次跑就撞唯一索引；
2. **格式不合法**：随机拼的字符串过不了前端校验，用例失败原因却是「数据不对」；
3. **数据不可复用**：同一个订单要在接口用例、UI 用例、报告里各写一遍。

一个 100 行的工具箱就能解决：**生成（唯一 + 合法）→ 校验 → 落盘 → 复读**。

这四步的顺序有讲究。生成器只负责「造出来」，不负责「造得对」；校验器只负责判断，不负责修数据；落盘只负责持久化，不负责兜底。任何一步越界，脏数据就会往下游流，最后在服务端 500 或者一条「断言失败」里才暴露，排查成本翻十倍。工具箱的价值不是代码短，而是把「数据合不合法」这件事挪到最早、最便宜的位置。

## 2. 结构

```text
labs/ch07-testkit/
├── testkit/
│   ├── validators.py    # is_phone / is_email / is_id_card / is_money / require
│   ├── datagen.py       # DataGen、unique_phone / unique_email / unique_order_no
│   ├── fixtures.py      # dump_json / dump_csv / write_text / load_json
│   └── __init__.py      # 统一导出，外面只 import testkit
├── tests/test_testkit.py
├── demo.py              # 生成 → 校验 → 落盘 → 复读，一条命令跑完
├── ch07_extras.py       # 本章扩展现场，纯标准库
└── conftest.py          # 让 pytest 从仓库根也能 import testkit
```

三个模块的分工是「判断 / 造数 / 持久化」，彼此不 import：

- `validators.py` 只有正则和布尔函数，连 `Path` 都不碰；
- `datagen.py` 只依赖 `random`、`uuid`、`datetime`，不知道文件为何物；
- `fixtures.py` 只依赖 `json`、`csv`、`Path`，不关心数据从哪来。

这种拆法的好处是测试时能单独替换。想验证「生成器造的手机号一定过校验器」，不需要碰文件系统；想验证「落盘失败会不会留下半个文件」，不需要造真数据。`__init__.py:9` 起把公开名字一次性导出，调用方写 `from testkit import DataGen, dump_json` 就行，不用记模块路径。

## 3. 校验：先判断，再抛错

```python
PHONE_RE = re.compile(r"^1[3-9]\d{9}$")

def is_phone(value) -> bool:
    return isinstance(value, str) and bool(PHONE_RE.match(value))

def require(field, value, check):
    if not check(value):
        raise ValidationError(field, value, "格式不符合要求")
    return value
```

仓库里的真实写法略有不同：`labs/ch07-testkit/testkit/validators.py:7` 起的四个正则都**不带** `^` 和 `$`，判断时统一用 `fullmatch`：

```python
PHONE_RE = re.compile(r"1[3-9]\d{9}")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
ID_RE = re.compile(r"\d{17}[\dXx]")
MONEY_RE = re.compile(r"\d+(\.\d{1,2})?")

def is_phone(value: str) -> bool:
    return isinstance(value, str) and bool(PHONE_RE.fullmatch(value))
```

设计取舍：

- `is_*` 只返回布尔，不打日志不抛异常 —— 方便在推导式、断言里用；
- 需要报错时用 `require`（`validators.py:43`），异常里带 `field`，接口用例可以直接断言「哪个字段错了」；
- `isinstance` 先挡住非字符串：正则函数遇到 `None` 会抛 `TypeError`，校验器不该把「类型不对」变成「程序崩了」；
- `is_money` 单独挡 `bool`（`validators.py:38`）：Python 里 `True` 是 `int` 的子类，`str(True)` 是 `"True"` 过不了正则，但 `is_money(1)` 会返回 `True`，边界要自己划清。

### 3.1 为什么用 `fullmatch` 而不是 `match` + `$`

因为 `$` 不是「字符串结尾」，是「结尾或结尾前的一个换行」。实测（本机 Python 3.11.9）：

```text
>>> is_phone("13800138000\n")
False
>>> re.match(r"^1[3-9]\d{9}$", "13800138000\n")
<re.Match object; span=(0, 11), match='13800138000'>
>>> re.match(r"1[3-9]\d{9}", "13800138000abc")
<re.Match object; span=(0, 11), match='13800138000'>
```

两行合起来说明两个问题：

1. `re.match` 只在**开头**尝试匹配，模式里不写 `$` 就完全不关心结尾，`"13800138000abc"` 照样通过；
2. 写了 `$` 也不够，`"13800138000\n"` 仍然通过——`$` 允许末尾恰好一个换行（Python 文档里写的是「end of string or just before the newline at the end of the string」）。

`fullmatch` 要求整个字符串都被模式吃掉，没有这两个后门。仓库的测试专门钉住这条：`labs/ch07-testkit/tests/test_testkit.py:140` 的 `test_is_phone_rejects_trailing_newline` 断言带换行的号码是 `False`。如果只写 `match` + `$`，这条测试会红。

同样的坑在 `EMAIL_RE`、`ID_RE`、`MONEY_RE` 上：它们都没写锚点，靠的是调用处统一 `fullmatch`。一旦有人图省事改成 `re.search`，`"xx13800138000yy"` 也会被判成合法手机号。

## 4. 生成：唯一性靠 uuid，可复现靠种子

```python
def unique_phone(rng=None) -> str:
    rng = rng or random.Random()
    return f"1{rng.choice('3456789')}{_digits(9, rng)}"
```

```python
@dataclass
class DataGen:
    seed: int = 20261116
```

两个关键点：

- **唯一**：手机号空间是 7×10^9（第二位只能 3–9，共 7 种；后面 9 位各 10 种）；真实项目里用 `uuid` 派生或加自增序列，本工具箱用「已用集合 + 重试」保证同实例内不重复（`labs/ch07-testkit/testkit/datagen.py:50`）；
- **可复现**：同一个 `seed` 生成同一批数据。失败用例能原地重放，不用截图存 Excel。

`orders()` 先生成结构化数据，再落盘：

```python
{"order_no": "SO20261116A1B2C3", "customer": "李静", "phone": "139...", "amount": 128.5, ...}
```

### 4.1 为什么「同一个 seed」不等于「逐字节相同」

这是本章最容易被讲错的一点。`DataGen` 里其实有三条独立的熵源：

| 字段 | 来源 | 受 seed 控制？ |
| --- | --- | --- |
| `customer` / `phone` / `qty` / `amount` | `random.Random(seed)` | 是 |
| `email` | `uuid.uuid4()`（`datagen.py:25`） | 否 |
| `order_no` | `datetime.now()` + `uuid.uuid4()`（`datagen.py:30`） | 否 |

所以「同一 seed 跑三次，文件逐字节相同」是**错的**。实测（`ch07_extras.py` 现场 1，`ch07_extras.py:43` 起；全量哈希每次都不同，这里只是某次现场，稳定的只有第二行）：

```text
全量哈希   : ebb7cc0bae2f6aae / f85265a883b12b90 / 79f1bf2da88e19e7
稳定字段哈希: 97bc143a33908b41 / 97bc143a33908b41 / 97bc143a33908b41
全量逐字节一致: False
稳定字段一致  : True
首条订单里会变的字段: ['order_no', 'email']
  order_no: SO20261211AC8000 vs SO20261211B79210
  email   : qa.203c1a9d@example.com vs qa.96415f11@example.com
  customer: 郑平 vs 郑平 (相同)
```

结论要分两层说：

- **随机流可复现**：姓名、手机号、数量、金额由同一条 `random.Random` 流决定，三次完全一致；
- **业务标识不可复现**：邮箱和订单号故意用了 uuid 与当前时间，保证跨进程、跨机器也不撞。这不是 bug，是设计——但它们让「全量字节比对」失去意义。

要比较两批数据是否「同一批」，有两个正确做法：抽稳定字段做指纹（`ch07_extras.py:29` 的 `STABLE_KEYS`），或者序列化时固定 `sort_keys=True`（`ch07_extras.py:34`）。直接 `sha256(文件字节)` 比的是「时间 + uuid」，不是数据。

仓库的测试也只断言了能复现的部分：`tests/test_testkit.py:77` 只比 `customer` 和 `qty`，没有比整条 payload。这是有意的克制，不是漏测。

失败重放的正确姿势是「记 seed，不记文件」：用例失败时把 seed 打进日志或 `pytest.fail` 的消息里，下次 `DataGen(seed=那个值)` 就能把同一批姓名、号码、金额重新造出来。订单号和邮箱仍然会变，但它们本来就是给服务端做唯一键的，重放时不需要一样；真正影响断言的是金额、数量、SKU 这些稳定字段。

### 4.2 唯一性：集合重试挡得住单实例，挡不住多进程

`DataGen.phone()` 用一个 `set` 记住发过的号码，撞了就重抽，最多重试 1000 次（`datagen.py:51`）。这对「一个测试进程里造几千条」足够，但它保证不了跨进程唯一——两个 worker 各自持有一个空集合，仍然可能发出同一个号。

先算清单实例内的碰撞概率。生日问题的近似式是 `1 - exp(-n(n-1) / 2N)`，N = 7×10^9：

```text
   10,000 条 -> 期望撞 0.01 次
  100,000 条 -> 期望撞 0.71 次
1,000,000 条 -> 期望撞 71.43 次
实测 1,000,000 条撞上的条数: 77
撞一次概率到 50% 大约需要 98,509 条
```

所以「一万条随机样本约 5% 会撞」的说法是错的：一万条只有约 0.7% 的概率至少撞一次；样本到十万条量级才接近一半。真正危险的是百万级批量造数，或者跑了很多轮、每轮都从同一个起点开始。

工程上的选择：

- 单进程、几千条：`set` + 重试够用；
- 多进程 / 多次运行：用 uuid 派生，或者数据库序列、账号池；
- 要「可读又唯一」：业务前缀 + 日期 + 自增，别用随机数硬扛。

## 5. 落盘：json 与 csv 的分工

| 格式 | 适合 | 注意 |
| --- | --- | --- |
| JSON | 嵌套结构、接口请求体、给代码读 | `ensure_ascii=False`、日期用 `default=` |
| CSV | 给人看、给 Excel、参数化用例 | `utf-8-sig` 防乱码、`newline=""` 防空行 |

```python
dump_json("data/orders.json", orders)
dump_csv("data/orders.csv", orders)
```

`fixtures.dump_json` 里加了 `default=`（`labs/ch07-testkit/testkit/fixtures.py:20`），`date`/`datetime` 自动转 ISO 字符串 —— 否则会抛：

```text
TypeError: Object of type date is not JSON serializable
```

`dump_csv` 用 `DictWriter`，表头取第一行的键（`fixtures.py:42`）。这要求所有行的字段集合一致：字段少了会写空，字段多了默认抛 `ValueError`，不会悄悄丢列。

### 5.1 为什么 CSV 要 `utf-8-sig` 加 `newline=""`

两件事各管一个毛病。

**BOM**：`utf-8-sig` 会在文件头写三个字节 `ef bb bf`。实测：

```text
BOM 前 3 字节: ef bb bf
```

Excel 打开不带 BOM 的 UTF-8 CSV 时，会按系统本地编码（中文 Windows 是 GBK）猜，中文就成乱码。加了 BOM，Excel 才认 UTF-8。代价是「按字节读」的程序会看到这三个字节，所以读的时候也要用 `utf-8-sig`——测试里就是这么读的（`tests/test_testkit.py:120`）。

**换行**：`csv` 模块自己会写 `\r\n`，而 `open()` 在文本模式下默认还会把 `\n` 翻译成 `\r\n`。两层叠加就变成 `\r\r\n`，用 `splitlines()` 看会多出空行。实测：

```text
不写 newline 的 repr: 'id,name\n\n1,张三\n\n'
不写 newline 行数: 4
原始字节: b'id,name\r\r\n1,\xe5\xbc\xa0\xe4\xb8\x89\r\r\n'
```

加上 `newline=""` 之后是 2 行、字节里只有单个 `\r\n`。这条在 Windows 上必踩，Linux 上因为默认不翻译换行而看不出来——同一份代码在两个平台产物不同，本身就是「不可复现」的一种。

## 6. 在用例里怎么用

```python
def test_create_order(tmp_path):
    gen = DataGen(seed=1)
    payload = gen.order("SKU-9", qty=2)

    assert is_phone(payload["phone"])
    assert is_money(f"{payload['amount']:.2f}")

    path = dump_json(tmp_path / "order.json", payload)
    body = load_json(path)          # 当成「接口返回」来断言
    assert body["sku"] == "SKU-9"
```

真实项目里把 `tmp_path` 换成 `data/fixtures/`，一次生成、多个用例共享，跑完不删——出问题能直接翻文件。

关于「落盘夹具」，分清两个层次：

- `tmp_path` 是 pytest 内置的**函数级**夹具，每个用例一个独立目录，跑完自动清。仓库里所有落盘测试都用它（`tests/test_testkit.py:104` 起）；
- 需要跨用例共享、又要清理的，用 `yield` 写自定义夹具：

```python
@pytest.fixture(scope="session")
def orders_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("data") / "orders.json"
    dump_json(path, DataGen(seed=7).orders(20))
    yield path
    path.unlink(missing_ok=True)     # yield 之后收尾
```

`conftest.py`（`labs/ch07-testkit/conftest.py:5`）只做一件事：把 `labs/ch07-testkit` 塞进 `sys.path`，让 `pytest labs` 从仓库根跑时也能 `import testkit`。它**不**负责清理 `_out/`——`demo.py` 是给人直接跑的，产物留在 `_out/` 里方便查看；测试则一律用 `tmp_path`，互不干扰。

复用同一份文件的写法见 `tests/test_testkit.py:130`：生成一次，读两次，断言两次结果相等，再断言 SKU 集合。这模拟的正是「接口用例写数据、UI 用例读同一份」。

夹具的 scope 要和数据的生命周期对齐：`tmp_path` 是函数级，适合「造一份、用一个、扔一个」；订单这种造一次给十个用例读的数据，用 `scope="session"` 的 `tmp_path_factory`，别用函数级夹具反复造。反过来说，任何会修改数据的用例都不该共享同一份文件——读的人多了，写的人就必须独占。

`_out/` 是 `demo.py` 的演示产物目录，不是夹具目录。它每次被覆盖写（文件名固定），适合人肉查看，不适合并行测试；测试代码不要从 `_out/` 读数据，否则 `demo.py` 一跑，测试输入就变了。

## 7. 一条命令验证

```powershell
python labs/ch07-testkit/demo.py
python -m pytest labs/ch07-testkit -q
```

`demo.py` 做四件事并自检：生成 5 条订单 → 校验手机号/邮箱 → 写 json 与 csv → 读回求和。本机实测输出：

```text
生成 5 条订单
JSON: labs\ch07-testkit\_out\orders.json（1023 B）
CSV : labs\ch07-testkit\_out\orders.csv（434 B）
复读条数 5，合计金额 2639.57
样例： {'order_no': 'SO20261211B5B231', 'customer': '郑平', 'phone': '16585908308', 'email': 'qa.4b1bc97a@example.com', 'sku': 'SKU-1', 'qty': 5, 'amount': 631.2}
自检通过
```

上面这行样例会变：`order_no` 带当前日期和 uuid，`email` 带 uuid，重跑一次就不同；`customer`、`phone`、`qty`、`amount` 每次都一样。

测试输出：

```text
.....................                                                    [100%]
21 passed in 0.20s
```

21 条不是随口说的：4 条参数化手机号 + 17 条单测，覆盖校验器边界、唯一性、seed 复现、JSON 日期、CSV 表头与空输入、夹具复用、末尾换行。

## 8. 还能往哪长

- **参数化**：把 `orders()` 的结果喂给 `@pytest.mark.parametrize`，一个用例覆盖 5 组数据；
- **落库**：`fixtures` 再加一个 `dump_sqlite()`，测试前灌数据、测试后清表；
- **清理**：加 `cleanup(path)` 或直接用 `tmp_path`，别把脏数据留在仓库里；
- **契约校验**：用 `jsonschema` 校验「接口返回结构」，比逐字段断言更省事。

## 常见坑（造数与落盘版）

1. **把「seed 相同」当成「文件相同」**。只有 `random.Random` 那条流可复现，uuid 和 `datetime.now()` 每次都在变。要比对就比稳定字段，或 `json.dumps(..., sort_keys=True)`；拿文件哈希比，永远为假。

2. **用 `re.match` + `$` 校验整串**。`$` 会放过末尾一个换行，`match` 不锚结尾。统一 `fullmatch`，或者至少 `\Z`；仓库测试 `tests/test_testkit.py:140` 就是钉这个的。

3. **以为 `is_money` 能挡负数和小数位**。`MONEY_RE` 只匹配「数字 + 最多两位小数」，`-1` 因为带负号过不了，`12.345` 因为三位小数过不了；但 `is_money(1e3)` 会先把浮点转成 `"1000.0"` 再通过——浮点转字符串的形态要心里有数，`" 12"` 则会被 `fullmatch` 挡住。金额的真问题在精度，不在形态，见延伸知识。

4. **`dump_csv` 传空列表**。`rows[0]` 直接 `IndexError`，仓库提前抛了更明确的 `ValueError("rows 不能为空")`（`fixtures.py:38`）。空数据要么别落盘，要么显式写表头。

5. **CSV 字段集合不一致**。`DictWriter` 以第一行定表头，后面的行多键会抛错、少键写空。要混着写就先取并集，或者按类型拆文件。

6. **相对路径依赖当前目录**。`dump_json("data/orders.json")` 从仓库根跑和从 `labs/` 跑会落到两个地方。脚本里用 `Path(__file__).resolve().parent` 定位（`demo.py:14`），测试里用 `tmp_path`。

7. **以为 `DataGen` 的唯一集合能跨进程**。`_used_phones` 是实例字段（`datagen.py:43`），每个进程一份；xdist 并行或两个脚本同时跑，照样可能撞。跨进程唯一要靠 uuid、数据库序列或预分配的号段。

8. **生成完不校验就落盘**。`ch07_extras.py` 现场 4 造了 200 条「看起来像订单」的数据：手机号第二位可能是 0/1/2，金额可能是负数、三位小数，邮箱可能少顶级域。结果手机号非法 63 条、金额非法 6 条、邮箱非法 29 条，而一个只检查「字段齐不齐」的松用例照样 PASS。脏数据已经写进 `dirty.json`，等下游断言或服务端才炸。校验要放在落盘之前。

9. **以为 `rng` 参数传进去就受 seed 控制**。`unique_email(prefix="qa", rng=None)` 的签名收 `rng`，函数体却直接 `uuid.uuid4()`（`datagen.py:25`），这个参数目前是摆设。`DataGen.email()` 把 `self._rng` 传进去，看起来串上了，其实邮箱仍然每次不同。要么把参数删掉，要么真用它（比如用 `rng` 生成十六进制串），别留下「看起来可复现」的假象。

## 8.5 本章实操

本章的实验全在 `labs/ch07-testkit/`，21 条测试对应三块能力：

| 文件 | 覆盖什么 | 对应正文 |
| --- | --- | --- |
| `labs/ch07-testkit/testkit/validators.py` | 校验器（类型/边界/错误信息）、`ValidationError` 带字段名 | §3 |
| `labs/ch07-testkit/testkit/datagen.py` | 数据生成（唯一性、可复现 seed、订单结构） | §4 |
| `labs/ch07-testkit/testkit/fixtures.py` | JSON / CSV 落盘、日期序列化、空输入保护 | §5 |
| `labs/ch07-testkit/demo.py` | 把三块串起来跑一遍并打印结果 | §6 §7 |
| `labs/ch07-testkit/conftest.py` | 把实验目录加进 `sys.path`，让 pytest 能 import | §6 |
| `labs/ch07-testkit/ch07_extras.py` | 扩展现场：seed 三次、换 seed、顺序/locale、脏数据、生日问题 | §4 §5 |

跑法：

```powershell
# 直接看输出（不需要 pytest）
.\.venv\Scripts\python.exe labs\ch07-testkit\demo.py

# 跑测试
.\.venv\Scripts\python.exe -m pytest labs\ch07-testkit -q

# 跑扩展现场（纯标准库，约 1 秒）
.\.venv\Scripts\python.exe labs\ch07-testkit\ch07_extras.py
```

实测（2026-12-11）：`demo.py` 打印 5 条订单、两个落盘路径、复读合计金额，最后 `自检通过`；`pytest labs\ch07-testkit -q` 输出 `21 passed`；`ch07_extras.py` 打印五个现场，末尾 `临时文件已清理。`

扩展现场的关键结论（原文见 `_out` 之外的控制台，脚本每次重算）：

```text
全量逐字节一致: False
稳定字段一致  : True
实测 1,000,000 条撞上的条数: 77
事后校验: 手机号非法 63/200，金额非法 6/200，邮箱非法 29/200
先校验再落盘: 200 条里只剩 118 条能用
```

## 9. 自测

1. 同一个 `seed` 跑两次 `orders()`，哪些字段相同？哪些不同？为什么？
2. 想判断「两批订单是不是同一批」，为什么不能直接比 JSON 文件字节？
3. `is_phone` 为什么用 `re.fullmatch`？`re.match` 加 `$` 差在哪？
4. `is_money(-1)`、`is_money(True)`、`is_money("12.345")` 分别返回什么？为什么？
5. `dump_csv` 为什么要 `utf-8-sig` 和 `newline=""`？各解决什么问题？
6. 生成 1 万条手机号，至少撞一次的概率大概多少？十万条呢？
7. `DataGen` 的「已用集合 + 重试」能保证多进程不重复吗？为什么？
8. 落盘夹具用 `tmp_path` 还是 `yield`？各适合什么场景？
9. 想把 5 条订单数据驱动到同一个用例，最小改动是什么？
10. 「生成函数没报错」为什么不等于「数据合法」？给一个本章的现场证据。

## 附：自测答案

1. `customer`、`phone`、`qty`、`amount` 相同（都由同一条 `random.Random(seed)` 流决定）；`order_no` 和 `email` 不同，前者用 `datetime.now()` + `uuid4`，后者直接用 `uuid4`。所以「可复现」只覆盖随机流，不覆盖业务标识。
2. 因为文件里混进了 uuid 和时间戳，同一批数据两次落盘的字节必然不同。要比对就抽稳定字段做哈希，或者序列化时 `sort_keys=True` 固定键顺序；直接比字节比的是「这次跑的时间」，不是数据本身。
3. `re.match` 只从开头匹配，不锚结尾，`"13800138000abc"` 会通过；`$` 又允许末尾一个换行，`"13800138000\n"` 也会通过。`fullmatch` 要求整串被模式吃完，两个后门都堵上。
4. 依次是 `False`、`False`、`False`。`-1` 带负号，正则不匹配；`True` 被显式的 `isinstance(value, bool)` 挡掉（否则 `str(True)` 虽不匹配，但 `1` 会匹配，边界会混）；`"12.345"` 是三位小数，`MONEY_RE` 只允许 1–2 位。
5. `utf-8-sig` 写 BOM，Excel 才按 UTF-8 解码，中文不乱码；`newline=""` 阻止 `open()` 再做一次换行翻译，否则 `csv` 写的 `\r\n` 会变成 `\r\r\n`，Windows 上多出空行。
6. 空间 N = 7×10^9。一万条的期望碰撞数约 `10^8 / (2N) ≈ 0.007`，至少撞一次约 0.7%；十万条约 50%（准确说 49% 左右）；实测一百万条撞 77 次。公式是 `1 - exp(-n(n-1)/2N)`。
7. 不能。`_used_phones` 是实例字段，每个进程各有一份，两个 worker 都从空集合开始，仍可能发出同一个号。跨进程要靠 uuid、数据库序列或预分配号段。
8. `tmp_path` 是函数级、自动清理，适合「每个用例独立造数、跑完就扔」；`yield` 适合跨用例共享、需要在结束后做额外清理（删文件、清表、停服务）的资源，清理代码写在 `yield` 之后。
9. 把 `gen.orders(5)` 的结果赋给一个列表常量，用例上加 `@pytest.mark.parametrize("row", CASES)`，用例体从 `row` 取字段，其余不动。
10. 生成器只保证「按规则拼出字符串」，不保证「符合业务约束」。现场 4 里 200 条数据全部成功生成、成功落盘，松用例也 PASS，但校验器查出 63 条手机号非法、6 条金额非法、29 条邮箱非法。只有把 `is_phone` / `is_money` / `is_email` 接在落盘之前，脏数据才进不了夹具。

## 学生常问

**Q：造数为什么要「唯一」，直接写死 alice 不行吗？**

A：写死的数据会被上一次运行留下，第二次跑就撞 409 或读到脏数据。唯一化的目的不是好看，是让用例可重复执行——同一个用例连跑十次结果一致。注意「唯一」的范围：同一个 `DataGen` 实例内唯一，不等于跨进程唯一。

**Q：正则写不出来怎么办？**

A：别硬憋。先把「必须匹配」和「必须不匹配」各写三个样例，再挑最简单的表达式；能用 `str` 方法（`startswith`、`isdigit`）就别上正则，正则只留给形态固定又复杂的字段。写完记得用 `fullmatch` 收口，再补一条「末尾带换行」的反例测试。

**Q：测试数据要不要入库管理？**

A：少量固定数据放代码里的常量或 CSV；大量组合数据用生成器现造；需要跨用例共享的才放夹具。把几百条数据塞进仓库，最后没人敢改。判断标准是「这份数据会不会被人手工编辑」——会，就放文件；不会，就现造。

**Q：有 Faker，为什么还要自己写这几十行？**

A：Faker 擅长「像真的」，不擅长「符合你的业务规则」。手机号段、订单号格式、金额精度、唯一键策略，这些都要按被测系统改；而且 Faker 的随机源同样要接 seed 才能复现。小项目直接引入 Faker 没问题，但至少要知道它生成的手机号未必过得了你家的正则——校验器仍然得自己写。

## 面试题

**Q：测试数据设计要考虑哪些维度？**

A：有效等价类、无效等价类、边界值、特殊字符与超长、类型错配、业务状态（未支付/已支付/已取消）、权限维度、并发与重复提交。造数时还要考虑「唯一性」和「可清理」。

**Q：断言写太严和太松，各自的风险？**

A：太严（全等、写死时间戳和自增 id）会在环境变化时大面积误报，团队开始无视红灯；太松（只断言 200）会漏掉业务错误，接口返回错误码也算通过。正确做法是断言契约里稳定的字段，加上业务语义。

**Q：为什么测试代码也要评审？**

A：测试代码的 bug 会让你「以为测过了」。评审关注：断言是否可判定、是否依赖执行顺序、数据是否可重复、失败信息是否足够定位。

## 延伸知识

- 金额用整数分或 `Decimal`，别用 `float` 比较；`Decimal("0.1") + Decimal("0.2") == Decimal("0.3")` 才成立。`validators.py:36` 的 `is_money` 只管形态，精度问题它管不了。
- 手机号、身份证这类有校验位的字段，生成时按规则算校验位，别用随机数字糊弄。`validators.py:31` 的 `is_id_card` 只查「17 位数字 + 数字/X」，不验最后一位校验码，随机生成的号过得了本地校验、过不了服务端。
- 数据工厂用固定 `seed` 便于复现问题，用随机 `seed` 便于发现边界，两套都留着。固定 seed 的入口在 `datagen.py:47` 的 `__post_init__`，要随机就别传 `seed`。
- 清理数据和造数据要成对出现，`yield` 之后统一清理，别指望用例自己收尾。仓库测试用 `tmp_path`（`tests/test_testkit.py:104`）把这件事交给 pytest。
