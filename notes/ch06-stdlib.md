# 第 6 章 · 标准库、文件、JSON 与异常

> 本章目标：能读写文件、处理 JSON 与 CSV、生成不重复的文件名，并用「异常 + 日志 + 测试」把失败管住。

## 1. 模块与导入

```python
import json
from pathlib import Path
from datetime import datetime, timedelta
from collections import Counter
```

- 一个 `.py` 文件就是一个模块，一个带 `__init__.py` 的目录就是包；
- `if __name__ == "__main__":` 里的代码只在「直接运行」时执行，被 import 时不执行；
- 标准库优先：路径用 `pathlib`，JSON 用 `json`，时间用 `datetime`，别自己造轮子。

### 1.1 为什么入口代码要包在 `main()` 里

`labs/ch06-stdlib/stdlib_demo.py:136` 那行 `if __name__ == "__main__":` 不是仪式。模块被 import 时 `__name__` 是模块名（`"stdlib_demo"`），只有直接运行时才是 `"__main__"`；把建目录、写文件、改 logging 配置这些动作放进这个分支，import 时就不会有副作用。

反例就在同一个文件里：`labs/ch06-stdlib/stdlib_demo.py:138` 的 `base = Path("labs/ch06-stdlib/_demo_out")` 和紧随其后的 `mkdir`，如果写在模块顶层，任何 `import stdlib_demo` 的测试都会顺手在仓库里建目录，甚至覆盖 `_demo_out` 里的文件——而且发生在 pytest 收集阶段，报错位置和真正的原因对不上。

判断标准：模块顶层只放定义（常量、函数、类、`log = logging.getLogger(__name__)`），所有「执行」——读配置、连数据库、写文件、`logging.basicConfig`——都放进 `main()`，由这行守卫调用。

## 2. 路径：pathlib 优于字符串拼接

```python
from pathlib import Path

root = Path(__file__).resolve().parent          # 当前文件所在目录
data_dir = root / "data"                        # 用 / 拼路径，跨平台
data_dir.mkdir(parents=True, exist_ok=True)     # 已存在也不报错

for p in data_dir.glob("*.json"):               # 只找一层
    print(p.name, p.suffix, p.stat().st_size)

for p in root.rglob("*.py"):                    # 递归
    print(p.relative_to(root))
```

常用：`.name` / `.stem` / `.suffix` / `.parent` / `.exists()` / `.is_file()` / `.read_text()` / `.write_text()`。

## 3. 文件读写

```python
path = Path("notes.txt")

path.write_text("第一行\n第二行\n", encoding="utf-8")     # 一次写
text = path.read_text(encoding="utf-8")                    # 一次读

with path.open("a", encoding="utf-8") as f:                # 追加
    f.write("第三行\n")

with path.open("r", encoding="utf-8") as f:
    for line in f:                                          # 逐行读，省内存
        print(line.rstrip())
```

要点：

- **永远显式写 `encoding="utf-8"`**：`open()` 不写时用系统 locale（中文 Windows 是 GBK/cp936，英文 Windows 是 cp1252），中文内容很容易乱码或直接报错；
- 用 `with`，离开代码块自动关闭文件（异常也会关）；
- 大文件不要 `read()` 全读进来，逐行迭代；
- 二进制用 `"rb"` / `"wb"`，拿到的是 `bytes`。

### 3.1 为什么每一处 `open()` 都要写 `encoding`

不写 `encoding` 时，`open()` 用的是 `locale.getpreferredencoding(False)`，不是 UTF-8。这台机器的实测（`labs/ch06-stdlib/ch06_extras.py` 的现场 1，代码在 `labs/ch06-stdlib/ch06_extras.py:31`）：

```text
系统默认编码: cp936
文件前 9 个字节: e7 ac ac e4 b8 80 e8 a1 8c
read_text() 不写 encoding -> UnicodeDecodeError: 'gbk' codec can't decode byte 0xac in position 2: illegal multibyte sequence
encoding="gbk", errors="replace": '绗�涓�琛�\n绗�浜岃��\n'
encoding="utf-8": '第一行\n第二行\n'
```

