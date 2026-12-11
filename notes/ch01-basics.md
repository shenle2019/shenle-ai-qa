# 第 1 章 · 环境、第一个程序与基础语法

> 本章目标：搞清楚「代码跑在哪」，然后一次性把变量、类型转换、输入输出、运算符这几块地基打平。

## 1. 三个角色：解释器、编辑器、终端

| 角色 | 做什么 | 常见选择 |
| --- | --- | --- |
| 解释器 | 真正执行 `.py`，把源码翻译成机器动作 | CPython 3.11+ |
| 编辑器 / IDE | 编辑文件、补全、调试，本身不执行 | VS Code、PyCharm |
| 终端 | 敲命令、看输出、装依赖 | PowerShell、bash |

链路是：**终端调用解释器 → 解释器读文件 → 输出回到终端**。IDE 的「运行」按钮不过是在后台替你敲了 `python xxx.py`。

排查「代码不跑」的三步：文件存了吗 → 终端当前目录对不对 → `python -V` 是哪个解释器。

```powershell
python -V                 # Python 3.11.9
where python              # 看有没有装出多份
python hello.py           # 在当前目录执行
```

把这三步落到本仓库的虚拟环境上，实际输出是这样：

```powershell
.\.venv\Scripts\python.exe -V
.\.venv\Scripts\python.exe -c "import sys; print(sys.version); print(sys.executable)"
```

```text
Python 3.11.9
3.11.9 (tags/v3.11.9:de54cf5, Apr  2 2024, 10:12:12) [MSC v.1938 64 bit (AMD64)]
E:\ailearning\shenle-ai-qa\.venv\Scripts\python.exe
```

`sys.executable` 是「这次到底用了哪个解释器」的唯一可信答案，`where python` 只列 PATH 上的候选。装了多个 Python 时，这两个答案经常不一致，先看前者。

## 2. 第一个程序与注释

```python
# 单行注释：井号后面到行尾
print("hello")

"""
三引号是多行字符串，
放在语句位置时常被当作多行注释用。
"""
```

`print()` 默认换行；`end=` 可以改结尾：

```python
print("A", end=" ")
print("B")        # A B
print()           # 空行
```

`sep` 管多个参数之间，`end` 管这一次 `print` 的结尾，两个参数各管一段：

```python
print("A", "B", "C")
print("A", "B", "C", sep="-")
print("A", end="|")
print("B")
```

```text
A B C
A-B-C
A|B
```

用 `sep` 拼日志比手写 `+` 稳：参数不用先转成字符串，`None`、数字都能直接传。

## 3. 变量与四种基础类型

```python
name = "李明"     # str
age = 18          # int
height = 1.75     # float
passed = True     # bool
```

- 变量是「有名字的盒子」，赋值即绑定；
- Python 是**动态类型**：同一个名字可以先后指向不同类型的值；
- 用 `type(x)` 查类型，`isinstance(x, int)` 做判断更稳妥（`bool` 是 `int` 的子类，`isinstance(True, int)` 为 `True`）。

把四个值摆在一起看，第三列就是「它算不算 int」：

```python
for value in ("李明", 18, 1.75, True):
    print(f"{value!r:<9}{type(value).__name__:<7}{isinstance(value, int)}")
```

```text
'李明'     str    False
18       int    True
1.75     float  False
True     bool   True
```

注意最后一行：`type(True)` 是 `bool`，`isinstance(True, int)` 却是 `True`。所以「类型名是什么」和「满不满足 isinstance」是两个问题，校验入参时用后者，打印排查时用前者。

## 4. 类型转换

```python
int("56")        # 56
int(34.87)       # 34   截断，不四舍五入
float("3.14")    # 3.14
str(89)          # "89"
bool(0)          # False
bool("")         # False
bool("False")    # True  非空字符串一律为真
```

`input()` 拿到的**永远是字符串**，要算数必须先转。这一条能解释掉初学阶段一半的报错。

