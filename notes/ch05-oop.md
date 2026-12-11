# 第 5 章 · 面向对象与装饰器

> 本章目标：会用类组织状态与行为，看懂 `@property`、`@classmethod`、`@staticmethod` 的区别，并能写一个带参数的装饰器。

## 1. 类的基本格式

```python
class Order:
    def __init__(self, order_id: int, amount: float):
        self.order_id = order_id      # 实例属性
        self.amount = amount

    def is_big(self) -> bool:
        return self.amount >= 1000

o = Order(1, 1200)
o.is_big()      # True
```

- `__init__` 不是构造函数，只是「对象建好之后的初始化钩子」；
- `self` 就是实例本身，方法调用时 Python 自动传；
- 属性直接挂在 `self` 上，不需要提前声明。

### 1.1 为什么 `__init__` 不是构造函数

严格说，对象分两步造出来：

1. `__new__` 负责「造」：分配内存，返回一个实例。它是类方法，第一个参数是 `cls`。
2. `__init__` 负责「装」：拿到已经造好的实例，往里填状态。它必须返回 `None`。

```python
class A:
    def __init__(self):
        return 1          # TypeError: __init__() should return None, not 'int'
```

返回值这一条不是风格建议，是硬约束：`__init__` 的返回值不会被使用，而且必须是 `None`，返回别的会直接报错。所以「单例」「不可变类型子类化（继承 `int` / `str` / `tuple`）」这些需要控制「怎么造」的场景，改的是 `__new__`，不是 `__init__`。另一个证据是 `__init__` 可以被绕过：`object.__new__(Order)` 能造出一个没跑过初始化的对象，这也说明它只是钩子，不是构造本身。

## 2. 实例属性 vs 类属性

```python
class Counter:
    total = 0                     # 类属性：所有实例共享

    def __init__(self):
        self.count = 0            # 实例属性：每个实例独立
        Counter.total += 1
```

`self.count` 与 `Counter.total` 是两个东西。**坑**：`self.total += 1` 会创建实例属性遮蔽类属性，想改类属性要写 `Counter.total += 1` 或 `type(self).total += 1`。

### 2.1 为什么 `self.total += 1` 改不动类属性

`self.total += 1` 不是「原地加」，它等价于：

```python
self.total = self.total + 1
#  写：进实例字典     读：实例字典没有，回落到类属性
```

读的那一步会沿「实例字典 → 类 → 父类」查找，拿到类属性的 `0`；写的那一步只写实例字典，于是实例有了自己的 `total`，类属性一点没动。`int` 本身不可变，`+=` 必然产生新对象再绑定，所以这个「读-算-写」过程无法绕过。

`labs/ch05-oop/ch05_extras.py:46` 的实测：

```text
a.created += 1 后（实例 / 类）： 3 2
'created' 也进了实例字典： True
```

类里的 `created` 还是 2，实例 `a` 已经变成 3。更隐蔽的是 `del a.rate` 之后又读回类属性（`labs/ch05-oop/ch05_extras.py:56`）：

```text
del a.rate 后回到类属性： 0.05
a.__dict__： {'name': 'a', 'created': 3}
```

删掉实例属性，类属性就重新「露」出来。这也是为什么排查这类问题时不要读代码猜，直接 `print(obj.__dict__)`：谁在实例字典里，谁就是遮蔽者。

三种写法对照：

| 写法 | 改的是谁 | 适合场景 |
| --- | --- | --- |
| `self.total += 1` | 实例（顺便遮蔽类属性） | 想给单个对象记独立计数 |
| `Counter.total += 1` | 类 | 类名确定、不需要子类多态 |
| `type(self).total += 1` | `type(self)`，子类调用时改子类 | 希望子类各自计数 |

最后一种要留意：在子类实例上执行 `type(self).total += 1`，创建的是**子类**的属性，父类的 `total` 不变。`labs/ch05-oop/ch05_extras.py:89` 用 `classmethod` 演示了同一机制：`FastConfig.set_timeout(1)` 之后 `FastConfig.timeout` 是 1，`Config.timeout` 还是 20。

### 2.2 类属性不要放可变对象

```python
class Cart:
    items = []          # 所有实例共享同一个列表

    def add(self, sku):
        self.items.append(sku)
```

