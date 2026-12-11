"""第 4 章补充实验：同一个函数五种写法，一次跑完五组对照。

只依赖标准库，直接运行：
    python labs/ch04-functions/ch04_extras.py

五组对照：
1. 可变默认参数：跨调用共享同一个 list；
2. *args / **kwargs 与关键字混用时的收集规则与报错；
3. 闭包捕获循环变量：晚绑定（late binding）与三种修法；
4. copy.copy 与 copy.deepcopy 在嵌套结构上的差异；
5. 递归深度：默认上限、真实 RecursionError 文本、迭代替代。
"""

from __future__ import annotations

import copy
import math
import sys


def show(title: str) -> None:
    print(f"\n== {title} ==")


def append_bad(item: str, bucket: list[str] = []) -> list[str]:  # noqa: B006 - 故意的反例
    bucket.append(item)
    return bucket


def append_ok(item: str, bucket: list[str] | None = None) -> list[str]:
    if bucket is None:
        bucket = []
    bucket.append(item)
    return bucket


def append_or(item: str, bucket: list[str] | None = None) -> list[str]:
    bucket = bucket or []          # 反例：显式传进来的空 list 会被换掉
    bucket.append(item)
    return bucket


def exp1_mutable_default() -> None:
    show("1. 可变默认参数：跨调用共享同一个 list")
    print("Python", sys.version.split()[0])
    first = append_bad("a")
    print("第一次：", first, "id(bucket) =", id(first))
    second = append_bad("b")
    print("第二次：", second, "id(bucket) =", id(second))
    print("两次拿到同一个对象：", first is second)
    print("append_bad.__defaults__ =", append_bad.__defaults__)

    print("append_ok 第一次：", append_ok("a"))
    print("append_ok 第二次：", append_ok("b"))
    print("append_ok 两次是同一个对象：", append_ok("a") is append_ok("b"))

    mine: list[str] = []
    returned = append_or("a", mine)
    print("显式传空 list 后，返回的仍是原对象吗：", returned is mine, "mine =", mine)

    append_bad.__defaults__[0].clear()   # 清掉累积，避免污染后续观察
    print("清空默认值后再调一次：", append_bad("z"))


def signature(a, b=2, *args, c=3, **kwargs):
    return a, b, args, c, kwargs


def exp2_varargs() -> None:
    show("2. *args / **kwargs：收集规则与报错")
    print("f(1)                    ->", signature(1))
    print("f(1, 5, 7, 8, c=9, d=10)->", signature(1, 5, 7, 8, c=9, d=10))
    print("f(*[1, 5], **{'c': 9})  ->", signature(*[1, 5], **{"c": 9}))
    print("f(1, 2, 3, 9)           ->", signature(1, 2, 3, 9))
    print("↑ 第 4 个位置参数进了 args，c 仍是默认的 3，不是 9")

    cases = [
        ("f(1, 2, 3, b=8)  b 被位置和关键字各给一次", lambda: signature(1, 2, 3, b=8)),
        ("f(1, c=9, **{'c': 10})  同一关键字给两次", lambda: signature(1, c=9, **{"c": 10})),
        ("f()  缺必填参数", lambda: signature()),
        ("f(1, zz=1)  多余关键字收进 kwargs", lambda: signature(1, zz=1)),
    ]
    for desc, call in cases:
        try:
            print(f"{desc} -> {call()}")
        except TypeError as exc:
            print(f"{desc} -> TypeError: {exc}")


def make_adders_bad():
    return [lambda x: x + i for i in range(3)]


def make_adders_default():
    return [lambda x, i=i: x + i for i in range(3)]


def make_adders_factory():
    def make(i):
        return lambda x: x + i
    return [make(i) for i in range(3)]


def make_counter(start: int = 0):
    n = start

    def counter() -> int:
        nonlocal n
        n += 1
        return n

    return counter


def exp3_late_binding() -> None:
    show("3. 闭包捕获循环变量：晚绑定")
    bad = make_adders_bad()
    print("bad   ：", [f(10) for f in bad])
    print("三个闭包各自捕获的 i：", [f.__closure__[0].cell_contents for f in bad])
    print("三个闭包共用同一个 cell：", bad[0].__closure__[0] is bad[1].__closure__[0])
    print("默认参数版：", [f(10) for f in make_adders_default()])
    print("工厂函数版：", [f(10) for f in make_adders_factory()])

    c1, c2 = make_counter(10), make_counter(10)
    print("两个计数器互不影响：", [c1(), c1(), c2()])
    print("c1 与 c2 的 cell 是同一个：", c1.__closure__[0] is c2.__closure__[0])


def exp4_copy_depth() -> None:
    show("4. copy.copy 与 copy.deepcopy：嵌套结构差几层")
    base = {"name": "订单A", "tags": ["paid"], "meta": {"owner": {"id": 7}}}
    shallow = copy.copy(base)
    deep = copy.deepcopy(base)
    print("顶层是同一个对象：", shallow is base)
    print("shallow['tags'] is base['tags']：", shallow["tags"] is base["tags"])
    print("shallow['meta']['owner'] is base 的：", shallow["meta"]["owner"] is base["meta"]["owner"])
    print("deep['tags'] is base['tags']：", deep["tags"] is base["tags"])
    print("deep['meta']['owner'] is base 的：", deep["meta"]["owner"] is base["meta"]["owner"])

    shallow["tags"].append("vip")
    print("浅拷贝改内层后 base['tags']：", base["tags"])
    deep["tags"].append("refund")
    print("深拷贝改内层后 base['tags']：", base["tags"], "，deep 自己的：", deep["tags"])

    rows = [[1], [2]]
    print("list[:] 与 copy.copy 等价吗：", rows[:][0] is rows[0], copy.copy(rows)[0] is rows[0])


def exp5_recursion() -> None:
    show("5. 递归深度：默认上限与真实报错")
    print("sys.getrecursionlimit() =", sys.getrecursionlimit())

    def descend(n: int = 0) -> int:
        return descend(n + 1)

    try:
        descend()
    except RecursionError as exc:
        print("异常类型：", type(exc).__name__)
        print("异常文本：", repr(exc))

    reached: list[int] = []

    def descend_count(n: int) -> int:
        reached.append(n)
        return descend_count(n + 1)

    try:
        descend_count(0)
    except RecursionError:
        pass
    print("实际进入的层数：", len(reached), "（比 1000 少，解释器自身已占若干帧）")

    def factorial(n: int) -> int:
        if n <= 1:
            return 1
        return n * factorial(n - 1)

    print("factorial(500) 位数：", len(str(factorial(500))))
    try:
        factorial(1000)
    except RecursionError as exc:
        print("factorial(1000) ->", type(exc).__name__, repr(exc))

    def factorial_iter(n: int) -> int:
        result = 1
        for k in range(2, n + 1):
            result *= k
        return result

    print(
        "迭代版 factorial_iter(1000) == math.factorial(1000)：",
        factorial_iter(1000) == math.factorial(1000),
    )


def main() -> None:
    exp1_mutable_default()
    exp2_varargs()
    exp3_late_binding()
    exp4_copy_depth()
    exp5_recursion()


if __name__ == "__main__":
    main()
