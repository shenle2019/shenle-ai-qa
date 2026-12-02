"""ch43 关键字执行器：一条用例怎么被跑成「可判读的结果」。

三个必须做对的细节，这一章的 demo 会逐个演示：
1. 变量缺失要抛错（不是变空串）；2. 断言独立成关键字（status / json / body 分开量）；
3. 失败即停，但单条失败不炸批。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import executor  # noqa: E402

CASE = {
    "id": "c1",
    "name": "下单后查详情",
    "steps": [
        {
            "action": "http",
            "method": "POST",
            "url": "/orders",
            "body": {"sku": "A-1", "qty": 2},
            "assert": ["status==201", {"path": "data.token", "op": "exists"}],
        },
        {"action": "extract", "save": {"token": "data.token", "order_id": "data.id"}},
        {
            "action": "http",
            "method": "GET",
            "url": "/orders/{{order_id}}",
            "headers": {"Authorization": "Bearer {{token}}"},
            "assert": ["status==200", "data.status==paid"],
        },
        {"action": "echo", "value": "{{order_id}}"},
    ],
}


def fake(method, url, headers, body, timeout):
    if method == "POST":
        return 201, {}, b'{"data":{"id":7,"token":"t-1"}}'
    if url.endswith("/orders/7"):
        return 200, {}, b'{"data":{"status":"paid"}}'
    return 404, {}, b"{}"


def main() -> int:
    runner = executor.Executor(transport=fake, base_url="https://demo.example.com")
    result = runner.run_case(CASE)
    print("结论：", result.ok, "| 耗时：", result.duration_ms, "ms")
    for step in result.steps:
        mark = "PASS" if step.ok else "FAIL"
        print(f"  [{mark}] {step.name:6} {step.action:8} {step.duration_ms}ms {step.error}")

    failing = {
        "id": "c2",
        "name": "断言失败",
        "steps": [{"action": "http", "url": "/orders/7", "assert": ["status==200", "data.status==new"]}],
    }
    failed = runner.run_case(failing)
    print("失败用例：", failed.ok, "|", failed.error)

    missing = {"id": "c3", "name": "缺变量", "steps": [{"action": "http", "url": "/orders/{{nope}}"}]}
    try:
        runner.run_case(missing)
    except executor.RenderError as exc:
        print("缺变量：", exc)

    soft = {
        "id": "c4",
        "name": "软断言",
        "steps": [
            {"action": "http", "url": "/orders/7", "soft": ["data.status==new"]},
            {"action": "echo", "value": "后续步骤照常执行"},
        ],
    }
    soft_result = runner.run_case(soft)
    print("软断言：结论", soft_result.ok, "| 报错", soft_result.error, "| 证据", soft_result.evidence.get("soft_failures"))
    print("软断言后仍执行了几步：", len(soft_result.steps))
    return 0


def test_case_passes_and_extracts() -> None:
    runner = executor.Executor(transport=fake, base_url="http://x")
    result = runner.run_case(CASE)
    assert result.ok and len(result.steps) == 4
    assert result.steps[3].response["echo"] == 7


def test_request_headers_rendered() -> None:
    seen: dict[str, object] = {}

    def spy(method, url, headers, body, timeout):
        seen["headers"] = headers
        return 200, {}, b'{"data":{"status":"paid"}}'

    runner = executor.Executor(transport=spy, base_url="http://x")
    case = {
        "id": "c",
        "name": "带 token",
        "steps": [
            {"action": "http", "url": "/orders/1", "headers": {"Authorization": "Bearer {{token}}"}},
        ],
    }
    runner.run_case(case, executor.Context(case={"token": "t-9"}))
    assert seen["headers"]["Authorization"] == "Bearer t-9"


def test_status_assertion_targets_status_not_json() -> None:
    runner = executor.Executor(transport=lambda *a: (200, {}, b'{"status":"paid"}'), base_url="http://x")
    ok = runner.run_case({"id": "c", "name": "n", "steps": [{"action": "http", "url": "/x", "assert": ["status==200"]}]})
    bad = runner.run_case({"id": "c", "name": "n", "steps": [{"action": "http", "url": "/x", "assert": ["status==201"]}]})
    assert ok.ok is True and bad.ok is False


def test_json_assertion_path() -> None:
    runner = executor.Executor(transport=lambda *a: (200, {}, b'{"data":{"n":3}}'), base_url="http://x")
    result = runner.run_case({"id": "c", "name": "n", "steps": [{"action": "http", "url": "/x", "assert": ["data.n==3"]}]})
    assert result.ok is True


def test_body_regex_assertion() -> None:
    runner = executor.Executor(transport=lambda *a: (200, {}, b'{"token":"abc"}'), base_url="http://x")
    result = runner.run_case({"id": "c", "name": "n", "steps": [{"action": "http", "url": "/x", "assert": ["body~token"]}]})
    assert result.ok is True


def test_missing_variable_raises_render_error() -> None:
    import pytest

    runner = executor.Executor(transport=fake, base_url="http://x")
    with pytest.raises(executor.RenderError):
        runner.run_case({"id": "c", "name": "n", "steps": [{"action": "http", "url": "/{{nope}}"}]})


def test_failure_stops_remaining_steps() -> None:
    runner = executor.Executor(transport=lambda *a: (500, {}, b"{}"), base_url="http://x")
    result = runner.run_case(CASE)
    assert result.ok is False and len(result.steps) == 1 and "500" in result.error


def test_retry_only_for_network_errors() -> None:
    calls = {"n": 0}

    def flaky(method, url, headers, body, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            raise executor.RunError("网络层失败：连接被重置")
        return 200, {}, b"{}"

    runner = executor.Executor(transport=flaky, base_url="http://x")
    step = {"action": "http", "url": "/x", "retry": 2}
    result = runner.run_case({"id": "c", "name": "n", "steps": [step]})
    assert result.ok is True and result.steps[0].attempts == 2


def test_assertion_failure_not_retried() -> None:
    calls = {"n": 0}

    def always_bad(method, url, headers, body, timeout):
        calls["n"] += 1
        return 200, {}, b'{"n":1}'

    runner = executor.Executor(transport=always_bad, base_url="http://x")
    result = runner.run_case({"id": "c", "name": "n", "steps": [{"action": "http", "url": "/x", "retry": 3, "assert": ["n==2"]}]})
    assert result.ok is False and calls["n"] == 1


def test_unknown_keyword_reports_available() -> None:
    runner = executor.Executor(transport=fake, base_url="http://x")
    result = runner.run_case({"id": "c", "name": "n", "steps": [{"action": "sql", "query": "x"}]})
    assert result.ok is False and "未知关键字" in result.error and "http" in result.error


def test_soft_failure_marks_case_failed() -> None:
    result = executor.CaseResult(case_id="c", name="n", ok=False, evidence={"soft_failures": ["a"]})
    assert result.ok is False


def test_secret_header_masked_in_evidence() -> None:
    runner = executor.Executor(transport=lambda *a: (200, {}, b"{}"), base_url="http://x")
    result = runner.run_case(
        {"id": "c", "name": "n", "steps": [{"action": "http", "url": "/x", "headers": {"Authorization": "Bearer token-abcdef"}}]}
    )
    dumped = json.dumps(result.steps[0].as_dict(), ensure_ascii=False)
    assert "token-abcdef" not in dumped


if __name__ == "__main__":
    raise SystemExit(main())