`Cart().add("A")` 之后，另一个 `Cart()` 的 `items` 里也有 `"A"`——`append` 没有触发「写实例字典」，它改的是类属性指向的那个列表。类属性适合放不可变默认值（数字、字符串、`None`、元组）；可变默认值要么在 `__init__` 里 `self.items = []`，要么用 `field(default_factory=list)` 交给 `dataclass`。

## 3. 三种方法

```python
class User:
    domain = "example.com"

    def __init__(self, name: str):
        self.name = name

    def mail(self) -> str:                 # 实例方法：要 self
        return f"{self.name}@{self.domain}"

    @classmethod
    def from_email(cls, email: str):       # 类方法：要 cls，常做备用构造
        name = email.split("@")[0]
        return cls(name)

    @staticmethod
    def valid_name(name: str) -> bool:     # 静态方法：不碰 self / cls
        return bool(name) and name.isascii()
```

| 装饰器 | 第一个参数 | 典型用途 |
| --- | --- | --- |
| 无 | `self` | 读写实例状态 |
| `@classmethod` | `cls` | 备用构造函数、读类级配置 |
| `@staticmethod` | 无 | 纯工具函数，放类里只是归类 |

### 3.1 三种方法的真实差别：绑定到了谁

同样是「用点号取方法」，取出来的东西不一样：

| 表达式 | 结果类型 | 自动绑定的对象 | 调用时还要传什么 |
| --- | --- | --- | --- |
| `User.mail` | `function` | 无 | 要传实例：`User.mail(u)` |
| `u.mail` | `method` | `u` | 不用传 |
| `User.from_email` | `method` | `User` | 不用传 |
| `u.from_email` | `method` | `User`（不是 `u`） | 不用传 |
| `User.valid_name` | `function` | 无 | 参数照传 |
| `u.valid_name` | `function` | 无 | 参数照传 |

关键在第三、四行：`classmethod` 无论从类还是从实例访问，`cls` 都是**类**。所以 `u.from_email("a@b.c")` 里拿不到 `u`，只能拿到 `User`；也正因为拿到的是类，子类调用 `VipUser.from_email(...)` 时 `cls` 是 `VipUser`，返回的自然是子类实例——这就是备用构造要写 `return cls(...)` 而不是 `return User(...)` 的原因。

`staticmethod` 则是「放在类命名空间里的普通函数」：类和实例访问都不绑定，既改不了实例也改不了类。它适合「逻辑上属于这个类、但不需要任何状态」的工具函数（校验、格式化、换算）；如果它跟类毫无关系，放模块级更诚实。

## 4. `@property`：把方法当属性用

```python
class Temperature:
    def __init__(self, celsius: float):
        self._celsius = celsius

    @property
    def celsius(self) -> float:
        return self._celsius

    @celsius.setter
    def celsius(self, value: float) -> None:
        if value < -273.15:
            raise ValueError("低于绝对零度")
        self._celsius = value

    @property
    def fahrenheit(self) -> float:
        return self._celsius * 9 / 5 + 32
```

好处：对外仍是 `t.celsius`，但读和写都能加校验，不用改成 `get_celsius()`。

### 4.1 只读属性与 setter 的边界

只写 getter 的 `property` 是只读的，但报错发生在**赋值那一刻**，不在定义时：

```text
只读派生值：AttributeError: property 'fahrenheit' of 'Temperature' object has no setter
```

（`labs/ch05-oop/ch05_extras.py:132` 的实测。）所以「为什么我的赋值没生效」这类问题，先看异常，不要怀疑 Python 静默失败——它没有静默。

三个边界值得记住：

- `__init__` 里的 `self.celsius = celsius` 也走 setter（`labs/ch05-oop/oop_demo.py:37`）。校验对构造同样生效，非法初值在创建时就会炸，这是好事，别在 `__init__` 里绕过 setter 直接写 `_celsius`。
- `property` 是**数据描述符**：它比实例字典优先。哪怕手动 `t.__dict__["celsius"] = 9`，`t.celsius` 仍然走 getter。所以内部存储必须换个名字（`_celsius`），不能和属性同名。
- 只读派生值（`fahrenheit`）不要缓存，除非你愿意维护失效逻辑；每次用公式算，慢不到哪里去，也不会出现「改了 `_celsius` 忘了刷新缓存」。

