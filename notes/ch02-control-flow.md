# 第 2 章 · 条件、循环与函数入门

> 本章目标：让程序会「分叉」和「重复」，并把重复逻辑收进函数。

## 1. 条件语句的三种形态

```python
# 单分支
if a >= b:
    print("a 大")

# 双分支
if x >= y:
    print("x 大")
else:
    print("y 大")

# 多分支：从上往下匹配，命中即跳出
score = 78
if score >= 90:
    grade = "A"
elif score >= 80:
    grade = "B"
elif score >= 60:
    grade = "C"
else:
    grade = "D"
```

要点：

- 条件表达式的结果会被当作真假判断（`0`、`""`、`[]`、`None` 为假）；
- `elif` 之间是互斥的，顺序错了结果就错（把 `>= 60` 写在 `>= 90` 前面，90 分也会判成 C）；
- 三元表达式适合一句话：`grade = "A" if score >= 90 else "B"`。

### 1.1 为什么守卫写在分支前、顺序从高到低

`grade_of` 的头两行是守卫，后面才是分级（`labs/ch02-control-flow/flow.py:14`）：

```python
    if not 0 <= score <= 100:
        raise ValueError(f"分数必须在 0-100 之间，收到 {score}")
    if score >= 90:
        return "A"
```

动机有两个，都是调用现场逼出来的：

- 越界分数不能静默降级。`-1` 或 `101` 如果不管，会一路落到最后的 `return "D"`，把「数据传错了」伪装成「成绩差」。`labs/ch02-control-flow/test_flow.py:23` 就是专门盯这件事的：`grade_of(-1)` 和 `grade_of(101)` 都必须抛 `ValueError`。
- 分支必须从高到低。`if` 链命中即走，95 分如果先遇到 `score >= 60`，后面的 `>= 90` 永远轮不到。把 `>= 60` 提到最前面跑一遍，结果是这样（`labs/ch02-control-flow/ch02_extras.py:22` 的 `grade_wrong_order`）：

```text
分数 | 正确（高到低） | 写反（>=60 在前）
95 | A | C
85 | B | C
72 | C | C
59 | D | D
```

85 也被判成 C，不是笔误：`>= 80` 那一支排在 `>= 60` 后面，永远进不去。顺序错了不是「边界差一点」，是整段逻辑作废。

判断标准：拿 90、89.9、80、79.9、60、59.9 各跑一次，结果与 `labs/ch02-control-flow/test_flow.py:12` 的断言一致；再把任意两条判断对调，必须有测试变红。只背「从高到低」而不跑边界，等于没查。

## 2. 循环：for 与 while

```python
# for：遍历可迭代对象
for i in range(1, 11):        # 1..10，不含 11
    result *= i

for ch in "abc":
    print(ch)

# while：条件为真就继续
n = 3
while n > 0:
    print(n)
    n -= 1
```

`range` 的三种写法：`range(5)` → 0..4；`range(1, 6)` → 1..5；`range(0, 10, 2)` → 0,2,4,6,8。

**选择建议**：次数已知或要遍历集合用 `for`；次数未知、靠条件退出用 `while`。`while` 一定要确认有让条件变假的路径，否则死循环。

### 2.1 while 条件里的赋值：三种写法三种结果

把赋值塞进条件，是 `while` 最常见的翻车点。三种写法（实测输出来自 `labs/ch02-control-flow/ch02_extras.py:90` 的 `while_assignment`）：

```text
  while n = 3:       -> SyntaxError: invalid syntax. Maybe you meant '==' or ':=' instead of '='?
  if n = 3:          -> SyntaxError: invalid syntax. Maybe you meant '==' or ':=' instead of '='?
  while (n := n - 1) > 0: 依次得到 [3, 2, 1]，退出时 n=0
  while n := n - 1 > 0: 循环体拿到 [True]，退出时 n=False
  while queue: 且 queue=[] -> 循环体执行 0 次
  更新写在 continue 之后：跑了 1001 轮，n 仍为 3（跑满安全上限，条件仍为真）
```

逐条说：

