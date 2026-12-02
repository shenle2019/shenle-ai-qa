"""接口资产（ch42）：OpenAPI 子集解析、一致性校验、版本 diff、Markdown 落地。

为什么自己写解析器而不是引 ``openapi-spec-validator``：本章要讲清「资产库到底
校验了什么」，用库会把规则藏起来。这里只覆盖测试平台真正会用到的子集，并且
**明确写清不支持什么**（见 ``LIMITS``）——比假装全能诚实。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

from .config import mask

LIMITS = (
    "只解析 OpenAPI 3.x 的 paths / components / parameters / requestBody / responses 五处；",
    "不在本地校验 JSON Schema 语义（那是被测服务的事）；",
    "不支持 Swagger 2.0，也不支持远程 $ref（只认 #/components/...）；",
    "allOf/oneOf/anyOf 只做浅合并，不展开成一棵完整的 schema 树。",
)

HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options")
LEVELS = {"error": 2, "warning": 1, "info": 0}


class AssetError(RuntimeError):
    """资产层错误：spec 不是合法 OpenAPI 子集、或必填结构缺失（退出码 2）。"""


@dataclass
class Issue:
    level: str
    code: str
    key: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"level": self.level, "code": self.code, "key": self.key, "message": self.message}


@dataclass
class Param:
    name: str
    location: str  # path / query / header / cookie
    required: bool = False
    type: str = "string"
    enum: list[Any] = field(default_factory=list)
    minimum: float | None = None
    maximum: float | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "in": self.location, "required": self.required, "type": self.type}
        if self.enum:
            out["enum"] = self.enum
        if self.minimum is not None:
            out["minimum"] = self.minimum
        if self.maximum is not None:
            out["maximum"] = self.maximum
        return out


@dataclass
class Endpoint:
    key: str
    method: str
    path: str
    summary: str = ""
    params: list[Param] = field(default_factory=list)
    body_required: bool = False
    body_schema: dict[str, Any] = field(default_factory=dict)
    responses: dict[str, str] = field(default_factory=dict)  # status → description
    security: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "method": self.method,
            "path": self.path,
            "summary": self.summary,
            "params": [p.as_dict() for p in self.params],
            "body_required": self.body_required,
            "body_schema": self.body_schema,
            "responses": self.responses,
            "security": self.security,
            "tags": self.tags,
        }

    def fingerprint(self) -> str:
        payload = json.dumps(self.as_dict(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:10]


# ---------------------------------------------------------------- $ref 与解析


def resolve_ref(spec: Mapping[str, Any], ref: str, _depth: int = 0) -> Any:
    """只解析本地 ``#/`` 引用；远程引用与环引用都要明确报错。"""
    if _depth > 8:
        raise AssetError(f"$ref 层数超过 8，疑似循环引用：{ref}")
    if not ref.startswith("#/"):
        raise AssetError(f"不支持远程或相对 $ref：{ref}（本实现只认 #/components/...）")
    node: Any = spec
    for part in ref[2:].split("/"):
        if not isinstance(node, Mapping) or part not in node:
            raise AssetError(f"$ref 指向了不存在的节点：{ref}")
        node = node[part]
    if isinstance(node, Mapping) and "$ref" in node:
        return resolve_ref(spec, str(node["$ref"]), _depth + 1)
    return node


def _type_of(schema: Mapping[str, Any]) -> str:
    return str(schema.get("type") or ("object" if "properties" in schema else "string"))


def _parse_param(raw: Mapping[str, Any], spec: Mapping[str, Any]) -> Param:
    raw = resolve_ref(spec, str(raw["$ref"])) if "$ref" in raw else raw
    schema = raw.get("schema") or {}
    if "$ref" in schema:
        schema = resolve_ref(spec, str(schema["$ref"]))
    return Param(
        name=str(raw.get("name", "")),
        location=str(raw.get("in", "query")),
        required=bool(raw.get("required", False)) or str(raw.get("in")) == "path",
        type=_type_of(schema),
        enum=list(schema.get("enum") or []),
        minimum=schema.get("minimum"),
        maximum=schema.get("maximum"),
    )


