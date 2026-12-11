"""第 36 章补充实操：把一段 nginx 日志和连接池排队算成能对答案的数字。

跑法::

    .\\.venv\\Scripts\\python.exe labs\\ch36-middleware\\ch36_extras.py
    .\\.venv\\Scripts\\python.exe labs\\ch36-middleware\\ch36_extras.py --check

和 `middleware.py` 的分工：那边是三个模型的最小实现（正则、P95、池等待、积压），
这边喂它一段接近真实格式的 combined 日志，把四件事钉死：

1. 严格 `parse_line()` 在 `$upstream_response_time` 为 ``-`` 时会抛异常，补 0 才能算全；
2. 状态码分布与 5xx 占比，比一个笼统的「错误率」更能定位问题；
3. `summarise()` 的 P95 索引（`int(n*0.95)-1`）在 n 不是 20 的倍数时比最近秩低一位；
4. 池 5、持有 200ms 时，并发 4→6 排队从 0 涨到 40ms，TPS 封顶在 25。

日志是写死的 24 行，不读文件、不联网，任何机器上输出逐字相同。
"""

from __future__ import annotations

import math
import sys
from collections import Counter
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from middleware import AccessLog, backlog_after, parse_line, pool_wait, summarise  # noqa: E402

WINDOW_S = 10.0
POOL_SIZE = 5
HOLD_MS = 200.0

# 24 行 combined 日志，末尾两列是 $request_time 和 $upstream_response_time（秒）。
# 时间跨度 10:00:00 ~ 10:00:10，正好 10 秒窗口；- 表示没有上游（静态文件、限流、客户端断开）。
LOG_LINES = (
    '10.0.0.7 - - [20/Nov/2025:10:00:00 +0800] "GET /api/orders HTTP/1.1" 200 512 0.012 0.010',
    '10.0.0.8 - - [20/Nov/2025:10:00:00 +0800] "GET /api/orders HTTP/1.1" 200 512 0.011 0.009',
    '10.0.0.9 - - [20/Nov/2025:10:00:01 +0800] "GET /api/orders HTTP/1.1" 200 512 0.013 0.011',
    '10.0.0.7 - - [20/Nov/2025:10:00:01 +0800] "GET /api/orders HTTP/1.1" 200 512 0.012 0.010',
    '10.0.0.8 - - [20/Nov/2025:10:00:02 +0800] "GET /api/items HTTP/1.1" 200 320 0.006 0.004',
    '10.0.0.9 - - [20/Nov/2025:10:00:02 +0800] "GET /api/items HTTP/1.1" 200 320 0.007 0.005',
    '10.0.0.7 - - [20/Nov/2025:10:00:03 +0800] "GET /api/items HTTP/1.1" 200 320 0.006 0.004',
    '10.0.0.8 - - [20/Nov/2025:10:00:03 +0800] "GET /api/cart HTTP/1.1" 200 256 0.009 0.007',
    '10.0.0.9 - - [20/Nov/2025:10:00:04 +0800] "GET /api/cart HTTP/1.1" 200 256 0.010 0.008',
    '10.0.0.7 - - [20/Nov/2025:10:00:04 +0800] "GET /api/user HTTP/1.1" 200 128 0.005 0.003',
    '10.0.0.8 - - [20/Nov/2025:10:00:05 +0800] "GET /api/user HTTP/1.1" 200 128 0.008 0.006',
    '10.0.0.9 - - [20/Nov/2025:10:00:05 +0800] "GET /api/orders HTTP/1.1" 200 512 0.014 0.012',
    '10.0.0.10 - - [20/Nov/2025:10:00:06 +0800] "GET /static/app.js HTTP/1.1" 304 0 0.001 -',
    '10.0.0.10 - - [20/Nov/2025:10:00:06 +0800] "GET /static/logo.png HTTP/1.1" 304 0 0.001 -',
    '10.0.0.11 - - [20/Nov/2025:10:00:07 +0800] "GET /api/orders HTTP/1.1" 404 0 0.004 0.002',
    '10.0.0.11 - - [20/Nov/2025:10:00:07 +0800] "POST /api/orders HTTP/1.1" 400 0 0.003 0.001',
    '10.0.0.12 - - [20/Nov/2025:10:00:07 +0800] "GET /api/user HTTP/1.1" 401 0 0.002 0.001',
    '10.0.0.12 - - [20/Nov/2025:10:00:08 +0800] "GET /api/orders HTTP/1.1" 429 0 0.001 -',
    '10.0.0.13 - - [20/Nov/2025:10:00:08 +0800] "GET /api/report HTTP/1.1" 499 0 0.150 -',
    '10.0.0.7 - - [20/Nov/2025:10:00:08 +0800] "POST /api/orders HTTP/1.1" 500 0 0.503 0.480',
    '10.0.0.8 - - [20/Nov/2025:10:00:09 +0800] "GET /api/search HTTP/1.1" 502 0 0.301 0.295',
    '10.0.0.9 - - [20/Nov/2025:10:00:09 +0800] "POST /api/orders HTTP/1.1" 503 0 0.204 0.198',
    '10.0.0.9 - - [20/Nov/2025:10:00:09 +0800] "GET /api/orders HTTP/1.1" 504 0 2.000 1.995',
    '10.0.0.7 - - [20/Nov/2025:10:00:10 +0800] "GET /api/orders HTTP/1.1" 200 512 0.018 0.015',
)


