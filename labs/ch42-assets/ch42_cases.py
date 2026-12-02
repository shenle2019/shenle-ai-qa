"""ch42 接口资产：把 OpenAPI 变成「可校验、可比较、可入库」的清单。

导入一份文档很容易，难的是**导进来之后能判断它有没有毛病**：路径变量没声明、
写接口没要鉴权、同一个参数出现两次。asset 层的价值就在这四条校验和一条门槛上。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import assets, store  # noqa: E402

SPEC = {
    "openapi": "3.0.3",
    "info": {"title": "订单服务", "version": "1.2.0"},
    "paths": {
        "/orders": {
            "get": {
                "summary": "查订单",
                "responses": {"200": {"description": "ok"}},
                "parameters": [
                    {"name": "page_size", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 100}},
                    {"name": "status", "in": "query", "schema": {"type": "string", "enum": ["paid", "new"]}},
                ],
                "security": [{"bearer": []}],
            },
            "post": {
                "summary": "建订单",
                "responses": {"201": {"description": "created"}},
                "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object"}}}},
            },
        },
        "/orders/{id}": {
            "get": {
                "summary": "订单详情（故意漏声明 id）",
                "responses": {"200": {"description": "ok"}},
            }
        },
        "/reports": {
            "get": {"summary": "没有响应定义", "responses": {}},
        },
    },
    "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}},
}


def main() -> int:
    endpoints = assets.parse_openapi(SPEC)
    print("解析条数：", len(endpoints))
    for ep in endpoints:
        params = ", ".join(f"{p.name}:{p.location}" for p in ep.params) or "-"
        print(f"  {ep.method:5} {ep.path:16} 参数[{params}] 鉴权={ep.security}")

    issues = assets.validate(endpoints)
    for issue in issues:
        print(f"  [{issue.level}] {issue.code} {issue.key} — {issue.message}")
    ok, blocking = assets.gate(issues)
    print("门槛：", ok, "| 阻塞：", [i.code for i in blocking])

    with store.open_store(":memory:") as st:
        with st.tx() as conn:
            conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p1", "订单", store.utcnow()))
        print("首次入库：", assets.save_endpoints(st, "p1", endpoints, store.utcnow()))
        print("再入一次：", assets.save_endpoints(st, "p1", endpoints, store.utcnow()))
        print("版本：", [row["version"] for row in st.rows("SELECT version FROM endpoints ORDER BY key")])

        changed = [
            ep for ep in assets.load_endpoints(st, "p1") if ep.key != "GET /reports"
        ] + [assets.Endpoint(key="GET /health", method="GET", path="/health", responses={200: {}})]
        delta = assets.diff(assets.load_endpoints(st, "p1"), changed)
        print("diff：", json.dumps({"added": delta["added"], "removed": delta["removed"], "changed": delta["changed"]}, ensure_ascii=False))
        print(assets.to_markdown(assets.load_endpoints(st, "p1")).splitlines()[0])
    return 0


def test_parse_counts_and_keys() -> None:
    keys = [ep.key for ep in assets.parse_openapi(SPEC)]
    assert keys == ["GET /orders", "POST /orders", "GET /orders/{id}", "GET /reports"]


def test_parse_rejects_swagger_20() -> None:
    import pytest

    with pytest.raises(assets.AssetError):
        assets.parse_openapi({"swagger": "2.0", "paths": {}})


def test_parse_rejects_remote_ref() -> None:
    import pytest

    spec = {
        "openapi": "3.0.0",
        "paths": {"/x": {"get": {"responses": {"200": {"description": "ok"}}, "parameters": [{"$ref": "https://x/y.json#/p"}]}}},
    }
    with pytest.raises(assets.AssetError):
        assets.parse_openapi(spec)


def test_validate_finds_undeclared_path_var() -> None:
    codes = {issue.code for issue in assets.validate(assets.parse_openapi(SPEC))}
    assert "PATH_VAR_UNDECLARED" in codes


def test_validate_finds_missing_2xx() -> None:
    codes = {issue.code for issue in assets.validate(assets.parse_openapi(SPEC))}
    assert "NO_2XX" in codes


def test_validate_warns_write_without_auth() -> None:
    issues = assets.validate(assets.parse_openapi(SPEC))
    warnings = {issue.code for issue in issues if issue.level == "warning"}
    assert "WRITE_WITHOUT_AUTH" in warnings


def test_gate_blocks_only_errors() -> None:
    ok, blocking = assets.gate(assets.validate(assets.parse_openapi(SPEC)))
    assert ok is False
    assert {issue.code for issue in blocking} == {"PATH_VAR_UNDECLARED", "NO_2XX"}


def test_defaulted_spec_passes_gate() -> None:
    clean = assets.parse_openapi(
        {
            "openapi": "3.0.0",
            "paths": {
                "/x": {
                    "post": {
                        "responses": {"201": {"description": "ok"}},
                        "security": [{"bearer": []}],
                        "requestBody": {"content": {"application/json": {"schema": {}}}},
                    }
                }
            },
        }
    )
    ok, blocking = assets.gate(assets.validate(clean))
    assert ok is True and blocking == []


def test_params_expose_enum_and_range() -> None:
    endpoint = assets.parse_openapi(SPEC)[0]
    page_size = next(p for p in endpoint.params if p.name == "page_size")
    status = next(p for p in endpoint.params if p.name == "status")
    assert (page_size.minimum, page_size.maximum) == (1, 100)
    assert status.enum == ["paid", "new"]


def test_save_is_upsert_and_versions_increase() -> None:
    with store.open_store(":memory:") as st:
        with st.tx() as conn:
            conn.execute("INSERT INTO projects (id,name,created_at) VALUES (?,?,?)", ("p1", "订单", store.utcnow()))
        endpoints = assets.parse_openapi(SPEC)
        first = assets.save_endpoints(st, "p1", endpoints, store.utcnow())
        second = assets.save_endpoints(st, "p1", endpoints, store.utcnow())
        versions = [row["version"] for row in st.rows("SELECT version FROM endpoints ORDER BY key")]
        assert first["created"] == 4 and second["updated"] == 4
        assert versions == [2, 2, 2, 2]


def test_diff_reports_added_removed_changed() -> None:
    old = assets.parse_openapi(SPEC)
    new = [ep for ep in old if ep.key != "GET /reports"] + [
        assets.Endpoint(key="GET /health", method="GET", path="/health", responses={200: {}})
    ]
    delta = assets.diff(old, new)
    assert delta["added"] == ["GET /health"] and "GET /reports" in delta["removed"]


def test_markdown_has_table_header() -> None:
    text = assets.to_markdown(assets.parse_openapi(SPEC))
    assert "| 方法 | 路径 |" in text or "| 方法" in text


if __name__ == "__main__":
    raise SystemExit(main())
