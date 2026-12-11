# 第 3 章 · 列表、元组、字典与推导式

> 本章目标：掌握四种常用容器，知道什么场景该用哪种，并能用推导式把「遍历 + 过滤 + 转换」写成一行。

## 1. 列表：有序、可变

```python
nums = [3, 1, 4, 1, 5]
nums.append(9)          # 尾部追加
nums.insert(1, 7)       # 指定位置插入
nums.remove(1)          # 删掉第一个值为 1 的元素
last = nums.pop()       # 弹出尾部（也可 pop(0)）
nums.sort()             # 原地排序
sorted_copy = sorted(nums, reverse=True)   # 返回新列表
```

常用操作：

| 操作 | 写法 | 复杂度 |
| --- | --- | --- |
| 取长度 | `len(nums)` | O(1) |
| 索引 | `nums[0]`、`nums[-1]` | O(1) |
| 切片 | `nums[1:3]`、`nums[::-1]` | O(k) |
| 查找值 | `nums.index(4)` | O(n) |
| 判断存在 | `4 in nums` | O(n) |

切片是**浅拷贝**：`nums[:]` 得到新列表，但里面的可变元素还是共享的。

### 1.1 为什么去重不能直接 `set(...)`

本章实验里的 `dedupe_keep_order()` 没有用 `set` 一步到位，而是 `seen` + `result` 两个容器（`labs/ch03-collections/collections_demo.py:9`）。核心只有三行：命中过就跳过，没命中就记进 `seen` 再追加到 `result`（`labs/ch03-collections/collections_demo.py:14`）。

动机很具体：`set` 能去重，但它的遍历顺序不是插入顺序。CPython 的 `set` 是哈希表，迭代时按槽位走；`str` 的哈希在每个进程启动时被随机加盐（`PYTHONHASHSEED`），所以同一份代码、同一台机器，换一个进程跑，`list(set(...))` 的顺序就可能变。实测（`labs/ch03-collections/ch03_extras.py` 的 `demo_dedupe()`）：

```text
原始： ['b', 'a', 'b', 'c', 'a']
dict.fromkeys： ['b', 'a', 'c']
set： ['b', 'c', 'a']
手写 seen： ['b', 'a', 'c']
dict.fromkeys 与手写一致： True
set 与插入序一致： False
```

把 `PYTHONHASHSEED` 固定成不同值再跑同一段，`set` 那一行会变：

```text
seed=0   set： ['c', 'a', 'b']
seed=1   set： ['a', 'b', 'c']
seed=7   set： ['b', 'a', 'c']
seed=42  set： ['c', 'a', 'b']
```

四次跑出三种顺序，其中 `seed=7` 恰好和插入序一致——这就是最危险的情况：本地跑一次「看着对」，CI 换个进程就红。`dict.fromkeys` 与手写版的结果始终是 `['b', 'a', 'c']`，因为字典从 3.7 起保证插入序，`fromkeys` 保留每个键第一次插入的位置。

`set` 不是没用：判存在、集合运算、以及「顺序无所谓、稍后 `sorted()`」的场景，成员判断是 O(1)，列表是 O(n)，差得很明显。`dict.fromkeys` 的代价是它和 `set` 一样要求元素可哈希，遇到列表、字典这类元素还得退回手写，或者先 `json.dumps` 成字符串键。

判断标准：结果要进 JSON、进快照、参与 diff、给人按顺序读——就必须保序，用 `dict.fromkeys` 或手写；只有「只问在不在」或「后面一定会排序」才让 `set` 出场。

## 2. 遍历的四种写法

```python
for x in nums:                 # 只要值
for i, x in enumerate(nums):   # 同时要下标
for x in reversed(nums):       # 反向
for a, b in zip(xs, ys):       # 并行遍历两个列表
```

`zip` 以最短的为准；需要等长补齐用 `itertools.zip_longest`。

## 3. 列表推导式

```python
squares = [x * x for x in range(10)]              # 映射
evens = [x for x in range(10) if x % 2 == 0]      # 过滤
pairs = [(a, b) for a in "ab" for b in [1, 2]]    # 双层
```

