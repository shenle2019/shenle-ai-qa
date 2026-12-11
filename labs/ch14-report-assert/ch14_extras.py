"""第 14 章补充演示：断言消息、JUnit XML、失败聚合、断言粒度。

只用标准库。直接运行：

    .\\.venv\\Scripts\\python.exe labs\\ch14-report-assert\\ch14_extras.py

脚本在临时目录里生成一个样本测试文件，用 pytest 的 ``--junitxml`` 真跑一次，
再解析产出的 XML。四个演示各自打印真实数据；末尾自检，任何一条不满足就非 0 退出。
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

# Windows 控制台默认不一定是 UTF-8；先固定输出编码，避免中文报错。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from assertkit import ISO8601, SoftAssert, assert_subset  # noqa: E402

# 样本文件里 __HERE__ 会被替换成本目录的 repr，方便直接 import assertkit。
SAMPLE = '''\
import sys
import time

import pytest

sys.path.insert(0, __HERE__)
from assertkit import assert_subset

BODY = {"id": 7, "name": "alice", "role": "tester", "total": 5, "active": True}
EXPECTED = dict(BODY, total=3)


def test_ok_id():
    assert BODY["id"] == 7


def test_ok_name():
    assert BODY["name"] == "alice"


def test_slow_ok():
    time.sleep(0.05)
    assert BODY["active"] is True


def test_bad_bare_assert():
    assert BODY["total"] == 3


def test_bad_full_dict():
    assert BODY == EXPECTED


def test_good_subset():
    assert_subset(BODY, {"total": 3})


def test_error_missing_key():
    BODY["email"]


@pytest.mark.skip(reason="演示 skipped 字段")
def test_skipped():
    pass
'''


# ---------------------------------------------------------------- 跑真实 pytest


def run_pytest(tmp: Path, tag: str = "junit") -> tuple[Path, str]:
    """在临时目录跑一次样本，返回 (xml 路径, pytest 摘要行)。"""
    test_file = tmp / "test_sample.py"
    if not test_file.exists():
        test_file.write_text(SAMPLE.replace("__HERE__", repr(str(HERE))), encoding="utf-8")
    xml = tmp / f"{tag}.xml"
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), f"--junitxml={xml}", "-q", "-p", "no:cacheprovider"],
        cwd=tmp,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if not xml.exists():
        print(proc.stdout[-1500:])
        print(proc.stderr[-1500:])
        raise SystemExit("pytest 没有产出 junit xml")
    summary = next((line for line in reversed(proc.stdout.splitlines()) if " in " in line), "")
    return xml, summary.strip()


def parse_junit(xml_path: Path) -> tuple[list[dict], dict]:
    """只读 4 个关键信息：用例标识、耗时、状态、失败消息。"""
    root = ET.parse(xml_path).getroot()
    # pytest 输出的是 <testsuites><testsuite>…</testsuite></testsuites>，
    # 合计属性在里面的 testsuite 上，不在最外层。
    suite_el = root if root.tag == "testsuite" else root.find("testsuite")
    if suite_el is None:
        raise SystemExit(f"{xml_path} 里找不到 testsuite 节点")
    cases: list[dict] = []
    for case in suite_el.iter("testcase"):
        failure = case.find("failure")
        error = case.find("error")
        skipped = case.find("skipped")
        node = failure if failure is not None else error
        if failure is not None:
            status = "failed"
        elif error is not None:
            status = "error"
        elif skipped is not None:
            status = "skipped"
        else:
            status = "passed"
        cases.append(
            {
                "classname": case.get("classname", ""),
                "name": case.get("name", ""),
                "time": float(case.get("time") or 0),
                "status": status,
                "message": (node.get("message") or node.text or "") if node is not None else "",
                "trace": (node.text or "") if node is not None else "",
            }
        )
    suite = {
        "name": suite_el.get("name", ""),
        "tests": int(suite_el.get("tests") or 0),
        "failures": int(suite_el.get("failures") or 0),
        "errors": int(suite_el.get("errors") or 0),
        "skipped": int(suite_el.get("skipped") or 0),
        "time": float(suite_el.get("time") or 0),
    }
    return cases, suite


def case_line(case: dict) -> str:
    return f"{case['classname']}::{case['name']}"


def e_lines(trace: str) -> list[str]:
    """pytest 把断言解释写成以 'E ' 开头的行，只取这些行并去掉缩进。"""
    return [line[2:].strip() for line in trace.splitlines() if line.startswith("E ")]


# ---------------------------------------------------------------- 演示 1


def demo_assert_message(cases: list[dict]) -> list[dict]:
    """同一份坏数据，三种断言写法，pytest 给出的定位信息差别有多大。"""
    print("\n" + "=" * 72)
    print("演示 1/4：断言消息怎么写才能定位（数据来自真实 pytest 运行）")
    print("=" * 72)
    rows = []
    for case in cases:
        if not case["name"].startswith(("test_bad", "test_good")):
            continue
        lines = e_lines(case["trace"])
        first = lines[0] if lines else case["message"].splitlines()[0] if case["message"] else ""
        rows.append(
            {
                "写法": case["name"],
                "E行数": len(lines),
                "E块字符": len(" ".join(lines)),
                "首行字符": len(first),
                "首行点名total": "total" in first,
                "首行": first,
            }
        )
    print(f"{'写法':<22}{'E行':>4}{'E块字符':>9}{'首行字符':>9}{'首行点名':>9}  首行内容")
    for row in rows:
        print(
            f"{row['写法']:<22}{row['E行数']:>4}{row['E块字符']:>9}"
            f"{row['首行字符']:>9}{'是' if row['首行点名total'] else '否':>9}  {row['首行'][:46]}"
        )
    print("\n结论：裸断言只有一行 `assert 5 == 3`，不说是哪个字段；")
    print("      整字典全等要先读一长串 repr，再找到 Differing items；")
    print("      assert_subset 一行给全 字段名 + 期望 + 实际。")
    return rows


# ---------------------------------------------------------------- 演示 2


def demo_junit_structure(xml_path: Path, cases: list[dict], suite: dict) -> None:
    """JUnit XML 的关键字段，以及机器读出来的合计。"""
    print("\n" + "=" * 72)
    print("演示 2/4：JUnit XML 的结构与关键字段")
    print("=" * 72)
    raw = xml_path.read_text(encoding="utf-8")
    start = raw.find("<testsuite ")
    print("原始行:", raw[start:raw.find(">", start) + 1][:180] if start >= 0 else "(无)")
    pos = 0
    shown = 0
    while shown < 2:
        pos = raw.find("<testcase ", pos)
        if pos < 0:
            break
        print("原始行:", raw[pos:raw.find(">", pos) + 1][:180])
        pos += 1
        shown += 1
    print(f"\nsuite 属性: tests={suite['tests']} failures={suite['failures']} "
          f"errors={suite['errors']} skipped={suite['skipped']} time={suite['time']:.3f}")
    print(f"\n{'状态':<9}{'classname':<18}{'name':<24}{'time':>7}  消息")
    for case in cases:
        msg = " ".join(case["message"].split())[:34]
        print(f"{case['status']:<9}{case['classname']:<18}{case['name']:<24}{case['time']:>7.3f}  {msg}")
    bad = suite["failures"] + suite["errors"]
    print(f"\n机器读取: 用例 {suite['tests']}，不合格 {bad}（失败 {suite['failures']} + 错误 {suite['errors']}），"
          f"跳过 {suite['skipped']}。")


# ---------------------------------------------------------------- 演示 3


def demo_aggregate(cases: list[dict], suite: dict, tmp: Path, repeats: list[float]) -> dict:
    """通过率、平均耗时、慢用例、失败分组——报告第一屏该有的数字。"""
    print("\n" + "=" * 72)
    print("演示 3/4：失败聚合与统计")
    print("=" * 72)
    total = len(cases)
    passed = sum(1 for c in cases if c["status"] == "passed")
    failed = sum(1 for c in cases if c["status"] == "failed")
    errored = sum(1 for c in cases if c["status"] == "error")
    skipped = sum(1 for c in cases if c["status"] == "skipped")
    rate = round(passed * 100 / total, 1) if total else 0.0
    avg = sum(c["time"] for c in cases) / total if total else 0.0
    print(f"用例 {total}：通过 {passed}，失败 {failed}，错误 {errored}，跳过 {skipped}")
    print(f"通过率 {passed}/{total} = {rate}%")
    print(f"总耗时 {suite['time']:.3f}s，平均每例 {avg * 1000:.1f}ms")
    print("\n最慢 3 例：")
    for case in sorted(cases, key=lambda c: c["time"], reverse=True)[:3]:
        print(f"  {case['time'] * 1000:6.1f}ms  {case_line(case)}")
    print("\n不合格用例按 classname 分组：")
    groups: dict[str, list[str]] = {}
    for case in cases:
        if case["status"] in ("failed", "error"):
            groups.setdefault(case["classname"], []).append(case["name"])
    for cls, names in sorted(groups.items()):
        print(f"  {cls}: {len(names)} 条 -> {', '.join(names)}")
    print(f"\n三次独立运行的总耗时: " + " / ".join(f"{t:.3f}s" for t in repeats))
    print(f"极差 {max(repeats) - min(repeats):.3f}s —— 绝对耗时阈值就是在这里翻车的。")
    return {"total": total, "passed": passed, "rate": rate}


# ---------------------------------------------------------------- 演示 4


ALLOWED_STATUS = {"pending", "paid", "refunded"}


def demo_granularity() -> int:
    """同一份有 3 个缺陷的响应：硬断言链、整条全等、软断言各能看到几条。"""
    print("\n" + "=" * 72)
    print("演示 4/4：断言粒度（一条断言 vs 多条）")
    print("=" * 72)
    payload = {
        "id": 7,
        "status": "shipped",
        "total": 5,
        "updated_at": "2026/11/16",
    }

    # 写法 A：硬断言链，第一条失败就中断。
    hard: list[str] = []
    try:
        assert_subset(payload, {"total": 3})
        assert_subset(payload, {"status": "paid"})
        assert ISO8601.match(payload["updated_at"]), f"updated_at 不是 ISO8601: {payload['updated_at']!r}"
    except AssertionError as exc:
        hard.append(str(exc))

    # 写法 B：整条全等，一条断言，一条消息。
    whole: list[str] = []
    expected = {"id": 7, "status": "paid", "total": 3, "updated_at": "2026-11-16T08:00:00Z"}
    try:
        assert payload == expected
    except AssertionError as exc:
        whole.append(str(exc) or "assert payload == expected")

    # 写法 C：软断言，三个字段各查一次，最后一次性汇总。
    soft = SoftAssert()
    soft.equal(payload["total"], 3, "total")
    soft.check(payload["status"] in ALLOWED_STATUS, f"status 期望属于 {sorted(ALLOWED_STATUS)}，实际 {payload['status']!r}")
    soft.check(bool(ISO8601.match(payload["updated_at"])), f"updated_at 期望 ISO8601，实际 {payload['updated_at']!r}")
    soft_msgs = list(soft.failures)
    try:
        soft.ok()
    except AssertionError as exc:
        print(f"\n软断言汇总消息：{exc}")

    print(f"\n{'写法':<24}{'报出问题数':>10}  内容")
    print(f"{'A 硬断言链':<24}{len(hard):>10}  {hard[0] if hard else ''}")
    print(f"{'B 整条全等':<24}{len(whole):>10}  一条消息，字段差异自己找")
    print(f"{'C SoftAssert':<24}{len(soft_msgs):>10}  " + "；".join(soft_msgs))
    print("\n结论：粒度不是越细越好——前置条件用硬断言立即停，字段校验用软断言一次报全。")
    return len(soft_msgs)


# ---------------------------------------------------------------- 自检


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="ch14-junit-") as raw:
        tmp = Path(raw)
        xml, summary = run_pytest(tmp)
        cases, suite = parse_junit(xml)
        print(f"pytest 摘要行: {summary}")
        print(f"XML: {xml}")

        demo_assert_message(cases)
        demo_junit_structure(xml, cases, suite)

        repeats = [suite["time"]]
        for i in range(2):
            _, _ = run_pytest(tmp, tag=f"junit{i + 2}")
            repeats.append(parse_junit(tmp / f"junit{i + 2}.xml")[1]["time"])
        stats = demo_aggregate(cases, suite, tmp, repeats)
        soft_count = demo_granularity()

        print("\n" + "=" * 72)
        print("自检")
        print("=" * 72)
        assert suite["tests"] == 8, suite
        assert (suite["failures"], suite["errors"], suite["skipped"]) == (4, 0, 1), suite
        assert stats == {"total": 8, "passed": 3, "rate": 37.5}, stats
        assert soft_count == 3, soft_count
        print("用例数 8、失败 4、错误 0、跳过 1、通过率 37.5%、软断言报出 3 条 —— 全部符合预期。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