```python
a = "1"; b = "2"
print(a + b)             # 12   字符串拼接
print(int(a) + int(b))   # 3    数值相加
```

转换的边界值得单独记一张表，下面每一行的结果都在 `labs/ch01-basics/ch01_extras.py` 里真跑过：

| 写法 | 结果 | 说明 |
| --- | --- | --- |
| `int("56")` | `56` | 整数字面量 |
| `int(" 42 ")` | `42` | 首尾空白被忽略 |
| `int("4_2")` | `42` | 下划线可作分隔符 |
| `int("3.5")` | `ValueError` | 带小数点，不解析 |
| `int(34.87)` | `34` | 向零截断 |
| `int(-3.9)` | `-3` | 向零截断，不是 `-4` |
| `float("1e3")` | `1000.0` | 接受指数写法 |
| `str(None)` | `'None'` | 得到字符串，不是空串 |
| `bool("False")` | `True` | 非空即真 |
| `bool("0")` | `True` | 非空即真 |

### 为什么 `int("3.5")` 不是「四舍五入」而是直接报错

直觉上 `3.5` 是个数，`int` 该给 3 或 4。但 `int()` 的契约是「按指定进制解析整数字面量」，它回答的是「这个字符串能不能读成一个整数」，不是「这个数往哪边取整」。本仓库的 `to_int` 就是为这个边界写的：

```python
def to_int(text: str) -> int:
    """把用户输入转成整数。

    int('3.5') 会抛 ValueError，所以先尝试 float 再截断，
    这样 '3.5' 和 '3' 都能被接受。
    """
    try:
        return int(text)
    except ValueError:
        return int(float(text))
```

（`labs/ch01-basics/basics.py:6-15`）

`int("3.5")` 的实际报错：

```text
Traceback (most recent call last):
  File "<string>", line 1, in <module>
ValueError: invalid literal for int() with base 10: '3.5'
```

两步走之后，`to_int("3.5")` 得到 `3`，因为 `int(float("3.5"))` 先变成 `3.5` 再向零截断。这是**截断**，不是四舍五入：`int(-3.9)` 是 `-3` 而不是 `-4`。

判断标准：看到 `ValueError` 先问「这个字符串是不是数字的合法写法」，再看要不要转；别把 `int()` 当舍入函数。另外注意 `to_int` 的兜底只接了 `int` 那一层，`to_int("abc")` 会从 `float("abc")` 再抛一次 `ValueError`——兜底不是「什么都收」，脏数据该在哪层报错就在哪层报。

## 5. 输出格式化

```python
n = 8
print("你有{}个".format(n))
print("你有%d个" % n)          # 老式写法，能读但别新写
print(f"你有{n}个")            # 推荐
print(f"{3.14159:.2f}")        # 3.14 保留两位
print(f"{n:>5}")               # 右对齐宽度 5
```

f-string 里可以写表达式：`f"{n * 2}"`、`f"{name.upper()}"`。

常用的格式说明符，结果都真跑过：

| 写法 | 结果 | 用途 |
| --- | --- | --- |
| `f"{n}"` | `8` | 直接插值 |
| `f"{n:>5}"` | `    8` | 右对齐，宽度 5 |
| `f"{n:02d}"` | `08` | 补零到两位 |
| `f"{1234567:,}"` | `1,234,567` | 千分位 |
| `f"{0.873:.1%}"` | `87.3%` | 百分比，一位小数 |

### 为什么秒数要写成 `{secs:02d}`，而不是直接拼

`labs/ch01-basics/basics.py` 里把秒数转成 `1h02m03s` 的函数只有九行，关键在最后两个 `return`：

```python
def format_duration(seconds: int) -> str:
    """把秒数格式化成 1h02m03s；不足一小时省略小时。"""
    if seconds < 0:
        raise ValueError("秒数不能为负")
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h{minutes:02d}m{secs:02d}s"
    return f"{minutes}m{secs:02d}s"
```

（`labs/ch01-basics/basics.py:18-26`）