## 5. 魔术方法

| 方法 | 触发时机 |
| --- | --- |
| `__str__` | `print(obj)`、`f"{obj}"` |
| `__repr__` | 交互式回显、调试输出 |
| `__eq__` | `==` |
| `__len__` | `len(obj)` |
| `__getitem__` | `obj[i]` |
| `__iter__` | `for x in obj` |
| `__enter__` / `__exit__` | `with obj:` |

```python
class Playlist:
    def __init__(self, songs: list[str]):
        self._songs = songs

    def __len__(self) -> int:
        return len(self._songs)

    def __getitem__(self, i):
        return self._songs[i]

    def __repr__(self) -> str:
        return f"Playlist({self._songs!r})"
```

经验：`__repr__` 给开发者看（尽量能重建对象），`__str__` 给用户看。

### 5.1 `__eq__` 与 `__hash__` 的连坐

这是本章最容易踩、也最容易被面试问到的规则：**类里定义了 `__eq__` 却没有定义 `__hash__`，Python 会把 `__hash__` 自动设为 `None`，实例立刻不可哈希。**

`labs/ch05-oop/ch05_extras.py:165` 的实测：

```text
p1 == p2： True
Point.__hash__ 是： None
hash(p1)：TypeError: unhashable type: 'Point'
{p1, p2}：TypeError: unhashable type: 'Point'
{p1: '点'}：TypeError: unhashable type: 'Point'
不进哈希容器也能判等： True
```

列表的 `in`、`==` 用的是逐个比较，不需要哈希，所以照样工作；`set` / `dict` 的键必须先算哈希，于是直接拒绝。

语言为什么这么设计？哈希容器靠「哈希相同 → 再用 `==` 确认」定位元素。如果两个对象 `==` 为真、哈希却不同，`set` 会把它们当成两个元素，去重和查找全部失真。与其让你写出这种容器，不如在类定义时就把 `__hash__` 关掉。

三条出路：

| 场景 | 做法 | 结果 |
| --- | --- | --- |
| 不可变值对象 | `@dataclass(frozen=True)` | 自动生成与字段一致的 `__eq__` / `__hash__`，可进 set |
| 可变对象 | 保持不可哈希 | 别放进 set / 当 dict 键，用列表 |
| 真要按身份进哈希容器 | `__hash__ = object.__hash__` | 能进，但相等对象哈希不同，set 里会出现两个 |

最后一条是反面教材，`labs/ch05-oop/ch05_extras.py:156` 的 `BadPoint` 实测 `len({BadPoint(1, 2), BadPoint(1, 2)})` 等于 **2**——两个 `==` 为真的对象在 set 里共存，正是语言想帮你避免的事。

顺带一提：`Playlist` 定义了 `__eq__`（`labs/ch05-oop/oop_demo.py:69`）却没有 `__hash__`，所以 `set(playlists)` 会抛 `TypeError`。这是有意为之：歌单是可变的，不该当键。

## 6. 继承与 super

```python
class Base:
    def greet(self) -> str:
        return "base"

class Child(Base):
    def greet(self) -> str:
        return super().greet() + " + child"
```

- `super()` 按 MRO（方法解析顺序）找下一个实现，多继承时尤其重要；
- 子类 `__init__` 里记得调 `super().__init__(...)`，否则父类状态没初始化；
- 组合（把对象当属性）通常比继承更灵活，先考虑组合。

### 6.1 MRO 与 super 到底调了谁

单继承时 `super()` 看起来就是「父类」，多继承时不是。菱形继承的实测：

```python
class Base:
    def f(self): return "Base"

class L(Base):
    def f(self): return "L+" + super().f()

class R(Base):
    def f(self): return "R+" + super().f()

class D(L, R):
    def f(self): return "D+" + super().f()

D().f()                            # "D+L+R+Base"
[c.__name__ for c in D.__mro__]    # ['D', 'L', 'R', 'Base', 'object']
```

`D` 的 MRO 是 `D → L → R → Base → object`。`L` 里的 `super()` 指向 `R`，不是 `Base`——super 是「MRO 里的下一个」，不是「父类」。所以合作式继承有一条纪律：链上每个实现都要调 `super()`，漏一个就断链，后面的类永远轮不到。

