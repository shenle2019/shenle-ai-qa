"""第 30 章补充实验：把 logcat 文本解析成「可判断」的结构（纯标准库，不需要真机）。

跑法::

    .\.venv\Scripts\python.exe labs\ch30-logcat\ch30_extras.py
    .\.venv\Scripts\python.exe labs\ch30-logcat\ch30_extras.py --check   # 自检，失败退出码 1

样例按 `adb logcat -v threadtime` 的列序手写：
`dd-mm HH:MM:SS.mmm  PID  TID LEVEL TAG: message`。
日期用 `12-11`：它既符合 dd-mm，也能被 Android 默认的 MM-DD 读成 12 月 11 日，
两种读法不改变本文件的计算——解析器只用 `HH:MM:SS.mmm` 做相对时间。

和 `applog.py` 的分工：那边判断「有没有崩、崩在哪个进程」，
这边把「崩之前 3 秒发生了什么、崩在哪个用例步骤」算出来。
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

YEAR = 2026
LEVEL_ORDER = {"V": 0, "D": 1, "I": 2, "W": 3, "E": 4, "F": 5}

LINE_RE = re.compile(
    r"^(?P<date>\d{2}-\d{2})\s+"
    r"(?P<clock>\d{2}:\d{2}:\d{2}\.\d{3})\s+"
    r"(?P<pid>\d+)\s+"
    r"(?P<tid>\d+)\s+"
    r"(?P<level>[VDIWEFA])\s+"
    r"(?P<tag>[^:]+):\s?"
    r"(?P<message>.*)$"
)
PROCESS_RE = re.compile(r"Process:\s*(?P<process>[\w.]+),\s*PID:\s*(?P<pid>\d+)")
ANR_RE = re.compile(r"ANR in\s+(?P<process>[\w.]+)")
REASON_RE = re.compile(r"Reason:\s*(?P<reason>.+)")
EXCEPTION_RE = re.compile(r"^(?P<type>[A-Za-z_$][\w.$]*(?:Exception|Error))(?::\s*(?P<msg>.*))?$")

# 一段真实列序的 logcat：一次 Java 崩溃 + 一次 ANR，都夹着用例步骤。
# PID 4211 是被测应用，PID 900 是 system_server，PID 4288 是应用的后台工作线程。
SAMPLE_LOG = """\
12-11 09:41:00.120  4211  4211 I TestRunner: [step] launch
12-11 09:41:00.512  4211  4211 I LoginActivity: onCreate btn=null
12-11 09:41:01.004  4211  4288 D NetworkClient: POST /login -> 200 (183 ms)
12-11 09:41:01.020  4211  4211 I TestRunner: [step] tap_login
12-11 09:41:01.180  4211  4211 W InputDispatcher: slow dispatch 412 ms
12-11 09:41:02.887  4211  4211 E ViewRootImpl: sendUserActionEvent() returned
12-11 09:41:02.900  4211  4211 E AndroidRuntime: FATAL EXCEPTION: main
12-11 09:41:02.901  4211  4211 E AndroidRuntime: Process: com.shenjiahang.logindemo, PID: 4211
12-11 09:41:02.902  4211  4211 E AndroidRuntime: java.lang.IllegalStateException: 登录按钮状态丢失
12-11 09:41:02.903  4211  4211 E AndroidRuntime: \tat com.shenjiahang.logindemo.LoginActivity.onClick(LoginActivity.java:88)
12-11 09:41:02.904  4211  4211 E AndroidRuntime: \tat android.view.View.performClick(View.java:7448)
12-11 09:41:02.905  4211  4211 E AndroidRuntime: Caused by: java.lang.NullPointerException: Attempt to invoke virtual method 'int android.widget.TextView.getVisibility()' on a null object reference
12-11 09:41:02.906  4211  4211 E AndroidRuntime: \tat com.shenjiahang.logindemo.LoginActivity.refreshState(LoginActivity.java:61)
12-11 09:41:02.907  4211  4211 E AndroidRuntime: \t... 11 more
12-11 09:41:02.990  4211  4211 I TestRunner: [step] assert_home
12-11 09:41:03.010  4211  4211 I TestRunner: case_login FAILED (12.1s)
12-11 09:42:10.000  4211  4211 I TestRunner: [step] tap_pay
12-11 09:42:12.400  4211  4288 D NetworkClient: heartbeat ok
12-11 09:42:13.400  4211  4288 D NetworkClient: heartbeat ok
12-11 09:42:14.400  4211  4288 D NetworkClient: heartbeat ok
12-11 09:42:15.010   900   900 E ActivityManager: ANR in com.shenjiahang.logindemo
12-11 09:42:15.011   900   900 E ActivityManager: Reason: Input dispatching timed out (Waiting to send key event because the focused window has not finished processing all of the input events)
12-11 09:42:15.012   900   900 E ActivityManager: PID: 4211
12-11 09:42:16.000  4211  4211 I TestRunner: case_pay FAILED (6.0s)
"""


@dataclass
class LogLine:
    date: str
    clock: str
    pid: int
    tid: int
    level: str
    tag: str
    message: str
    dt: datetime
    raw: str
    extra: list[str] = field(default_factory=list)

    @property
    def who(self) -> str:
        return f"{self.pid}/{self.tid}"


@dataclass
class CrashEvent:
    kind: str
    at: LogLine
    process: str
    summary: str
    first_frame: str = ""
    caused_by: list[str] = field(default_factory=list)
    reason: str = ""


def parse_line(raw: str) -> LogLine | None:
    """一行 threadtime 日志 → LogLine；栈续行（没有表头）返回 None。"""
    match = LINE_RE.match(raw)
    if not match:
        return None
    got = match.groupdict()
    dt = datetime.strptime(f"{YEAR}-{got['date']} {got['clock']}", "%Y-%m-%d %H:%M:%S.%f")
    return LogLine(
        date=got["date"],
        clock=got["clock"],
        pid=int(got["pid"]),
        tid=int(got["tid"]),
        level=got["level"],
        tag=got["tag"].strip(),
        message=got["message"],
        dt=dt,
        raw=raw.rstrip(),
    )


def parse_log(text: str) -> list[LogLine]:
    """表头行进 rows，紧随其后的续行挂到上一条的 extra 里。"""
    rows: list[LogLine] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        line = parse_line(raw)
        if line is not None:
            rows.append(line)
        elif rows:
            rows[-1].extra.append(raw.strip())
    return rows


def at_least(rows: list[LogLine], level: str = "E") -> list[LogLine]:
    """按级别阈值过滤：E 会同时保留 E 和 F。"""
    floor = LEVEL_ORDER[level.upper()]
    return [row for row in rows if LEVEL_ORDER[row.level] >= floor]


def group_by_tag(rows: list[LogLine]) -> list[tuple[str, int]]:
    """按 tag 归类，条数多的在前；同条数按名字排序，保证输出稳定。"""
    counts = Counter(row.tag for row in rows)
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def _clean_frame(message: str) -> str:
    text = message.strip()
    while text.startswith("\\t"):
        text = text[2:]
    return text.lstrip("\t ")


def find_crashes(rows: list[LogLine]) -> list[CrashEvent]:
    """找 FATAL EXCEPTION / ANR，并补上进程、异常首行、首个栈帧与 Caused by。"""
    events: list[CrashEvent] = []
    for index, row in enumerate(rows):
        if "FATAL EXCEPTION" in row.message:
            block = rows[index : index + 10]
            process = ""
            for follow in block:
                match = PROCESS_RE.search(follow.message)
                if match:
                    process = match.group("process")
                    break
            summary = "未知异常"
            first_frame = ""
            caused_by: list[str] = []
            for follow in block[1:]:
                text = _clean_frame(follow.message)
                match = EXCEPTION_RE.match(text)
                if match and summary == "未知异常":
                    summary = match.group("type")
                    if match.group("msg"):
                        summary += f"：{match.group('msg').strip()}"
                if text.startswith("at ") and not first_frame:
                    first_frame = text
                if text.startswith("Caused by:"):
                    caused_by.append(text)
            events.append(CrashEvent("CRASH", row, process, summary, first_frame, caused_by))
        elif "ANR in" in row.message:
            match = ANR_RE.search(row.message)
            reason = ""
            for follow in rows[index : index + 6]:
                found = REASON_RE.search(follow.message)
                if found:
                    reason = found.group("reason").strip()
                    break
            events.append(CrashEvent("ANR", row, match.group("process") if match else "", "主线程被阻塞", reason=reason))
    return events


def window_before(rows: list[LogLine], event: CrashEvent, seconds: float = 3.0) -> list[tuple[LogLine, float]]:
    """崩溃/ANR 前 N 秒的窗口，返回 (日志行, 相对秒数)，按时间正序。"""
    start = event.at.dt - timedelta(seconds=seconds)
    picked = [row for row in rows if start <= row.dt < event.at.dt]
    return [(row, round((row.dt - event.at.dt).total_seconds(), 3)) for row in picked]


def steps_of(rows: list[LogLine]) -> list[tuple[datetime, str]]:
    """TestRunner 打的步骤标记：`[step] 名字`。"""
    steps: list[tuple[datetime, str]] = []
    for row in rows:
        if row.tag == "TestRunner" and row.message.startswith("[step] "):
            steps.append((row.dt, row.message[len("[step] ") :]))
    return steps


def align_steps(rows: list[LogLine], event: CrashEvent) -> tuple[str, float]:
    """事件落在哪个步骤里：取事件之前最近的一个 step，返回到该 step 的秒数。"""
    previous = [(when, name) for when, name in steps_of(rows) if when <= event.at.dt]
    if not previous:
        return "<无步骤>", 0.0
    when, name = previous[-1]
    return name, round((event.at.dt - when).total_seconds(), 3)


def main() -> int:
    rows = parse_log(SAMPLE_LOG)
    crashes = find_crashes(rows)
    raw_count = len([line for line in SAMPLE_LOG.splitlines() if line.strip()])
    continuation = sum(len(row.extra) for row in rows)

    print("== 1. 解析概览 ==")
    print(f"原始行        {raw_count}")
    print(f"日志条目      {len(rows)}（另有栈续行 {continuation} 行）")
    print(f"时间范围      {rows[0].clock} → {rows[-1].clock}")
    print(f"出现过的 PID  {sorted({row.pid for row in rows})}")

    print("\n== 2. 按级别过滤（阈值 E，含 F）==")
    levels = Counter(row.level for row in rows)
    print("各级条数      " + "  ".join(f"{level}={levels[level]}" for level in "VDIWEF" if levels[level]))
    for row in at_least(rows, "E"):
        print(f"  {row.clock} {row.level} {row.tag:<15} {row.message[:56]}")

    print("\n== 3. 按 tag 归类（条数降序）==")
    for tag, count in group_by_tag(rows):
        print(f"  {tag:<18} {count}")

    print("\n== 4. 崩溃提取 ==")
    for event in crashes:
        print(f"[{event.kind}] {event.at.clock}  pid={event.at.pid}  process={event.process}")
        print(f"  摘要        {event.summary}")
        if event.kind == "CRASH":
            print(f"  首个栈帧    {event.first_frame}")
            for caused in event.caused_by:
                print(f"  Caused by   {caused}")
        else:
            print(f"  ANR 原因    {event.reason}")

    print("\n== 5. 事件前 3 秒窗口 ==")
    for event in crashes:
        print(f"[{event.kind}] {event.at.clock} 前 3 秒：")
        for row, delta in window_before(rows, event):
            print(f"  {delta:+.3f}s  {row.who:<9} {row.level} {row.tag:<15} {row.message[:44]}")

    print("\n== 6. CRASH / ANR 与用例步骤对齐 ==")
    for event in crashes:
        step, delta = align_steps(rows, event)
        print(f"  {event.kind:<5} {event.at.clock}  ← 步骤 {step:<10} 距步骤开始 +{delta:.3f}s")

    return 0


def check() -> int:
    rows = parse_log(SAMPLE_LOG)
    crashes = find_crashes(rows)
    crash, anr = crashes
    crash_window = window_before(rows, crash)
    checks = [
        ("崩溃条数为 2", len(crashes) == 2),
        ("首条是 CRASH", crash.kind == "CRASH"),
        ("进程名正确", crash.process == "com.shenjiahang.logindemo"),
        ("异常类型正确", "IllegalStateException" in crash.summary),
        ("首个栈帧指向 LoginActivity.java:88", "LoginActivity.java:88" in crash.first_frame),
        ("Caused by 链非空", bool(crash.caused_by) and "NullPointerException" in crash.caused_by[0]),
        ("ANR 原因带输入超时", "Input dispatching timed out" in anr.reason),
        ("崩溃前窗口 6 行", len(crash_window) == 6),
        ("崩溃对齐到 tap_login", align_steps(rows, crash)[0] == "tap_login"),
        ("ANR 对齐到 tap_pay", align_steps(rows, anr)[0] == "tap_pay"),
    ]
    for name, ok in checks:
        print(f"  {'OK  ' if ok else 'FAIL'} {name}")
    failed = [name for name, ok in checks if not ok]
    print(f"CHECK {'OK' if not failed else 'FAILED'}（{len(checks) - len(failed)}/{len(checks)}）")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(check() if "--check" in sys.argv else main())