如果图省事写成 `f"{minutes}m{secs}s"`，63 秒会变成 `1m3s`，和 `1m03s` 混在日志里既难扫，也没法直接按字符串排序。实测对比：

```python
format_duration(3600)   # '1h00m00s'
format_duration(63)     # '1m03s'
f"{1}m{63 - 60}s"       # '1m3s'
format_duration(59)     # '0m59s'
```

判断标准：凡是「人能读、机器也要比」的时间、编号、日期，宽度和补零写进格式串；靠事后 `zfill` 或字符串替换，迟早漏一处。

## 6. 运算符

| 类别 | 运算符 | 说明 |
| --- | --- | --- |
| 算术 | `+ - * / // % **` | `/` 得浮点，`//` 地板除，`%` 取余，`**` 幂 |
| 比较 | `== != > >= < <=` | 结果是 `bool` |
| 逻辑 | `and or not` | 短路求值 |
| 成员 | `in` / `not in` | 字符串、列表、字典都用得上 |
| 身份 | `is` / `is not` | 比的是**是不是同一个对象**，不是值相等 |
| 赋值 | `= += -= *= /= %=` | 对数字/字符串，`x += 1` 等价 `x = x + 1`；对列表，`lst += [1]` 是就地扩展，`lst = lst + [1]` 才新建 |

```python
print("abc" * 3)          # abcabcabc
print(6 ** 2)             # 36
print(7 % 2)              # 1
print("Hello" in "Hello World")   # True
print(3 in [1, 2, 3])             # True

a = [1, 2, 3]
b = a
c = [1, 2, 3]
print(a is b, a == c)     # True True
print(a is c)             # False  值相同但不是同一个对象
```

::: tip `==` 与 `is` 的分工
判断「值一样」用 `==`；判断「是不是同一个对象」用 `is`。日常只有和 `None` 比较时才惯用 `is None`。
:::

### 为什么 `1 / 2 * 2` 是 1.0，而 `-2 ** 2` 是 -4

这两个表达式都像「先算后面」，实际是两条不同的规则：`*` 和 `/` 同级，从左往右；`**` 比一元负号紧，而且右结合。`labs/ch01-basics/ch01_extras.py` 把这类容易写错的表达式逐条求了值：

```python
("2 + 3 * 4", lambda: 2 + 3 * 4, "先乘后加"),
("(2 + 3) * 4", lambda: (2 + 3) * 4, "括号优先"),
("10 - 4 - 3", lambda: 10 - 4 - 3, "同级左结合"),
("10 - (4 - 3)", lambda: 10 - (4 - 3), "括号改变顺序"),
("1 / 2 * 2", lambda: 1 / 2 * 2, "陷阱：同级从左往右"),
("1 / (2 * 2)", lambda: 1 / (2 * 2), "想要 0.25 得加括号"),
("-2 ** 2", lambda: -2**2, "陷阱：** 比一元负号紧"),
("(-2) ** 2", lambda: (-2) ** 2, "加括号才是 4"),
("2 ** 3 ** 2", lambda: 2**3**2, "** 右结合"),
("7 / 2", lambda: 7 / 2, "真除法得浮点"),
("7 // 2", lambda: 7 // 2, "地板除"),
("-7 // 2", lambda: -7 // 2, "陷阱：向下取整得 -4"),
```

（`labs/ch01-basics/ch01_extras.py:45-56`）

同一次运行里，这几条的结果是（整理成表，值未改动）：

| 表达式 | 结果 | 读法 |
| --- | --- | --- |
| `2 + 3 * 4` | `14` | 先乘后加 |
| `1 / 2 * 2` | `1.0` | 同级从左往右，不是 0.25 |
| `1 / (2 * 2)` | `0.25` | 括号改变顺序 |
| `-2 ** 2` | `-4` | 先算 `2 ** 2`，再取负 |
| `(-2) ** 2` | `4` | 括号包住负号 |
| `2 ** 3 ** 2` | `512` | `**` 右结合，先算 `3 ** 2` |
| `-7 // 2` | `-4` | 向下取整，不是向零截断 |