同一份文件，`"第一行"` 的 UTF-8 字节是 `e7 ac ac e4 b8 80 e8 a1 8c`，一共 9 字节；GBK 解码器按双字节去配对，配不上就在那个字节上报 `illegal multibyte sequence`。报错里的 `position 2` 是解码器判定「从这里开始不合法」的位置，换一段文字，位置也会跟着变——它只能告诉你「坏了」，不会告诉你「原文是什么」。

中间那行更值得警惕：加上 `errors="replace"` 之后程序不抛异常了，坏字节被换成 `�`，读出来一行垃圾。测试照样绿、日志照样有，数据却已经错了。`errors="ignore"` 更狠，坏字节直接删掉，长度都对不上。这两种参数只适合「打日志给人看」，落盘、入库、参与断言都不行。

还有两个容易混的默认值：`sys.getdefaultencoding()` 是 `utf-8`，那是 `str` 和 `bytes` 互转时的默认编码，跟 `open()` 无关；`-X utf8` / `PYTHONUTF8=1` 会把 `open()` 的默认编码切成 UTF-8，但那是运行环境替你兜底，代码里不能假设对面机器也这么启动。`Path.read_text()` / `write_text()` 的默认编码和 `open()` 是同一个，所以它们一样要写 `encoding="utf-8"`。

## 4. JSON

```python
import json

data = {"id": 1, "tags": ["a", "b"], "ok": True}

text = json.dumps(data, ensure_ascii=False, indent=2)   # Python -> 字符串
back = json.loads(text)                                  # 字符串 -> Python

Path("x.json").write_text(text, encoding="utf-8")
loaded = json.loads(Path("x.json").read_text(encoding="utf-8"))
```

- `ensure_ascii=False` 才能输出中文而不是 `\u4e2d`；
- 只支持基本类型：dict / list / str / int / float / bool / None；
- 遇到 `datetime`、`Decimal`、自定义对象要传 `default=`：`json.dumps(obj, default=str)`；
- `json.load(f)` / `json.dump(obj, f)` 是文件版。

### 4.1 为什么默认写 `ensure_ascii=False`

`ensure_ascii` 只决定「序列化时非 ASCII 字符是原样输出还是转成 `\uXXXX`」，`json.loads` 两种都能读回来。实测（`labs/ch06-stdlib/ch06_extras.py:49`）：

```text
ensure_ascii=True : {"city": "\u676d\u5dde", "note": "\u96e8\u5929"}
ensure_ascii=False: {"city": "杭州", "note": "雨天"}
字符数: 48 vs 28
UTF-8 字节数: 48 vs 36
loads 之后相等: True
```

一个汉字按 UTF-8 存占 3 字节，转义成 `\u676d` 是 6 个 ASCII 字节，正好翻倍；四个汉字多出 12 字节，和 `48 - 36` 对得上。JSON 规范允许 `\uXXXX`，所以 `True` 不是错，只是难读：日志里一片 `\u`，git diff 里改一个汉字整行都变红。接口传数据、落盘给人看，都写 `False`。

反过来的坑在同一个现场里（`labs/ch06-stdlib/ch06_extras.py:71`）：`ensure_ascii=False` 之后，如果落盘还用默认编码，emoji 会直接失败。

```text
write_text() 默认编码写 emoji -> UnicodeEncodeError: 'gbk' codec can't encode character '\U0001f642' in position 10: illegal multibyte sequence
```

汉字还能被 GBK 勉强收下（虽然字节和 UTF-8 不是一回事），emoji 这种 4 字节字符 GBK 根本没有对应码位，只能抛异常。所以 `ensure_ascii=False` 和 `encoding="utf-8"` 是一对，要么都做，要么都别做——只做一半，不是乱码就是异常。

