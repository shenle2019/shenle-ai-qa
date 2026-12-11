# 第 4 章 · 函数进阶与内存模型

> 本章目标：搞清参数怎么传、变量在哪层可见、对象在内存里怎么共享，以及为什么「可变默认参数」会咬人。

## 1. 参数的五种形态

```python
def f(a, b=2, *args, c=3, **kwargs):
    print(a, b, args, c, kwargs)

f(1)                       # 1 2 () 3 {}
f(1, 5, 7, 8, c=9, d=10)   # 1 5 (7, 8) 9 {'d': 10}
```

| 形态 | 写法 | 说明 |
| --- | --- | --- |
| 位置参数 | `a` | 按顺序传 |
| 默认参数 | `b=2` | 不传就用默认值 |
| 可变位置 | `*args` | 多余的按元组收 |
| 仅关键字 | 放在 `*args` 之后的 `c=3` | 必须用 `c=` 传 |
| 可变关键字 | `**kwargs` | 多余的按字典收 |

调用时用 `*` / `**` 解包：`f(*[1, 2], **{"c": 3})`。

### 1.1 为什么「仅关键字」参数必须排在 `*args` 后面

```python
def signature(a, b=2, *args, c=3, **kwargs):
    return a, b, args, c, kwargs

signature(1)                     # (1, 2, (), 3, {})
signature(1, 5, 7, 8, c=9, d=10) # (1, 5, (7, 8), 9, {'d': 10})
signature(1, 2, 3, 9)            # (1, 2, (3, 9), 3, {})  ← 9 没给 c
signature(1, 2, 3, b=8)          # TypeError: got multiple values for argument 'b'
```

动机：位置参数是「从左往右一个个占坑」，`*args` 一旦开始接，后面就没有位置槽了。所以写在 `*args` 之后的 `c` 只能按名字传。把 `c=3` 挪到 `*args` 前面，`signature(1, 2, 3, 9)` 里的 9 会先绑给 `c`、`args` 只剩空元组——同一行调用，两种定义顺序给出两个不同的结果。

真实输出（Python 3.11.9）：

```text
f(1)                    -> (1, 2, (), 3, {})
f(1, 5, 7, 8, c=9, d=10)-> (1, 5, (7, 8), 9, {'d': 10})
f(*[1, 5], **{'c': 9})  -> (1, 5, (), 9, {})
f(1, 2, 3, 9)           -> (1, 2, (3, 9), 3, {})
f(1, 2, 3, b=8)  b 被位置和关键字各给一次 -> TypeError: signature() got multiple values for argument 'b'
f(1, c=9, **{'c': 10})  同一关键字给两次 -> TypeError: __main__.signature() got multiple values for keyword argument 'c'
f()  缺必填参数 -> TypeError: signature() missing 1 required positional argument: 'a'
```

判断标准：打印返回的 `(a, b, args, c)` 元组，看 9 落在 `args` 还是 `c`。落在 `args` 里 = 顺序正确、`c` 是仅关键字；`c` 变成 9 = 顺序写反。报错里的参数名（`'b'`、`'c'`）就是「哪个坑被占了两次」的直接答案——注意两条 `TypeError` 的前缀不一样（一条带 `__main__.`），那是调用位置不同导致解释器加了模块限定，参数名才是要看的。

## 2. 默认参数只在定义时求值一次

```python
def bad(item, bucket=[]):      # 错：所有调用共享同一个 list
    bucket.append(item)
    return bucket

bad(1)   # [1]
bad(2)   # [1, 2]  ← 不是 [2]
```

正确写法：

```python
def good(item, bucket=None):
    if bucket is None:
        bucket = []
    bucket.append(item)
    return bucket
```

原理：默认值在 `def` 执行时创建一次，之后每次调用都复用那个对象。

### 2.1 为什么默认值只在 `def` 那一行求值一次