`1 / 2 * 2` 不是 `0.25`：`/` 先算，得到 `0.5`，再乘 2。`-2 ** 2` 也不是 `4`：先算 `2 ** 2 = 4`，再取负。判断标准：同级运算符从左往右，`**` 比一元负号紧且右结合；拿不准就加括号，括号不影响可读性，猜错才影响。

## 7. 标识符与命名

- 由字母、数字、下划线组成，不能数字开头；
- 区分大小写；不能与关键字重名（`if`、`for`、`class`…）；
- 约定：变量/函数 `snake_case`，类 `PascalCase`，常量 `UPPER_CASE`；
- 别用 `list`、`dict`、`str` 这种内置名当变量名，会把内置函数遮住。

「关键字」不止硬关键字。`match` 是软关键字，只在 `match ...:` 这种语法位置才当关键字，所以 `match = 1` 是合法的：

```python
import keyword

print(len(keyword.kwlist))              # 35
print(keyword.iskeyword("match"))       # False
print(keyword.issoftkeyword("match"))   # True
match = 1                               # 合法：软关键字
print(match)                            # 1
```

```text
35
False
True
1
```

软关键字能当变量名，但不建议——同一段代码里既当名字又出现在 `match` 语句里，读的人要多想一步。遮住内置名的后果更直接：

```python
list = [1, 2]
list((3, 4))
```

```text
TypeError: 'list' object is not callable
```

变量名先被找到，`list` 就不再是那个类型构造器。查的时候看报错里的 `'list' object`：它说的是「你给的名字现在指向一个 list 对象」，不是「list 不能用」。

## 8. 本章实操

`labs/ch01-basics/`：

```powershell
python labs/ch01-basics/basics.py        # 跑一遍基础语法 demo
python -m pytest labs/ch01-basics -q     # 跑测试
```

三个文件各管一段，行数是实际数出来的：

| 文件 | 行数 | 作用 |
| --- | --- | --- |
| `basics.py` | 55 | 类型转换、时长格式化、`is`/`==`、优先级 demo |
| `test_basics.py` | 51 | 10 条测试，覆盖边界与负例 |
| `ch01_extras.py` | 137 | 42 条表达式对照，13 条标了「陷阱」 |

`ch01_extras.py` 是纯标准库、可直接跑的补充实验，补的是正文里容易「看懂了但会写错」的地方：类型转换的边界、`/` 与 `//` 的符号、`**` 与一元负号的优先级、浮点误差、软关键字与内置名遮蔽。

```powershell
.\.venv\Scripts\python.exe labs\ch01-basics\basics.py
.\.venv\Scripts\python.exe labs\ch01-basics\ch01_extras.py
.\.venv\Scripts\python.exe -m pytest labs\ch01-basics -q
```

`basics.py` 的输出：

```text
to_int('3.5') = 3
format_duration(3723) = 1h02m03s
format_duration(83) = 1m23s
姓名: 李明 | 年龄: 18
2+3*4 / (2+3)*4 = [14, 20]
a is b: True | a == c: True | a is c: False
bool('False') = True | bool('') = False
```

`ch01_extras.py` 的头尾（中间是同一格式的逐条结果，节选）：

```text
Python 3.11.9 | 第 1 章补充实验

== 类型转换 ==
int("56")                          56    # 正常
int(34.87)                         34    # 截断，不四舍五入
int("3.5")                         ValueError: invalid literal for int() with base 10: '3.5'    # 陷阱：只认整数字面量
...
== 遮住内置名 ==
list = [1, 2] 之后再调用 list((3, 4))：
  TypeError: 'list' object is not callable

共 42 条表达式，其中 13 条标了「陷阱」。
```

测试结果：

```text
..........                                                               [100%]
10 passed in 0.08s
```

耗时那一项每次跑都不同，只看 `10 passed`，别对时间。