## 5. CSV

```python
import csv

with open("rows.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=["id", "name"])
    writer.writeheader()
    writer.writerows([{"id": 1, "name": "a"}])

with open("rows.csv", newline="", encoding="utf-8-sig") as f:
    for row in csv.DictReader(f):
        print(row["id"], row["name"])
```

`utf-8-sig` 让 Excel 打开不乱码；`newline=""` 防止 Windows 写出多余空行。

### 5.1 逗号字段的转义交给 `csv` 模块，不要自己拼

`",".join(...)` 和 `split(",")` 只在「字段里没有逗号、引号、换行」时成立。实测（`labs/ch06-stdlib/ch06_extras.py:79`）：

```text
csv.writer 落盘: 7,"张三,李四","备注：带""引号"""
csv.reader 读回: ['7', '张三,李四', '备注：带"引号"'] | 字段数 3
手写拼接落盘: 7,张三,李四,备注：带"引号"
split(",") 读回: ['7', '张三', '李四', '备注：带"引号"'] | 字段数 4
```

转义规则就三条：字段含逗号、双引号或换行时，整个字段用双引号包起来；字段内部的双引号写成两个；行分隔用 `\r\n`。`csv.writer` 三条都做了，手写拼接一条都没做。错位不会报错，只会让下游拿到 4 个字段去对 3 个表头——要么 `IndexError`，要么更糟：第 3 列存的是「李四」，第 4 列存的是备注，看着都像字符串，一路错到报表。

读的时候同理，`csv.reader` 才能把 `"张三,李四"` 还原成一个字段。先 `read().splitlines()` 再 `split(",")` 的写法还有第二个问题：字段里带换行时（比如多行备注），连行都切错了，`csv` 会把换行当成字段的一部分，手写版会多出一行。

### 5.2 `DictWriter` 的列顺序由 `fieldnames` 决定

`write_csv()` 用 `list(rows[0].keys())` 当表头（`labs/ch06-stdlib/stdlib_demo.py:73`），所以**第一行的键顺序就是列顺序**，后面每行按 `fieldnames` 取值，不看字典自己的顺序：

```python
import csv, io

buf = io.StringIO()
writer = csv.DictWriter(buf, fieldnames=["id", "name"])
writer.writeheader()
writer.writerow({"name": "甲", "id": 1})          # 字典顺序反着写
print(buf.getvalue().strip())
try:
    writer.writerow({"id": 2, "name": "乙", "extra": 1})
except ValueError as exc:
    print("ValueError:", exc)
```

```text
id,name
1,甲
ValueError: dict contains fields not in fieldnames: 'extra'
```

多出的键直接报错，不会悄悄丢列。这是默认的 `extrasaction="raise"`；改成 `"ignore"` 会把多出来的键丢掉，但那是连「数据模型不一致」这个信号一起丢了，只在确认多余字段无害时用。

反过来说，字段集合不同的行不能混着写：要么先取并集当表头，要么按行类型分开写两个文件。

## 6. 时间、随机与唯一文件名

```python
from datetime import datetime, timedelta
import uuid, random, hashlib

now = datetime.now()
stamp = now.strftime("%Y%m%d-%H%M%S")
later = now + timedelta(days=7)

unique = uuid.uuid4().hex[:8]
digest = hashlib.md5(b"abc").hexdigest()

def unique_name(directory: Path, stem: str = "report", suffix: str = ".json") -> Path:
    """时间戳 + 短 uuid；若已存在就再抽一次。"""
    while True:
        candidate = directory / f"{stem}-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}{suffix}"
        if not candidate.exists():
            return candidate
```

要点：时间戳会撞（同一秒），uuid 才真正唯一；`random` 是伪随机，不要用于安全场景。

### 6.1 唯一文件名：`exists()` 只能降低概率，`open("x")` 才是判定