```python
def append_bad(item, bucket=[]):
    bucket.append(item)
    return bucket

first = append_bad("a")      # ['a']
second = append_bad("b")     # ['a', 'b']
first is second              # True
append_bad.__defaults__      # (['a', 'b'],)
```

动机：`def` 是一条可执行语句，执行到它时把 `bucket=[]` 求值一次，结果挂在函数对象的 `__defaults__` 上；之后每次省略这个参数，传进来的都是同一个 list。所以「默认空列表」不是「每次调用新建一个」，而是「定义时建一个、大家一直用」。这是可变默认参数咬人的全部机制，也是为什么修法是 `None` 占位、在函数体里新建。

真实输出：

```text
第一次： ['a'] id(bucket) = 2039285976896
第二次： ['a', 'b'] id(bucket) = 2039285976896
两次拿到同一个对象： True
append_bad.__defaults__ = (['a', 'b'],)
append_ok 第一次： ['a']
append_ok 第二次： ['b']
append_ok 两次是同一个对象： False
显式传空 list 后，返回的仍是原对象吗： False mine = []
```

`id` 每次运行都会变，同一次运行里两行相等才是信号。

判断标准：连续调两次，把两个返回值 `is` 一下，`True` 就是共享。再 `print(f.__defaults__)` 能直接看到那个被改过的 list——这是「定义期求值」的物证，比读十遍文档快。另有一条容易漏的：`bucket = bucket or []` 不是安全写法，显式传进来的空 list 会被换成新对象（实测 `returned is mine` 为 `False`，调用方的 `mine` 仍是空），要判空只能用 `is None`。

## 3. 作用域：LEGB

Python 找名字的顺序是 **Local → Enclosing → Global → Builtin**。

```python
x = "global"

def outer():
    x = "enclosing"

    def inner():
        print(x)        # enclosing
    inner()

outer()
```

函数内给名字**赋值**会让它变成局部变量，除非声明 `global` / `nonlocal`：

```python
count = 0
def inc():
    global count
    count += 1
```

实践建议：少用 `global`，把状态放进参数或对象。

## 4. 函数是一等公民

函数可以赋值给变量、当参数、当返回值：

```python
def apply(fn, value):
    return fn(value)

apply(str.upper, "abc")     # "ABC"
```

回调的典型用法是排序键：

```python
rows = [{"n": "b", "v": 2}, {"n": "a", "v": 9}]
rows.sort(key=lambda r: r["v"], reverse=True)
```

## 5. 闭包与嵌套

```python
def make_counter():
    n = 0
    def counter():
        nonlocal n
        n += 1
        return n
    return counter

c = make_counter()
c(); c()      # 1, 2
```

内层函数记住了外层函数的变量，这就是闭包。`nonlocal` 用来修改外层变量（只读时不需要声明）。

### 5.1 为什么循环里创建的闭包都返回最后一个值

```python
def make_adders_bad():
    return [lambda x: x + i for i in range(3)]

bad = make_adders_bad()
[f(10) for f in bad]                            # [12, 12, 12]
[f.__closure__[0].cell_contents for f in bad]   # [2, 2, 2]
bad[0].__closure__[0] is bad[1].__closure__[0]  # True
```

动机：闭包捕获的是「变量（cell）」，不是「当时的值」。循环结束时 `i` 的 cell 停在 2，三个 lambda 读同一个 cell，于是都返回 `10 + 2`。`lambda x, i=i:` 在创建时把当前值存进函数对象的 `__defaults__`，相当于给每个 lambda 拍一张快照；工厂函数则是每次调用生成一个新的外层作用域、新的 cell。两条修法对应两种心智模型：拍值，或者给每个闭包独立作用域。

真实输出：

```text
bad   ： [12, 12, 12]
三个闭包各自捕获的 i： [2, 2, 2]
三个闭包共用同一个 cell： True
默认参数版： [10, 11, 12]
工厂函数版： [10, 11, 12]
两个计数器互不影响： [11, 12, 11]
c1 与 c2 的 cell 是同一个： False
```