等价于「建空列表 + for + if + append」，但更快也更短。超过两层嵌套或条件太复杂就不该硬写推导式，可读性优先。

### 3.1 双层推导式：外层循环决定「分块」，不是结果里的位置

`[(a, b) for a in "ab" for b in [1, 2]]` 的书写顺序和嵌套 `for` 同序：左边是外层、右边是内层；外层每走一步，内层整轮跑完。实测（`python -c` 原样输出）：

```text
[(a, b) for a in "ab" for b in [1, 2]]
[('a', 1), ('a', 2), ('b', 1), ('b', 2)]
[(a, b) for b in [1, 2] for a in "ab"]
[('a', 1), ('b', 1), ('a', 2), ('b', 2)]
```

第一行按 `a` 分块：`a='a'` 时把 `b` 走完，再换 `a='b'`；第二行按 `b` 分块。所以「先按谁分组」就把谁写在外层，别靠结果猜。

判断标准：写 `[(k, v) for k, vs in groups.items() for v in vs]` 这种「分组展开」时，外层必须是分组键；写反了不会报错，只会得到一份顺序不对的扁平列表，而且往往要到下游排序或断言时才暴露。

## 4. 元组：有序、不可变

```python
point = (3, 4)
x, y = point              # 解包
single = (5,)             # 单元素必须带逗号
```

不可变带来两个好处：可以作为字典的键、可以安全地当「只读记录」传参。`namedtuple` / `dataclass(frozen=True)` 是可读性更好的替代。

### 4.1 单元素元组和「能不能当键」是同一个问题

`(5)` 是整数，`(5,)` 才是元组——这不是风格问题，是语法：元组由逗号定义，括号只负责分组。实测：

```text
type((5))   -> <class 'int'>
type((5,))  -> <class 'tuple'>
(5) == 5    -> True
```

`labs/ch03-collections/test_collections_demo.py:72` 那组断言就是在钉这件事，最后一行 `assert not isinstance((5), tuple)`（`labs/ch03-collections/test_collections_demo.py:77`）专门防「以为加了括号就是元组」。

「元组能当字典键」也有前提：整条链上每个元素都得可哈希。实测（`labs/ch03-collections/ch03_extras.py` 的 `demo_unhashable()`）：

```text
元组里套列表 -> TypeError: unhashable type: 'list'
元组里全是不可变对象才行： {(1, (2, 3)): 'x'}
```

判断标准：要当键或进 `set`，容器里就不能有 `list` / `dict` / `set`；只是当「只读记录」传参，里面装列表完全没问题，别为了「能哈希」把数据硬改成 tuple。

## 5. 字典：键值映射

```python
user = {"name": "李明", "age": 18}
user["age"] = 19                  # 改
user["city"] = "杭州"             # 增
del user["city"]                  # 删
age = user.get("age", 0)          # 取，缺省给默认值（不会 KeyError）
```

遍历：

```python
for k in user: ...                    # 键
for k, v in user.items(): ...         # 键值
for v in user.values(): ...           # 值
```

**坑**：`user["not_exist"]` 抛 `KeyError`；`user.get("not_exist")` 返回 `None`。计数场景用 `collections.Counter` 或 `dict.setdefault`。

### 5.1 计数的三种写法，从最容易炸的开始

最直觉的写法在键第一次出现时就炸。实测：

```text
counts = {}
counts["the"] += 1
-> KeyError: 'the'
```

注意日志里往往只有 `'the'`：`KeyError` 的 `str()` 返回的是键的 `repr`，`print(e)` 打出来是带引号的键名，看不到异常类名。排查时用 `repr(e)` 或 `e.args[0]`。

三种可行写法，越往后越省事：

```text
d.get("the", 0) + 1         # 键不在时给 0
d.setdefault("the", 0) + 1  # 键不在时先写入 0
Counter(words)              # 一次统计完，缺键按 0 算
```

本章的 `word_count()` 用的是第三种：先把标点剥掉、统一小写（`labs/ch03-collections/collections_demo.py:22`），再交给 `Counter`，最后 `dict(...)` 转回普通字典（`labs/ch03-collections/collections_demo.py:23`）。实测（`python labs/ch03-collections/collections_demo.py`）：