通过标准：`10 passed`，且 `ch01_extras.py` 结尾会打印 `共 42 条表达式，其中 13 条标了「陷阱」。`——数字对不上，说明你改过文件，回头核对。

## 常见坑（8 条）

### 坑 1：`input()` 的返回值直接参与加法

- 症状：`TypeError: can only concatenate str (not "int") to str`，代码形如 `age = input("年龄：") + 1`。
- 原因：`input()` 永远返回 `str`；`+` 在 `str` 上是拼接，右边是 `int` 时它不会隐式转换，直接拒绝。
- 怎么查：`print(repr(age))`，输出带引号（`'18'`）就是字符串；不带引号（`18`）才是数字。`type(age)` 也能确认，但 `repr` 一眼就能看出值本身长什么样。

### 坑 2：`int("3.5")` 抛 `ValueError`，于是改成 `int(float(...))` 就以为万事大吉

- 症状：`ValueError: invalid literal for int() with base 10: '3.5'`；改成 `int(float("3.5"))` 后得到 `3`，但 `int(float("-3.9"))` 得到 `-3`，和业务说的「向下取整到 -4」不一致。
- 原因：`int()` 只解析整数字面量，不管小数；`int(float(...))` 是**向零截断**，不是四舍五入，也不是向下取整。
- 怎么查：先跑 `labs/ch01-basics/ch01_extras.py:29` 那条 case 看原始异常，再看 `labs/ch01-basics/basics.py:6` 的 `to_int` 是怎么两步走的；要按小数位取整用 `round`（注意它是银行家舍入，见坑 7），要向下取整用 `math.floor`，别让 `int` 兼职。

### 坑 3：`bool("False")` 和 `bool("0")` 都是 `True`

- 症状：配置里写 `DEBUG="False"`，程序却按调试模式跑；表单里填 `"0"`，被当成「有值」。
- 原因：`bool()` 只看空不空，非空字符串一律为真，跟字符串内容是不是「假」无关。
- 怎么查：`print(bool("False"), bool("0"), bool(""))`，实测输出 `True True False`；要按语义判真，比较字符串本身，例如 `text.strip().lower() in ("true", "1", "yes")`。

### 坑 4：`1 / 2 * 2` 以为是 `0.25`，`-2 ** 2` 以为是 `4`

- 症状：面积、单价、折扣算出来差几倍；幂运算结果符号反了。
- 原因：`*` 与 `/` 同级、从左往右；`**` 的优先级高于一元负号，且右结合。
- 怎么查：把两种写法并排打印（`labs/ch01-basics/ch01_extras.py:49` 起就是这张对照表），看哪个符合业务定义；拿不准就加括号，括号是零成本的。

### 坑 5：`b = a` 以为是复制

- 症状：只改了 `b`，`a` 也跟着变；函数里改参数，调用方的列表被改。
- 原因：赋值是给同一个对象再绑一个名字，`id(a) == id(b)`；列表的 `append`、`+=` 都是原地修改。
- 怎么查：`print(a is b, id(a), id(b))`；`labs/ch01-basics/basics.py:29` 的 `same_object` 就是干这个的。要真复制用 `b = a[:]`、`list(a)`，嵌套结构用 `copy.deepcopy`。

### 坑 6：`f"{minutes}m{secs}s"` 输出 `1m3s`

- 症状：时长日志里 `1m3s`、`1m03s`、`1h2m3s` 混着出现，肉眼能读，按字符串排序就乱。
- 原因：整数转字符串不带前导零；`02d` 里的 `0` 是「补零」，`2` 是「最小宽度」，两个都不能省。
- 怎么查：拿 `labs/ch01-basics/basics.py:26` 的写法和手拼的 `f"{minutes}m{secs}s"` 对比，实测 `'1m03s'` 对 `'1m3s'`；再跑一个 `format_duration(59)`，看是不是 `'0m59s'`。

### 坑 7：`f"{x:.2f}"` 不是「四舍五入」