def parse_openapi(spec: Mapping[str, Any], prefix: str = "") -> list[Endpoint]:
    """把 OpenAPI 3 子集解析成 Endpoint 列表。``prefix`` 用于多项目共库时避免 key 撞车。"""
    if not isinstance(spec, Mapping):
        raise AssetError("spec 必须是 JSON/YAML 映射")
    version = str(spec.get("openapi", ""))
    if not version.startswith("3."):
        raise AssetError(f"只支持 OpenAPI 3.x，收到 openapi={version or '(缺失)'}")
    paths = spec.get("paths")
    if not isinstance(paths, Mapping):
        raise AssetError("spec.paths 缺失或不是映射")

    endpoints: list[Endpoint] = []
    for path, item in paths.items():
        if not isinstance(item, Mapping):
            raise AssetError(f"paths.{path} 必须是映射")
        shared_params = [p for p in item.get("parameters", []) or []]
        for method in HTTP_METHODS:
            op = item.get(method)
            if not isinstance(op, Mapping):
                continue
            params = [_parse_param(p, spec) for p in [*shared_params, *(op.get("parameters") or [])]]
            body_required = False
            body_schema: dict[str, Any] = {}
            body = op.get("requestBody")
            if isinstance(body, Mapping):
                body = resolve_ref(spec, str(body["$ref"])) if "$ref" in body else body
                body_required = bool(body.get("required", False))
                content = (body.get("content") or {}).get("application/json") or {}
                schema = content.get("schema") or {}
                if isinstance(schema, Mapping) and "$ref" in schema:
                    schema = resolve_ref(spec, str(schema["$ref"]))
                body_schema = dict(schema) if isinstance(schema, Mapping) else {}
            responses: dict[str, str] = {}
            for code, response in (op.get("responses") or {}).items():
                # 真 OpenAPI 要求 {"description": ...}，但手写 spec 常直接写字符串，
                # 两种都收：教学场景里手写 spec 的概率远高于机器生成。
                if isinstance(response, Mapping):
                    responses[str(code)] = str(response.get("description", ""))
                else:
                    responses[str(code)] = str(response)
            security: list[str] = []
            for requirement in op.get("security") or []:
                if isinstance(requirement, Mapping):
                    security.extend(str(k) for k in requirement)
            key = f"{prefix}{method.upper()} {path}"
            endpoints.append(
                Endpoint(
                    key=key,
                    method=method.upper(),
                    path=str(path),
                    summary=str(op.get("summary") or op.get("operationId") or ""),
                    params=params,
                    body_required=body_required,
                    body_schema=body_schema,
                    responses=responses,
                    security=security,
                    tags=[str(t) for t in (op.get("tags") or [])],
                )
            )
    if not endpoints:
        raise AssetError("spec 里没有解析出任何接口（paths 下没有 method）")
    return endpoints


# ---------------------------------------------------------------- 一致性校验


def _path_vars(path: str) -> list[str]:
    out, buf, inside = [], "", False
    for ch in path:
        if ch == "{":
            inside, buf = True, ""
        elif ch == "}":
            inside = False
            out.append(buf)
        elif inside:
            buf += ch
    return out


def validate(endpoints: Iterable[Endpoint]) -> list[Issue]:
    """六条规则，分 error/warning 两级——CI 里靠 level 决定阻断还是告警。

    error：①key 重复 ②路径变量未在参数里声明 ③没有任何 2xx 响应
    warning：④GET 声明了必填 body ⑤写操作没有任何鉴权声明 ⑥参数名重复
    """
    issues: list[Issue] = []
    seen_keys: set[str] = set()
    for ep in endpoints:
        if ep.key in seen_keys:
            issues.append(Issue("error", "DUP_KEY", ep.key, "接口 key 重复，导入会互相覆盖"))
        seen_keys.add(ep.key)

        declared = {p.name for p in ep.params if p.location == "path"}
        for var in _path_vars(ep.path):
            if var not in declared:
                issues.append(
                    Issue("error", "PATH_VAR_UNDECLARED", ep.key, f"路径变量 {{{var}}} 没有在 parameters 里声明")
                )

        if not any(code.startswith("2") for code in ep.responses):
            issues.append(Issue("error", "NO_2XX", ep.key, f"没有 2xx 响应，只有 {sorted(ep.responses) or '空'}"))

        if ep.method == "GET" and ep.body_required:
            issues.append(Issue("warning", "GET_WITH_BODY", ep.key, "GET 声明了必填 requestBody，部分网关会丢弃"))

        if ep.method in ("POST", "PUT", "PATCH", "DELETE") and not ep.security:
            issues.append(Issue("warning", "WRITE_WITHOUT_AUTH", ep.key, "写操作没有声明 security，建议显式标注"))

        names = [(p.location, p.name) for p in ep.params]
        if len(names) != len(set(names)):
            issues.append(Issue("warning", "DUP_PARAM", ep.key, "同一位置的参数名重复"))
    return issues