另外两点：

- 无参 `super()` 依赖编译器在方法里塞的 `__class__` 单元格，只在类体内的方法里有效；挪到普通函数里会报 `RuntimeError: super(): no arguments`。
- 子类 `__init__` 忘调 `super().__init__()` 的典型症状是「父类字段不存在」，直到访问时才 `AttributeError`。`labs/ch05-oop/oop_demo.py:95` 的 `Tagged.__init__` 先调 `super().__init__()` 再写自己的字段：通用顺序是先让父类初始化，再覆盖成自己的值，反过来父类可能把你刚设好的字段又改掉。

## 7. 装饰器

装饰器就是「接收函数、返回函数」的高阶函数：

```python
import functools

def timing(fn):
    @functools.wraps(fn)                 # 保留 __name__ / __doc__
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            print(f"{fn.__name__} 耗时 {time.perf_counter() - start:.4f}s")
    return wrapper
```

带参数的装饰器要多包一层：

```python
def retry(times: int):
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            for i in range(times):
                try:
                    return fn(*args, **kwargs)
                except Exception:
                    if i == times - 1:
                        raise
        return wrapper
    return decorator
```

`@functools.wraps` 一定要加，否则被装饰函数的 `__name__`、文档、类型标注都会变成 `wrapper`。

### 7.1 不写 `functools.wraps` 的真实代价

（上面两段片段假设文件头已经 `import time`；完整可运行版见 `labs/ch05-oop/oop_demo.py:99`。）

`labs/ch05-oop/ch05_extras.py:229` 把「写 wraps」和「不写 wraps」并排跑，真实输出：

```text
plain 装饰后 __name__ / __qualname__： wrapper plain_decorator.<locals>.wrapper
plain 装饰后 __doc__： None
plain 装饰后 signature： (*args, **kwargs)
wraps 装饰后 __name__ / __qualname__： fetch_order fetch_order
wraps 装饰后 __doc__： 按 id 取订单。
wraps 装饰后 signature： (order_id: int) -> dict
plain 有 __wrapped__ 吗： False
wraps 有 __wrapped__ 吗： True
两个 plain 函数按 __name__ 注册，注册表只剩： 1 ['wrapper']
```

丢的不只是名字：文档没了、签名退化成 `(*args, **kwargs)`、`inspect` 再也找不到原函数（`__wrapped__` 不存在）。`functools.wraps` 做的事就是把这些元数据从原函数复制到 wrapper 上，并挂一个 `__wrapped__` 指回去，让 `inspect.signature` 能顺着找到原始签名。

最后一行是生产事故的缩影：按 `__name__` 建注册表，两个被装饰的函数都叫 `wrapper`，后一个把前一个覆盖掉。日志里全是 `wrapper`、pytest 收集到同名用例、APM 面板上接口名重复，根因都是这一行。

### 7.2 带参装饰器的三层执行顺序

`@retry(3)` 不是「装饰」，是「先调用 `retry(3)`，再用返回值装饰」：

```python
flaky = retry(3)(flaky)
#        └── 第一层：定义时执行一次，返回 decorator
#               └── 第二层：decorator(flaky) 立刻执行，返回 wrapper
#                      └── 第三层：wrapper 每次调用才执行
```

由此得到两条实践：

- 参数校验放最外层（`oop_demo.py:116` 的 `if times < 1: raise ValueError`），定义阶段就炸，别等第一次调用；放 wrapper 里就晚了。
- `@retry` 忘写括号时，`times` 收到的是函数对象，`times < 1` 会在定义时抛 `TypeError: '<' not supported between instances of 'function' and 'int'`——这也是「参数校验放外层」能提前暴露的错误。

## 常见坑（OOP 版）