```text
词频: {'the': 3, 'cat': 1, 'and': 1, 'dog': 1, 'end': 1}
```

`the` 出现 3 次，是被 `lower()` 合并过的结果：原文里 `the` 两次、`The` 一次。不转小写就会得到 `the: 2` 和 `The: 1` 两个键。

判断标准：只是累加一个已知存在的键，就 `d[k] += 1`，让缺失立刻暴露；键可能第一次出现才用 `get` / `setdefault`；要排名（`most_common(n)`）、要合并两份计数、要按次数过滤，就直接 `Counter`。

## 6. 字典推导式

```python
squares = {x: x * x for x in range(5)}
index = {name: i for i, name in enumerate(["a", "b"])}
# 反转：值 -> 键（值必须唯一，否则后者覆盖前者）
flipped = {v: k for k, v in index.items()}
```

### 6.1 为什么反转字典会静默丢键

`invert()` 只有一行（`labs/ch03-collections/collections_demo.py:28`）：`{v: k for k, v in mapping.items()}`。字典推导式逐项赋值，遇到重复的值，后写的覆盖先写的，不报错、不告警。测试已经把这个行为固定下来（`labs/ch03-collections/test_collections_demo.py:42`）：`invert({"a": 1, "b": 1}) == {1: "b"}`——留下的是后出现的 `b`，`a` 消失。

实测（`labs/ch03-collections/ch03_extras.py` 的 `demo_invert_collision()`）：

```text
原字典： {'amy': 90, 'bob': 90, 'cy': 85}
反转后： {90: 'bob', 85: 'cy'}
被覆盖的键： ['amy']
反转成值 -> 键列表： {90: ['amy', 'bob'], 85: ['cy']}
```

为什么不是「随机丢」？因为覆盖顺序由插入序决定：`amy` 先写入 90，`bob` 后写入同一个键，后者胜出。所以「丢谁」是可预测的，但没人会在调用处记得这件事。

判断标准：反转前先比 `len(d) == len(set(d.values()))`，不相等就别用单值反转，改用 `defaultdict(list)` 分组（`labs/ch03-collections/ch03_extras.py:102`）；接口层尤其不能做静默反转，否则「按分数查人」少了一半记录，报告还会显示一切正常。

## 7. 嵌套结构：真实数据长什么样

接口返回、JSON、配置，基本都是「字典套列表套字典」：

```python
orders = [
    {"id": 1, "items": [{"sku": "A", "qty": 2}], "status": "paid"},
    {"id": 2, "items": [], "status": "cancelled"},
]

paid_ids = [o["id"] for o in orders if o["status"] == "paid"]
total_qty = sum(item["qty"] for o in orders for item in o["items"])
```

读这种数据的心法：**先确定外层是什么（列表还是字典），再一层层往里取**，取值一律用 `.get()` 兜底。

### 7.1 为什么聚合前要给 `items` 一个空列表

`total_qty()` 的关键不是 `sum`，是那句 `order.get("items", [])`（`labs/ch03-collections/collections_demo.py:33`）。订单可能整个没有 `items` 字段，直接 `order["items"]` 会 `KeyError`；给个空列表，缺失就等价于「没有商品」，求和自然是 0。测试 `labs/ch03-collections/test_collections_demo.py:50` 把这条固定成 `total_qty([{"id": 9}]) == 0`。实测（同一次 demo 运行）：

```text
总件数: 11 已支付 SKU: ['A', 'B', 'D']
```

但这个兜底只兜「键不存在」，不兜「键存在且值为 `None`」。真实接口里 `"items": null` 很常见，`get` 拿到 `None` 之后照样去迭代，报的是：

```text
TypeError: 'NoneType' object is not iterable
```

改成 `order.get("items") or []` 就能过（实测求和为 0），代价是 `0`、`""`、`False` 这类假值也会被当成空。所以判断标准要按数据来源分：

- 字段可能缺、也可能显式为 `null` → `(... or [])`，接受「假值即空」；
- 结构由自己构造、字段一定在 → 直接 `order["items"]`，让拼写错误当场炸；
- 既要兜底又要区分 `null` 与缺失 → 先 `items = order.get("items")`，再 `items = [] if items is None else items`。

