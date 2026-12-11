"""第 45 章补充实验：同一批 Outcome，三种读法各自看到什么、在哪里翻车。

跑法::

    .\\.venv\\Scripts\\python.exe labs\\ch45-report\\ch45_extras.py

只依赖标准库与本章的 platform_kit.report，不碰网络、不写库（第 7 组用内存库）。
每个实验都带 assert：打印的是实测值，不是设计意图。
"""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import report, store  # noqa: E402

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

ITEMS = [
    report.Outcome(case_id="c1", name="正常登录", ok=True, duration_ms=120),
    report.Outcome(case_id="c2", name="错误密码", ok=True, duration_ms=90),
    report.Outcome(
        case_id="c3",
        name="超长昵称",
        ok=False,
        duration_ms=3100,
        attempts=2,
        error="断言失败 eq status：期望 400，实际 500",
    ),
    report.Outcome(case_id="c4", name="并发下单", ok=True, duration_ms=450),
]


def title(n: int, text: str) -> None:
    print(f"\n=== {n}) {text} ===")


def demo_three_readers() -> None:
    title(1, "同一批 Outcome：Markdown / JUnit / gate 各读各的")
    stats = report.summarize(ITEMS)
    print("summarize:", json.dumps(stats, ensure_ascii=False))

    md = report.to_markdown("回归计划", ITEMS)
    print("--- to_markdown（全文 %d 行 / %d 字符）" % (len(md.splitlines()), len(md)))
    print(md, end="")

    xml = report.to_junit("回归计划", ITEMS)
    print("--- to_junit（全文 %d 字符）" % len(xml))
    print(xml, end="")

    verdict = report.gate(ITEMS)
    print("--- gate")
    print("ok =", verdict["ok"])
    print("blocking =", verdict["blocking"])
    print("warnings =", verdict["warnings"])

    html = report.to_html("回归计划", ITEMS)
    print("--- to_html: %d 字符 | 含 http: %s | 含 <script: %s"
          % (len(html), "http" in html, "<script" in html))

    # gate 只认 summarize 的三个键；JUnit 完全不看 attempts / steps。
    assert verdict["stats"] == stats
    assert 'attempts="2"' not in xml and "尝试" not in xml.split("<testsuite")[0]
    assert "| 2 |" in md and "attempts" not in md
    assert "http" not in html and "<script" not in html


def demo_gate_reasons() -> None:
    title(2, "gate 的原因列表：为什么不是布尔")
    verdict = report.gate(ITEMS)
    print("默认三条 ->", verdict["blocking"], "+", verdict["warnings"])
    print("ok =", verdict["ok"], "（只看 blocking，warnings 不参与）")

    strict = [report.GateRule("pass_rate", ">=", 1.0)]
    print("把阈值提到 1.0 ->", report.gate(ITEMS, strict)["blocking"])

    typo = [report.GateRule("passrate", ">=", 0.95)]
    print("指标名拼错 ->", report.gate(ITEMS, typo)["blocking"])

    try:
        report.gate(ITEMS, [report.GateRule("pass_rate", "!=", 0.5)])
    except ValueError as exc:
        print("未知比较符 -> ValueError:", exc)

    empty = report.gate([])
    print("空列表 ->", empty["blocking"], "| stats:", empty["stats"])

    assert verdict["blocking"] == ["pass_rate=0.75 >= 0.95", "failed=1 <= 0"]
    assert verdict["warnings"] == ["p95_ms=3100 <= 2000"]
    assert "passrate=0 >= 0.95" in report.gate(ITEMS, typo)["blocking"]
    assert empty["ok"] is False