| 坑 | 症状 | 原因 | 怎么查 |
| --- | --- | --- | --- |
| `self.total += 1` 想改类属性 | 类计数不涨，某个实例自己涨 | `+=` 是「读-算-写」，写进了实例字典 | `print(obj.__dict__)`，看 `total` 在不在里面 |
| 类属性写成 `items = []` | 两个实例的数据互相串 | 类属性只有一份，`append` 改的是共享列表 | `a.items is b.items` 为 `True` 就是共享 |
| 子类 `__init__` 忘调 `super().__init__()` | 访问父类字段时 `AttributeError` | 父类初始化没跑，字段根本没建 | 在子类 `__init__` 末尾打印 `self.__dict__` |
| 给只读 property 赋值 | `AttributeError: ... has no setter` | 只有 getter，没有 `@x.setter` | 看异常信息里有没有 `has no setter` |
| 定义 `__eq__` 后塞进 `set` | `TypeError: unhashable type: 'X'` | 语言自动把 `__hash__` 设为 `None` | `X.__hash__ is None`；要可哈希就补一致的 `__hash__` |
| 装饰器忘 `functools.wraps` | 日志、注册表、pytest 全是 `wrapper` | 元数据没复制，`__wrapped__` 也没有 | 打印 `fn.__name__`、`inspect.signature(fn)` |
| `@retry` 忘写括号 | `TypeError: '<' not supported ...` | `times` 收到的是函数对象 | 看报错发生在定义时还是调用时 |

七条分三类：第 1、2 条是「属性住在哪」（实例字典 vs 类字典）；第 3、4 条是「初始化与描述符」（`super` 链、property 的 setter）；第 5、6、7 条是「协议与元数据」（哈希协议、wraps、装饰器求值顺序）。查法也统一：先 `print(obj.__dict__)` 和 `type(obj).__dict__`，再打印 `__name__` / `__hash__` / `inspect.signature`，最后才读代码。

## 8. 本章实操

`labs/ch05-oop/`：

```powershell
python labs/ch05-oop/oop_demo.py
python -m pytest labs/ch05-oop -q
```

包含：实例/类属性对比、三种方法、`@property` 校验、`__eq__/__len__/__getitem__`、继承 + `super()`、计时装饰器与带参数的 retry 装饰器。

### 8.1 五组对照实验（`ch05_extras.py`）

`labs/ch05-oop/ch05_extras.py` 是本章新增的演示脚本，只用标准库，一次跑完五组对照：类属性与实例属性互相遮蔽、`classmethod` 改类属性对已存在实例的影响、`property` 只读与 setter 校验、`__eq__` 不定义 `__hash__` 后能否进 set、不写 `functools.wraps` 的装饰器丢什么。命令：

```powershell
cd E:\ailearning\shenle-ai-qa; $env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe labs\ch05-oop\ch05_extras.py
```

真实输出（Python 3.11.9，原样粘贴）：

```text
Python 3.11.9

== 1. 类属性与实例属性互相遮蔽 ==
a.rate / b.rate： 0.05 0.05
'rate' 在实例字典里： False
a.__dict__： {'name': 'a'}
a.rate = 0.09 后（a / b / 类）： 0.09 0.05 0.05
这次 'rate' 在实例字典里： True
a.__dict__： {'name': 'a', 'rate': 0.09}
a.created += 1 后（实例 / 类）： 3 2
'created' 也进了实例字典： True
b.count 直接读： AttributeError: 'Account' object has no attribute 'count'
del a.rate 后回到类属性： 0.05
a.__dict__： {'name': 'a', 'created': 3}

== 2. classmethod 改类属性，已存在的实例跟着变 ==
c1 / c2 初始 timeout： 3 3
Config.set_timeout(10) 后： 10 10
实例字典里没有 timeout： {}
先 c1.timeout = 99，再 set_timeout(20)： 99 20
c1.__dict__： {'timeout': 99}
FastConfig.set_timeout(1) 后（Fast / Config）： 1 20
del c1.timeout 后又读类属性： 20

== 3. property 只读与 setter 校验 ==
25 摄氏度 = 华氏： 77.0
改成 0 摄氏度后（摄氏度 / 华氏）： 0.0 32.0
t.__dict__： {'_celsius': 0.0}
Temperature.celsius 本身是： property
setter 校验：ValueError: 低于绝对零度
只读派生值：AttributeError: property 'fahrenheit' of 'Temperature' object has no setter

== 4. 定义了 __eq__ 不定义 __hash__，还能进 set 吗 ==
p1 == p2： True
Point.__hash__ 是： None
hash(p1)：TypeError: unhashable type: 'Point'
{p1, p2}：TypeError: unhashable type: 'Point'
{p1: '点'}：TypeError: unhashable type: 'Point'
不进哈希容器也能判等： True
BadPoint 两个相等对象进 set： 2 （哈希不同，set 认成两个）
FrozenPoint 相等对象进 set： 1

== 5. 装饰器不写 functools.wraps 会丢什么 ==
plain 装饰后 __name__ / __qualname__： wrapper plain_decorator.<locals>.wrapper
plain 装饰后 __doc__： None
plain 装饰后 signature： (*args, **kwargs)
wraps 装饰后 __name__ / __qualname__： fetch_order fetch_order
wraps 装饰后 __doc__： 按 id 取订单。
wraps 装饰后 signature： (order_id: int) -> dict
plain 有 __wrapped__ 吗： False
wraps 有 __wrapped__ 吗： True
两个 plain 函数按 __name__ 注册，注册表只剩： 1 ['wrapper']
```