`unique_name()` 里的 `while` + `exists()` 挡不住竞态：两个进程同时检查 `report-...json` 都不存在，然后一起写，后写的覆盖先写的。时间戳只精确到秒，同一秒内必然撞（`labs/ch06-stdlib/stdlib_demo.py:91` 就是拿秒级时间戳拼名字）；uuid 把碰撞概率压到可以忽略，但「检查 + 创建」仍然是两步，中间有窗口。

让内核来判定：`open(path, "x")` 在文件已存在时抛 `FileExistsError`，创建与判存在是一条原子操作。实测（`labs/ch06-stdlib/ch06_extras.py:118`）：

```text
已存在再用 "x" 打开 -> FileExistsError errno=17: File exists
```

所以稳的写法是 uuid 命名 + `"x"` 打开，撞了就换一个 uuid 重试；`exists()` 那一步可以留作快速跳过，但不能当成保证。

写正式文件也是同一思路：先写同目录的临时文件，写完再 `os.replace(tmp, target)`。实测（`labs/ch06-stdlib/ch06_extras.py:103`）：

```text
崩在半路，正式文件仍是: {"v": 1}
replace 之后正式文件: {"v": 2, "items": [1, 2, 3]}
临时文件还在吗: False
```

`os.replace` 是改名，不是「复制到目标再删源」：同一卷内目标路径在任何时刻都指向一份完整文件，所以哪怕进程崩在写临时文件的中途，读的人拿到的还是旧的完整版本。跨卷就会露馅（`labs/ch06-stdlib/ch06_extras.py:133`）：

```text
跨盘 replace -> OSError winerror=17: 系统无法将文件移到不同的磁盘驱动器。
```

这条报错正好反证了「改名」这件事——如果是复制再删，跨盘就该能跑。所以临时文件要放在目标所在目录（比如 `target.with_suffix(".json.tmp")`），不要图省事丢进系统临时目录：那多半在 C 盘，项目在别的盘，`replace` 必然失败。

## 7. 异常

```python
try:
    value = int("abc")
except ValueError as exc:
    print("转换失败:", exc)
else:
    print("没出错才走这里")
finally:
    print("无论如何都走这里")
```

- 只捕获**你预期**的异常类型，别裸 `except:`；
- `raise` 重新抛出当前异常，`raise X from exc` 保留因果链；
- 自定义异常继承 `Exception`，带上下文信息：

```python
class ConfigError(Exception):
    def __init__(self, path: Path, reason: str):
        super().__init__(f"{path} 配置有问题：{reason}")
        self.path = path
        self.reason = reason
```

`EAFP`（先做再兜）在 Python 里比 `LBYL`（先检查再做）更常见，但**检查一次就能避免的**（如 `path.exists()`）还是先检查。

### 7.1 为什么 `raise ... from` 值得多打四个字符

`raise X from exc` 把 `exc` 记进 `X.__cause__`，同时把 `__suppress_context__` 置真。打印时，Python 会在两段 traceback 之间插一句 `The above exception was the direct cause of the following exception:`。实测（`labs/ch06-stdlib/ch06_extras.py:176`）：

```text
Traceback (most recent call last):
  File "labs\ch06-stdlib\ch06_extras.py", line 149, in parse_port
    return int(raw)
           ^^^^^^^^
ValueError: invalid literal for int() with base 10: '8o'

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "labs\ch06-stdlib\ch06_extras.py", line 170, in capture
    fn(*args)
  File "labs\ch06-stdlib\ch06_extras.py", line 151, in parse_port
    raise ConfigError(f"端口配置非法: {raw!r}") from exc
ConfigError: 端口配置非法: '8o'
```

同一段代码，只改 `raise` 那一行，三种写法的属性与打印就不一样：

```text
from exc   cause=ValueError context=ValueError suppress=True | The above exception was the direct cause of the following exception:
直接 raise   cause=None context=ValueError suppress=False | During handling of the above exception, another exception occurred:
from None  cause=None context=ValueError suppress=True | (无分隔句)
```