def demo_junit_escape() -> None:
    title(3, "JUnit 转义：& < > \" ' 与控制字符")
    nasty = [
        report.Outcome(case_id="x1", name="p&1", ok=True, duration_ms=0),
        report.Outcome(case_id="x2", name='<html> "错误" & 页', ok=True, duration_ms=10),
        report.Outcome(case_id="x3", name="it's", ok=True, duration_ms=10),
    ]
    xml = report.to_junit("p&1", nasty)
    for line in xml.splitlines():
        if line.strip().startswith("<testcase") or line.strip().startswith("<testsuite"):
            print(line)
    root = ET.fromstring(xml)
    print("解析后 name 还原为:", [case.get("name") for case in root.iter("testcase")])
    print("解析后 testsuite name:", root.get("name"))
    assert root.get("name") == "p&1"
    assert "<html>" not in xml

    print("--- 控制字符：escape 不处理 XML 1.0 非法字符")
    for code in (0x00, 0x0B, 0x1F):
        bad = [report.Outcome(case_id="b", name="控制字符", ok=False, duration_ms=1,
                              error="bad" + chr(code) + "char")]
        text = report.to_junit("计划", bad)
        print("  chr(0x%02X) -> 生成 %d 字符, " % (code, len(text)), end="")
        try:
            ET.fromstring(text)
        except ET.ParseError as exc:
            print("ET.ParseError:", exc)
        else:
            print("解析通过（不该发生）")
    assert "bad\x00char" in report.to_junit(
        "计划", [report.Outcome("b", "n", False, 1, 1, "bad\x00char")]
    )

    print("--- 换行：quoteattr 把它写成字符引用，读回来还在")
    multiline = [report.Outcome(case_id="n", name="多行", ok=False, duration_ms=1,
                               error="第一行\n第二行")]
    xml2 = report.to_junit("计划", multiline)
    raw = [line for line in xml2.splitlines() if "<failure" in line][0]
    print("  XML 原文:", raw.strip()[:60])
    parsed = ET.fromstring(xml2).find("testcase/failure")
    print("  写进去:", repr("第一行\n第二行"), "-> 读出来:", repr(parsed.get("message")))
    assert "&#10;" in raw
    assert parsed.get("message") == "第一行\n第二行"


def demo_markdown_table() -> None:
    title(4, "Markdown 表格：竖线、换行、截断")
    rows = [
        report.Outcome(case_id="m1", name="a|b", ok=True, duration_ms=1),
        report.Outcome(case_id="m2", name="两行\n名字", ok=True, duration_ms=1),
        report.Outcome(case_id="m3", name="长" * 120, ok=False, duration_ms=1,
                       error="错|误" * 60),
    ]
    md = report.to_markdown("表格", rows)
    for line in md.splitlines()[6:]:
        print(repr(line))
    assert "| a\\|b |" in md
    assert "\\|" in md and "错\\|误" in md
    print("失败原因单元格长度:", len(md.splitlines()[-1]))
    print("名字单元格没截断:", "长" * 120 in md)


def demo_skipped() -> None:
    title(5, "跳过用例怎么记：三种编码，三个通过率")
    base = [
        report.Outcome(case_id="s1", name="登录", ok=True, duration_ms=10),
        report.Outcome(case_id="s2", name="下单", ok=True, duration_ms=10),
    ]
    as_pass = base + [report.Outcome(case_id="s3", name="跳过：灰度未开", ok=True, duration_ms=0)]
    as_fail = base + [report.Outcome(case_id="s3", name="跳过：灰度未开", ok=False, duration_ms=0)]
    print("记成通过 -> pass_rate =", report.summarize(as_pass)["pass_rate"],
          "| gate.ok =", report.gate(as_pass)["ok"])
    print("记成失败 -> pass_rate =", report.summarize(as_fail)["pass_rate"],
          "| gate.ok =", report.gate(as_fail)["ok"])
    print("不入 results -> 分母 =", report.summarize(base)["total"],
          "| pass_rate =", report.summarize(base)["pass_rate"],
          "| gate.ok =", report.gate(base)["ok"])
    print("Outcome 字段:", list(report.Outcome.__dataclass_fields__))
    print("results 表字段里没有 skipped：", "skipped" not in
          [line.split()[0] for line in store.SCHEMA.splitlines() if line.startswith("    ")])
    assert report.summarize(as_pass)["pass_rate"] == 1.0
    assert report.summarize(as_fail)["pass_rate"] == 0.6667
    assert report.gate(as_fail)["ok"] is False
    assert report.summarize(base)["total"] == 2