- 症状：`f"{2.675:.2f}"` 得到 `'2.67'`，财务说应该是 `2.68`；`round(2.5)` 得到 `2`，和小学学的「四舍五入」不一样。
- 原因：`2.675` 在二进制里存不下，实际存的是 `2.67499999999999982236`；`round` 与格式化都按存储值取整，`round` 还用银行家舍入（`.5` 向偶数靠）。
- 怎么查：`format(2.675, '.20f')` 看真实存储值；金额别用 `float`，用 `Decimal(str(x))` 加显式舍入模式，实测 `Decimal("2.5").quantize(Decimal("1"), rounding=ROUND_HALF_UP)` 得到 `3`。

### 坑 8：用 `list`、`str` 这类内置名当变量

- 症状：后面再调 `list(...)` 报 `TypeError: 'list' object is not callable`。
- 原因：名字查找先命中你定义的变量，内置名字被遮住；模块级、函数级都会发生。
- 怎么查：搜同文件里有没有 `list =`、`str =`、`id =`；跑 `labs/ch01-basics/ch01_extras.py:87` 的 `shadow_builtin` 能直接复现，报错里 `'list' object` 指的是「这个名字现在指向一个列表对象」。

## 9. 自测

1. `int("3.5")` 会怎样？该怎么写才对？
2. `bool("False")` 为什么是 `True`？
3. `a = [1,2]; b = a; b.append(3)` 之后 `a` 是什么？为什么？
4. 用一行 f-string 输出 `姓名: 李明 | 年龄: 18`。
5. `7 // -2` 和 `-7 % 2` 各是多少？`divmod(-7, 2)` 呢？
6. `1 / 2 * 2` 与 `-2 ** 2` 各是多少？为什么和直觉不一样？
7. `f"{2.675:.2f}"` 输出什么？为什么不是 `2.68`？
8. `type(True)` 是什么？`isinstance(True, int)` 呢？这两个结论矛盾吗？
9. `keyword.iskeyword("match")` 返回什么？能拿 `match` 当变量名吗？
10. `format_duration(3600)` 与 `format_duration(-1)` 分别返回什么？

## 附：自测答案

1. `int("3.5")` 抛 `ValueError`，因为 `int()` 只认整数字面量。要转就写 `int(float("3.5"))`，但更稳的是先判断字符串是不是整数形态，别让脏数据把用例炸掉。
2. `bool("False")` 是 `True`——`bool()` 只看「空不空」，非空字符串一律为真。要判断真假语义，比较字符串本身：`text.strip().lower() in ("true", "1", "yes")`。
3. `a` 会变成 `[1, 2, 3]`。`b = a` 只是把同一个列表对象多挂一个名字，`append` 原地修改，所以两边都变。要各改各的，用 `b = a[:]` 或 `list(a)`。
4. `print(f"姓名: {name} | 年龄: {age}")`。
5. `7 // -2` 是 `-4`，`-7 % 2` 是 `1`，`divmod(-7, 2)` 是 `(-4, 1)`。`//` 向负无穷取整，`%` 的符号跟除数走，所以商乘除数加余数正好还原被除数：`-4 * 2 + 1 == -7`。
6. `1 / 2 * 2` 是 `1.0`（同级从左往右，先 `0.5` 再乘 2）；`-2 ** 2` 是 `-4`（`**` 比一元负号紧，先算 `2 ** 2` 再取负）。想要 `0.25` 写 `1 / (2 * 2)`，想要 `4` 写 `(-2) ** 2`。
7. 输出 `'2.67'`。`2.675` 的二进制存储是 `2.67499999999999982236`，格式化按存储值取整；与此同时 `round` 用的是银行家舍入，`.5` 向偶数靠。金额用 `Decimal` 并显式指定 `ROUND_HALF_UP`。
8. `type(True)` 是 `<class 'bool'>`，`isinstance(True, int)` 是 `True`。不矛盾：`bool` 是 `int` 的子类，`True` 参与算术时就是 `1`；`type()` 回答「精确类型」，`isinstance()` 回答「是不是某一类」。
9. `keyword.iskeyword("match")` 返回 `False`，`keyword.issoftkeyword("match")` 返回 `True`。所以 `match = 1` 合法；但软关键字只在特定语法位置生效，同一个名字两种角色，读起来费劲，不建议用。
10. `format_duration(3600)` 返回 `'1h00m00s'`（小时位出现，分秒补零）；`format_duration(-1)` 抛 `ValueError: 秒数不能为负`，因为函数第一行就挡了负数。