判断标准：期望 `[10, 11, 12]` 却拿到三个相同的值，就是晚绑定。查法不是读代码，而是打印 `__closure__[0].cell_contents` 和 cell 的 `is`——三个 cell 是同一个对象，说明没拍快照。反过来，`make_counter` 每次调用生成独立 cell（`False`），所以两个计数器互不影响。

## 6. 递归

```python
def factorial(n: int) -> int:
    if n <= 1:
        return 1
    return n * factorial(n - 1)
```

两个必要条件：**终止条件** + **规模递减**。Python 默认递归深度约 1000，深递归要改写成迭代。

### 6.1 递归到 1000 层时到底发生什么

```python
import sys
sys.getrecursionlimit()        # 1000

def descend(n=0):
    return descend(n + 1)

descend()                      # RecursionError: maximum recursion depth exceeded
```

动机：每进一次函数就压一个栈帧，CPython 用 `sys.getrecursionlimit()` 的计数器在解释器层拦截，默认 1000。它数的是「当前栈上有多少层 Python 帧」，不是「这个函数被调了多少次」，所以真正能到的深度会比 1000 少几层。到顶抛的是 `RecursionError`，不是 `MemoryError`。

真实输出：

```text
sys.getrecursionlimit() = 1000
异常类型： RecursionError
异常文本： RecursionError('maximum recursion depth exceeded')
实际进入的层数： 997 （比 1000 少，解释器自身已占若干帧）
factorial(500) 位数： 1135
factorial(1000) -> RecursionError RecursionError('maximum recursion depth exceeded')
迭代版 factorial_iter(1000) == math.factorial(1000)： True
```

判断标准：先分清是「递归没收敛」还是「深度本来就这么大」。前者是终止条件/规模递减写错，改逻辑；后者（阶乘、深链遍历）改迭代。`sys.setrecursionlimit` 只挪检查点、不减每层栈占用，调大能到多深取决于平台和每层局部变量，本仓库没实测过安全值，别把它当默认解法——脚本里 `factorial_iter` 对 1000 层是跑通且与 `math.factorial` 相等的。

## 7. 内存模型：id、引用、拷贝

```python
a = [1, 2]
b = a            # 同一个对象，id 相同
c = a[:]         # 浅拷贝，新列表，内层元素仍共享
d = copy.deepcopy(a)   # 深拷贝，递归复制
```

- `id(obj)` 是对象地址的近似值，`a is b` 就是比较 `id`；
- 赋值不复制对象，只复制引用；
- 浅拷贝只复制第一层，嵌套的可变对象还是同一份 —— 这是「改副本影响原数据」的根源；
- 不可变对象（int/str/tuple）共享是安全的，可变对象（list/dict/set）要当心。

```python
import copy
m = [[1], [2]]
shallow = m[:]
shallow[0].append(9)     # m 也变了
deep = copy.deepcopy(m)
deep[1].append(8)        # m 不变
```

## 8. 常用函数式工具

```python
list(map(str, [1, 2]))              # ['1', '2']
list(filter(None, [0, 1, "", "a"])) # [1, 'a']
sorted(words, key=len)              # 按长度
sum(x for x in range(10) if x % 2)  # 生成器表达式，省内存
```

推导式和 `map/filter` 都能表达同样的意思，团队里选一种就好。

## 9. 本章实操

`labs/ch04-functions/`：

```powershell
python labs/ch04-functions/functions_demo.py
python -m pytest labs/ch04-functions -q
```

包含：可变默认参数的 bug 与修复、`*args/**kwargs` 收集、闭包计数器、深/浅拷贝对比、`sorted(key=)` 多字段排序。

### 9.1 五个对照实验（`ch04_extras.py`）

`labs/ch04-functions/ch04_extras.py` 是本章新增的演示脚本，只用标准库，一次跑完五组对照：可变默认参数累计、`*args` 与关键字混用、闭包捕获循环变量、浅/深拷贝、递归深度。命令：