## 8. 该用哪个

| 容器 | 有序 | 可变 | 能当键 | 典型场景 |
| --- | --- | --- | --- | --- |
| `list` | 是 | 是 | 否 | 有序集合、队列、结果集 |
| `tuple` | 是 | 否 | 是 | 固定结构、多返回值 |
| `dict` | 是（3.7+） | 是 | 否 | 带名字的字段、索引、计数 |
| `set` | 否 | 是 | 否 | 去重、集合运算 |

### 8.1 三条判断线，比背表格有用

1. **要不要顺序？** 要 → 列表 / 元组 / 字典（3.7+）；不要 → `set`。
2. **要不要按名字取？** 要 → 字典；只按下标 → 列表 / 元组。
3. **要不要改？** 要 → 列表 / 字典 / `set`；不要 → 元组（顺带获得可哈希），字段多又要可读就 `dataclass(frozen=True)`。

三条线走完还决定不了，通常是「数据形状」没想清楚，不是容器没选对：先把一条真实样本写出来（`orders` 那种嵌套），再决定外层是列表还是字典。形状定了，容器基本只剩一个答案。

## 常见坑（容器版）

| 坑 | 症状 | 原因 | 怎么查 |
| --- | --- | --- | --- |
| 用 `set` 去重后顺序变了 | 接口数组顺序对不上；快照测试时红时绿 | `set` 按哈希槽迭代，`str` 哈希每进程随机 | 打印 `list(set(xs))`，再用不同 `PYTHONHASHSEED` 跑两次 |
| `[[0] * 2] * 2` 改一行全变 | 改 `grid[0][0]`，`grid[1][0]` 也变了 | `*` 复制的是同一个内层列表的引用 | `grid[0] is grid[1]` 为 `True` |
| `d.copy()` 后改嵌套值，原字典跟着变 | 造测试数据时用例互相污染 | `copy()` 只复制最外层 | `shallow["meta"] is base["meta"]` 为 `True` |
| `{[1, 2]}` / `{["a"]: 1}` 抛 `TypeError` | 报 `unhashable type: 'list'` | `set` 元素与 `dict` 键必须可哈希 | 先 `hash(x)` 试；改用 tuple 或转成字符串键 |
| 字典反转后少了几条 | 反查结果条数少于原字典 | 值重复，后者覆盖前者 | `len(d) != len(set(d.values()))` 就是有重复 |
| `d["missing"]` 的日志只有 `'missing'` | 看不出是 `KeyError`，误判成普通字符串 | `KeyError.__str__` 返回键的 `repr` | 用 `repr(e)` 或 `e.args[0]` |
| `get("items", [])` 没兜住 `null` | `TypeError: 'NoneType' object is not iterable` | 默认值只在键缺失时生效 | 构造 `{"items": None}` 跑一遍 |

七条分三类：第 2、3 条是「共享引用」，赋值和 `copy()` 都不会帮你断开；第 1、4、5 条是「哈希与顺序」，由 `set` / `dict` 的规则决定；第 6、7 条是「异常与默认值」，报错信息和兜底语义各有一个反直觉点。查法也有共同套路——别读代码猜，构造一行最小输入，把 `is`、`hash()`、`len(set(...))` 打出来。

## 9. 本章实操

`labs/ch03-collections/`：

```powershell
python labs/ch03-collections/collections_demo.py
python -m pytest labs/ch03-collections -q
```

包含：列表去重保序、`Counter` 词频、字典反转、嵌套订单聚合、切片浅拷贝的验证。

### 9.1 五个对照实验（`ch03_extras.py`）

`labs/ch03-collections/ch03_extras.py` 是本章新增的演示脚本，只用标准库，一次跑完五个对照：去重保序三种写法、`[[0] * 2] * 2` 的共享行、`dict.copy()` 的浅一层、不可哈希对象的报错、字典反转的覆盖。命令：

```powershell
cd E:\ailearning\shenle-ai-qa; $env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe labs\ch03-collections\ch03_extras.py
```

真实输出（Python 3.11.9；`set` 那一行随进程变，原因见 §1.1）：