- 不带 `from` 时，Python 也会把「正在处理的异常」自动塞进 `__context__`，打印成 `During handling of the above exception, another exception occurred:`——因果是隐式的；
- `from exc` 把它显式写成 `__cause__`，并把隐式的 context 打印压掉，换成 direct cause 那句；
- `from None` 只压打印，`__context__` 里那条异常还在，`exc.__context__` 照样拿得到。

实战判据：包装底层异常（解析、IO、网络）一律 `from exc`，日志里用 `logger.exception` 打全栈；`from None` 只留给「底层细节对调用方没意义、还会误导」的场合，比如把 `KeyError` 包装成「配置缺字段」。

## 8. 日志

```python
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger(__name__)
log.info("开始处理 %s", path)
```

用 `%s` 占位而不是 f-string：级别不够时不会白算字符串。

## 9. 单元测试

```python
import pytest

def test_add():
    assert 1 + 1 == 2

@pytest.mark.parametrize("raw,expected", [("1", 1), (" 2 ", 2)])
def test_to_int(raw, expected):
    assert int(raw) == expected

with pytest.raises(ValueError):
    int("x")
```

- 一个测试只测一件事，名字写清「什么条件下发生什么」；
- 用 `tmp_path` fixture 造临时目录，别往真实目录写；
- 断言失败信息要能定位问题。

### 9.1 异常怎么写成测试：类型、消息、因果链三件套

`pytest.raises` 只断言「抛了这类异常」还不够，业务异常要连消息一起钉住。仓库里的写法（`labs/ch06-stdlib/test_stdlib_demo.py:28`）：

```python
def test_count_lines_missing_file(tmp_path):
    with pytest.raises(DataFileError) as info:
        count_lines(tmp_path / "nope.txt")
    assert "文件不存在" in str(info.value)
```

`as info` 拿到的是 `ExceptionInfo`，`info.value` 是真正的异常对象，所以消息、`__cause__`、自定义属性都能断言。异常链的用例（`labs/ch06-stdlib/test_stdlib_demo.py:74`）：

```python
def test_parse_int_wraps_error():
    assert parse_int("42") == 42
    with pytest.raises(DataFileError) as info:
        parse_int("abc")
    assert info.value.__cause__ is not None
```

只写 `pytest.raises(DataFileError)` 的话，`raise DataFileError("xxx")` 不带 `from` 也能过——因果链断了测试也不知道。`info.value.__cause__ is not None` 这一句，才是「确实用 `from exc` 包装过」的证据。

两个附带结论：`pytest.raises` 块里如果没抛异常，测试直接失败，不用额外写 `assert False`；异常类型别写宽（写 `Exception` 等于没测），那和裸 `except` 是同一个毛病。

## 常见坑（文件、编码与异常版）

1. **读写文本不写 `encoding`。** 本机默认 cp936，Linux 默认 UTF-8，同一份代码换台机器就 `UnicodeDecodeError` 或乱码。`open`、`read_text`、`write_text` 三处都要写。
2. **用 `errors="ignore"` 或 `errors="replace"` 压解码错误。** 报错没了，数据也没了：`replace` 把坏字节换成 `�`，`ignore` 直接删。只有「打日志给人看」可以这么干，落盘和入库不行。
3. **`json.dumps` 忘了 `ensure_ascii=False`。** 中文全变 `\uXXXX`，git diff 里一个字都认不出；反过来写了 `False` 却用默认编码落盘，遇到 emoji 直接 `UnicodeEncodeError`。这两件事要一起做。
4. **CSV 用 `split(",")` 解析。** 字段里一个逗号就让后面的列整体错位，而且不报错。写的时候漏 `newline=""`，Windows 上每行还会多一个空行。
5. **直接 `write_text` 覆盖正式文件。** 写到一半进程被杀、磁盘满、断电，正式文件就剩半截。先写同目录 `.tmp`，再 `os.replace`。
6. **临时文件放系统临时目录，再 replace 到项目盘。** 跨卷改名直接 `WinError 17`；临时文件必须和目标同目录。
7. **裸 `except:`。** 它连 `KeyboardInterrupt`、`SystemExit` 一起吞，Ctrl+C 都停不下来；`except Exception` 不吞这两个，但会把 `TypeError`、`KeyError` 这类编码错误当业务异常。只捕获你能处理的那几种。
8. **在 `except` 块外面调 `logger.exception`。** 那时没有「当前异常」，日志里只有 `NoneType: None`，等于没记。它只在 `except` 里有效。