```powershell
cd E:\ailearning\shenle-ai-qa; $env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe labs\ch04-functions\ch04_extras.py
```

真实输出（Python 3.11.9，全量）：

```text
== 1. 可变默认参数：跨调用共享同一个 list ==
Python 3.11.9
第一次： ['a'] id(bucket) = 2039285976896
第二次： ['a', 'b'] id(bucket) = 2039285976896
两次拿到同一个对象： True
append_bad.__defaults__ = (['a', 'b'],)
append_ok 第一次： ['a']
append_ok 第二次： ['b']
append_ok 两次是同一个对象： False
显式传空 list 后，返回的仍是原对象吗： False mine = []
清空默认值后再调一次： ['z']

== 2. *args / **kwargs：收集规则与报错 ==
f(1)                    -> (1, 2, (), 3, {})
f(1, 5, 7, 8, c=9, d=10)-> (1, 5, (7, 8), 9, {'d': 10})
f(*[1, 5], **{'c': 9})  -> (1, 5, (), 9, {})
f(1, 2, 3, 9)           -> (1, 2, (3, 9), 3, {})
↑ 第 4 个位置参数进了 args，c 仍是默认的 3，不是 9
f(1, 2, 3, b=8)  b 被位置和关键字各给一次 -> TypeError: signature() got multiple values for argument 'b'
f(1, c=9, **{'c': 10})  同一关键字给两次 -> TypeError: __main__.signature() got multiple values for keyword argument 'c'
f()  缺必填参数 -> TypeError: signature() missing 1 required positional argument: 'a'
f(1, zz=1)  多余关键字收进 kwargs -> (1, 2, (), 3, {'zz': 1})

== 3. 闭包捕获循环变量：晚绑定 ==
bad   ： [12, 12, 12]
三个闭包各自捕获的 i： [2, 2, 2]
三个闭包共用同一个 cell： True
默认参数版： [10, 11, 12]
工厂函数版： [10, 11, 12]
两个计数器互不影响： [11, 12, 11]
c1 与 c2 的 cell 是同一个： False

== 4. copy.copy 与 copy.deepcopy：嵌套结构差几层 ==
顶层是同一个对象： False
shallow['tags'] is base['tags']： True
shallow['meta']['owner'] is base 的： True
deep['tags'] is base['tags']： False
deep['meta']['owner'] is base 的： False
浅拷贝改内层后 base['tags']： ['paid', 'vip']
深拷贝改内层后 base['tags']： ['paid', 'vip'] ，deep 自己的： ['paid', 'refund']
list[:] 与 copy.copy 等价吗： True True

== 5. 递归深度：默认上限与真实报错 ==
sys.getrecursionlimit() = 1000
异常类型： RecursionError
异常文本： RecursionError('maximum recursion depth exceeded')
实际进入的层数： 997 （比 1000 少，解释器自身已占若干帧）
factorial(500) 位数： 1135
factorial(1000) -> RecursionError RecursionError('maximum recursion depth exceeded')
迭代版 factorial_iter(1000) == math.factorial(1000)： True
```

五组各回答一个问题：

| 实验 | 函数位置 | 关键输出 | 结论 |
| --- | --- | --- | --- |
| 可变默认参数 | `labs/ch04-functions/ch04_extras.py:43` | `两次拿到同一个对象： True`、`__defaults__ = (['a', 'b'],)` | 默认值定义期建一次，所有调用共享 |
| 参数收集 | `labs/ch04-functions/ch04_extras.py:69` | `(1, 2, (3, 9), 3, {})` | `*args` 之后没有位置槽，第 4 个位置参数进 `args` |
| 闭包晚绑定 | `labs/ch04-functions/ch04_extras.py:115` | `[12, 12, 12]`、`共用同一个 cell： True` | 捕获变量不捕获值，要拍快照 |
| 深浅拷贝 | `labs/ch04-functions/ch04_extras.py:129` | `shallow['tags'] is base['tags']： True` | `copy.copy` 只浅一层 |
| 递归上限 | `labs/ch04-functions/ch04_extras.py:149` | `实际进入的层数： 997`、`RecursionError(...)` | 默认上限 1000，实到 997 |