```text
Python 3.11.9
PYTHONHASHSEED = (未设置，进程随机)
== 1. 去重保序：dict.fromkeys / set / 手写 ==
原始： ['b', 'a', 'b', 'c', 'a']
dict.fromkeys： ['b', 'a', 'c']
set： ['b', 'c', 'a']
手写 seen： ['b', 'a', 'c']
dict.fromkeys 与手写一致： True
set 与插入序一致： False
整数版 set： [1, 2, 3] （小整数哈希等于自身，看着像升序）

== 2. [[0] * 2] * 2 的共享行 ==
改 grid[0][0] = 1 后： [[1, 0], [1, 0]]
两行是同一对象： True
列表推导式建的行： [[1, 0], [0, 0]]
两行是同一对象： False

== 3. d.copy() 与嵌套字典的浅拷贝 ==
改副本顶层字段后，原字典 name： 订单A
改副本内层列表后，原字典 tags： ['paid', 'vip']
顶层是同一对象： False
内层是同一对象： True
deepcopy 再改内层，原字典 tags： ['paid', 'vip']

== 4. set 元素 / dict 键收不可哈希对象 ==
set 收列表 -> TypeError: unhashable type: 'list'
dict 键用列表 -> TypeError: unhashable type: 'list'
元组里套列表 -> TypeError: unhashable type: 'list'
set 收集合 -> TypeError: unhashable type: 'set'
元组里全是不可变对象才行： {(1, (2, 3)): 'x'}

== 5. 字典反转：值重复时丢哪个键 ==
原字典： {'amy': 90, 'bob': 90, 'cy': 85}
反转后： {90: 'bob', 85: 'cy'}
被覆盖的键： ['amy']
反转成值 -> 键列表： {90: ['amy', 'bob'], 85: ['cy']}
```

五组各回答一个问题：

| 实验 | 函数位置 | 关键输出 | 结论 |
| --- | --- | --- | --- |
| 去重保序 | `labs/ch03-collections/ch03_extras.py:33` | `dict.fromkeys： ['b', 'a', 'c']`、`set： ['b', 'c', 'a']` | 要顺序就别用 `set` |
| 共享行 | `labs/ch03-collections/ch03_extras.py:45` | `[[1, 0], [1, 0]]`、`两行是同一对象： True` | `*` 不复制内层 |
| 浅拷贝 | `labs/ch03-collections/ch03_extras.py:58` | `内层是同一对象： True` | `copy()` 只浅一层 |
| 不可哈希 | `labs/ch03-collections/ch03_extras.py:84` | `TypeError: unhashable type: 'list'` | 键必须可哈希 |
| 反转覆盖 | `labs/ch03-collections/ch03_extras.py:94` | `{90: 'bob', 85: 'cy'}`、`['amy']` | 值重复时先出现的被覆盖 |

改一处再跑，比读十遍解释有用：

- 用 `$env:PYTHONHASHSEED="7"` 跑同一个脚本，第 1 组的 `set 与插入序一致` 会从 `False` 变成 `True`——不是代码改对了，是哈希种子刚好让 `set` 的顺序等于插入序；
- 第 2 组脚本里自带对照：`fixed` 用推导式建行，两行 `is` 就是 `False`，改的是同一个下标，结果只影响一行。

本章测试同步跑一遍：

```powershell
.\.venv\Scripts\python.exe -m pytest labs\ch03-collections -q
```

```text
12 passed in 0.10s
```

12 个用例覆盖的就是上面这些行为：去重保序、大小写不敏感词频、空串不计、反转覆盖、缺 `items` 记 0、分块边界、浅拷贝为真、单元素元组。

## 10. 自测

1. `nums[:]` 和 `nums` 是同一个对象吗？
2. `(5)` 和 `(5,)` 有什么区别？
3. `dict.get(k)` 与 `dict[k]` 在键不存在时分别怎样？
4. 用一行推导式取出下面数据里所有已支付订单的商品名：
   `[{"status":"paid","items":[{"name":"A"}]}, {"status":"new","items":[{"name":"B"}]}]`

### 10.1 补测 6 题

