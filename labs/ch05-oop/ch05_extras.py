"""第 5 章补充实验：五种「方法」的真实差别。

只用标准库，直接运行：

    .\\.venv\\Scripts\\python.exe labs\\ch05-oop\\ch05_extras.py

五组实验依次回答：类属性怎么被实例属性遮住、classmethod 改类属性对已存在
实例有什么影响、property 的只读与校验、定义了 __eq__ 之后还能不能进 set、
装饰器不写 functools.wraps 会丢什么。
"""

import functools
import inspect
import sys
from dataclasses import dataclass


def section(title: str) -> None:
    print()
    print(f"== {title} ==")


class Account:
    """类属性是共享默认值，实例属性一旦赋值就把同名类属性遮住。"""

    rate = 0.05
    created = 0

    def __init__(self, name: str) -> None:
        self.name = name
        Account.created += 1


def exp1_shadowing() -> None:
    section("1. 类属性与实例属性互相遮蔽")
    a, b = Account("a"), Account("b")
    print("a.rate / b.rate：", a.rate, b.rate)
    print("'rate' 在实例字典里：", "rate" in a.__dict__)
    print("a.__dict__：", a.__dict__)

    a.rate = 0.09
    print("a.rate = 0.09 后（a / b / 类）：", a.rate, b.rate, Account.rate)
    print("这次 'rate' 在实例字典里：", "rate" in a.__dict__)
    print("a.__dict__：", a.__dict__)

    a.created += 1
    print("a.created += 1 后（实例 / 类）：", a.created, Account.created)
    print("'created' 也进了实例字典：", "created" in a.__dict__)

    print("b.count 直接读：", end=" ")
    try:
        print(b.count)
    except AttributeError as exc:
        print(f"AttributeError: {exc}")

    del a.rate
    print("del a.rate 后回到类属性：", a.rate)
    print("a.__dict__：", a.__dict__)


class Config:
    """classmethod 拿到的 cls 是「调用它的那个类」，不是写死的 Config。"""

    timeout = 3

    @classmethod
    def set_timeout(cls, value: int) -> None:
        cls.timeout = value


class FastConfig(Config):
    pass


def exp2_classmethod() -> None:
    section("2. classmethod 改类属性，已存在的实例跟着变")
    c1, c2 = Config(), Config()
    print("c1 / c2 初始 timeout：", c1.timeout, c2.timeout)

    Config.set_timeout(10)
    print("Config.set_timeout(10) 后：", c1.timeout, c2.timeout)
    print("实例字典里没有 timeout：", c1.__dict__)

    c1.timeout = 99
    Config.set_timeout(20)
    print("先 c1.timeout = 99，再 set_timeout(20)：", c1.timeout, c2.timeout)
    print("c1.__dict__：", c1.__dict__)

    FastConfig.set_timeout(1)
    print("FastConfig.set_timeout(1) 后（Fast / Config）：", FastConfig.timeout, Config.timeout)

    del c1.timeout
    print("del c1.timeout 后又读类属性：", c1.timeout)


class Temperature:
    """property：读走 getter，写走 setter，派生值只有 getter。"""

    def __init__(self, celsius: float) -> None:
        self.celsius = celsius

    @property
    def celsius(self) -> float:
        return self._celsius

    @celsius.setter
    def celsius(self, value: float) -> None:
        if value < -273.15:
            raise ValueError("低于绝对零度")
        self._celsius = float(value)

    @property
    def fahrenheit(self) -> float:
        return self._celsius * 9 / 5 + 32


def exp3_property() -> None:
    section("3. property 只读与 setter 校验")
    t = Temperature(25)
    print("25 摄氏度 = 华氏：", t.fahrenheit)
    t.celsius = 0
    print("改成 0 摄氏度后（摄氏度 / 华氏）：", t.celsius, t.fahrenheit)
    print("t.__dict__：", t.__dict__)
    print("Temperature.celsius 本身是：", type(Temperature.celsius).__name__)

    try:
        t.celsius = -300
    except ValueError as exc:
        print(f"setter 校验：ValueError: {exc}")

    try:
        t.fahrenheit = 100
    except AttributeError as exc:
        print(f"只读派生值：AttributeError: {exc}")


class Point:
    """只定义 __eq__，没有定义 __hash__。"""

    def __init__(self, x: int, y: int) -> None:
        self.x = x
        self.y = y

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Point):
            return NotImplemented
        return (self.x, self.y) == (other.x, other.y)

    def __repr__(self) -> str:
        return f"Point({self.x}, {self.y})"


class BadPoint(Point):
    """把 object.__hash__ 塞回来：能进 set，但相等的对象哈希不同。"""

    __hash__ = object.__hash__


@dataclass(frozen=True)
class FrozenPoint:
    x: int
    y: int


def exp4_hash() -> None:
    section("4. 定义了 __eq__ 不定义 __hash__，还能进 set 吗")
    p1, p2 = Point(1, 2), Point(1, 2)
    print("p1 == p2：", p1 == p2)
    print("Point.__hash__ 是：", Point.__hash__)

    try:
        hash(p1)
    except TypeError as exc:
        print(f"hash(p1)：TypeError: {exc}")

    try:
        {p1, p2}
    except TypeError as exc:
        print(f"{{p1, p2}}：TypeError: {exc}")

    try:
        {p1: "点"}
    except TypeError as exc:
        print(f"{{p1: '点'}}：TypeError: {exc}")

    print("不进哈希容器也能判等：", p1 in [p2])

    print(
        "BadPoint 两个相等对象进 set：",
        len({BadPoint(1, 2), BadPoint(1, 2)}),
        "（哈希不同，set 认成两个）",
    )
    print("FrozenPoint 相等对象进 set：", len({FrozenPoint(1, 2), FrozenPoint(1, 2)}))


def plain_decorator(fn):
    def wrapper(*args, **kwargs):
        return fn(*args, **kwargs)

    return wrapper


def wrapping_decorator(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        return fn(*args, **kwargs)

    return wrapper


@plain_decorator
def fetch_user(user_id: int) -> dict:
    """按 id 取用户。"""
    return {"id": user_id}


@wrapping_decorator
def fetch_order(order_id: int) -> dict:
    """按 id 取订单。"""
    return {"id": order_id}


@plain_decorator
def fetch_ping() -> str:
    """探活。"""
    return "pong"


def exp5_wraps() -> None:
    section("5. 装饰器不写 functools.wraps 会丢什么")
    print("plain 装饰后 __name__ / __qualname__：", fetch_user.__name__, fetch_user.__qualname__)
    print("plain 装饰后 __doc__：", fetch_user.__doc__)
    print("plain 装饰后 signature：", inspect.signature(fetch_user))
    print("wraps 装饰后 __name__ / __qualname__：", fetch_order.__name__, fetch_order.__qualname__)
    print("wraps 装饰后 __doc__：", fetch_order.__doc__)
    print("wraps 装饰后 signature：", inspect.signature(fetch_order))
    print("plain 有 __wrapped__ 吗：", hasattr(fetch_user, "__wrapped__"))
    print("wraps 有 __wrapped__ 吗：", hasattr(fetch_order, "__wrapped__"))

    registry: dict[str, object] = {}
    for fn in (fetch_user, fetch_ping):
        registry[fn.__name__] = fn
    print("两个 plain 函数按 __name__ 注册，注册表只剩：", len(registry), sorted(registry))


def main() -> None:
    print(f"Python {sys.version.split()[0]}")
    exp1_shadowing()
    exp2_classmethod()
    exp3_property()
    exp4_hash()
    exp5_wraps()


if __name__ == "__main__":
    main()