1. `=` 是语句，不是表达式，写在条件里在**编译期**就报 `SyntaxError`，不是运行到那一行才炸。报错信息已经给了两条出路：写 `==`，或者写 `:=`。
2. `:=`（海象运算符）才是「条件里赋值」的合法写法，但括号位置决定语义。`while (n := n - 1) > 0` 先减再比，`n=4` 时依次得到 3、2、1，退出时 `n=0`。
3. 不加括号也能跑，但 `:=` 的优先级低于比较，`while n := n - 1 > 0` 等价于 `while n := ((n - 1) > 0)`：`n` 变成布尔值，循环体拿到 `[True]`，退出时 `n=False`。想要「先减再比」，括号必须加在 `n - 1` 外面。
4. `while queue:` 直接拿真值判断，`queue=[]` 时循环体执行 0 次，不用写 `len(queue) > 0`。
5. 真正难查的不是语法错，是 `continue` 跳过了状态更新。`labs/ch02-control-flow/ch02_extras.py:118` 里 `n=3`，`n % 2 == 1` 时 `continue`，而 `n -= 1` 写在 `continue` 后面，循环永远出不去；靠 1000 轮的安全上限才退出来，打印的 `n` 仍然是 3。

判断标准：每个 `continue` 之前，条件依赖的变量必须已经更新；不确定的循环先加上限计数器，让「跑满上限」替你把死循环暴露出来，而不是等进程卡住。

## 3. break / continue / else

```python
for i in range(1, 100):
    if i * i > 50:
        print("第一个平方超过 50 的是", i)
        break          # 整个循环结束
    if i % 2 == 0:
        continue       # 跳过本次，进入下一次
```

`for ... else` 是 Python 特色：循环**没有被 break 打断**时执行 else，适合「找一圈没找到」的场景。

```python
for user in users:
    if user == target:
        print("找到了")
        break
else:
    print("没有这个人")
```

### 3.1 为什么 for...else 能替掉标志位

「找一圈没找到」写成标志位，要在三个位置各写一次：

```python
found = False
for user in users:
    if user == target:
        found = True
        break
if not found:
    print("没有这个人")
```

`for ... else` 把这三处压成一处：`else` 绑定的是「循环有没有被 `break` 打断」，不是「循环有没有跑完」。四个场景实测（`labs/ch02-control-flow/ch02_extras.py:42` 的 `probe_else`）：

```text
场景 | break | else 执行 | 循环跑了几轮
自然跑完 | False | True | 3
第 2 个元素 break | True | False | 2
每个元素 continue | False | True | 3
空循环 | False | True | 0
最后一个元素 break | True | False | 3
```

两行反直觉的要记住：

- `continue` 不影响 `else`。每个元素都 `continue`，循环仍然正常结束，`else` 照样执行。
- `break` 发生在最后一个元素，`else` 也不执行。判断依据是「有没有 break」，不是「有没有提前结束」。

`is_prime` 是这套语义的现成用法（`labs/ch02-control-flow/flow.py:73`）：

```python
    for i in range(2, int(n**0.5) + 1):
        if n % i == 0:
            break
    else:
        return True
    return False
```

`91 = 7 × 13`，在 `i=7` 处 `break`，`else` 不执行，落到 `return False`；`97` 没有因子，循环自然结束，`else` 里的 `return True` 生效。实测两行：

```text
flow.is_prime(91) = False
flow.is_prime(97) = True
```

判断标准：能说清「break 才跳过 else」，并举出一个 `continue` 不影响 `else` 的例子。只会背「循环完执行 else」的人，遇到 `continue` 就会判错。

## 4. 嵌套循环

```python
for i in range(1, 10):
    for j in range(1, i + 1):
        print(f"{j}x{i}={i*j}", end="\t")
    print()
```

九九乘法表的关键在**内层上界跟着外层走**（`i + 1`）。嵌套的复杂度是乘积：外层 9 次 × 内层平均 5 次 ≈ 45 次。

### 4.1 双层跳出：只 break、标志位、return 的实测差别

同一个 3×3 矩阵找 5，三种退出方式（`labs/ch02-control-flow/ch02_extras.py:132` 起）：

```python
# 版本 1：只 break 内层
for row in MATRIX:
    for value in row:
        if value == TARGET:
            break

# 版本 2：标志位
found = False
for row in MATRIX:
    for value in row:
        if value == TARGET:
            found = True
            break
    if found:
        break

# 版本 3：抽成函数，用 return
def find_position(matrix, target):
    for row_index, row in enumerate(matrix):
        for col_index, value in enumerate(row):
            if value == target:
                return row_index, col_index
    return None
```

