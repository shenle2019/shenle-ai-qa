"""第 3 章补充实测：容器选择的五个对照实验。

跑法（仓库根目录）：
    .\\.venv\\Scripts\\python.exe labs\\ch03-collections\\ch03_extras.py

只用标准库，每组都真跑真打印，不写死结果。注意第 1 组：set 的遍历顺序由
哈希槽位决定，str 的哈希每个进程都加了随机种子（PYTHONHASHSEED），所以
同一份代码换一次运行，set 那一行可能就变了——这本身就是结论的一部分。
"""

from __future__ import annotations

import copy
import os
import sys
from collections import defaultdict
from typing import Callable

RAW = ["b", "a", "b", "c", "a"]


def dedupe_by_loop(items: list[str]) -> list[str]:
    """手写版：seen 负责判重，result 负责保序，两个容器各干一件事。"""
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def demo_dedupe() -> None:
    """三种去重写法的顺序对照。"""
    print("== 1. 去重保序：dict.fromkeys / set / 手写 ==")
    print("原始：", RAW)
    print("dict.fromkeys：", list(dict.fromkeys(RAW)))
    print("set：", list(set(RAW)))
    print("手写 seen：", dedupe_by_loop(RAW))
    print("dict.fromkeys 与手写一致：", list(dict.fromkeys(RAW)) == dedupe_by_loop(RAW))
    print("set 与插入序一致：", list(set(RAW)) == ["b", "a", "c"])
    print("整数版 set：", list(set([3, 1, 3, 2, 1])), "（小整数哈希等于自身，看着像升序）")


def demo_shared_rows() -> None:
    """[[0] * 2] * 2：两行是同一个列表对象。"""
    print("== 2. [[0] * 2] * 2 的共享行 ==")
    grid = [[0] * 2] * 2
    grid[0][0] = 1
    print("改 grid[0][0] = 1 后：", grid)
    print("两行是同一对象：", grid[0] is grid[1])
    fixed = [[0] * 2 for _ in range(2)]
    fixed[0][0] = 1
    print("列表推导式建的行：", fixed)
    print("两行是同一对象：", fixed[0] is fixed[1])


def demo_shallow_copy() -> None:
    """dict.copy() 只复制最外层，嵌套的可变值仍然共享。"""
    print("== 3. d.copy() 与嵌套字典的浅拷贝 ==")
    base = {"name": "订单A", "meta": {"tags": ["paid"]}}
    shallow = base.copy()
    shallow["name"] = "订单B"
    shallow["meta"]["tags"].append("vip")
    print("改副本顶层字段后，原字典 name：", base["name"])
    print("改副本内层列表后，原字典 tags：", base["meta"]["tags"])
    print("顶层是同一对象：", shallow is base)
    print("内层是同一对象：", shallow["meta"] is base["meta"])
    deep = copy.deepcopy(base)
    deep["meta"]["tags"].append("refund")
    print("deepcopy 再改内层，原字典 tags：", base["meta"]["tags"])


def show_error(label: str, thunk: Callable[[], object]) -> None:
    """跑一个会失败的表达式，把异常类型和原文打出来。"""
    try:
        thunk()
    except TypeError as exc:
        print(f"{label} -> TypeError: {exc}")
    else:
        print(f"{label} -> 没有报错（不该出现）")


def demo_unhashable() -> None:
    """set 元素与 dict 键必须可哈希，否则 TypeError。"""
    print("== 4. set 元素 / dict 键收不可哈希对象 ==")
    show_error("set 收列表", lambda: {[1, 2]})
    show_error("dict 键用列表", lambda: {["a"]: 1})
    show_error("元组里套列表", lambda: {(1, [2]): "x"})
    show_error("set 收集合", lambda: {{1, 2}})
    print("元组里全是不可变对象才行：", {(1, (2, 3)): "x"})


def demo_invert_collision() -> None:
    """字典反转：值重复时后出现的键覆盖先出现的键。"""
    print("== 5. 字典反转：值重复时丢哪个键 ==")
    scores = {"amy": 90, "bob": 90, "cy": 85}
    flipped = {v: k for k, v in scores.items()}
    print("原字典：", scores)
    print("反转后：", flipped)
    print("被覆盖的键：", [k for k in scores if flipped.get(scores[k]) != k])
    grouped: dict[int, list[str]] = defaultdict(list)
    for name, score in scores.items():
        grouped[score].append(name)
    print("反转成值 -> 键列表：", dict(grouped))


def main() -> None:
    print("Python", sys.version.split()[0])
    print("PYTHONHASHSEED =", os.environ.get("PYTHONHASHSEED", "(未设置，进程随机)"))
    demo_dedupe()
    print()
    demo_shared_rows()
    print()
    demo_shallow_copy()
    print()
    demo_unhashable()
    print()
    demo_invert_collision()


if __name__ == "__main__":
    main()