def demo_p95_and_empty() -> None:
    title(6, "p95 取位、空输入与分母")
    two = [report.Outcome("a", "a", True, 10), report.Outcome("b", "b", True, 2400)]
    print("[10, 2400] -> p95_ms =", report.summarize(two)["p95_ms"])
    twenty = [report.Outcome(f"c{i}", f"c{i}", True, i) for i in range(1, 21)]
    print("1..20 -> p95_ms =", report.summarize(twenty)["p95_ms"], "（第 19 个，不是最大）")
    print("空列表 ->", json.dumps(report.summarize([]), ensure_ascii=False))
    print("空列表 gate ->", report.gate([])["ok"], report.gate([])["blocking"])
    assert report.summarize(two)["p95_ms"] == 2400
    assert report.summarize(twenty)["p95_ms"] == 19
    assert report.summarize([])["pass_rate"] == 0.0


def demo_two_flaky_definitions() -> None:
    title(7, "两种 flaky：summarize 看重试，flaky() 看历史")
    retried = report.Outcome(case_id="r1", name="重试后通过", ok=True, duration_ms=70, attempts=2)
    print("summarize 的 flaky：", report.summarize([retried])["flaky"], "（attempts>1 且 ok）")
    always_fail = report.Outcome(case_id="r2", name="一直挂", ok=False, duration_ms=70, attempts=3)
    print("一直挂但 attempts=3：", report.summarize([always_fail])["flaky"], "（ok=False 不算）")

    import ch45_cases

    with store.open_store(":memory:") as st:
        with st.tx() as conn:
            conn.execute(
                "INSERT INTO projects (id,name,created_at) VALUES (?,?,?)",
                ("p1", "订单", store.utcnow()),
            )
        ch45_cases._seed_history(st)
        found = report.flaky(st, "p1")
        print("flaky(store, 'p1') ->", json.dumps(found, ensure_ascii=False))
        run0 = report.load_outcomes(st, "run-0")
        print("run-0 的 summarize.flaky ->", report.summarize(run0)["flaky"])
    assert report.summarize([retried])["flaky"] == 1
    assert report.summarize([always_fail])["flaky"] == 0
    assert [item["case_id"] for item in found] == ["c1"]


def demo_compare_same_rate() -> None:
    title(8, "compare：两次通过率一样，内容全换了")
    before = [
        report.Outcome("c1", "正常登录", True, 100),
        report.Outcome("c2", "错误密码", True, 90),
        report.Outcome("c3", "超长昵称", False, 120, 1, "超时"),
        report.Outcome("c4", "并发下单", False, 80, 1, "500"),
    ]
    now = [
        report.Outcome("c1", "正常登录", False, 110, 1, "401"),
        report.Outcome("c2", "错误密码", True, 90),
        report.Outcome("c3", "超长昵称", True, 120),
        report.Outcome("c4", "并发下单", False, 80, 1, "500"),
    ]
    diff = report.compare(now, before)
    print(json.dumps(diff, ensure_ascii=False))
    assert diff["pass_rate_now"] == diff["pass_rate_before"] == 0.5
    assert diff["delta"] == 0.0 and diff["broke"] == ["c1"] and diff["fixed"] == ["c3"]


def main() -> int:
    print("report.py:", Path(report.__file__).relative_to(RACINE))
    demo_three_readers()
    demo_gate_reasons()
    demo_junit_escape()
    demo_markdown_table()
    demo_skipped()
    demo_p95_and_empty()
    demo_two_flaky_definitions()
    demo_compare_same_rate()
    print("\nASSERTIONS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
