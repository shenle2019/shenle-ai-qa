"""ch42 接口资产 · 复现脚本（只用标准库 + 本章 kit）。

跑法::

    .\\.venv\\Scripts\\python.exe labs\\ch42-assets\\ch42_extras.py

覆盖五块真实行为：
1. ``$ref`` 链式解析、层数上限 8、环引用、远程引用；
2. path 级与 operation 级 parameters 的合并（不查重）；
3. 没有 ``operationId`` / ``summary`` 时 summary 的取值；
4. 六条校验规则各触发一次，打印 code / level / message；
5. ``diff()`` 的三类结果，以及「哪一类算破坏性变更」的判定。
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labs._shared.platform_kit import assets, store  # noqa: E402

# 验收命令不一定带 PYTHONIOENCODING；统一按 UTF-8 输出，避免中文在 GBK 控制台直接抛错。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def title(text: str) -> None:
    print(f"\n== {text} ==")


def spec_with(paths: dict, components: dict | None = None) -> dict:
    spec = {"openapi": "3.0.3", "info": {"title": "demo", "version": "1"}, "paths": paths}
    if components is not None:
        spec["components"] = components
    return spec


# ---------------------------------------------------------------- 1. $ref


def demo_ref() -> None:
    title("$ref：链式解析 / 层数上限 / 环引用 / 远程引用")
    components = {
        "schemas": {
            "Uuid": {"type": "string", "format": "uuid"},
            "OrderId": {"$ref": "#/components/schemas/Uuid"},
            "Bad": {"$ref": "#/components/schemas/Missing"},
        },
        "parameters": {
            "PageSize": {"name": "page_size", "in": "query", "schema": {"type": "integer", "minimum": 1}},
        },
    }
    ep = assets.parse_openapi(
        spec_with(
            {
                "/orders": {
                    "get": {
                        "responses": {"200": {"description": "ok"}},
                        "parameters": [
                            {"$ref": "#/components/parameters/PageSize"},
                            {"name": "id", "in": "query", "schema": {"$ref": "#/components/schemas/OrderId"}},
                        ],
                    }
                }
            },
            components,
        )
    )[0]
    print("参数组件 $ref 解析：", [(p.name, p.location, p.type, p.minimum) for p in ep.params])
    print("schema 链式 $ref 解析：", ep.params[1].type)

    for label, ref in (
        ("缺失节点", "#/components/schemas/Bad"),
        ("远程引用", "https://example.com/openapi.json#/components/schemas/Uuid"),
        ("相对文件", "./common.yaml#/components/schemas/Uuid"),
    ):
        try:
            assets.resolve_ref({"components": components["schemas"]}, ref)
        except assets.AssetError as exc:
            print(f"{label}：AssetError: {exc}")

    # 10 级链：s0 -> s1 -> ... -> s10，第 9 次递归时 _depth 变成 9，触发 > 8。
    chain = {f"s{i}": {"$ref": f"#/components/schemas/s{i + 1}"} for i in range(10)}
    chain["s10"] = {"type": "string"}
    try:
        assets.resolve_ref({"components": {"schemas": chain}}, "#/components/schemas/s0")
    except assets.AssetError as exc:
        print("10 级链：AssetError:", exc)

    circular = {"a": {"$ref": "#/components/schemas/b"}, "b": {"$ref": "#/components/schemas/a"}}
    try:
        assets.resolve_ref({"components": {"schemas": circular}}, "#/components/schemas/a")
    except assets.AssetError as exc:
        print("环引用：AssetError:", exc)


# ---------------------------------------------------------------- 2. parameters


def demo_params_merge() -> None:
    title("parameters：path 级 + operation 级直接拼接")
    ep = assets.parse_openapi(
        spec_with(
            {
                "/orders/{id}": {
                    "parameters": [
                        {"name": "id", "in": "path", "schema": {"type": "string"}},
                        {"name": "page_size", "in": "query", "schema": {"type": "integer"}},
                    ],
                    "get": {
                        "responses": {"200": {"description": "ok"}},
                        "parameters": [
                            {"name": "page_size", "in": "query", "schema": {"type": "integer", "minimum": 1}},
                            {"name": "status", "in": "query", "schema": {"type": "string"}},
                        ],
                    },
                }
            }
        )
    )[0]
    print("合并后顺序：", [(p.name, p.location, p.required, p.minimum) for p in ep.params])
    print("path 参数自动 required：", next(p.required for p in ep.params if p.name == "id"))
    print("重复项不被覆盖：", [p.name for p in ep.params].count("page_size"))
    print("validate 的告警：", [(i.level, i.code) for i in assets.validate([ep])])


# ---------------------------------------------------------------- 3. operationId


def demo_summary_fallback() -> None:
    title("summary 的取值：summary > operationId > 空串")
    spec = spec_with(
        {
            "/a": {"get": {"summary": "手写摘要", "operationId": "op_a", "responses": {"200": {"description": "ok"}}}},
            "/b": {"get": {"operationId": "op_b", "responses": {"200": {"description": "ok"}}}},
            "/c": {"get": {"responses": {"200": {"description": "ok"}}}},
        }
    )
    for ep in assets.parse_openapi(spec):
        print(f"{ep.key:12} summary={ep.summary!r}")


# ---------------------------------------------------------------- 4. 六条规则


def demo_six_rules() -> None:
    title("六条规则：一份坏 spec 各触发一次")
    spec = spec_with(
        {
            "/dup": {
                "get": {
                    "responses": {"200": {"description": "ok"}},
                    "parameters": [
                        {"name": "q", "in": "query", "schema": {"type": "string"}},
                        {"name": "q", "in": "query", "schema": {"type": "string"}},
                    ],
                }
            },
            "/orders/{id}": {"get": {"responses": {"200": {"description": "ok"}}}},
            "/empty": {"get": {"responses": {}}},
            "/search": {
                "get": {
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}},
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/orders": {"post": {"responses": {"201": {"description": "ok"}}}},
        }
    )
    endpoints = assets.parse_openapi(spec)
    # DUP_KEY 不可能由单份 spec 产生（paths 是字典），把同一批再拼一遍才复现「重复导入」。
    issues = assets.validate([*endpoints, *endpoints])
    seen: set[str] = set()
    for issue in issues:
        if issue.code in seen:  # 同一条规则只打印首次命中，完整条数看下面的汇总
            continue
        seen.add(issue.code)
        print(f"[{issue.level:7}] {issue.code:21} {issue.key:26} {issue.message}")
    codes = {issue.code for issue in issues}
    print("覆盖规则数：", len(codes), sorted(codes))
    ok, blocking = assets.gate(issues)
    print(f"issue 总数 {len(issues)}；gate：{ok}，阻塞 {len(blocking)} 条，告警 {len(issues) - len(blocking)} 条")


# ---------------------------------------------------------------- 5. diff


def _param_map(ep: assets.Endpoint) -> dict[tuple[str, str], assets.Param]:
    return {(p.location, p.name): p for p in ep.params}


def breaking_reasons(old: assets.Endpoint, new: assets.Endpoint) -> list[str]:
    """本脚本的判定口径：只认「会让老调用方失败」的改动。"""
    reasons: list[str] = []
    old_params, new_params = _param_map(old), _param_map(new)
    for sig, param in old_params.items():
        if sig not in new_params:
            reasons.append(f"删除参数 {param.location}:{param.name}")
        elif not param.required and new_params[sig].required:
            reasons.append(f"参数 {param.location}:{param.name} 变为必填")
    for sig, param in new_params.items():
        if sig not in old_params and param.required:
            reasons.append(f"新增必填参数 {param.location}:{param.name}")
    old_2xx = [c for c in old.responses if c.startswith("2")]
    new_2xx = [c for c in new.responses if c.startswith("2")]
    if old_2xx and not new_2xx:
        reasons.append(f"2xx 响应全部消失（原为 {old_2xx}）")
    if not old.body_required and new.body_required:
        reasons.append("requestBody 由可选变为必填")
    if not old.security and new.security:
        reasons.append("新增鉴权要求")
    return reasons


def demo_diff() -> None:
    title("diff：added / removed / changed 与破坏性判定")
    old_spec = spec_with(
        {
            "/orders": {
                "get": {
                    "responses": {"200": {"description": "ok"}},
                    "parameters": [{"name": "page_size", "in": "query", "schema": {"type": "integer"}}],
                },
                "post": {
                    "responses": {"201": {"description": "created"}},
                    "security": [{"bearer": []}],
                    "requestBody": {"content": {"application/json": {"schema": {}}}},
                },
            },
            "/orders/{id}": {
                "get": {
                    "responses": {"200": {"description": "ok"}},
                    "parameters": [{"name": "id", "in": "path", "schema": {"type": "string"}}],
                },
                "delete": {
                    "responses": {"204": {"description": "deleted"}},
                    "security": [{"bearer": []}],
                    "parameters": [{"name": "id", "in": "path", "schema": {"type": "string"}}],
                },
            },
        }
    )
    new_spec = spec_with(
        {
            "/orders": {
                "get": {
                    "responses": {"200": {"description": "ok"}},
                    "parameters": [{"name": "status", "in": "query", "required": True, "schema": {"type": "string"}}],
                },
                "post": {
                    "responses": {"201": {"description": "created"}},
                    "security": [{"bearer": []}],
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}},
                },
            },
            "/orders/{id}": {
                "get": {
                    "responses": {"200": {"description": "ok"}},
                    "parameters": [{"name": "id", "in": "path", "schema": {"type": "string"}}],
                }
            },
            "/health": {"get": {"responses": {"200": {"description": "ok"}}}},
        }
    )
    old = {ep.key: ep for ep in assets.parse_openapi(old_spec)}
    new = {ep.key: ep for ep in assets.parse_openapi(new_spec)}
    delta = assets.diff(old.values(), new.values())
    print("原始结果：", json.dumps(delta, ensure_ascii=False))

    print("新增：", [(k, "兼容") for k in delta["added"]])
    print("删除：", [(k, "破坏性") for k in delta["removed"]])
    for key in delta["changed"]:
        reasons = breaking_reasons(old[key], new[key])
        print(f"变更：{key} -> {'破坏性' if reasons else '兼容'}；原因：{reasons or ['仅描述/标签变化']}")


# ---------------------------------------------------------------- 6. 入库与前缀


def demo_diff_blindspot() -> None:
    title("diff 判定的盲区：类型变化 / 枚举收缩 / 2xx 语义")
    old = assets.parse_openapi(
        spec_with(
            {
                "/t": {
                    "get": {
                        "responses": {"200": {"description": "ok"}},
                        "parameters": [
                            {"name": "id", "in": "query", "schema": {"type": "string"}},
                            {"name": "status", "in": "query", "schema": {"type": "string", "enum": ["new", "paid", "done"]}},
                        ],
                    }
                }
            }
        )
    )[0]
    new = assets.parse_openapi(
        spec_with(
            {
                "/t": {
                    "get": {
                        "responses": {"201": {"description": "created"}},
                        "parameters": [
                            {"name": "id", "in": "query", "schema": {"type": "integer"}},
                            {"name": "status", "in": "query", "schema": {"type": "string", "enum": ["new", "paid"]}},
                        ],
                    }
                }
            }
        )
    )[0]
    print("changed：", assets.diff([old], [new])["changed"])
    print("类型 string->integer，reasons：", breaking_reasons(old, new) or "[]（漏判）")
    print("枚举 3 值->2 值，reasons：", breaking_reasons(old, new) or "[]（漏判）")
    print("200->201，reasons：", breaking_reasons(old, new) or "[]（都是 2xx，被判兼容）")
    print("参数类型：", old.params[0].type, "->", new.params[0].type)
    print("参数枚举：", old.params[1].enum, "->", new.params[1].enum)


def demo_store() -> None:
    title("入库：外键、upsert、prefix")
    with store.open_store(":memory:") as st:
        one = assets.parse_openapi(
            spec_with({"/ping": {"get": {"responses": {"200": {"description": "ok"}}}}})
        )
        try:
            assets.save_endpoints(st, "missing", one, store.utcnow())
        except sqlite3.IntegrityError as exc:
            print("项目不存在：IntegrityError:", exc)

        with st.tx() as conn:
            conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p1", "订单", store.utcnow()))
            conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p2", "订单2", store.utcnow()))

        print("首次入库：", assets.save_endpoints(st, "p1", one, store.utcnow()))
        print("再次入库：", assets.save_endpoints(st, "p1", one, store.utcnow()))
        print("版本：", st.scalar("SELECT version FROM endpoints WHERE project_id='p1' AND key='GET /ping'"))

        prefixed = assets.parse_openapi(
            spec_with({"/ping": {"get": {"responses": {"200": {"description": "ok"}}}}}), prefix="p2:"
        )
        print("prefix 后的 key：", [ep.key for ep in prefixed])
        print("入库到 p2：", assets.save_endpoints(st, "p2", prefixed, store.utcnow()))
        print("p2 的主键：", st.scalar("SELECT id FROM endpoints WHERE project_id='p2'"))


def main() -> int:
    demo_ref()
    demo_params_merge()
    demo_summary_fallback()
    demo_six_rules()
    demo_diff()
    demo_diff_blindspot()
    demo_store()
    print("\n全部演示完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