def gate(issues: Iterable[Issue]) -> tuple[bool, list[Issue]]:
    """按 level 汇总：有 error 就不许入库。返回值可直接当 CI 退出依据。"""
    blocking = [i for i in issues if i.level == "error"]
    return (not blocking, blocking)


# ---------------------------------------------------------------- 版本与 diff


def diff(old: Iterable[Endpoint], new: Iterable[Endpoint]) -> dict[str, list[str]]:
    """接口级 diff：新增/删除/改签名。改签名按 ``key`` + 指纹判断，人读友好。"""
    old_map = {e.key: e for e in old}
    new_map = {e.key: e for e in new}
    added = sorted(set(new_map) - set(old_map))
    removed = sorted(set(old_map) - set(new_map))
    changed = sorted(k for k in set(old_map) & set(new_map) if old_map[k].fingerprint() != new_map[k].fingerprint())
    return {"added": added, "removed": removed, "changed": changed}


# ---------------------------------------------------------------- 入库与导出


def save_endpoints(store, project_id: str, endpoints: Iterable[Endpoint], now: str) -> dict[str, int]:
    """入库：按 (project_id, key) upsert，version 自增；返回新增/更新计数。"""
    from .store import utcnow as _now  # 局部导入，避免循环

    created = updated = 0
    stamp = now or _now()
    with store.tx() as conn:
        for ep in endpoints:
            row = conn.execute(
                "SELECT version FROM endpoints WHERE project_id=? AND key=?", (project_id, ep.key)
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO endpoints (id, project_id, key, method, path, summary, spec_json, version, created_at)"
                    " VALUES (?,?,?,?,?,?,?,1,?)",
                    (f"ep-{project_id}-{ep.key}", project_id, ep.key, ep.method, ep.path, ep.summary,
                     json.dumps(ep.as_dict(), ensure_ascii=False), stamp),
                )
                created += 1
            else:
                conn.execute(
                    "UPDATE endpoints SET method=?, path=?, summary=?, spec_json=?, version=version+1 WHERE project_id=? AND key=?",
                    (ep.method, ep.path, ep.summary, json.dumps(ep.as_dict(), ensure_ascii=False), project_id, ep.key),
                )
                updated += 1
    return {"created": created, "updated": updated}


def load_endpoints(store, project_id: str) -> list[Endpoint]:
    out: list[Endpoint] = []
    for row in store.rows("SELECT spec_json FROM endpoints WHERE project_id=? ORDER BY key", (project_id,)):
        data = json.loads(row["spec_json"])
        out.append(
            Endpoint(
                key=data["key"], method=data["method"], path=data["path"], summary=data.get("summary", ""),
                params=[
                    Param(
                        name=str(p["name"]),
                        location=str(p.get("in", "query")),
                        required=bool(p.get("required", False)),
                        type=str(p.get("type", "string")),
                        enum=list(p.get("enum") or []),
                        minimum=p.get("minimum"),
                        maximum=p.get("maximum"),
                    )
                    for p in data.get("params", [])
                ],
                body_required=bool(data.get("body_required")),
                body_schema=data.get("body_schema") or {},
                responses=data.get("responses") or {},
                security=data.get("security") or [],
                tags=data.get("tags") or [],
            )
        )
    return out


def to_markdown(endpoints: Iterable[Endpoint], title: str = "接口清单") -> str:
    """给 PR / 工单贴的 Markdown。密钥一类的示例值要脱敏后再进文档。"""
    rows = ["| 方法 | 路径 | 说明 | 参数 | 鉴权 |", "| --- | --- | --- | --- | --- |"]
    for ep in endpoints:
        params = ", ".join(f"{p.name}({p.location}{'*' if p.required else ''})" for p in ep.params) or "-"
        auth = ", ".join(ep.security) or "-"
        summary = mask(ep.summary) if any(h in ep.summary.lower() for h in ("token", "secret")) else ep.summary
        rows.append(f"| {ep.method} | `{ep.path}` | {summary or '-'} | {params} | {auth} |")
    return f"# {title}\n\n" + "\n".join(rows) + "\n"