## 10. 本章实操

`labs/ch06-stdlib/`：

```powershell
python labs/ch06-stdlib/stdlib_demo.py
python labs/ch06-stdlib/ch06_extras.py
python -m pytest labs/ch06-stdlib -q
```

`stdlib_demo.py` 包含：UTF-8 文件读写与逐行统计、JSON 往返（含中文与 `default=str`）、CSV 读写、唯一文件名生成、自定义异常与 `from` 链、`tmp_path` 下的完整文件用例。

`ch06_extras.py` 是五个能直跑的现场，输出就是 3.1 / 4.1 / 5.1 / 6.1 / 7.1 里贴的那几段：默认编码下的真实报错、`ensure_ascii` 的字节差、CSV 的引号规则、`os.replace` 的原子换文件与跨卷报错、`raise ... from` 的三种打印。它自己建临时目录、跑完删干净，不碰仓库里的文件。

## 11. 自测

1. `open(..., encoding="utf-8")` 不写会怎样？
2. `json.dumps` 输出 `\u4e2d` 是缺了哪个参数？
3. `except Exception` 为什么不该滥用？
4. 同一秒生成两个文件名，只用时间戳会出什么问题？
5. `ensure_ascii=True` 和 `False` 生成的字符串，`json.loads` 结果一样吗？字节数差在哪？
6. 字段是 `张三,李四` 时，`csv.writer` 写出来长什么样？用 `split(",")` 读会得到几个字段？
7. `os.replace(tmp, target)` 能不能把 `C:\Temp\x.json` 换到 `E:\proj\x.json`？为什么？
8. `raise X from exc` 之后，`exc.__cause__`、`exc.__context__`、`__suppress_context__` 分别是什么？
9. `open(path, "x")` 和 `if not path.exists(): open(path, "w")` 有什么区别？
10. 用 `utf-8-sig` 写 CSV 的目的是什么？读的时候也必须用 `utf-8-sig` 吗？

## 附：自测答案

1. 会用操作系统的默认编码：Windows 上常是 GBK，Linux/macOS 是 UTF-8。同一份代码换台机器就乱码或抛 `UnicodeDecodeError`，所以读写文本一律显式 `encoding="utf-8"`。
2. 缺 `ensure_ascii=False`。默认会把非 ASCII 转成 `\uXXXX`，人看着像乱码，文件也变大。
3. `except Exception` 会把「本该暴露的程序 bug」一起吞掉，日志里只剩一句「出错了」，定位不到行号；还会把 `KeyError`、`TypeError` 这类编码错误当成业务异常处理。正确做法是捕获具体异常，兜底层记录完整堆栈后再 `raise`。
4. 同一秒会生成同名文件，后写的覆盖先写的，测试数据悄悄丢一份。用 `uuid4().hex`、时间戳加序号，或者 `open(..., "x")` 让系统保证「不存在才创建」。
5. 一样。两种写法 `loads` 回来都是同一份数据（实测 `loads 之后相等: True`）。差别只在字节：`True` 把每个汉字写成 6 个 ASCII 字节的 `\uXXXX`，`False` 按 UTF-8 写 3 字节，4 个汉字差 12 字节。
6. 落盘是 `7,"张三,李四","备注：带""引号"""`：含逗号的字段整体加引号，字段里的引号翻倍。`split(",")` 会切出 4 个字段（`7`、`张三`、`李四`、`备注：带"引号"`），`csv.reader` 读回 3 个。
7. 不能。`os.replace` 是改名，要求源和目标在同一个卷；跨卷抛 `OSError: [WinError 17] 系统无法将文件移到不同的磁盘驱动器`。所以临时文件要写在目标目录里。
8. `__cause__` 是 `ValueError`，`__context__` 也是 `ValueError`，`__suppress_context__` 是 `True`——direct cause 的打印替换了 During handling 的打印。
9. `"x"` 是原子的「不存在才创建」，已存在抛 `FileExistsError`；`exists()` + `"w"` 是两步，中间有窗口，两个进程可能同时通过检查再互相覆盖。
10. `utf-8-sig` 写时在文件头加 BOM（`ef bb bf`），Excel 靠它认出 UTF-8；读的时候也用 `utf-8-sig` 才会把 BOM 吃掉，用 `utf-8` 读第一格会带上 `\ufeff`，表头对不上。

