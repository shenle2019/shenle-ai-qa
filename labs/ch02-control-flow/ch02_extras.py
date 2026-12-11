"""第 2 章补充实验：控制流的四个陷阱（外加一段顺序对照）。

跑法（仓库根目录）：
    .\\.venv\\Scripts\\python.exe labs\\ch02-control-flow\\ch02_extras.py

只用标准库，不依赖其它章节。四段实验各自独立，输出照实打印：
    0. 对照：把 >= 60 提到最前面，95 分会判成什么
    1. for...else 在 break / continue / 自然结束 / 空循环下的真实走法
    2. while 条件里写赋值：报什么错、:= 怎么用、continue 跳过更新会怎样
    3. 嵌套循环双层跳出：只 break 内层 / 标志位 / 函数 return
    4. 带退避的 retry：第几次成功、等了多久、全失败抛哪个异常
"""

from __future__ import annotations

import sys
import time

import flow


def grade_wrong_order(score: float) -> str:
    """把 flow.grade_of 的 >= 60 判断提到最前面，专门用来看顺序的后果。"""
    if not 0 <= score <= 100:
        raise ValueError(f"分数必须在 0-100 之间，收到 {score}")
    if score >= 60:
        return "C"
    if score >= 80:
        return "B"
    if score >= 90:
        return "A"
    return "D"


def compare_grade_order() -> None:
    """同一个分数，两种判断顺序并排看。"""
    print("分数 | 正确（高到低） | 写反（>=60 在前）")
    for score in (95, 85, 72, 59):
        print(f"{score} | {flow.grade_of(score)} | {grade_wrong_order(score)}")


def probe_else(
    values: list[int],
    stop_at: int | None = None,
    skip_all: bool = False,
) -> tuple[bool, bool, int]:
    """跑一次 for...else，返回 (是否 break, else 是否执行, 循环体走了几个元素)。"""
    broke = False
    walked = 0
    for value in values:
        walked += 1
        if skip_all:
            continue
        if value == stop_at:
            broke = True
            break
    else:
        return broke, True, walked
    return broke, False, walked


def else_table() -> None:
    """四种走法并排：break 的位置决定 else 走不走。"""
    cases = [
        ("自然跑完", [1, 2, 3], None, False),
        ("第 2 个元素 break", [1, 2, 3], 2, False),
        ("每个元素 continue", [1, 2, 3], None, True),
        ("空循环", [], None, False),
        ("最后一个元素 break", [1, 2, 3], 3, False),
    ]
    print("场景 | break | else 执行 | 循环体走了几个")
    for label, values, stop_at, skip_all in cases:
        broke, ran, walked = probe_else(values, stop_at, skip_all)
        print(f"{label} | {broke} | {ran} | {walked}")


def trace_else() -> None:
    """带打印的走法：break 在第 2 个元素，else 被跳过。"""
    for i in (1, 2, 3):
        if i == 2:
            print("  循环体 i=2 -> break")
            break
        print(f"  循环体 i={i}")
    else:
        print("  else 分支执行")
        return
    print("  else 分支跳过")


def while_assignment() -> None:
    """while 条件里的 = 与 :=，以及 continue 跳过更新后的结果。"""
    for source in ("while n = 3:\n    pass", "if n = 3:\n    pass"):
        first = source.splitlines()[0]
        try:
            compile(source, "<demo>", "exec")
        except SyntaxError as exc:
            print(f"  {first:<18} -> {type(exc).__name__}: {exc.msg}")

    n = 4
    seen = []
    while (n := n - 1) > 0:
        seen.append(n)
    print(f"  while (n := n - 1) > 0: 依次得到 {seen}，退出时 n={n}")

    n = 4
    seen_bool = []
    while n := n - 1 > 0:
        seen_bool.append(n)
    print(f"  while n := n - 1 > 0: 循环体拿到 {seen_bool}，退出时 n={n}")

    queue: list[str] = []
    runs = 0
    while queue:
        runs += 1
    print(f"  while queue: 且 queue=[] -> 循环体执行 {runs} 次")


def continue_skips_update(limit: int = 1000) -> tuple[int, int, str]:
    """n 为奇数时 continue，n -= 1 永远轮不到，靠安全上限才退出来。"""
    n = 3
    rounds = 0
    while n > 0:
        rounds += 1
        if rounds > limit:
            return n, rounds, "跑满安全上限，条件仍为真"
        if n % 2 == 1:
            continue
        n -= 1
    return n, rounds, "正常退出"


def trace_inner_break() -> tuple[int, str]:
    """只 break 内层：外层会继续跑，返回值证明它没停。"""
    rounds = 0
    hit = "没有命中"
    for row in MATRIX:
        rounds += 1
        print(f"  外层第 {rounds} 轮：{row}")
        for value in row:
            if value == TARGET:
                hit = f"命中 {value}"
                print(f"    内层命中 {value} -> break（只跳出内层）")
                break
    return rounds, hit


