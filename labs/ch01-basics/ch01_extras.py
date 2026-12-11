"""第 1 章补充实验：类型转换、运算优先级与命名对照。

跑法（仓库根目录）：
    .\\.venv\\Scripts\\python.exe labs\\ch01-basics\\ch01_extras.py

只用标准库。每条表达式都真求值，异常照实打印，不做美化。
"""

from __future__ import annotations

import keyword
import math
import sys
from decimal import Decimal
from fractions import Fraction
from typing import Callable

Case = tuple[str, Callable[[], object], str]


def conversions() -> list[Case]:
    """容易写错的类型转换，逐条给结果。"""
    return [
        ('int("56")', lambda: int("56"), "正常"),
        ("int(34.87)", lambda: int(34.87), "截断，不四舍五入"),
        ("int(-3.9)", lambda: int(-3.9), "向零截断，不是向下取整"),
        ('int(" 42 ")', lambda: int(" 42 "), "首尾空白可以"),
        ('int("4_2")', lambda: int("4_2"), "下划线分隔符也认"),
        ('int("3.5")', lambda: int("3.5"), "陷阱：只认整数字面量"),
        ('float("3.14")', lambda: float("3.14"), "正常"),
        ('float("1e3")', lambda: float("1e3"), "科学计数法"),
        ("str(89)", lambda: str(89), "正常"),
        ("str(None)", lambda: str(None), "得到字符串 'None'"),
        ('bool("False")', lambda: bool("False"), "陷阱：非空即真"),
        ('bool("0")', lambda: bool("0"), "陷阱：非空即真"),
        ("bool(0)", lambda: bool(0), "数字 0 为假"),
        ('"1" + "2"', lambda: "1" + "2", "陷阱：字符串拼接"),
        ('int("1") + int("2")', lambda: int("1") + int("2"), "先转再算"),
    ]


def precedence() -> list[Case]:
    """优先级、结合性与整除取余的符号。"""
    return [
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
        ("7 % 3", lambda: 7 % 3, "取余"),
        ("-7 % 3", lambda: -7 % 3, "陷阱：余数符号跟除数"),
        ("7 % -3", lambda: 7 % -3, "陷阱：余数符号跟除数"),
        ("divmod(-7, 2)", lambda: divmod(-7, 2), "商和余一起拿"),
    ]


def precision() -> list[Case]:
    """浮点误差与三种精确表示。"""
    return [
        ("0.1 + 0.2", lambda: 0.1 + 0.2, "陷阱：二进制表示误差"),
        ("0.1 + 0.2 == 0.3", lambda: 0.1 + 0.2 == 0.3, "陷阱：直接比是 False"),
        ("math.isclose(0.1+0.2, 0.3)", lambda: math.isclose(0.1 + 0.2, 0.3), "浮点比较用它"),
        ('Decimal("0.1") + Decimal("0.2")', lambda: Decimal("0.1") + Decimal("0.2"), "十进制精确"),
        ("Fraction(1, 3) * 3", lambda: Fraction(1, 3) * 3, "分数精确"),
        ("round(2.675, 2)", lambda: round(2.675, 2), "陷阱：存的是 2.67499…"),
        ('f"{2.675:.2f}"', lambda: f"{2.675:.2f}", "陷阱：格式化同样不是四舍五入"),
    ]


def naming() -> list[Case]:
    """关键字与软关键字：match 为什么能当变量名。"""
    return [
        ('keyword.iskeyword("for")', lambda: keyword.iskeyword("for"), "硬关键字，不能当名字"),
        ('keyword.iskeyword("match")', lambda: keyword.iskeyword("match"), "软关键字不算硬关键字"),
        ('keyword.issoftkeyword("match")', lambda: keyword.issoftkeyword("match"), "单独查软关键字"),
        ("len(keyword.kwlist)", lambda: len(keyword.kwlist), "3.11 的硬关键字个数"),
    ]


def shadow_builtin() -> str:
    """遮住内置名 list 之后再调用，看报什么。"""
    list = [1, 2]  # noqa: A001 - 故意遮住内置名
    try:
        list((3, 4))
    except TypeError as exc:
        return f"{type(exc).__name__}: {exc}"
    return "没有报错"


GROUPS: list[tuple[str, list[Case]]] = [
    ("类型转换", conversions()),
    ("运算优先级与结合性", precedence()),
    ("浮点与精确计算", precision()),
    ("关键字与命名", naming()),
]


def run_group(title: str, cases: list[Case]) -> int:
    """打印一组表达式，返回其中的陷阱条数。"""
    print(f"\n== {title} ==")
    traps = 0
    for expr, fn, note in cases:
        try:
            shown = repr(fn())
        except Exception as exc:
            shown = f"{type(exc).__name__}: {exc}"
        print(f"{expr:<34} {shown}    # {note}")
        if note.startswith("陷阱"):
            traps += 1
    return traps


def main() -> None:
    print(f"Python {sys.version.split()[0]} | 第 1 章补充实验")
    total = 0
    traps = 0
    for title, cases in GROUPS:
        traps += run_group(title, cases)
        total += len(cases)

    print("\n== 遮住内置名 ==")
    print("list = [1, 2] 之后再调用 list((3, 4))：")
    print("  " + shadow_builtin())

    print(f"\n共 {total} 条表达式，其中 {traps} 条标了「陷阱」。")
    print("判断标准：能解释「为什么和直觉不一样」，才算看懂；只背结果没用。")


if __name__ == "__main__":
    main()