## 学生常问

**Q：`pathlib` 和 `os.path` 该用哪个？**

A：新代码用 `pathlib`：`Path("data") / "users.csv"` 拼路径、`.exists()`、`.read_text()` 都在对象上，跨平台不用管分隔符。维护老代码时遇到 `os.path` 再跟着用。

**Q：日志和 `print` 的区别到底在哪？**

A：`print` 写到标准输出，没有级别、没有时间、没法关；`logging` 有级别、时间、模块名，能按需开关、能写文件、能按大小切分。测试框架里必须用日志，CI 上才有据可查。

**Q：自定义异常有必要吗？**

A：有。`ValidationError`、`DataFileError` 这类名字本身就是信息，调用方可以只捕获它、不影响其他异常；还能带上字段名、原始值，报错时不用再拼字符串。

## 面试题

**Q：`with open(...)` 相比 `try/finally` 好在哪？**

A：`with` 保证退出时一定关闭文件（异常也会关），代码更短；它依赖上下文管理器协议（`__enter__`/`__exit__`），自己写的资源类也能支持 `with`。

**Q：JSON 序列化遇到 `datetime`、`Decimal` 会怎样？怎么处理？**

A：抛 `TypeError: Object of type datetime is not JSON serializable`。两种办法：序列化前手动转成字符串/浮点（推荐，格式可控），或者给 `json.dumps(..., default=str)` 兜底（省事但格式不可控）。

**Q：异常处理的三条铁律？**

A：一，捕获具体异常，不写裸 `except:`；二，要么处理、要么记录后重新抛出，不要静默吞掉；三，兜底层一定要带堆栈（`logger.exception`），否则等于没记录。

## 延伸知识

- `csv` 读出来全是字符串，`"1"` 不会自动变 `1`（`labs/ch06-stdlib/stdlib_demo.py:84` 的 `read_csv` 直接返回 `DictReader` 的行），要数字得自己 `int()`；写 CSV 时 `newline=""` 能避免 Windows 上多出空行。
- `datetime.now()` 是本地时间、无时区，跨机器比较会错（`labs/ch06-stdlib/stdlib_demo.py:146` 的 `datetime(2026, 11, 16, 9, 0)` 就没有 tzinfo）；要存就用带时区的 `datetime.now(timezone.utc)`。
- 文件路径别拼接字符串，`Path` 会自动处理分隔符和多余的斜杠（`labs/ch06-stdlib/stdlib_demo.py:92` 就是用 `/` 拼出文件名）。
- `logging.basicConfig(level=..., format=...)` 只在入口配置一次，模块里用 `logging.getLogger(__name__)`（`labs/ch06-stdlib/stdlib_demo.py:137` 是唯一的配置点，`:12` 是模块级 logger）。