## 学生常问

**Q：`print(a, b)` 中间的空格能去掉吗？**

A：能。`print` 的 `sep` 默认是一个空格，`print(a, b, sep="")` 就不带空格；行尾换行由 `end` 控制，`end=""` 表示不换行。

**Q：Python 变量要不要先声明类型？**

A：不用，赋值即创建。但「不用声明」不等于「没有类型」：`type(x)` 随时能查，写类型标注（`def f(x: int) -> str`）只是给人看和给编辑器看，运行时不强制。

**Q：读文件报 `UnicodeDecodeError` 怎么办？**

A：先把编码说清楚，`open(path, encoding="utf-8")`。Windows 上老文件可能是 GBK，实在不确定就用 `errors="replace"` 先看内容再决定，别直接忽略。

## 面试题

**Q：Python 里哪些类型可变、哪些不可变？这有什么实际影响？**

A：`list`、`dict`、`set` 可变；`int`、`str`、`tuple`、`frozenset` 不可变。影响有三处：**不可哈希**的对象不能当字典键（`list`/`dict`/`set` 不行，含这些元素的 `tuple` 也不行；反过来，自己实现了 `__hash__` 的可变类可以当键）；函数默认参数写成 `[]` 会被所有调用共享；多线程共享可变对象要加锁。

**Q：`is` 和 `==` 有什么区别？**

A：`==` 比值（调用 `__eq__`），`is` 比身份（是不是同一个对象）。判断 `None` 用 `is None`；比较数值和字符串用 `==`。小整数和短字符串有驻留机制，`is` 偶尔「看起来对」，但那是实现细节，不能依赖。

**Q：为什么说 `a = b` 不是复制？**

A：它是给同一个对象再绑一个名字，`id(a) == id(b)`。要复制得显式：切片 `a[:]`、`list(a)`、`dict(a)`，或者 `copy.copy` / `copy.deepcopy`。

## 延伸知识

- 整除与取余是一对，别拆开算：`divmod(-7, 2)` 给 `(-4, 1)`（`labs/ch01-basics/ch01_extras.py:60`），商向负无穷取整，余数符号跟除数走。分页、时间换算里用 `divmod` 比先 `//` 再 `%` 少写一遍重复表达式，也不会出现「商和余对不上」。
- 三种「精确数」各有适用面：`Decimal("0.1") + Decimal("0.2")` 得 `Decimal('0.3')`，`Fraction(1, 3) * 3` 得 `Fraction(1, 1)`（`labs/ch01-basics/ch01_extras.py:70`）。金额用 `Decimal` 并显式指定舍入模式，比例用 `Fraction`，`float` 只留给度量值；`math.isclose` 只用于比较，不能拿来修精度。
- 关键字分硬软两层：`len(keyword.kwlist)` 是 35，`match` 不在里面，`keyword.issoftkeyword("match")` 才是 `True`（`labs/ch01-basics/ch01_extras.py:80-83`）。这解释了为什么 `match = 1` 能跑；但命名时仍要避开，别让读代码的人去查语法。
- 格式化的宽度、补零、千分位、百分比都是格式串的一部分：`f"{n:>5}"`、`f"{n:02d}"`、`f"{1234567:,}"`、`f"{0.873:.1%}"` 分别得到 `    8`、`08`、`1,234,567`、`87.3%`。先定输出长什么样，再写格式串；反过来「先拼出来再修」会留下 `1m3s` 这种只有人眼能容忍的字符串。
