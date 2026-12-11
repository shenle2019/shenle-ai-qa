"""第 6 章扩展现场：编码、JSON、CSV、原子写与异常链的五个真实现场。

只依赖标准库，直接运行：

    python labs/ch06-stdlib/ch06_extras.py

每个现场自己造临时文件，跑完删干净，不读写仓库里的其他文件。
所有输出都是当场算出来的，不是写死的字符串。
"""

from __future__ import annotations

import csv
import json
import locale
import os
import shutil
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # labs/ch06-stdlib/ch06_extras.py -> 仓库根


def _trim(text: str) -> str:
    """把仓库根路径换成空串，打印时短一点（兼容 Windows 的转义双反斜杠）。"""
    doubled = str(ROOT).replace(os.sep, os.sep * 2) + os.sep * 2
    return text.replace(str(ROOT) + os.sep, "").replace(doubled, "")


# ---------------------------------------------------------------- 现场 1
def scene_default_encoding(work: Path) -> None:
    """open() 不写 encoding 时，用的是系统默认编码。"""
    path = work / "note.txt"
    path.write_text("第一行\n第二行\n", encoding="utf-8")
    print("系统默认编码:", locale.getpreferredencoding(False))
    print("文件前 9 个字节:", path.read_bytes()[:9].hex(" "))

    try:
        path.read_text()  # 不写 encoding
    except UnicodeDecodeError as exc:
        print(f"read_text() 不写 encoding -> {type(exc).__name__}: {exc}")

    replaced = path.read_text(encoding="gbk", errors="replace")
    print('encoding="gbk", errors="replace":', repr(replaced))
    print('encoding="utf-8":', repr(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------- 现场 2
def scene_ensure_ascii(work: Path) -> None:
    """ensure_ascii 只影响「怎么写成字节」，不影响读回来的对象。"""
    payload = {"city": "杭州", "note": "雨天"}
    ascii_text = json.dumps(payload, ensure_ascii=True)
    utf8_text = json.dumps(payload, ensure_ascii=False)
    print("ensure_ascii=True :", ascii_text)
    print("ensure_ascii=False:", utf8_text)
    print("字符数:", len(ascii_text), "vs", len(utf8_text))
    print(
        "UTF-8 字节数:",
        len(ascii_text.encode("utf-8")),
        "vs",
        len(utf8_text.encode("utf-8")),
    )
    print(
        "loads 之后相等:",
        json.loads(ascii_text) == json.loads(utf8_text),
    )

    emoji = work / "emoji.json"
    text = json.dumps({"mood": "🙂"}, ensure_ascii=False)
    try:
        emoji.write_text(text)  # 默认 cp936
    except UnicodeEncodeError as exc:
        print(f"write_text() 默认编码写 emoji -> {type(exc).__name__}: {exc}")
    emoji.write_text(text, encoding="utf-8")
    print("显式 utf-8 写 emoji 后字节数:", len(emoji.read_bytes()))


# ---------------------------------------------------------------- 现场 3
def scene_csv_quoting(work: Path) -> None:
    """字段里有逗号时，csv 会加引号；手写拼接不会。"""
    row = {"id": "7", "name": "张三,李四", "memo": '备注：带"引号"'}
    path = work / "rows.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["id", "name", "memo"])
        writer.writerow([row["id"], row["name"], row["memo"]])

    printed = path.read_text(encoding="utf-8").rstrip("\r\n").splitlines()
    print("csv.writer 落盘:", printed[1])
    with path.open("r", encoding="utf-8", newline="") as fh:
        table = list(csv.reader(fh))
    print("csv.reader 读回:", table[1], "| 字段数", len(table[1]))

    hand = work / "rows_hand.csv"
    hand.write_text("id,name,memo\n" + ",".join(row.values()) + "\n", encoding="utf-8")
    hand_line = hand.read_text(encoding="utf-8").splitlines()[1]
    print("手写拼接落盘:", hand_line)
    broken = hand_line.split(",")
    print('split(",") 读回:', broken, "| 字段数", len(broken))


# ---------------------------------------------------------------- 现场 4
def scene_atomic_replace(work: Path) -> None:
    """先写临时文件，再 os.replace：读者永远看不到写了一半的文件。"""
    target = work / "report.json"
    target.write_text('{"v": 1}', encoding="utf-8")

    tmp = work / "report.json.tmp"
    tmp.write_text('{"v": 2, "items": [1, 2', encoding="utf-8")  # 模拟写到一半崩了
    print("崩在半路，正式文件仍是:", target.read_text(encoding="utf-8"))

    tmp.write_text('{"v": 2, "items": [1, 2, 3]}', encoding="utf-8")
    os.replace(tmp, target)
    print("replace 之后正式文件:", target.read_text(encoding="utf-8"))
    print("临时文件还在吗:", tmp.exists())

    try:
        with target.open("x", encoding="utf-8") as fh:  # 已存在就抛异常
            fh.write("{}")
    except FileExistsError as exc:
        print(f'已存在再用 "x" 打开 -> {type(exc).__name__}: {_trim(str(exc))}')

    repo_dir = Path(__file__).resolve().parent
    temp_dir = Path(tempfile.gettempdir())
    if repo_dir.drive.lower() == temp_dir.drive.lower():
        print("跨盘 replace: 同一个卷，跳过")
        return

    cross_src = temp_dir / f"ch06-cross-{os.getpid()}.txt"
    cross_src.write_text("x", encoding="utf-8")
    cross_dst = Path(tempfile.mkdtemp(prefix=".ch06-cross-", dir=repo_dir))
    try:
        os.replace(cross_src, cross_dst / "cross.txt")
        print("跨盘 replace: 成功")
    except OSError as exc:
        print(f"跨盘 replace -> {type(exc).__name__}: {_trim(str(exc))}")
    finally:
        cross_src.unlink(missing_ok=True)
        shutil.rmtree(cross_dst, ignore_errors=True)


# ---------------------------------------------------------------- 现场 5
class ConfigError(Exception):
    """配置项非法：业务异常，调用方只需捕获它。"""


def parse_port(raw: str) -> int:
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"端口配置非法: {raw!r}") from exc


def parse_port_implicit(raw: str) -> int:
    try:
        return int(raw)
    except ValueError:
        raise ConfigError(f"端口配置非法: {raw!r}")


def parse_port_silent(raw: str) -> int:
    try:
        return int(raw)
    except ValueError:
        raise ConfigError(f"端口配置非法: {raw!r}") from None


def capture(fn, *args) -> tuple[ConfigError, str]:
    try:
        fn(*args)
    except ConfigError as exc:
        return exc, traceback.format_exc()
    raise AssertionError("应当抛出 ConfigError")


def scene_exception_chain() -> None:
    """from exc 决定打印里有没有「前一个异常」。"""
    _, text = capture(parse_port, "8o")
    print("--- raise ... from exc 的完整打印（仓库根前缀已省去）---")
    print(_trim(text).rstrip())

    print("--- 三种写法对照（cause / context / suppress / 分隔句）---")
    for label, fn in (
        ("from exc", parse_port),
        ("直接 raise", parse_port_implicit),
        ("from None", parse_port_silent),
    ):
        exc, text = capture(fn, "8o")
        sep = next(
            (
                line
                for line in text.splitlines()
                if "direct cause" in line or "During handling" in line
            ),
            "(无分隔句)",
        )
        cause = type(exc.__cause__).__name__ if exc.__cause__ else None
        context = type(exc.__context__).__name__ if exc.__context__ else None
        print(
            f"{label:<10} cause={cause} context={context} "
            f"suppress={exc.__suppress_context__} | {sep}"
        )


# ---------------------------------------------------------------- 入口
def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="ch06-extras-"))
    try:
        scenes = (
            ("现场 1 · open() 不写 encoding", scene_default_encoding),
            ("现场 2 · ensure_ascii 的字节差异", scene_ensure_ascii),
            ("现场 3 · CSV 的逗号与引号", scene_csv_quoting),
            ("现场 4 · 原子写：replace 与独占创建", scene_atomic_replace),
            ("现场 5 · raise ... from 的异常链", lambda _: scene_exception_chain()),
        )
        for title, fn in scenes:
            print(f"\n=== {title} ===")
            fn(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("\n临时文件已清理。")


if __name__ == "__main__":
    main()