实测走法（同一个矩阵 `[[1, 2, 3], [4, 5, 6], [7, 8, 9]]`，目标是 5）：

```text
  -- 只 break 内层 --
  外层第 1 轮：[1, 2, 3]
  外层第 2 轮：[4, 5, 6]
    内层命中 5 -> break（只跳出内层）
  外层第 3 轮：[7, 8, 9]
  结果：外层实际跑了 3 轮，命中 5
  -- 标志位 --
  外层第 1 轮：[1, 2, 3]
  外层第 2 轮：[4, 5, 6]
    内层命中 5 -> 置 found=True 并 break
    检查 found=True -> 外层 break
  结果：外层实际跑了 2 轮
  -- 函数 return --
  find_position(MATRIX, 5) -> (1, 1)
```

三点差别：

- 版本 1 外层跑满 3 轮，第 3 轮 `[7, 8, 9]` 还在跑。找到之后的结果如果被后面的轮次覆盖，就是这里的锅。
- 版本 2 外层只跑 2 轮。代价是 `found` 要在循环外初始化、循环内赋值、外层再检查，三处漏一处就退化成版本 1。
- 版本 3 一次 `return` 结束整个函数，两层一起停，还能顺手把坐标带出去（`(1, 1)`）。`labs/ch02-control-flow/flow.py:44` 的 `first_pair_sum_over` 就是这种写法：`flow.py:51` 用 `enumerate` 遍历外层，内层只扫当前元素之后的切片。

判断标准：能指着输出说出「第 3 轮为什么还在」「第 2 轮为什么停」。只会写 `break` 而说不清停在哪一层，等于没掌握。

## 5. 函数：把一段逻辑命名

```python
def max_of_three(a, b, c):
    """返回三个数里的最大值。"""
    result = a
    if b > result:
        result = b
    if c > result:
        result = c
    return result
```

- `def` 定义，缩进体是函数体；
- `return` 结束函数并交回值；没有 `return` 时返回 `None`；
- 参数可以有默认值：`def greet(name, prefix="你好")`；
- 文档字符串写在函数第一行，`help(f)` 能看到。

## 6. return 与 break 的区别

这两个最容易被混：

| | 作用范围 | 之后发生什么 |
| --- | --- | --- |
| `break` | 只跳出**当前这一层**循环 | 循环后面的代码继续执行 |
| `return` | 结束**整个函数** | 函数内剩余代码（含外层循环）都不再执行 |

```python
def find_first_even(nums):
    for n in nums:
        if n % 2 == 0:
            return n      # 直接交回结果，函数结束
    return None           # 一个都没有

def count_even(nums):
    count = 0
    for n in nums:
        if n % 2 == 0:
            count += 1
    return count
```

在嵌套循环里想「一次跳出两层」，`break` 做不到，要么用标志位，要么把内层抽成函数用 `return`。

## 7. 一个能用的例子：重试

```python
def retry(times: int, fn):
    for attempt in range(1, times + 1):
        try:
            return fn()
        except Exception as exc:
            last = exc
            print(f"第 {attempt} 次失败：{exc}")
    raise last
```

这段把「循环 + 条件 + 函数 + 异常」串起来了，第 6 章会真的用上。

### 7.1 为什么 retry 要退避，失败又抛哪一个

先看 `flow.py` 的版本（`labs/ch02-control-flow/flow.py:58` 定义，`flow.py:63` 是循环）：

```python
    for attempt in range(1, times + 1):
        try:
            return fn()
        except Exception as exc:
            last = exc
            print(f"第 {attempt} 次失败：{exc}")
    raise last
```

这个版本只有次数、没有间隔：失败立刻重试。快速失败（比如参数写错）这样没问题，但对端正在恢复时，三次重试会在毫秒内打满，等于只试了一次。带退避的版本在每次失败后等 `first_delay * backoff ** (attempt - 1)` 秒（`labs/ch02-control-flow/ch02_extras.py:174` 的 `retry_with_backoff`）。

实测：`times=4`、`first_delay=0.1`、`backoff=2.0`，前两次失败、第三次成功：