def _width(text: str) -> int:
    """终端显示宽度：中文算 2 列。"""
    return sum(2 if ord(ch) > 127 else 1 for ch in text)


def _pad(text: str, width: int, align: str = "<") -> str:
    fill = " " * max(width - _width(text), 0)
    return fill + text if align == ">" else text + fill


def _fill_missing_upstream(line: str) -> str:
    """把行尾的 ``-`` 换成 0；只动最后一个字段。

    nginx 的 `$upstream_response_time` 在没有上游时写 ``-``，
    `parse_line()` 里的 ``float("-")`` 会抛 ValueError（不是返回 None）。
    """
    head, sep, upstream = line.rpartition(" ")
    if sep and upstream == "-":
        return f"{head} 0"
    return line


def parse_log(lines: list[str]) -> tuple[list[AccessLog], list[str]]:
    """逐行解析，补掉 ``-`` 之后返回 (成功的记录, 失败的行)。"""
    parsed: list[AccessLog] = []
    failed: list[str] = []
    for line in lines:
        try:
            log = parse_line(_fill_missing_upstream(line))
        except ValueError:
            failed.append(line)
            continue
        if log is None:
            failed.append(line)
        else:
            parsed.append(log)
    return parsed, failed


def count_without_patch(lines: list[str]) -> tuple[int, int]:
    """不补 ``-`` 直接解析：返回 (成功, 抛 ValueError 的行数)。"""
    ok = 0
    crashed = 0
    for line in lines:
        try:
            if parse_line(line) is not None:
                ok += 1
        except ValueError:
            crashed += 1
    return ok, crashed