五组各回答一个问题：

| 实验 | 函数位置 | 关键输出 | 结论 |
| --- | --- | --- | --- |
| 属性遮蔽 | `labs/ch05-oop/ch05_extras.py:34` | `a.created += 1 后（实例 / 类）： 3 2` | 写实例不等于改类 |
| classmethod | `labs/ch05-oop/ch05_extras.py:75` | `先 c1.timeout = 99，再 set_timeout(20)： 99 20` | 已存在实例读类属性会跟着变，但被实例遮蔽的不变 |
| property | `labs/ch05-oop/ch05_extras.py:117` | `AttributeError: ... has no setter` | 只读属性赋值在赋值时炸 |
| `__eq__` / `__hash__` | `labs/ch05-oop/ch05_extras.py:165` | `Point.__hash__ 是： None`、`BadPoint ... 2` | 相等不等于可哈希 |
| 装饰器元数据 | `labs/ch05-oop/ch05_extras.py:229` | `signature： (*args, **kwargs)`、注册表 `1 ['wrapper']` | 不写 wraps 就丢身份 |

改一处再跑，比读十遍解释有用：

- 把第 1 组的 `a.created += 1` 改成 `Account.created += 1`，再跑，类计数才会真的加；
- 把第 2 组里 `c1.timeout = 99` 那行删掉，`set_timeout(20)` 之后 `c1` 和 `c2` 都是 20；
- 把第 4 组的 `Point` 换成 `@dataclass(frozen=True)`，set 长度从报错变成 1；
- 把第 5 组的 `@plain_decorator` 换成 `@wrapping_decorator`，注册表立刻能装下两个名字。

### 8.2 跑本章测试

```powershell
.\.venv\Scripts\python.exe -m pytest labs\ch05-oop -q
```

```text
12 passed in 0.11s
```

12 个用例覆盖：类属性计数、实例计数独立、classmethod/staticmethod、property 读与校验、魔术方法（`len` / 下标 / 迭代 / 相等 / `str` / `repr`）、`super()` 继承链、计时装饰器保留元数据、retry 成功/耗尽/参数非法、memoize 缓存、基类可实例化。

## 9. 自测

1. `self.x += 1` 与 `ClassName.x += 1` 的区别？
2. `@classmethod` 的第一个参数是什么，什么时候必须用它？
3. 为什么装饰器里要写 `@functools.wraps(fn)`？
4. `__str__` 和 `__repr__` 分别在什么时候被调用？

### 9.1 补测 6 题

5. 类属性 `rate` 被实例赋值后，`del a.rate` 再读会得到什么？`a.__dict__` 里发生了什么？
6. `@classmethod` 里写 `cls.timeout = 10`，已存在的实例会怎样？如果某个实例自己先赋过 `timeout` 呢？
7. 只写 getter 的 `@property`，对 `t.fahrenheit = 100` 赋值会怎样？异常类型和信息是什么？
8. 一个类只定义 `__eq__`、不定义 `__hash__`，`{a, b}` 会发生什么？语言为什么这样设计？
9. `@dataclass(frozen=True)` 为什么能进 set？用 `__hash__ = object.__hash__` 补救为什么是错的？
10. 不写 `functools.wraps` 时，`inspect.signature` 看到的是什么？按 `__name__` 建注册表会怎样？