```text
  第 1 次失败：第 1 次就是不行
  等 0.10s 再试
  第 2 次失败：第 2 次就是不行
  等 0.20s 再试
  第 3 次成功，等待 [0.1, 0.2]s，总耗时 0.30s
```

等待是 0.1 + 0.2 = 0.3 秒，和总耗时对得上——这就是「退避是乘法」的直接后果：第 n 次失败等 `0.1 × 2^(n-1)` 秒。次数给到 4，但第 3 次就成功，第 4 次不会再调用。

三次都失败的版本（`times=3`、`first_delay=0.05`）：

```text
  第 1 次失败：boom-1
  等 0.05s 再试
  第 2 次失败：boom-2
  等 0.10s 再试
  第 3 次失败：boom-3
  抛出的异常：boom-3（最后一次，不是第一次）
```

注意抛的是 `boom-3`：循环里每次覆盖 `last`，耗尽后 `raise last`。调用方应该拿到最新一次的原因；抛第一次的异常会把中间两次的信息丢掉。

对照 `flow.retry`（无退避）同一段逻辑，实测输出是「调用次数 3，总耗时 0.00s（没有退避）」。重试次数对，节奏不对：如果对端要 0.2 秒才恢复，这三次全落在恢复之前。

判断标准：日志里同时有「第几次」「等了多久」「最后抛哪个异常」，且等待之和与总耗时对得上（0.1 + 0.2 ≈ 0.30s）；三者对不上，说明退避公式或计时位置写错了。

## 8. 本章实操

`labs/ch02-control-flow/`：

```powershell
python labs/ch02-control-flow/flow.py
python -m pytest labs/ch02-control-flow -q
```

包含：分数转等级（边界值 90/80/60）、九九乘法表生成、`find_first_even` 与 `break` 的对比、`retry` 重试器。

### 8.1 补充实验：四个陷阱一次跑完

```powershell
.\.venv\Scripts\python.exe labs\ch02-control-flow\ch02_extras.py
```

`labs/ch02-control-flow/ch02_extras.py` 只用标准库，直接 `import flow` 复用本章的 `grade_of`、`is_prime`、`retry`，不复制实现。五段输出对应上面五处：顺序对照（1.1）、`for...else` 走法（3.1）、`while` 赋值（2.1）、双层跳出（4.1）、带退避的 retry（7.1）。退出码 0 才算跑完；输出里的等待秒数和总耗时应当对得上。

## 常见坑

**坑 1：`if` 链从低到高写，高分被低档截走**

- 症状：95 分和 85 分都判成 C；单看某个分数「好像也对」，整体统计才露馅。
- 原因：`if` 链命中即走，`>= 80`、`>= 90` 排在 `>= 60` 后面，永远轮不到。
- 怎么查：把正确版和写反版并排跑（`labs/ch02-control-flow/ch02_extras.py:35` 的 `compare_grade_order`），95 那一行出现 `A | C` 就确认了；再补一条覆盖 90、80、60 的边界测试。

**坑 2：把 `for...else` 当成「循环结束就一定执行」**

- 症状：找到元素 `break` 之后，仍然打印「没有这个人」。
- 原因：`else` 只在循环没有被 `break` 打断时执行；`continue` 和空循环都算正常结束。
- 怎么查：在循环体、`break` 之后、`else` 里各打一行，跑一次「能找到」和「找不到」两个用例；输出里 `else` 是否出现，一眼就能对上（`labs/ch02-control-flow/ch02_extras.py:42` 的 `probe_else` 把四种走法列成表）。

**坑 3：在 `while` 条件里写 `=`**

- 症状：脚本一行都没跑就报 `SyntaxError: invalid syntax. Maybe you meant '==' or ':=' instead of '='?`。
- 原因：赋值是语句不是表达式，条件位置只接受表达式；Python 3.8 起要用 `:=`。
- 怎么查：看报错里的两条建议；真要「条件里赋值」就写 `while (n := n - 1) > 0`，并确认括号把整个赋值表达式包住，否则 `n` 会变成布尔值（`labs/ch02-control-flow/ch02_extras.py:90`）。

**坑 4：`continue` 跳过了状态更新，循环出不去**