脚本把「错法」和「对法」放在同一份输出里，不用改代码就能对照：第 1 组 `append_bad` 的 `True` 对 `append_ok` 的 `False`；第 3 组 `[12, 12, 12]` 对 `[10, 11, 12]`；第 4 组 `shallow["tags"] is base["tags"]` 的 `True` 对 `deep` 的 `False`。要亲手改的话只改一处：把 `append_bad` 的 `bucket=[]` 换成 `bucket=None` 并在函数体里新建，第 1 组的 `True` 会变 `False`。

本章测试：

```text
$ .\.venv\Scripts\python.exe -m pytest labs\ch04-functions -q
13 passed in 0.13s
```

13 个用例覆盖：参数收集、可变默认参数的 bug 与修复、闭包独立计数、函数当参数、排序不改入参、多字段排序、阶乘（含负数报错）、递归展平、浅/深拷贝、赋值 vs 切片、推导式与函数式等价。

## 常见坑（函数版）

| 坑 | 症状 | 原因 | 怎么查 |
| --- | --- | --- | --- |
| `def f(x, box=[])` | 第二次调用多出上次的元素；用例之间互相污染 | 默认值在 `def` 时建一次，所有调用共享 | 连续两次调用的返回值 `is` 为 `True`；`f.__defaults__` 里能看到被改过的对象 |
| `box = box or []` 当默认值 | 显式传入的空 list 被丢掉，`append` 落不到调用方的对象上 | `or` 对空 list 也判假 | 传 `[]` 调用，看返回值 `is` 入参（实测 `False`） |
| 循环里 `lambda: i` | 三个闭包返回同一个值 | 捕获 cell 不是值 | `f.__closure__[0].cell_contents` 全一样，cell 的 `is` 为 `True` |
| `*args` 后面的参数按位置传 | 值静默进了 `args`，仅关键字参数还是默认值 | 位置参数从左往右绑，`*args` 之后没有位置槽 | 打印 `(a, b, args, c)`，看值落在哪一格 |
| 同名参数给两次 | `TypeError: got multiple values for argument 'b'` | 位置和关键字各绑一次 | 看报错里的参数名，删掉重复的那一次 |
| 浅拷贝嵌套 dict 后改内层 | 原数据跟着变 | `copy.copy` 只复制最外层 | `shallow["meta"] is base["meta"]` 为 `True` |
| 递归处理深链 | `RecursionError`，或没算完就退出 | 每层一个栈帧，默认上限 1000（实测到 997） | `sys.getrecursionlimit()` 打上限，把实际深度打出来，然后改迭代 |

七条分三类：前三条是「默认值与闭包的状态被复用」，第四到第六条是「参数绑定与拷贝的边界」，第七条是「递归深度的硬上限」。查法有共同套路——别读代码猜，构造一行最小输入，把 `is`、`__defaults__`、`__closure__`、`getrecursionlimit()` 打出来。

## 10. 自测

1. `def f(x, box={})` 连续调两次，第二次的 `box` 里有几个元素？
2. 函数里读全局变量要声明 `global` 吗？修改呢？
3. `copy.copy` 与 `copy.deepcopy` 在 `[[1]]` 上的差别是什么？
4. 用 `sorted` 按「分数降序、姓名升序」排一个字典列表。

### 10.1 补测 6 题