5. `list(dict.fromkeys(xs))` 和 `list(set(xs))` 都能去重，什么情况下必须选前者？
6. `[[0] * 2] * 2` 与 `[[0] * 2 for _ in range(2)]` 的区别，用 `is` 怎么一句话证明？
7. `shallow = base.copy()` 之后执行 `shallow["meta"]["tags"].append("vip")`，`base` 变了吗？为什么？要怎么写才不变？
8. `{[1, 2]}` 报什么错？为什么 `{(1, (2, 3)): "x"}` 不报？
9. `{"amy": 90, "bob": 90}` 反转得到什么？消失的是哪个键，规则是什么？怎样做到一个都不丢？
10. `order.get("items", [])` 在 `{"items": None}` 上能兜住吗？写出更稳的写法。

## 附：自测答案

1. 不是同一个对象（`nums[:]` 是新列表），但里面装的是同一批元素引用——浅拷贝。元素是可变对象时，改元素两边都变。
2. `(5)` 只是加了括号的整数 5，类型是 `int`；`(5,)` 才是单元素元组。定义元组靠逗号，不靠括号。
3. `d[k]` 键不存在抛 `KeyError`；`d.get(k)` 返回 `None`（可给默认值 `d.get(k, 0)`）。要「必须存在」用 `d[k]`，要「可缺省」用 `get`。
4. `[item["name"] for order in orders if order["status"] == "paid" for item in order["items"]]`。

### 补测答案

5. 结果需要保序时必须选 `dict.fromkeys`：`list(set(xs))` 的顺序由哈希槽决定，`str` 每进程加盐，同一份数据两次运行可能不同（§1.1 的四个种子跑出三种顺序）。只要「去重后要按原顺序输出 / 进快照 / 进 JSON」，就用 `dict.fromkeys` 或手写 `seen` + `result`。反过来，只判存在、或后面一定 `sorted()`，用 `set` 更直接。
6. `*` 复制的内层是同一个列表：`grid[0] is grid[1]` 为 `True`，改一行另一行跟着变，实测 `[[1, 0], [1, 0]]`；推导式每轮新建一行，`is` 为 `False`，实测 `[[1, 0], [0, 0]]`。
7. 变了，`base["meta"]["tags"]` 变成 `['paid', 'vip']`。`copy()` 只复制最外层字典，`shallow["meta"]` 与 `base["meta"]` 是同一个对象（`is` 为 `True`）。要断开，用 `copy.deepcopy(base)`，或者干脆不共享可变值（元组、字符串）。
8. 报 `TypeError: unhashable type: 'list'`。哈希表的键必须先算出哈希值，列表可变、哈希值会变，所以被拒绝；`(1, (2, 3))` 里全是不可变对象，整条链可哈希，可以当键。注意 `(1, [2])` 同样报 `unhashable type: 'list'`——外层是元组也救不了里面的列表。
9. 得到 `{90: 'bob'}`，`amy` 消失。规则是「后写入的覆盖先写入的」，由插入序决定，不随机（实测 `{'amy': 90, 'bob': 90, 'cy': 85}` → `{90: 'bob', 85: 'cy'}`，被覆盖的是 `['amy']`）。要一个不丢，用 `defaultdict(list)` 把值映射到键列表：`{90: ['amy', 'bob']}`。
10. 兜不住。`get` 的默认值只在「键不存在」时生效，键存在但值为 `None` 时拿到 `None`，迭代它就报 `TypeError: 'NoneType' object is not iterable`。更稳的是 `order.get("items") or []`，实测求和为 0；要区分 `null` 与缺失就显式判 `is None`。

## 学生常问

**Q：列表推导式和 `for` 循环该选哪个？**

A：只是为了生成一个新列表就用推导式，一行能看懂；循环体里有 `print`、`try`、多个分支、或者要改外部状态，就用普通循环。

**Q：字典能排序吗？**

A：字典本身按插入顺序遍历，不能「排序」。要按值看排行，就 `sorted(d.items(), key=lambda kv: kv[1], reverse=True)`，结果是一个列表。

**Q：`set` 能去重，为什么不能直接当接口返回？**

A：`set` 无序且不能 JSON 序列化。要返回就转 `list`，但转换后顺序不保证，需要稳定顺序就 `sorted(set(...))`。

### 学生常问（增补 3 条）