- 症状：CPU 占满、日志停在同一个值；加了超时也只是「卡住」而不是报错。
- 原因：`n -= 1` 写在 `continue` 后面，`continue` 一旦命中，更新永远执行不到。
- 怎么查：在循环体第一行加轮次计数，超过上限就返回并打印 `n`；实测跑满 1001 轮时 `n` 仍是 3（`labs/ch02-control-flow/ch02_extras.py:118` 的 `continue_skips_update`）。

**坑 5：嵌套循环只 `break` 内层，外层继续跑**

- 症状：明明找到了，后面几轮又把结果覆盖；日志里命中之后还有外层轮次。
- 原因：`break` 只结束当前这一层，外层循环完全不知道内层发生了什么。
- 怎么查：数外层轮次。3×3 矩阵找 5，只 break 内层跑 3 轮，标志位版本跑 2 轮（`labs/ch02-control-flow/ch02_extras.py:132` 与 `labs/ch02-control-flow/ch02_extras.py:147`）；两个数字对不上就是没跳出去。

**坑 6：重试耗尽后既不抛异常也不返回，调用方拿到 `None`**

- 症状：三次都失败，函数正常返回 `None`，下一行 `None.xxx` 才报 `AttributeError`，错误现场已经丢了。
- 原因：`except` 里只记录不处理，循环结束后没有 `raise`；或者抛了第一次的异常，把后面的原因丢掉。
- 怎么查：让被调函数永远失败，断言「抛异常」而不是「返回 None」，并检查异常消息是最后一次的（`labs/ch02-control-flow/test_flow.py:63` 就是这条断言；`labs/ch02-control-flow/flow.py:70` 用 `raise last` 保证抛最新一次）。

## 9. 自测

1. 把 `>= 60` 的判断挪到 `>= 90` 前面，90 分会得到什么？为什么？
2. `for ... else` 里的 else 什么时候**不**执行？
3. 嵌套两层循环，内层 `break` 之后外层还在跑吗？
4. 写一个 `count_words(text)`，统计一段文字里每个单词出现次数（提示：先 `split()`，再用字典，第 3 章会正式讲字典）。
5. 一个 `for` 循环里每个元素都执行 `continue`，循环的 `else` 会执行吗？列表为空呢？
6. `while (n := n - 1) > 0` 和 `while n := n - 1 > 0` 都能跑，结果差在哪？
7. 3×3 矩阵找 5：只 `break` 内层，外层跑几轮？标志位版本呢？为什么差一轮？
8. `times=4`、`first_delay=0.1`、`backoff=2.0`、第 3 次成功，总共等了多久？如果三次全失败，抛的是哪个异常？
9. 把 `grade_of` 里的 `>= 60` 提到最前面，95 和 85 分别判成什么？为什么 85 也错？

## 附：自测答案

1. 90 分会落进 `>= 60` 那一支，被判成及格甚至更低——条件从上往下走，第一个命中的分支直接返回。高优先级的判断必须写在前面。
2. 循环被 `break` 打断时 `else` 不执行；循环自然跑完（包括空循环）才执行。它等价于「没找到才走这里」。
3. 还在跑。`break` 只跳出它所在的那一层，外层循环继续下一轮。要一起退出，用标志位或把逻辑抽成函数 `return`。
4. ```python
   def count_words(text: str) -> dict:
       result = {}
       for word in text.split():
           result[word] = result.get(word, 0) + 1
       return result
   ```

5. 会执行，空列表也会执行。`else` 只跟 `break` 绑定，`continue` 不打断循环，空列表算自然结束。3.1 的实测表里，`每个元素 continue` 一行是 `False | True | 3`，`空循环` 一行是 `False | True | 0`。
6. 括号版先减再比：`n=4` 时依次得到 3、2、1，退出时 `n=0`。不加括号版等价于 `n := ((n - 1) > 0)`：`n` 变成布尔值，循环体拿到 `[True]`，退出时 `n=False`。差别在 `:=` 的优先级，不在语法是否合法。
7. 只 break 内层跑 3 轮，标志位版本跑 2 轮。第 2 轮命中 5 时，内层 `break` 只停内层，外层没有理由停，于是进入第 3 轮 `[7, 8, 9]`；标志位让外层在当轮检查 `found`，命中就跟着 break。
8. 等 0.1 + 0.2 = 0.3 秒（实测总耗时 0.30s）。三次全失败时抛 `boom-3`，也就是最后一次的异常，不是第一次的 `boom-1`；`raise last` 在循环里被最后一次覆盖。
9. 95 判 C，85 也判 C。`>= 60` 先命中就直接返回 C，后面的 `>= 80`、`>= 90` 变成不可达代码；85 同样落在 `>= 60` 那一支，所以两个分数结果一样。