5. `def f(x, box=[])` 与 `def f(x, box=None)` 在「显式传入一个已有 list」时行为一样吗？
6. `signature(1, 2, 3, 9)` 里 9 给了谁？为什么 `c` 没变成 9？
7. 循环里建 3 个 `lambda: i`，调用得到什么？写出两种修法。
8. `copy.copy` 一个 `{"tags": ["a"]}` 后 `["tags"].append("b")`，原字典变吗？为什么？换成 `deepcopy` 呢？
9. `factorial(1000)` 为什么报 `RecursionError` 而不是算得慢？改成迭代后结果对不对？
10. `def f(a, *args, c=3)` 里，`c` 能不能用 `f(1, 2, 3)` 传到？怎么传？

## 附：自测答案

1. 第二次调用时 `box` 里有两个元素——默认参数只在函数定义时求值一次，`{}` 被所有调用共享。默认值写 `None`，函数体里用 `if box is None: box = {}` 判空再累加；写成 `box = box or {}` 会把「显式传进来的空 dict」也换成新对象，跟本节的正解不一致。
2. 只读不用声明；要重新绑定（`x = ...`）才需要 `global`。只想修改可变对象的内容（`lst.append`）也不用 `global`。
3. `copy.copy([[1]])` 的内层还是同一个列表，改内层两边都变；`deepcopy` 连内层一起复制，互不影响。
4. `sorted(rows, key=lambda r: (-r["score"], r["name"]))`——数字取负实现降序，字符串按原序升序。

### 补测答案

5. 不一样，差别在「省略参数」那一刻。`box=None` 版本每次调用新建 list，显式传入已有 list 时直接用它、原地追加并返回同一个对象；`box=[]` 版本显式传 list 时也是原地改，但省略参数时共享默认值。实测 `append_or` 用 `bucket or []` 时，显式传空 list 会被换成新对象（`returned is mine` 为 `False`，`mine` 仍是空）。
6. 9 进了 `args`，`c` 仍是 3。因为 `*args` 之后没有位置槽，`c` 只能按关键字传；`(a, b, args, c)` 实测为 `(1, 2, (3, 9), 3, {})`。要传 c 就写 `signature(1, 2, 3, c=9)`。
7. 得到 `[12, 12, 12]`（`x=10`），三个闭包共用一个 cell，循环结束时 `i=2`。两种修法：`lambda x, i=i: x + i`（默认参数拍快照）或工厂函数 `def make(i): return lambda x: x + i`，实测都是 `[10, 11, 12]`。
8. 变了。`copy.copy` 只复制最外层字典，`shallow["tags"]` 与 `base["tags"]` 是同一个 list（实测 `is` 为 `True`），append 后 base 变成 `['paid', 'vip']`。`deepcopy` 递归复制，`deep["tags"] is base["tags"]` 为 `False`，改 deep 只让 deep 自己变成 `['paid', 'refund']`。
9. 因为每层递归压一个栈帧，1000 层的阶乘需要约 1000 个帧，超过默认上限就抛 `RecursionError('maximum recursion depth exceeded')`；不是算得慢，是根本没算到。改成 `factorial_iter` 循环后 `factorial_iter(1000) == math.factorial(1000)` 为 `True`。
10. 不能。`def f(a, *args, c=3)` 里 1 给 `a`、2 和 3 都进 `args`，`c` 保持 3。要传 c 必须写 `f(1, 2, 3, c=9)` 或 `f(1, c=9)`。这条和第 6 题是同一个机制：仅关键字参数没有位置槽。

## 学生常问

**Q：`*args` 和 `**kwargs` 到底装了什么？**

A：`*args` 收集位置参数成元组，`**kwargs` 收集关键字参数成字典。顺序固定：普通参数 → 默认参数 → `*args` → 关键字-only → `**kwargs`。

**Q：闭包和普通函数有什么区别？**

A：闭包把外层函数的变量「记住」了，外层返回后这些变量还活着，所以能做计数器、缓存。代价是状态藏在函数里，调试时不好看，写的时候给它一个明确的名字。

**Q：递归会不会栈溢出？**

A：会。Python 默认递归深度约 1000，深了就 `RecursionError`。能用循环就用循环，递归只留给天然的树形结构，并且先写终止条件。

