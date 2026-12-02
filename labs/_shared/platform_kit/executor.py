"""关键字执行器（ch43）：步骤渲染、关键字注册、断言、超时重试、结果落库。

关键设计（也是 ch43「三个必须做对的细节」的代码化）：

1. **变量缺失要抛错**：``${var}`` / ``{{var}}`` 取不到就抛 ``RenderError``，不许变空串——
   否则请求打到 ``/api/users/`` 只会得到 404，还以为是接口坏了。
2. **断言独立成关键字**：``http`` 只负责发请求，``status`` / ``json`` 只负责判真假，
   失败原因一眼能看出是「没发出去」还是「发出去但不符合预期」。
3. **失败即停，但单条失败不炸批**：一条用例内部遇到第一个失败就停（后续步骤依赖它），
   批量执行时这一条的异常被收成 ``CaseResult``，不影响下一条。
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from .config import mask

VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\}\}")


class RunError(RuntimeError):
    """用例执行失败（退出码 1）。断言失败不用异常，落成 ok=False 的结果行。"""


class RenderError(RunError):
    """变量没绑上。单独成类，是为了让调用方能区分「环境问题」与「用例写错」。"""


# ---------------------------------------------------------------- 变量与渲染


@dataclass
class Context:
    """三层作用域：case（本条用例）> env（当前环境）> global（跨用例）。

    读的时候从窄到宽找，写的时候只写 case（``extract`` 默认写 case，
    显式 ``scope="global"`` 才往上传）——跨用例传值是最容易被误用的功能。
    """

    case: dict[str, Any] = field(default_factory=dict)
    env: dict[str, Any] = field(default_factory=dict)
    global_: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str) -> Any:
        for scope in (self.case, self.env, self.global_):
            if key in scope:
                return scope[key]
        raise RenderError(f"变量未绑定：{{{{{key}}}}}")

    def put(self, key: str, value: Any, scope: str = "case") -> None:
        target = {"case": self.case, "env": self.env, "global": self.global_}.get(scope)
        if target is None:
            raise RunError(f"未知作用域：{scope}（可选 case/env/global）")
        target[key] = value


def render(value: Any, ctx: Context) -> Any:
    """递归渲染 ``{{var}}``。整串只有一个占位符时返回原值（保住 int/bool/list）。"""
    if isinstance(value, str):
        lone = VAR_RE.fullmatch(value.strip())
        if lone:
            return ctx.get(lone.group(1))
        return VAR_RE.sub(lambda m: str(ctx.get(m.group(1))), value)
    if isinstance(value, dict):
        return {k: render(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, ctx) for v in value]
    return value


def pick(source: Any, path: str) -> Any:
    """``data.token`` / ``items.0.id`` 取子值；取不到抛 RenderError（不返回 None）。"""
    node = source
    for part in path.split("."):
        if isinstance(node, list):
            try:
                node = node[int(part)]
                continue
            except (ValueError, IndexError) as exc:
                raise RenderError(f"抽取失败：{path} 在列表下标 {part} 处越界") from exc
        if not isinstance(node, Mapping) or part not in node:
            raise RenderError(f"抽取失败：{path} 在 {part} 处不存在")
        node = node[part]
    return node


# ---------------------------------------------------------------- 断言


@dataclass
class Assertion:
    """一条断言。``target`` 决定去哪儿取值，``path`` 只在 ``json`` 目标下用。

    ``status`` 量的是响应码，``body`` 量的是整段文本，``json`` 量的是解析后的字段——
    三者混在一起写，失败原因就会变成「期望 200 实际 None」这种看不懂的话。
    """

    op: str
    target: str = "json"
    path: str | None = None
    expect: Any = None

    def check(self, status: int, body: Any) -> tuple[bool, str]:
        # 断言里取不到路径 = 这条断言不成立（尤其是 exists），不是配置错。
        # 只有「变量没绑定」才该抛 RenderError 击穿 run_case。
        try:
            if self.target == "status":
                actual = status
            elif self.target == "body":
                actual = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
            else:
                actual = pick(body, self.path) if self.path else body
        except RenderError as exc:
            return False, f"取不到值：{exc}"
        op = self.op
        if op == "eq":
            return actual == self.expect, f"期望 {self.expect!r}，实际 {actual!r}"
        if op == "ne":
            return actual != self.expect, f"期望不等于 {self.expect!r}，实际 {actual!r}"
        if op == "exists":
            return actual is not None, "值为 None"
        if op == "contains":
            return str(self.expect) in str(actual), f"{self.expect!r} 不在 {str(actual)[:60]!r} 里"
        if op == "regex":
            return bool(re.search(str(self.expect), str(actual))), f"{actual!r} 不匹配 /{self.expect}/"
        if op == "gt":
            return actual > self.expect, f"期望 > {self.expect}，实际 {actual!r}"
        if op == "lt":
            return actual < self.expect, f"期望 < {self.expect}，实际 {actual!r}"
        if op == "ge":
            return actual >= self.expect, f"期望 >= {self.expect}，实际 {actual!r}"
        if op == "le":
            return actual <= self.expect, f"期望 <= {self.expect}，实际 {actual!r}"
        if op == "in":
            return actual in self.expect, f"{actual!r} 不在 {self.expect!r} 里"
        if op == "len_gte":

            return len(actual) >= self.expect, f"长度是 {len(actual)}，要求 >= {self.expect}"
        raise RunError(f"未知断言操作符：{op}")


def parse_assertions(raw: list[Any] | None) -> list[Assertion]:
    """三种写法：``"status==200"``、``"data.name!=null"``、``{"path": "data.id", "op": "exists"}``。

    前缀约定：``status`` 量响应码、``body`` 量整段文本，其余当作 JSON 路径。
    """
    out: list[Assertion] = []
    for item in raw or []:
        if isinstance(item, str):
            # 顺序要紧：先长后短，否则 ">=" 会被 ">" 抢走、">=200" 变成 "==200"
            for sep, op in ((">=", "ge"), ("<=", "le"), ("==", "eq"), ("!=", "ne"), (">", "gt"), ("<", "lt"), ("~", "regex")):
                if sep in item:
                    left, right = item.split(sep, 1)
                    name = left.strip()
                    value = right.strip()
                    if op in ("eq", "ne") and value.isdigit():
                        value = int(value)
                    elif op in ("gt", "lt", "ge", "le") and value.lstrip("-").isdigit():
                        value = int(value)
                    elif value == "null":
                        value = None
                    if name == "status":
                        out.append(Assertion(op=op, target="status", expect=value))
                    elif name == "body":
                        out.append(Assertion(op=op, target="body", expect=value))
                    else:
                        out.append(Assertion(op=op, target="json", path=name, expect=value))
                    break
            else:
                raise RunError(f"看不懂的断言写法：{item}（例：status==200、data.name!=null、body~token）")
        elif isinstance(item, Mapping):
            out.append(
                Assertion(
                    op=str(item.get("op", "exists")),
                    target=str(item.get("target", "json")),
                    path=item.get("path"),
                    expect=item.get("value"),
                )
            )
        else:
            raise RunError(f"断言必须是字符串或映射，收到 {type(item).__name__}")
    return out


# ---------------------------------------------------------------- 结果


@dataclass
class StepResult:
    action: str
    name: str
    ok: bool
    attempts: int = 1
    duration_ms: int = 0
    request: dict[str, Any] = field(default_factory=dict)
    response: dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def as_dict(self, *, mask_secrets: bool = True) -> dict[str, Any]:
        req = dict(self.request)
        if mask_secrets and req.get("headers"):
            req["headers"] = {
                k: (mask(v) if k.lower() in ("authorization", "token", "x-api-key") else v)
                for k, v in req["headers"].items()
            }
        return {
            "action": self.action,
            "name": self.name,
            "ok": self.ok,
            "attempts": self.attempts,
            "duration_ms": self.duration_ms,
            "request": req,
            "response": self.response,
            "error": self.error,
        }


@dataclass
class CaseResult:
    case_id: str
    name: str
    ok: bool
    attempts: int = 1
    duration_ms: int = 0
    steps: list[StepResult] = field(default_factory=list)
    error: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "name": self.name,
            "ok": self.ok,
            "attempts": self.attempts,
            "duration_ms": self.duration_ms,
            "steps": [s.as_dict() for s in self.steps],
            "error": self.error,
            "evidence": self.evidence,
        }


# ---------------------------------------------------------------- 关键字


Transport = Callable[[str, str, dict[str, str], Any, float], tuple[int, dict[str, str], bytes]]


def urllib_transport(method: str, url: str, headers: dict[str, str], body: Any, timeout: float) -> tuple[int, dict[str, str], bytes]:
    """标准库发送；4xx/5xx 不抛异常（要当数据看），只有网络层错误才抛。"""
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {**headers, "Content-Type": "application/json"}
    req = urllib.request.Request(url, data=data, method=method.upper(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()
    except urllib.error.URLError as exc:
        raise RunError(f"网络层失败：{method} {url} → {exc.reason}") from exc


class Executor:
    """一条用例 = 一串步骤 + 一组断言。步骤之间共享 ``Context``。

    ``retry`` 只对**传输层异常**生效（HTTP 5xx 之外、超时、连接重置），断言失败不重试——
    重试断言只会让一次失败变成三次失败，还把耗时翻倍。
    """

    def __init__(
        self,
        transport: Transport = urllib_transport,
        *,
        base_url: str = "",
        default_headers: Mapping[str, str] | None = None,
        default_timeout: float = 5.0,
        max_steps: int = 30,
    ) -> None:
        self.transport = transport
        self.base_url = base_url.rstrip("/")
        self.default_headers = dict(default_headers or {})
        self.default_timeout = default_timeout
        self.max_steps = max_steps

    def run_case(self, case: Mapping[str, Any], ctx: Context | None = None) -> CaseResult:
        started = time.perf_counter()
        ctx = ctx or Context()
        steps = list(case.get("steps") or [])
        if not steps:
            raise RunError(f"用例 {case.get('id')} 没有 steps")
        if len(steps) > self.max_steps:
            raise RunError(f"用例 {case.get('id')} 有 {len(steps)} 步，超过上限 {self.max_steps}")

        result = CaseResult(case_id=str(case.get("id", "")), name=str(case.get("name", "")), ok=True)
        soft: list[str] = []
        for index, step in enumerate(steps, 1):
            step = dict(step)
            # soft 可以写 true（这一步的断言都算软），也可以直接写成断言列表（只有列出来的算软）
            raw_soft = step.get("soft")
            if isinstance(raw_soft, (list, tuple)) and raw_soft:
                step["assert"] = list(step.get("assert") or []) + list(raw_soft)
                step["soft"] = True
            action = str(step.get("action", ""))
            name = str(step.get("name") or f"步骤{index}")
            retry = int(step.get("retry", 0))
            attempts = 0
            step_started = time.perf_counter()
            step_result = StepResult(action=action, name=name, ok=False)
            while True:
                attempts += 1
                try:
                    self._dispatch(action, step, ctx, step_result)
                    step_result.ok = True
                    break
                except RunError as exc:
                    step_result.error = str(exc)
                    # 变量没绑上是「环境/计划配错了」，不是「用例失败」：
                    # 继续跑后面的用例只会让同一个配置错误报 N 次，直接抛出去由上层按退出码 2 处理。
                    if isinstance(exc, RenderError):
                        raise
                    retriable = action == "http" and "网络层失败" in str(exc)
                    if attempts > retry or not retriable:
                        break
                    time.sleep(min(0.05 * attempts, 0.3))
            step_result.attempts = attempts
            step_result.duration_ms = int((time.perf_counter() - step_started) * 1000)
            result.steps.append(step_result)
            if not step_result.ok:
                if step.get("soft"):
                    soft.append(f"{name}: {step_result.error}")
                    continue
                result.ok = False
                result.error = f"{name} 失败：{step_result.error}"
                break
        result.attempts = max((s.attempts for s in result.steps), default=1)
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        if soft:
            result.ok = False
            result.evidence["soft_failures"] = soft
            result.error = result.error or f"{len(soft)} 个软断言未通过"
        return result

    # ---- 分发 ----

    def _dispatch(self, action: str, step: Mapping[str, Any], ctx: Context, out: StepResult) -> None:
        handler = getattr(self, f"kw_{action.replace('-', '_')}", None)
        if handler is None:
            raise RunError(f"未知关键字：{action}（可用：{', '.join(sorted(self.keywords()))}）")
        handler(step, ctx, out)

    @classmethod
    def keywords(cls) -> list[str]:
        return sorted(name[3:].replace("_", "-") for name in dir(cls) if name.startswith("kw_"))

    # ---- 内置关键字 ----

    def kw_http(self, step: Mapping[str, Any], ctx: Context, out: StepResult) -> None:
        method = str(render(step.get("method", "GET"), ctx)).upper()
        url = str(render(step.get("url", ""), ctx))
        if not url.startswith(("http://", "https://")):
            url = f"{self.base_url}{url if url.startswith('/') else '/' + url}"
        headers = {**self.default_headers, **{k: str(v) for k, v in (render(step.get("headers") or {}, ctx)).items()}}
        body = render(step.get("body"), ctx) if "body" in step else None
        timeout = float(step.get("timeout", self.default_timeout))
        out.request = {"method": method, "url": url, "headers": headers, "body": body, "timeout": timeout}
        status, resp_headers, raw = self.transport(method, url, headers, body, timeout)
        text = raw.decode("utf-8", errors="replace")
        try:
            parsed: Any = json.loads(text) if text else None
        except json.JSONDecodeError:
            parsed = None
        out.response = {"status": status, "headers": {k.lower(): v for k, v in resp_headers.items()}, "body": parsed, "text": text[:500]}
        ctx.put("__last_status", status)
        ctx.put("__last_body", parsed)
        ctx.put("__last_text", text)
        assertions = parse_assertions(step.get("assert"))
        for item in assertions:
            ok, detail = item.check(status, text if item.target == "body" else parsed)
            if not ok:
                where = "status" if item.target == "status" else (item.path or "body")
                raise RunError(f"断言失败 {item.op} {where}：{detail}")
        if not assertions and status >= 500:
            raise RunError(f"服务端错误：HTTP {status}")

    def kw_status(self, step: Mapping[str, Any], ctx: Context, out: StepResult) -> None:
        expect = int(render(step.get("expect", 200), ctx))
        actual = ctx.get("__last_status")
        if actual != expect:
            raise RunError(f"状态码期望 {expect}，实际 {actual}")

    def kw_json(self, step: Mapping[str, Any], ctx: Context, out: StepResult) -> None:
        body = ctx.get("__last_body")
        for item in parse_assertions(step.get("expect")):
            ok, detail = item.check(ctx.get("__last_status"), body)
            if not ok:
                raise RunError(f"JSON 断言失败 {item.path}：{detail}")

    def kw_extract(self, step: Mapping[str, Any], ctx: Context, out: StepResult) -> None:
        body = ctx.get("__last_body")
        mapping = step.get("save") or {}
        if not mapping:
            raise RunError("extract 关键字缺少 save（例：save: {token: data.token}）")
        for key, path in mapping.items():
            ctx.put(str(key), pick(body, str(render(path, ctx))), str(step.get("scope", "case")))

    def kw_sleep(self, step: Mapping[str, Any], ctx: Context, out: StepResult) -> None:
        seconds = float(render(step.get("seconds", 0.05), ctx))
        time.sleep(max(0.0, min(seconds, 5.0)))

    def kw_echo(self, step: Mapping[str, Any], ctx: Context, out: StepResult) -> None:
        out.response = {"echo": render(step.get("value"), ctx)}


def save_result(store, execution_id: str, result: CaseResult) -> str:
    """结果落库：evidence 存脱敏后的请求/响应，报告和回放都靠它。"""
    payload = result.as_dict()
    with store.tx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO results"
            " (id, execution_id, case_id, name, ok, attempts, duration_ms, steps_json, evidence_json, error)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                f"{execution_id}-{result.case_id}",
                execution_id,
                result.case_id,
                result.name,
                1 if result.ok else 0,
                result.attempts,
                result.duration_ms,
                json.dumps([s.as_dict() for s in result.steps], ensure_ascii=False),
                json.dumps(payload["evidence"], ensure_ascii=False),
                result.error,
            ),
        )
    return f"{execution_id}-{result.case_id}"