## 学生常问

**Q：`while True` 会不会写死循环？**

A：只要里面有明确的退出条件（`break`、`return` 或状态翻转）就不会。真正危险的是「条件依赖的变量在循环里没被更新」，写完先问自己：哪一行会让条件变成假？

**Q：`range(1, 5)` 为什么没有 5？**

A：区间左闭右开。想包含 5 就是 `range(1, 6)`，或者 `range(1, n + 1)`。切片、`range` 都是这个约定，记住一次就够。

**Q：`continue` 和 `break` 分不清怎么办？**

A：`continue` 是「这一轮到此为止，下一轮继续」；`break` 是「整个循环到此为止」。用打印计数器的办法跑一遍，比背定义快。

**Q：`for...else` 里的 `else` 能写 `return` 吗？会不会和函数返回值打架？**

A：能写，`is_prime` 就是这么用的（`labs/ch02-control-flow/flow.py:81` 的 `return True` 就在 `else` 分支里），循环外面再 `return False`。`else` 只是普通语句块，`return` 会结束整个函数，不会「跳出 else 再回来」。要注意：`else` 里一旦 `return`，循环后面的代码就不执行了；如果后面还有收尾逻辑，得挪到 `return` 之前。

**Q：嵌套循环用标志位，标志位应该放在哪一层？**

A：放在**外层循环之外**初始化，内层命中时赋值，外层在本轮结束时检查。放在内层会每轮重置，放在循环体里会每次重新赋值，两种都让外层永远看不到「已找到」。如果嫌三处太散，就把双层循环抽成函数用 `return`（`labs/ch02-control-flow/ch02_extras.py:165` 的 `find_position`），标志位和检查一起消失。

## 面试题

**Q：`for ... else` 的执行时机是什么？举个真实用途。**

A：循环正常结束执行 `else`，`break` 跳出则不执行。典型用途是「查找」：遍历列表找目标，找到就 `break`，`else` 分支里报「没找到」，比设标志位干净。

**Q：三元表达式、`and/or` 短路在测试代码里怎么用？**

A：`value = a if cond else b` 只求值一个分支；`x = cfg.get("timeout") or 5` 利用 `or` 短路给默认值（注意 `0`、`""` 也会被当假值，这种场景要写 `if x is None`）。

**Q：函数里 `return` 和 `break` 谁先谁后？**

A：`return` 直接结束整个函数，`break` 只结束当前循环。循环里想带结果出去，用 `return`；只是想跳出继续执行后面的代码，用 `break`。

## 延伸知识

- 条件写法：`if 0 < size <= 100` 是合法链式比较，别再写 `0 < size and size <= 100`。
- 早返回：把「参数不合法」的守卫写在函数开头 `return` / `raise`，主逻辑少一层缩进。
- 循环优先用 `enumerate`、`zip`、`items()`，比下标和 `range(len(...))` 可读。
- 别在遍历列表时增删元素，要改就先复制一份，或者收集起来循环后统一处理。

从本章代码里还能量出四条：

- `labs/ch02-control-flow/flow.py:52` 的 `first_pair_sum_over` 内层用 `values[i + 1:]` 切片，每轮都新建一个列表，最坏情况复制 O(n²) 个元素；数据量大时改成下标 `for j in range(i + 1, len(values))`，用可读性换内存。
- `labs/ch02-control-flow/flow.py:31` 用列表推导一次生成一行，比「先建空列表再 append」少两行，也少一次属性查找；但推导式里塞 `if`/`for` 超过两层就该拆回循环。
- `labs/ch02-control-flow/flow.py:63` 用 `range(1, times + 1)`，`attempt` 直接就是 1..times，日志里的「第 n 次」不用再 +1；换成 `range(times)` 会打出「第 0 次失败」，差一错误最爱藏在这种地方。
- `labs/ch02-control-flow/test_flow.py:60` 断言 `calls["n"] == 3`，不只断言返回值；只断言 `"ok"` 的话，重试 1 次和 3 次都能过，测不出「重试了几次」。