### 学生常问（增补 3 条）

**Q：为什么 `print(f.__defaults__)` 能看到被改过的 list，而不是每次调用前的初始值？**

A：`__defaults__` 存的是默认值对象的引用，不是副本。`bucket.append` 改的就是 `__defaults__[0]` 指向的那个 list，所以打印出来是累积后的样子。也正因如此，测试里要复现「第一次调用」得先 `.clear()`（`labs/ch04-functions/test_functions_demo.py:39`），否则上个用例的残留会带进来。

**Q：`nonlocal` 和 `global` 该用哪个？**

A：看变量定义在哪一层。要改的是「外层函数」的变量用 `nonlocal`（`make_counter` 的 `n`）；要改的是模块级变量用 `global`。只读都不用声明；一旦在函数里赋值又没声明，Python 会把它当局部变量，读的时候报 `UnboundLocalError`。

**Q：闭包会不会把数据一直留在内存里？**

A：会。外层变量挂在函数对象的 `__closure__` 里，返回的闭包活着，那些变量就活着。计数器、缓存这类闭包如果长期持有大对象，内存就跟着涨；要能主动清，用类挂状态、或者给缓存一个 `clear()` 方法，别指望函数返回后自动释放。

## 面试题

**Q：Python 的参数传递是值传递还是引用传递？**

A：都不是，叫「对象引用传递」：传的是对象的引用，形参和实参指向同一个对象。可变对象在函数里被修改会影响外部；给形参重新赋值只是换绑定，不影响外部。

**Q：说说 LEGB 和作用域链，实际踩过什么坑？**

A：查找顺序 Local → Enclosing → Global → Builtin。常见坑两个：函数里给变量赋值会把它变成局部变量，导致读全局时报 `UnboundLocalError`；闭包里改外层变量要 `nonlocal`。

**Q：装饰器在测试框架里有什么真实用途？**

A：计时、重试、日志、权限校验、把函数注册进用例表（`@case("登录成功")`）。关键是 `functools.wraps` 保住原函数名和文档，否则 pytest 收集到的用例名全是 `wrapper`。

## 延伸知识

- 函数是第一类对象：可以当参数、当返回值、放进列表，`map/filter/sorted(key=...)` 全靠这个。
- `functools` 三件套：`wraps`（保元信息）、`partial`（预设参数）、`lru_cache`（记忆化）。
- 别用可变默认参数；也别在函数里改传入的列表，除非函数名明确写了「原地」。
- 推导式里的变量不会泄漏到外层（Python 3），但 `for` 循环的变量会，起名时注意。

### 延伸：四个可以继续挖的点

- `append_bad` 的默认值物证：`append_bad.__defaults__`（`labs/ch04-functions/ch04_extras.py:51`）打印出 `(['a', 'b'],)`，`clear()` 一下（`labs/ch04-functions/ch04_extras.py:61`）才回到干净状态——默认值是函数对象的属性，不是每次调用的局部量。
- `signature(1, 2, 3, 9)`（`labs/ch04-functions/ch04_extras.py:74`）返回 `(1, 2, (3, 9), 3, {})`：`*args` 之后的位置参数没有槽位，全被 `args` 收走，`c` 保持默认 3。
- 闭包 cell 可以直接打印：`[f.__closure__[0].cell_contents for f in bad]`（`labs/ch04-functions/ch04_extras.py:119`）得到 `[2, 2, 2]`，再用 `is` 比两个 cell（`labs/ch04-functions/ch04_extras.py:120`）为 `True`——「捕获变量不捕获值」的物证。
- `copy.copy` 只浅一层（`labs/ch04-functions/ch04_extras.py:135`）：`shallow["tags"] is base["tags"]` 为 `True`；同一次运行里 `deepcopy` 的同一判断为 `False`，`factorial_iter`（`labs/ch04-functions/ch04_extras.py:185`）则证明深递归可以改成循环。