## 附：自测答案

1. `self.x += 1` 改的是实例属性（先读实例的 `x`，再写回实例）；`ClassName.x += 1` 改的是类属性，所有实例看到的都变。两者混用会出现「有的实例改了、有的没改」。
2. 第一个参数是类本身 `cls`。需要「不依赖实例、但要拿到类」的构造场景必须用它，最典型是备选构造函数：`@classmethod def from_env(cls, name)`。
3. 不写 `wraps` 的话，被装饰函数的 `__name__`、`__doc__`、`__module__` 都会变成内层 `wrapper` 的，pytest 收集、日志、调试堆栈全是一堆 `wrapper`。
4. `str()`、`print()`、f-string 用 `__str__`（给人看）；交互式回显、`repr()`、容器打印用 `__repr__`（给开发者看，理想情况能重建对象）。

### 补测答案

5. 读回类属性的值（实测 `0.05`）。`a.rate = 0.09` 往实例字典写了一条 `'rate': 0.09`，`del a.rate` 删掉这条，查找重新回落到类；`a.__dict__` 从 `{'name': 'a', 'rate': 0.09}` 变成 `{'name': 'a'}`（若之前还有别的实例属性则保留）。
6. 已存在的实例只要没被遮蔽，读到的 `timeout` 立刻变成 10——它们没有自己的 `timeout`，每次都回落到类属性。若 `c1.timeout = 99` 先执行过，`c1` 有自己的实例属性，`cls.timeout = 20` 改不到它，`c1` 仍是 99，`c2` 变成 20（实测 `99 20`）。
7. 抛 `AttributeError: property 'fahrenheit' of 'Temperature' object has no setter`。只读 property 不是「赋值无效」，而是显式拒绝；要允许写就补 `@fahrenheit.setter`，并在里面维护 `_celsius`。
8. 抛 `TypeError: unhashable type: 'X'`。因为定义了 `__eq__` 后 `__hash__` 被自动置为 `None`；语言要求「相等对象必须同哈希」，默认的身份哈希不满足，于是干脆禁止入哈希容器，避免 set/dict 出现重复语义的元素。
9. `frozen=True` 让 dataclass 不可变，并生成与字段一致的 `__eq__` 和 `__hash__`，相等对象哈希相同，所以能进 set。`__hash__ = object.__hash__` 只是把身份哈希塞回来，两个 `==` 为真的对象哈希不同，set 会同时收下（实测 `BadPoint` 长度 2），与「相等即同元素」的语义直接冲突。
10. 看到的是 wrapper 的签名 `(*args, **kwargs)`，原函数的参数表和返回标注都丢了；`__wrapped__` 也不存在，`inspect` 无法回溯。按 `__name__` 建注册表时，多个被装饰函数都叫 `wrapper`，后写的覆盖先写的（实测两个 plain 函数只剩 1 条）。

## 学生常问

**Q：什么时候该写类，什么时候一个函数就够了？**

A：有持续状态要维护（连接、配置、缓存）或者有成组的方法共享数据时才用类；纯计算、无状态的逻辑写成函数更轻。为了「看起来面向对象」而包一层类，是最常见的过度设计。

**Q：`self` 能不能省？**

A：定义时不能省，它是实例的入口；调用时不用传，`obj.method()` 会自动把 `obj` 传进去。写成 `staticmethod` 才没有 `self`。

**Q：继承和组合怎么选？**

A：能用组合就用组合——把另一个对象当属性，改起来影响面小。继承留给真正的「is-a」关系，且层级别超过两层，深继承是维护灾难。

### 学生常问（增补 3 条）

**Q：`@property` 和直接写 `get_x()` / `set_x()` 比，好在哪、坏在哪？**

A：好在调用方看到的是普通属性，`t.celsius = 0` 和 `t.celsius` 都自然，将来要把字段换成计算属性也不用改调用方；校验集中在 setter，不会出现「绕过 setter 直接写字段」的口子。坏在它把「读一个属性」变成了「跑一段代码」：getter 里做 I/O、加锁、抛异常都合法，但调用方看不出来，调试时也容易忘了它是方法。规则是 getter 保持廉价、无副作用；真要做重活，老老实实叫 `load()` / `refresh()`。

