"""冒烟：assets 的解析 / 校验 / diff / 入库 / Markdown 出得来（写完先跑一遍）。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from _shared.platform_kit import open_store  # noqa: E402
from _shared.platform_kit.assets import (  # noqa: E402
    AssetError,
    diff,
    gate,
    load_endpoints,
    parse_openapi,
    save_endpoints,
    to_markdown,
    validate,
)
from _shared.platform_kit.store import utcnow  # noqa: E402

SPEC = {
    "openapi": "3.0.3",
    "info": {"title": "示例商城 API", "version": "1.0.0"},
    "components": {
        "schemas": {
            "LoginBody": {
                "type": "object",
                "required": ["phone", "password"],
                "properties": {"phone": {"type": "string"}, "password": {"type": "string"}},
            }
        },
        "parameters": {
            "PageSize": {"name": "page_size", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 100}}
        },
    },
    "paths": {
        "/user/login": {
            "post": {
                "summary": "手机号密码登录",
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/LoginBody"}}},
                },
                "responses": {"200": "登录成功", "401": "账号或密码错"},
            }
        },
        "/orders": {
            "get": {
                "summary": "订单列表",
                "parameters": [
                    {"$ref": "#/components/parameters/PageSize"},
                    {"name": "status", "in": "query", "schema": {"type": "string", "enum": ["paid", "new"]}},
                ],
                "security": [{"bearer": []}],
                "responses": {"200": "成功"},
            },
            "post": {
                "summary": "创建订单",
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"type": "object", "properties": {"sku": {"type": "string"}}}}},
                },
                "responses": {"201": "已创建"},
            },
        },
        "/orders/{order_id}": {
            "get": {
                "summary": "订单详情",
                "parameters": [{"name": "order_id", "in": "path", "required": True, "schema": {"type": "string"}}],
                "security": [{"bearer": []}],
                "responses": {"200": "成功", "404": "不存在"},
            }
        },
        # 故意写错的两条，用来验证校验规则
        "/broken/{id}": {
            "get": {"summary": "路径变量没声明", "responses": {"200": "成功"}}
        },
        "/noresponse": {"post": {"summary": "没有 2xx", "responses": {"500": "炸了"}}},
    },
}


def main() -> None:
    eps = parse_openapi(SPEC)
    print("[assets] 解析出接口数 =", len(eps))
    print("[assets] key 列表 =", [e.key for e in eps])
    login = next(e for e in eps if e.path == "/user/login")
    print("[assets] login body_required =", login.body_required, "schema 字段 =", sorted(login.body_schema.get("properties", {})))
    orders_get = next(e for e in eps if e.key == "GET /orders")
    print("[assets] GET /orders 参数 =", [(p.name, p.location, p.type, p.enum, p.minimum, p.maximum) for p in orders_get.params])
    print("[assets] GET /orders security =", orders_get.security)

    issues = validate(eps)
    for issue in issues:
        print(f"[assets] {issue.level:7} {issue.code:20} {issue.key} — {issue.message}")
    ok, blocking = gate(issues)
    print("[assets] gate ok =", ok, "阻塞条数 =", len(blocking))

    # 修掉两条错误后再 gate 应该放行
    fixed = [e for e in eps if e.path not in ("/broken/{id}", "/noresponse")]
    print("[assets] 修完 gate ok =", gate(validate(fixed))[0])

    print("[assets] markdown 前 3 行 =\n" + "\n".join(to_markdown(eps).splitlines()[:3]))

    # 失败路径：Swagger 2.0 与远程 $ref 都要明确报错
    for bad in ({"swagger": "2.0", "paths": {}}, {"openapi": "3.0.0", "paths": {"/a": {"get": {"parameters": [{"$ref": "https://x/y"}]}}}}):
        try:
            parse_openapi(bad)
        except AssetError as exc:
            print("[assets] 拒绝 =", exc)

    # 入库 + 版本递增 + diff
    store = open_store(":memory:")
    with store.tx() as conn:
        conn.execute("INSERT INTO projects (id,name,owner,created_at) VALUES (?,?,?,?)", ("proj-1", "示例项目", "shenle", utcnow()))
    print("[assets] 首次入库 =", save_endpoints(store, "proj-1", fixed, utcnow()))
    print("[assets] 再入库一次 =", save_endpoints(store, "proj-1", fixed, utcnow()))
    print("[assets] 库内版本号 =", [r["version"] for r in store.rows("SELECT version FROM endpoints ORDER BY key")])
    before = load_endpoints(store, "proj-1")

    newer = parse_openapi(
        {
            "openapi": "3.0.3",
            "paths": {
                "/orders": {
                    "get": {
                        "summary": "订单列表（加了 status 必填）",
                        "parameters": [{"name": "status", "in": "query", "required": True, "schema": {"type": "string"}}],
                        "security": [{"bearer": []}],
                        "responses": {"200": "成功"},
                    }
                },
                "/new-endpoint": {"get": {"summary": "新增", "responses": {"200": "ok"}}},
            },
        }
    )
    print("[assets] diff =", diff(before, newer))
    store.close()
    print("SMOKE_OK")


if __name__ == "__main__":
    main()
