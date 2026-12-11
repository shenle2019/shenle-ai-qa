"""ch43 关键字执行器 · 复现脚本（只用标准库 + 本章 kit）。

跑法::

    .\\.venv\\Scripts\\python.exe labs\\ch43-executor\\ch43_extras.py

覆盖六块真实行为：

1. 两层占位符：配置层 ``${VAR}``（``config.expand``）与执行层 ``{{var}}``（``executor.render``）；
2. ``Context`` 的取值优先级 case > env > global_，以及缺变量时的 ``RenderError``；
3. ``pick`` 的点号 / 列表下标子集，和三种失败文案（越界、缺键、误写 ``$``）；
4. 六种断言的失败文案（eq/ne/exists/contains/regex/len_gte），以及
   「字符串语法里 ``>=`` 其实是 ``ge``」「``len_gte`` 只能走字典写法」；
5. 一条失败用例的完整 ``CaseResult``（本地 HTTP 服务 + 默认 ``urllib_transport``）；
6. 「步骤失败即中止」与「单条失败不拖垮整批」的区别，外加软断言和 ``RenderError`` 击穿。
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labs._shared.platform_kit import config, executor  # noqa: E402
from labs._shared.platform_kit.executor import (  # noqa: E402
    Assertion,
    Context,
    Executor,
    RenderError,
    parse_assertions,
    pick,
    render,
)


def title(text: str) -> None:
    print(f"\n== {text} ==")


# ---------------------------------------------------------------- 1. 两层占位符


def demo_placeholders() -> None:
    title("两层占位符：${VAR} 在配置层，{{var}} 在执行层")

    print("config.expand 带值：", config.expand("Bearer ${TOKEN}", {"TOKEN": "t-1"}))
    print("config.expand 默认值：", config.expand("${TOKEN:-guest}", {}))
    try:
        config.expand("${TOKEN}", {})
    except config.ConfigError as exc:
        print("缺环境变量：", type(exc).__name__, "|", exc)

    # ${} 在加载配置时就被替换掉；进入执行器时只剩 {{}}。
    header = config.expand("Bearer ${TOKEN}", {"TOKEN": "t-1"})
    print("配置层替换后：", header)
    print("执行层再渲染：", render("{{auth}}", Context(case={"auth": header})))

    ctx = Context(
        case={"page_size": 5, "flag": False},
        env={"page_size": 20},
        global_={"page_size": 100},
    )
    for raw in ("{{page_size}}", "page={{page_size}}", "{{flag}}", "  {{page_size}}  "):
        value = render(raw, ctx)
        print(f"render({raw!r}) -> {value!r} ({type(value).__name__})")

    try:
        render("{{data.id}}", ctx)
    except RenderError as exc:
        print("点号不是嵌套取值：", exc)
    print("扁平键 'data.id' 才能命中：", render("{{data.id}}", Context(case={"data.id": 9})))
    print("执行器不认 ${}：", repr(render("${TOKEN}", Context(env={"TOKEN": "t-1"}))))

    print("优先级 case > env > global_：", ctx.get("page_size"))
    print("没有 case 时 env > global_：", Context(env={"page_size": 20}, global_={"page_size": 100}).get("page_size"))
    print("只有 global_ 时：", Context(global_={"page_size": 100}).get("page_size"))
    try:
        Context().get("missing")
    except RenderError as exc:
        print("三处都没有：", exc)


# ---------------------------------------------------------------- 2. pick


def demo_pick() -> None:
    title("pick：点号 + 列表下标，没有 JSONPath 的 $ / [ ] / 通配")

    body = {"data": {"items": [{"name": "a"}, {"name": "b"}]}}
    for path in ("data.items.0.name", "data.items.-1.name"):
        print(f"pick({path!r}) ->", pick(body, path))

    for path in ("data.items.2.name", "data.nope", "$.data.items"):
        try:
            pick(body, path)
        except RenderError as exc:
            print(f"pick({path!r}) -> RenderError: {exc}")


# ---------------------------------------------------------------- 3. 断言


def demo_assertions() -> None:
    title("断言：六种操作符的失败文案")

    checks = [
        (Assertion(op="eq", target="status", expect=200), 201, {}),
        (Assertion(op="ne", path="data.status", expect="paid"), 200, {"data": {"status": "paid"}}),
        (Assertion(op="exists", path="data.token"), 200, {"data": {"token": None}}),
        (Assertion(op="contains", path="data.name", expect="zzz"), 200, {"data": {"name": "xxabcxx"}}),
        (Assertion(op="regex", target="body", expect=r"^\d{3}$"), 200, "abc"),
        (Assertion(op="len_gte", path="data.items", expect=3), 200, {"data": {"items": [1, 2]}}),
    ]
    for assertion, status, body in checks:
        ok, detail = assertion.check(status, body)
        print(f"{assertion.op:8} ok={str(ok):5} {detail}")

    ok, detail = Assertion(op="contains", path="data.name", expect="abc").check(200, {"data": {"name": "xxabcxx"}})
    print(f"注意：contains 命中时 ok={ok}，第二个返回值仍是失败句式：{detail}")

    print("\n字符串写法解析成什么：")
    for raw in ("status>=200", "status==200", "data.name!=null", "data.count>=10", "data.delta==-1"):
        one = parse_assertions([raw])[0]
        print(f"  {raw:20} -> op={one.op}, target={one.target}, path={one.path}, expect={one.expect!r}")

    dict_form = parse_assertions([{"op": "len_gte", "path": "data.items", "value": 3}])[0]
    print("len_gte 只能走字典写法：", dict_form)

    try:
        Assertion(op="len_gte", path="data.id", expect=2).check(200, {"data": {"id": 7}})
    except TypeError as exc:
        print("len_gte 量到 int：TypeError:", exc)


# ---------------------------------------------------------------- 4. 重试


def demo_retry(base: str) -> None:
    title("retry：只对网络层失败生效，retry=2 最多 3 次尝试")

    first = {"n": 0}

    def flaky(method, url, headers, body, timeout):
        first["n"] += 1
        if first["n"] <= 2:
            raise executor.RunError("网络层失败：模拟连接重置")
        return executor.urllib_transport(method, url, headers, body, timeout)

    runner = Executor(transport=flaky, base_url=base)
    result = runner.run_case({"id": "r1", "name": "网络抖动", "steps": [{"action": "http", "url": "/ok", "retry": 2}]})
    print(f"网络层失败 + retry=2：ok={result.ok}, attempts={result.steps[0].attempts}, 真实调用={first['n']} 次")

    second = {"n": 0}

    def always_ok(method, url, headers, body, timeout):
        second["n"] += 1
        return 200, {}, b'{"data": {"status": "paid"}}'

    runner = Executor(transport=always_ok, base_url=base)
    result = runner.run_case(
        {
            "id": "r2",
            "name": "断言不重试",
            "steps": [{"action": "http", "url": "/ok", "retry": 3, "assert": ["data.status==new"]}],
        }
    )
    print(f"断言失败   + retry=3：ok={result.ok}, attempts={result.steps[0].attempts}, 真实调用={second['n']} 次")


# ---------------------------------------------------------------- 5. 完整 CaseResult


def stable_view(result: executor.CaseResult, base: str) -> dict:
    """把端口换成 ``$BASE``，其余字段保持 ``as_dict()`` 原样。"""
    data = result.as_dict()
    for step in data["steps"]:
        url = step.get("request", {}).get("url", "")
        if url.startswith(base):
            step["request"]["url"] = "$BASE" + url[len(base) :]
    return data


def failing_case() -> dict:
    return {
        "id": "f1",
        "name": "详情页状态断言",
        "steps": [
            {"action": "http", "url": "/ok", "assert": ["status==200"]},
            {"action": "http", "url": "/ok", "assert": ["data.status==new"]},
            {"action": "echo", "value": "{{__last_status}}"},
        ],
    }


def demo_failure_result(base: str) -> None:
    title("一条失败用例的完整 CaseResult")

    runner = Executor(base_url=base)
    result = runner.run_case(failing_case())
    print(f"ok={result.ok} | steps={len(result.steps)} | error={result.error}")
    print("duration_ms 每次运行会变，其余字段可逐字对照：")
    print(json.dumps(stable_view(result, base), ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- 6. 批内与软断言


def demo_batch(base: str) -> None:
    title("步骤失败即停 vs 单条失败不拖垮整批")

    runner = Executor(base_url=base)
    cases = [
        {
            "id": "p1",
            "name": "通过",
            "steps": [{"action": "http", "url": "/ok", "assert": ["status==200"]}],
        },
        failing_case(),
        {
            "id": "p2",
            "name": "还是通过",
            "steps": [{"action": "http", "url": "/created", "assert": ["status==201"]}],
        },
    ]
    for case in cases:
        one = runner.run_case(case)
        print(f"{one.case_id:4} ok={str(one.ok):5} steps={len(one.steps)} error={one.error!r}")
    print("批内 ok 序列：", [runner.run_case(case).ok for case in cases])

    try:
        runner.run_case(
            {"id": "bad", "name": "缺变量", "steps": [{"action": "http", "url": "/ok/{{nope}}"}]}
        )
    except RenderError as exc:
        print("RenderError 不写结果行，直接抛给上层：", exc)

    soft = {
        "id": "s1",
        "name": "软断言",
        "steps": [
            {"action": "http", "url": "/ok", "soft": ["data.status==new"]},
            {"action": "echo", "value": "后续步骤照常执行"},
        ],
    }
    one = runner.run_case(soft)
    print(
        f"soft：ok={one.ok}, steps={len(one.steps)}, "
        f"evidence={one.evidence.get('soft_failures')}"
    )


# ---------------------------------------------------------------- HTTP 服务


class _Handler(BaseHTTPRequestHandler):
    """固定四条路由；去掉 Date/Server 头，让输出可逐字粘贴。"""

    def log_message(self, *args) -> None:  # noqa: D401 - 静音访问日志
        pass

    def send_response(self, code: int, message: str | None = None) -> None:
        # 父类会追加 Server/Date 两个每次运行都变的头，这里只发状态行。
        self.send_response_only(code, message)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        routes = {
            "/ok": (200, {"data": {"id": 7, "status": "paid", "items": [{"name": "a"}, {"name": "b"}]}}),
            "/created": (201, {"data": {"id": 7}}),
            "/missing": (404, {"error": "not found"}),
            "/boom": (500, {"error": "boom"}),
        }
        code, payload = routes.get(self.path.split("?")[0], (404, {"error": "unknown"}))
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        demo_placeholders()
        demo_pick()
        demo_assertions()
        demo_retry(base)
        demo_failure_result(base)
        demo_batch(base)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    print("\n全部演示完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