def trace_flag_break() -> int:
    """标志位：内层 break 之后，外层再检查一次标志位。"""
    rounds = 0
    found = False
    for row in MATRIX:
        rounds += 1
        print(f"  外层第 {rounds} 轮：{row}")
        for value in row:
            if value == TARGET:
                found = True
                print(f"    内层命中 {value} -> 置 found=True 并 break")
                break
        if found:
            print("    检查 found=True -> 外层 break")
            break
    return rounds


def find_position(matrix: list[list[int]], target: int) -> tuple[int, int] | None:
    """函数 return：一次结束整个函数，两层循环一起停。"""
    for row_index, row in enumerate(matrix):
        for col_index, value in enumerate(row):
            if value == target:
                return row_index, col_index
    return None


def retry_with_backoff(
    times: int,
    fn,
    first_delay: float = 0.1,
    backoff: float = 2.0,
) -> tuple[int, object, list[float]]:
    """带退避的重试，返回 (第几次成功, 结果, 每次等待的秒数)。"""
    waits: list[float] = []
    last: Exception | None = None
    for attempt in range(1, times + 1):
        try:
            value = fn(attempt)
        except Exception as exc:  # noqa: BLE001 - 这里就是要兜住所有失败
            last = exc
            print(f"  第 {attempt} 次失败：{exc}")
            if attempt < times:
                wait = first_delay * backoff ** (attempt - 1)
                waits.append(round(wait, 2))
                print(f"  等 {wait:.2f}s 再试")
                time.sleep(wait)
        else:
            return attempt, value, waits
    assert last is not None
    raise last


def flaky_twice(attempt: int) -> str:
    """前两次失败，第三次成功。"""
    if attempt < 3:
        raise RuntimeError(f"第 {attempt} 次就是不行")
    return "ok"


def always_fail(attempt: int) -> str:
    """每次都失败，异常消息带次数，方便看最后抛的是哪一个。"""
    raise RuntimeError(f"boom-{attempt}")


def retry_flow_contrast() -> None:
    """flow.retry 没有退避，连续失败会立刻打满次数。"""
    calls = {"n": 0}

    def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError(f"模拟第 {calls['n']} 次失败")
        return "ok"

    start = time.perf_counter()
    result = flow.retry(3, flaky)
    elapsed = time.perf_counter() - start
    print(f"  flow.retry(3, flaky) -> {result}")
    print(f"  调用次数 {calls['n']}，总耗时 {elapsed:.2f}s（没有退避）")


MATRIX = [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
TARGET = 5


def main() -> None:
    print(f"Python {sys.version.split()[0]} | 第 2 章补充实验")

    print("\n== 0. 顺序对照：把 >= 60 提到最前面 ==")
    compare_grade_order()

    print("\n== 1. for...else 到底走哪条 ==")
    else_table()
    print("  -- 带打印的走法（break 在第 2 个元素）--")
    trace_else()
    print(f"  flow.is_prime(91) = {flow.is_prime(91)}（7*13，在 i=7 处 break，else 不执行）")
    print(f"  flow.is_prime(97) = {flow.is_prime(97)}（没有因子，循环自然结束，else 里 return True）")

    print("\n== 2. while 条件里的赋值 ==")
    while_assignment()
    n, rounds, reason = continue_skips_update()
    print(f"  更新写在 continue 之后：跑了 {rounds} 轮，n 仍为 {n}（{reason}）")

    print("\n== 3. 嵌套循环双层跳出 ==")
    print("  -- 只 break 内层 --")
    rounds, hit = trace_inner_break()
    print(f"  结果：外层实际跑了 {rounds} 轮，{hit}")
    print("  -- 标志位 --")
    rounds = trace_flag_break()
    print(f"  结果：外层实际跑了 {rounds} 轮")
    print("  -- 函数 return --")
    print(f"  find_position(MATRIX, 5) -> {find_position(MATRIX, TARGET)}")

    print("\n== 4. 带退避的 retry 第几次成功 ==")
    print("  -- 前两次失败，第三次成功 --")
    start = time.perf_counter()
    attempt, value, waits = retry_with_backoff(4, flaky_twice, first_delay=0.1)
    elapsed = time.perf_counter() - start
    print(f"  第 {attempt} 次成功，等待 {waits}s，总耗时 {elapsed:.2f}s")

    print("  -- 三次都失败 --")
    try:
        retry_with_backoff(3, always_fail, first_delay=0.05)
    except RuntimeError as exc:
        print(f"  抛出的异常：{exc}（最后一次，不是第一次）")

    print("  -- 对照：flow.retry 不带退避 --")
    retry_flow_contrast()

    print("\n判断标准：能指出「哪一行让条件变假」「哪一层真的跳了」「第几次成功」，才算看懂。")


if __name__ == "__main__":
    main()