**Q：`@staticmethod` 和模块级函数有什么区别？为什么还要放进类里？**

A：运行时几乎没区别，都不绑定 `self` / `cls`。区别在命名空间和意图：放进类里表示「它只服务这个类」，`Temperature.c_to_f(...)` 比全局的 `c_to_f(...)` 更容易被发现，也不会污染模块命名空间；继承时还能被子类覆盖，做轻量的策略替换。如果这个函数跟类没有概念上的关系，放模块级更诚实——别为了整齐把工具函数都塞进类。

**Q：装饰器能装饰类吗？带参装饰器为什么非要三层？**

A：能。类也是对象，`@decorator` 作用在类上就是 `MyClass = decorator(MyClass)`，`dataclass` 就是典型；返回的可以是原类（改了几个属性）、包装类或完全不同的东西。带参装饰器三层是因为求值顺序：`@retry(3)` 先算 `retry(3)` 得到 decorator，再用它装饰函数，所以「参数层 → 装饰层 → 包装层」缺一不可。少一层就变成「参数被当成函数」或「装饰器立刻执行」，报错通常出现在定义阶段而不是调用阶段。

## 面试题

**Q：`__new__` 和 `__init__` 的区别？**

A：`__new__` 负责创建并返回实例（类方法，第一个参数是 `cls`），`__init__` 负责初始化已创建的实例（返回 `None`）。单例、不可变类型子类化要改 `__new__`。

**Q：类属性、实例属性、`@property` 三者的边界？**

A：类属性是共享默认值；实例属性是每个对象自己的；`@property` 把方法伪装成属性，做校验和派生值（例如 `bmi`）。写 `@property` 时后面要跟 `@x.setter`，否则赋值会报 `AttributeError`。

**Q：装饰器和闭包是什么关系？**

A：装饰器本质是「接收函数、返回函数」的闭包，`@deco` 等价于 `f = deco(f)`。带参数的装饰器还要再包一层：`@retry(times=3)` 实际是 `retry(times=3)(f)`。

## 延伸知识

- `__slots__` 能省内存、防手滑新增属性，代价是不能动态加字段。
- `@dataclass` 自动生成 `__init__`、`__repr__`、`__eq__`，写纯数据类首选它。
- `super()` 的好处是配合 MRO 支持多继承协作，别写死父类名。
- 魔术方法少写为妙：只实现真正需要的（`__repr__`、`__eq__`、`__len__`），否则行为会变得难以预测。

### 延伸：四个可以继续挖的点

- `Counter.total += 1` 写在 `__init__` 里（`labs/ch05-oop/oop_demo.py:18`），而清零用 `cls.total = 0`（`labs/ch05-oop/oop_demo.py:26`）：`reset_total()` 若被某个子类调用，改的是子类的 `total`，父类计数不会清零——和 §2.1 的 `type(self)` 是同一个机制，写类级状态时要先想清楚「哪个类」。
- `Playlist.__eq__`（`labs/ch05-oop/oop_demo.py:69`）让 `Playlist` 不可哈希，但 `test_magic_methods`（`labs/ch05-oop/test_oop_demo.py:48`）只测了 `==` 和 `!=`，没测 `hash`。补一条 `with pytest.raises(TypeError): hash(pl)` 才算把这个副作用钉住——测试不只验证「能用的」，也要锁住「故意不能用的」。
- `timing` 把耗时挂在 `wrapper.elapsed` 上（`labs/ch05-oop/oop_demo.py:108`）而不是塞进返回值，说明装饰器可以只加旁路信息、不改变函数契约；`memoize` 把缓存挂在 `wrapper.cache`（`labs/ch05-oop/oop_demo.py:148`）同理。代价是这些属性是「约定」而非接口，调用方得知道它们存在；多线程下对 `cache` 的读写还需要加锁，本章不展开。
- `Tagged.__init__` 调 `super().__init__()`（`labs/ch05-oop/oop_demo.py:95`），而 `Base` 根本没定义 `__init__`，最终落到 `object.__init__`。合作式继承里「父类没有 `__init__` 也能 `super()`」是常态，别以为 super 一定有事可做；但不调它，多继承链上后面的类就可能被跳过。