def percentile_nearest_rank(values: list[float], p: float) -> float:
    """最近秩：第 ceil(p/100 * n) 个样本（1-based），不插值。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(math.ceil(p / 100 * len(ordered)), 1)
    return ordered[min(rank - 1, len(ordered) - 1)]


def status_distribution(logs: list[AccessLog]) -> dict[int, int]:
    return dict(sorted(Counter(log.status for log in logs).items()))


def show_log_section(logs: list[AccessLog]) -> None:
    ok, crashed = count_without_patch(list(LOG_LINES))
    print("== 1. 24 行 nginx 日志：严格解析 vs 补掉 '-' ==")
    print(f"日志行 {len(LOG_LINES)}；严格 parse_line 成功 {ok} 行，抛 ValueError {crashed} 行")
    print(f"补 0 后成功 {len(logs)} 行，失败 {len(LOG_LINES) - len(logs)} 行")
    report = summarise(logs, window_s=WINDOW_S)
    print(f"窗口 {WINDOW_S:.1f}s -> TPS {report['tps']:.2f}，5xx 占比 {report['error_rate']:.2%}")
    print("\n状态码明细：")
    dist = status_distribution(logs)
    print(_pad("状态码", 8) + _pad("条数", 8, ">") + _pad("占比", 10, ">"))
    for code, count in dist.items():
        print(_pad(str(code), 8) + _pad(str(count), 8, ">") + _pad(f"{count / len(logs):.1%}", 10, ">"))
    classes = Counter(f"{log.status // 100}xx" for log in logs)
    print("分类：" + " / ".join(f"{name} {classes[name]}" for name in sorted(classes)))


def show_latency_section(logs: list[AccessLog]) -> None:
    rts = [log.rt_ms for log in logs]
    ups = [log.upstream_ms for log in logs if log.upstream_ms > 0]
    report = summarise(logs, window_s=WINDOW_S)
    nearest_p95 = percentile_nearest_rank(rts, 95)
    print("\n== 2. 耗时：P95 的两种口径 ==")
    print(f"总耗时 rt_ms    合计 {sum(rts):.1f}  均值 {sum(rts) / len(rts):.2f}  "
          f"P50 {percentile_nearest_rank(rts, 50):.2f}  P95 {report['p95_ms']:.2f}  最大 {max(rts):.2f}")
    print(f"上游耗时 up_ms  合计 {sum(ups):.1f}  均值 {sum(ups) / len(ups):.2f}  "
          f"（{len(ups)} 行有上游，{len(LOG_LINES) - len(ups)} 行为 '-'）")
    print(f"上游占比 {report['upstream_share']:.3f}")
    print(f"summarise() 的 P95 = {report['p95_ms']:.2f}ms，最近秩 P95 = {nearest_p95:.2f}ms，"
          f"差 {nearest_p95 - report['p95_ms']:.2f}ms")

    slow = sorted(logs, key=lambda log: log.rt_ms, reverse=True)[:3]
    print("\n最慢 3 条：")
    for log in slow:
        non_upstream = log.rt_ms - log.upstream_ms
        print(f"  {log.status} {log.path:<12} rt {log.rt_ms:8.2f}ms  up {log.upstream_ms:8.2f}ms  "
              f"非上游 {non_upstream:7.2f}ms")
    total = sum(rts)
    slowest_share = max(rts) / total
    rest = [log for log in logs if log.rt_ms != max(rts)]
    rest_share = sum(log.upstream_ms for log in rest) / sum(log.rt_ms for log in rest)
    print(f"\n最慢一条占总耗时 {slowest_share:.1%}；去掉它后上游占比 {rest_share:.3f}")


def show_pool_section() -> None:
    print("\n== 3. 连接池：池 5、持有 200ms，并发 4→6 ==")
    print(_pad("并发", 6) + _pad("排队(ms)", 10, ">") + _pad("单请求(ms)", 12, ">")
          + _pad("TPS", 8, ">") + "  说明")
    notes = {
        4: "池未满",
        5: "刚好占满",
        6: "多 1 个在池外等",
        8: "等待随并发线性涨",
        10: "排队 200ms，TPS 不涨",
        20: "排队 600ms，TPS 仍不涨",
    }
    for concurrency in (4, 5, 6, 8, 10, 20):
        wait = pool_wait(concurrency, POOL_SIZE, HOLD_MS)
        latency = HOLD_MS + wait
        print(_pad(str(concurrency), 6) + _pad(f"{wait:.2f}", 10, ">") + _pad(f"{latency:.2f}", 12, ">")
              + _pad(f"{concurrency / (latency / 1000):.1f}", 8, ">") + f"  {notes[concurrency]}")

    ceiling = POOL_SIZE / (HOLD_MS / 1000)
    wait_6 = pool_wait(6, POOL_SIZE, HOLD_MS)
    print(f"\n判断：并发 4→6，排队 0 → {wait_6:.0f}ms；TPS 从 20.0 到 25.0 之后不再涨。")
    print(f"      理论上限 = 池 {POOL_SIZE} / 持有 {HOLD_MS / 1000:.1f}s = {ceiling:.0f} TPS。")

    print("\n换个池子，看并发 20 时的等待与上限：")
    print(_pad("池大小", 8) + _pad("排队(ms)", 10, ">") + _pad("TPS 上限", 10, ">"))
    for pool in (5, 8, 10):
        wait = pool_wait(20, pool, HOLD_MS)
        print(_pad(str(pool), 8) + _pad(f"{wait:.0f}", 10, ">") + _pad(f"{pool / (HOLD_MS / 1000):.0f}", 10, ">"))


def show_backlog_section() -> None:
    print("\n== 4. 顺带核对积压模型 ==")
    for seconds in (0, 10, 30, 60):
        print(f"生产 100/s、消费 80/s，{seconds:>2}s 后积压 {backlog_after(100, 80, seconds):>4} 条")
    print(f"积压上限 3000 条时，打满需要 {3000 / (100 - 80):.0f}s")


def main() -> int:
    logs, failed = parse_log(list(LOG_LINES))
    show_log_section(logs)
    show_latency_section(logs)
    show_pool_section()
    show_backlog_section()
    return 0 if not failed else 1


def check() -> int:
    logs, failed = parse_log(list(LOG_LINES))
    report = summarise(logs, window_s=WINDOW_S)
    rts = [log.rt_ms for log in logs]
    dist = status_distribution(logs)

    # 逗号多值：只取到第一个数，不报错。
    retry_line = ('10.0.0.7 - - [20/Nov/2025:10:00:00 +0800] '
                  '"GET /api/orders HTTP/1.1" 200 512 0.512 0.500, 0.010')
    retry_log = parse_line(retry_line)
    raised = False
    try:
        parse_line('10.0.0.10 - - [20/Nov/2025:10:00:06 +0800] '
                   '"GET /static/app.js HTTP/1.1" 304 0 0.001 -')
    except ValueError:
        raised = True

    checks = [
        ("24 行全部解析成功", len(logs) == 24 and not failed),
        ("不补 '-' 时 4 行抛 ValueError", count_without_patch(list(LOG_LINES)) == (20, 4)),
        ("2xx 13 条", dist.get(200, 0) == 13),
        ("5xx 4 条", sum(count for code, count in dist.items() if code >= 500) == 4),
        ("5xx 占比 16.67%", report["error_rate"] == 0.1667),
        ("上游占比 0.932", report["upstream_share"] == 0.932),
        ("summarise P95 = 301.0", report["p95_ms"] == 301.0),
        ("最近秩 P95 = 503.0", percentile_nearest_rank(rts, 95) == 503.0),
        ("浮点 '-' 会抛 ValueError", raised),
        ("逗号多值只取第一个", retry_log is not None and retry_log.upstream_ms == 500.0),
        ("并发 4 不排队", pool_wait(4, 5, 200) == 0.0),
        ("并发 6 排队 40ms", pool_wait(6, 5, 200) == 40.0),
        ("并发 20 排队 600ms", pool_wait(20, 5, 200) == 600.0),
        ("池 5 上限 25 TPS", POOL_SIZE / (HOLD_MS / 1000) == 25.0),
        ("积压 10s 为 200", backlog_after(100, 80, 10) == 200),
    ]
    for name, ok in checks:
        print(f"  {'OK  ' if ok else 'FAIL'} {name}")
    bad = [name for name, ok in checks if not ok]
    print(f"CHECK {'OK' if not bad else 'FAILED'}（{len(checks) - len(bad)}/{len(checks)}）")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(check() if "--check" in sys.argv else main())