**Q：为什么往列表头部 `insert(0, x)` 会慢？**

A：列表是连续数组，头部插入要把后面所有元素整体后移一位，复杂度 O(n)；`append` 是均摊 O(1)。真需要频繁两端进出，用 `collections.deque`，`appendleft` / `popleft` 都是 O(1)。只是偶尔插一次，别为此改数据结构——先量再改。

**Q：字典「有序」是从哪个版本开始的？我能依赖它吗？**

A：CPython 3.6 起，字典保持插入序是实现的副作用；3.7 起写进语言规范，成为可依赖的保证。所以代码要跑在 3.7 及以上才能依赖遍历顺序，项目的 `requires-python` 是这句话的书面形式。跨版本不确定时，显式 `sorted(d.items())` 比「知道它有序」稳。

**Q：元组和 `dataclass(frozen=True)` 都不可变，怎么选？**

A：字段少、靠位置就能读懂（坐标 `(x, y)`、RGB、多返回值）用元组；字段一多、需要名字、默认值、类型检查，用 `dataclass(frozen=True)`。注意 `frozen=True` 只挡「重新赋值字段」，字段本身若是列表照样能 `append`；而且含不可哈希字段时 `hash(instance)` 仍会抛 `TypeError`——「不可变」是浅的，深不可变要自己用元组或 `deepcopy` 收口。

## 面试题

**Q：列表、元组、集合、字典的底层差别，各自适合什么场景？**

A：列表是动态数组，按下标访问快、中间插入慢；元组是不可变序列，可作为字典键、可哈希；集合是哈希表，去重和成员判断 O(1)；字典是哈希表存键值对，按 key 查 O(1)。选型看访问方式：按位置用列表/元组，按 key 用字典，去重和集合运算用 set。

**Q：`dict` 的 key 为什么必须可哈希？**

A：哈希表靠 key 的哈希值定位槽位，key 一旦可变、哈希值就会变，之前存的位置再也找不到。所以 `list`、`dict`、`set` 不能当 key，`tuple` 里只要含可变元素也不能。

**Q：`copy.copy` 和 `copy.deepcopy` 的区别？**

A：浅拷贝只复制最外层容器，内层还是共享引用；深拷贝递归复制所有层级。接口测试里造数据，嵌套结构一律深拷贝，否则用例之间会互相污染。

## 延伸知识

- 推导式可以带条件：`[x for x in xs if x > 0]`；也能嵌套，但超过两层就该拆函数。
- `dict` 合并：Python 3.9+ 用 `a | b`，3.8 及以前用 `{**a, **b}`。
- `collections` 里三个常用件：`defaultdict`（免去 get 默认值）、`Counter`（计数）、`deque`（两端进出）。
- 切片是浅拷贝，`[::-1]` 反转、`[::2]` 隔一个取一个；切片越界不会报错，这点和下标不同。

### 延伸：四个可以继续挖的点

- `chunk()` 用切片分块（`labs/ch03-collections/collections_demo.py:46`），最后一块天然变短，因为切片越界不报错（`labs/ch03-collections/collections_demo.py:50`）；`size < 1` 则显式抛 `ValueError`（`labs/ch03-collections/collections_demo.py:48`）——「越界安静、参数非法响亮」是同一条原则的两面。
- `word_count()` 的 `strip(".,!?;:")` 是「字符集合」不是「后缀」（`labs/ch03-collections/collections_demo.py:22`）：`",,,"` 会被剥成空串，再被 `if w` 过滤掉；所以 `word_count("  ")` 返回 `{}` 而不是报错（`labs/ch03-collections/test_collections_demo.py:33`）。
- `paid_skus()` 用 `order.get("status")` 而不是 `order["status"]`（`labs/ch03-collections/collections_demo.py:41`）：缺字段的订单不会 `KeyError`，只会被过滤。代价是字段名拼错也静默变成空结果——兜底与早失败按数据来源选，不是越宽容越好。
- `slice_is_shallow()` 靠「改副本、看原数据」返回布尔值（`labs/ch03-collections/collections_demo.py:56`），这种带副作用的验证函数只适合教学；生产里验证拷贝语义用 `is` 判断更直接，构造数据用 `deepcopy` 更安全。
