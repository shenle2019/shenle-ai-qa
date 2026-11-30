# -*- coding: utf-8 -*-
"""AIQE 测试计划执行器（ch46 的最小可用实现）。

它不是「一整套 agent」：真正跑用例的是这个模块，agent 只是读 ``SKILL.md``
这份规约、按同样的步骤调它。实现范围见 ``--help``：api 与 dynamic-function
两类任务做完整；web/app 交给 shenle-web-cli / shenle-android-cli，不在本进程里跑。

用法::

    python labs/ch46-toolchain/ch46_runner.py --project <项目根> --plan <plan_id>
    python labs/ch46-toolchain/ch46_runner.py --project <项目根> --plan <plan_id> --dry-run

退出码：0 全通过 / 1 有用例失败 / 2 计划或配置本身有问题。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import traceback
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import yaml

PLAN_DIR = "AI-自动化测试计划"
FLOW_DIR = "AI-自动化测试编排"
CASE_DIR = "AI-自动化测试用例"
FUNC_DIR = "AI-动态函数管理"
ENV_DIR = "AI-环境变量"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_CONFIG = 2

SUPPORTED_TYPES = ("api", "dynamic-function")
DEFERRED_TYPES = ("web", "app")


class RunnerError(Exception):
    """计划/配置层面的错误：退出码 2。"""


class TaskError(Exception):
    """单条任务执行失败：整份 plan 记 fail，退出码 1。"""


# ---------------------------------------------------------------- 变量与渲染


@dataclass
class VarPool:
    """变量池：任务之间传值就靠它。"""

    values: dict[str, Any] = field(default_factory=dict)

    def put(self, name: str, value: Any) -> None:
        self.values[str(name)] = value

    def get(self, name: str) -> Any:
        return self.values[name]

    def __contains__(self, name: object) -> bool:
        return str(name) in self.values


def _pairs_to_dict(items: Any) -> dict[str, Any]:
    """把 ``[{name: ..., value: ...}]`` 这种列表转成 dict。"""
    result: dict[str, Any] = {}
    if not items:
        return result
    if isinstance(items, dict):
        return dict(items)
    for item in items:
        if not isinstance(item, dict) or "name" not in item:
            raise RunnerError(f"input_datas/output_datas 的每一项都要有 name：{item!r}")
        result[str(item["name"])] = item.get("value")
    return result


def render(text: Any, resolve: Callable[[str], Any]) -> Any:
    """把字符串里的 ``{{name}}`` 换成真值。

    整个字符串就是一个占位符时返回原值（数字还是数字），否则按字符串拼接。
    """
    if not isinstance(text, str) or "{{" not in text:
        return text

    stripped = text.strip()
    if stripped.startswith("{{") and stripped.endswith("}}") and stripped.count("{{") == 1:
        return resolve(stripped[2:-2].strip())

    out = text
    cursor = 0
    while True:
        start = out.find("{{", cursor)
        if start == -1:
            return out
        end = out.find("}}", start)
        if end == -1:
            raise RunnerError(f"占位符没有闭合：{text!r}")
        name = out[start + 2 : end].strip()
        out = out[:start] + str(resolve(name)) + out[end + 2 :]
        cursor = start


def render_tree(node: Any, resolve: Callable[[str], Any]) -> Any:
    """递归渲染 dict / list / str。"""
    if isinstance(node, dict):
        return {k: render_tree(v, resolve) for k, v in node.items()}
    if isinstance(node, list):
        return [render_tree(v, resolve) for v in node]
    return render(node, resolve)


def pick_json(source: Any, path: str) -> Any:
    """极简 JSONPath：支持 ``$.a.b`` 与 ``$.a[0].b``。"""
    if not path:
        raise RunnerError("JSONPath 不能为空")
    expr = path.strip()
    if expr.startswith("$"):
        expr = expr[1:]
    if expr.startswith("."):
        expr = expr[1:]
    current = source
    for raw in [p for p in expr.replace("[", ".").replace("]", "").split(".") if p != ""]:
        if isinstance(current, list):
            try:
                current = current[int(raw)]
                continue
            except (ValueError, IndexError) as exc:
                raise RunnerError(f"JSONPath {path} 在列表上取不到 {raw!r}") from exc
        if not isinstance(current, dict) or raw not in current:
            raise RunnerError(f"JSONPath {path} 取不到字段 {raw!r}")
        current = current[raw]
    return current


# ---------------------------------------------------------------- 数据加载


def load_yaml(path: Path) -> Any:
    if not path.exists():
        raise RunnerError(f"找不到文件：{path}")
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise RunnerError(f"YAML 解析失败：{path}：{exc}") from exc


def find_plan(project: Path, plan_id: str) -> Path:
    plan = project / PLAN_DIR / plan_id
    if not plan.is_dir():
        raise RunnerError(f"没有这个计划目录：{plan}")
    return plan


def load_env(project: Path, environment_key: str) -> dict[str, Any]:
    path = project / ENV_DIR / environment_key / "env_var.yaml"
    data = load_yaml(path)
    if not isinstance(data, dict):
        raise RunnerError(f"环境变量文件必须是映射：{path}")
    return {str(k): v for k, v in data.items()}


def find_case(project: Path, case_type: str, source_id: str) -> dict[str, Any]:
    """按 case_id 在 ``AI-自动化测试用例/<type>/`` 里找用例。"""
    root = project / CASE_DIR / case_type
    if not root.is_dir():
        raise RunnerError(f"没有用例目录：{root}")
    for path in sorted(root.rglob("*.yaml")) + sorted(root.rglob("*.yml")):
        data = load_yaml(path)
        if isinstance(data, dict) and str(data.get("case_id")) == str(source_id):
            data["__path__"] = str(path)
            return data
    raise RunnerError(f"用例 {source_id} 不在 {root} 下（按 case_id 匹配）")


def load_dynamic_function(project: Path, source_id: str) -> tuple[dict[str, Any], Callable[..., dict]]:
    """按 META 头里的 function_code 找动态函数，返回 (meta, execute)。"""
    root = project / FUNC_DIR
    if not root.is_dir():
        raise RunnerError(f"没有动态函数目录：{root}")
    for path in sorted(root.rglob("*.py")):
        first = path.read_text(encoding="utf-8").splitlines()[:1]
        if not first or "AIQE_DYNAMIC_FUNCTION_META" not in first[0]:
            continue
        meta = json.loads(first[0].split("AIQE_DYNAMIC_FUNCTION_META", 1)[1].strip())
        if str(meta.get("function_code")) != str(source_id):
            continue
        if meta.get("enabled") is False:
            raise TaskError(f"动态函数 {source_id} 的 enabled 为 false，本任务跳过")
        spec = importlib.util.spec_from_file_location(f"aiqe_fn_{source_id}", path)
        if spec is None or spec.loader is None:
            raise RunnerError(f"加载不了动态函数：{path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        execute = getattr(module, "execute", None)
        if not callable(execute):
            raise RunnerError(f"动态函数 {source_id} 没有 execute(**kwargs)：{path}")
        return meta, execute
    raise RunnerError(f"找不到 function_code == {source_id} 的动态函数（在 {root} 下）")


# ---------------------------------------------------------------- HTTP 客户端


def urllib_client(method: str, url: str, headers: dict[str, str], body: Any, timeout: float = 10.0):
    """默认的 HTTP 客户端：返回 (status, json_or_None, text)。"""
    payload = None
    headers = dict(headers or {})
    if body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=payload, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", errors="replace")
            status = response.status
    except urllib.error.HTTPError as exc:  # 4xx/5xx 也是「有响应」，交给断言判断
        text = exc.read().decode("utf-8", errors="replace")
        status = exc.code
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = None
    return status, parsed, text


# ---------------------------------------------------------------- 执行


@dataclass
class TaskResult:
    title: str
    type: str
    status: str
    duration_ms: int
    error: str = ""
    response_excerpt: Any = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "title": self.title,
            "type": self.type,
            "status": self.status,
            "duration_ms": self.duration_ms,
        }
        if self.error:
            data["error"] = self.error
        if self.response_excerpt is not None:
            data["response_excerpt"] = self.response_excerpt
        return data


@dataclass
class FlowResult:
    source_flow_file: str
    case_flow: str
    status: str
    tasks: list[TaskResult] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "sourceFlowFile": self.source_flow_file,
            "case_flow": self.case_flow,
            "status": self.status,
            "tasks": [t.as_dict() for t in self.tasks],
        }


class Runner:
    def __init__(self, project: Path, client: Callable[..., tuple] | None = None, dry_run: bool = False):
        self.project = Path(project).resolve()
        self.client = client or urllib_client
        self.dry_run = dry_run

    # -- 变量解析：池 > task 注入 > case 默认 > 环境变量

    def resolve_factory(
        self,
        pool: VarPool,
        task_inputs: dict[str, Any],
        case_inputs: dict[str, Any],
        env: dict[str, Any],
    ) -> Callable[[str], Any]:
        def resolve(name: str) -> Any:
            if name in pool:
                return pool.get(name)
            if name in task_inputs:
                value = task_inputs[name]
                return self._resolve_value(value, pool, task_inputs, case_inputs, env, seen={name})
            if name in case_inputs:
                value = case_inputs[name]
                return self._resolve_value(value, pool, task_inputs, case_inputs, env, seen={name})
            if name in env:
                return env[name]
            raise RunnerError(f"变量未绑定：{{{{{name}}}}}（变量池/用例/env 都没有）")

        return resolve

    def _resolve_value(
        self,
        value: Any,
        pool: VarPool,
        task_inputs: dict[str, Any],
        case_inputs: dict[str, Any],
        env: dict[str, Any],
        seen: set[str],
    ) -> Any:
        if not isinstance(value, str) or "{{" not in value:
            return value
        resolve = self.resolve_factory(pool, {k: v for k, v in task_inputs.items() if k not in seen}, case_inputs, env)
        return render(value, resolve)

    # -- 主流程

    def run(self, plan_id: str) -> dict[str, Any]:
        plan_dir = find_plan(self.project, plan_id)
        meta = load_yaml(plan_dir / "meta.yaml")
        if not isinstance(meta, dict):
            raise RunnerError(f"meta.yaml 必须是映射：{plan_dir / 'meta.yaml'}")
        env_key = meta.get("environmentKey")
        if not env_key:
            raise RunnerError("meta.yaml 缺少 environmentKey")
        strategy = str(meta.get("executionStrategy") or "serial")
        if strategy != "serial":
            raise RunnerError(f"暂不支持 executionStrategy={strategy}（本实现只有 serial）")
        env = load_env(self.project, str(env_key))
        flows = meta.get("flows") or []
        if not flows:
            raise RunnerError("meta.yaml 的 flows 是空的")

        pool = VarPool()
        started = datetime.now().isoformat(timespec="seconds")
        flow_results: list[FlowResult] = []
        status = "pass"

        for flow_item in flows:
            source_file = str(flow_item.get("sourceFlowFile") or "")
            flow_data = load_yaml(self.project / FLOW_DIR / source_file)
            case_flows = (flow_data or {}).get("case_flows") or []
            for case_flow in case_flows:
                name = str(case_flow.get("name") or source_file)
                result = FlowResult(source_flow_file=source_file, case_flow=name, status="pass")
                tasks = case_flow.get("tasks") or []
                for task in tasks:
                    try:
                        result.tasks.append(self._run_task(task, pool, env))
                    except (TaskError, RunnerError) as exc:
                        result.tasks.append(
                            TaskResult(
                                title=str(task.get("title") or "?"),
                                type=str(task.get("type") or "?"),
                                status="fail",
                                duration_ms=0,
                                error=str(exc),
                            )
                        )
                        result.status = "fail"
                        status = "fail"
                        break  # serial：一条失败就停下后续 task
                    except Exception as exc:  # noqa: BLE001 - 兜底留栈
                        # 未预期异常也要落进报告，否则报告会说「全绿」
                        result.tasks.append(
                            TaskResult(
                                title=str(task.get("title") or "?"),
                                type=str(task.get("type") or "?"),
                                status="fail",
                                duration_ms=0,
                                error=f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}",
                            )
                        )
                        result.status = "fail"
                        status = "fail"
                        break
                flow_results.append(result)
                if status == "fail" and strategy == "serial":
                    break
            if status == "fail" and strategy == "serial":
                break

        finished = datetime.now().isoformat(timespec="seconds")
        report = {
            "plan_id": plan_id,
            "started_at": started,
            "finished_at": finished,
            "status": status,
            "environment": str(env_key),
            "variables": dict(pool.values),
            "flows": [f.as_dict() for f in flow_results],
        }
        if not self.dry_run:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            out = plan_dir / f"result-{stamp}.yaml"
            out.write_text(yaml.safe_dump(report, allow_unicode=True, sort_keys=False), encoding="utf-8")
            report["report_path"] = str(out)
        return report

    def _run_task(self, task: dict[str, Any], pool: VarPool, env: dict[str, Any]) -> TaskResult:
        title = str(task.get("title") or "?")
        task_type = str(task.get("type") or "")
        source_id = str(task.get("source_id") or "")
        started = time.monotonic()

        if task_type not in SUPPORTED_TYPES + DEFERRED_TYPES:
            raise RunnerError(f"未知任务类型 {task_type!r}，只认 {SUPPORTED_TYPES + DEFERRED_TYPES}")
        if task_type in DEFERRED_TYPES:
            raise RunnerError(
                f"type={task_type} 不在本进程里跑：本最小实现只做 api 与 dynamic-function，"
                f"{task_type} 请交给 shenle-web-cli / shenle-android-cli"
            )

        task_inputs = _pairs_to_dict(task.get("input_datas"))
        output_specs = task.get("output_datas") or []

        if task_type == "dynamic-function":
            meta, execute = load_dynamic_function(self.project, source_id)
            outputs_meta = {str(o["key"]): str(o["name"]) for o in meta.get("outputs") or []}
            resolve = self.resolve_factory(pool, task_inputs, {}, env)
            kwargs = {k: render_tree(v, resolve) for k, v in task_inputs.items()}
            produced = execute(**kwargs) or {}
            for key, var_name in outputs_meta.items():
                if key in produced:
                    pool.put(var_name, produced[key])
            return TaskResult(title, task_type, "pass", int((time.monotonic() - started) * 1000))

        # api
        case = find_case(self.project, "api", source_id)
        case_inputs = _pairs_to_dict(case.get("input_datas"))
        resolve = self.resolve_factory(pool, task_inputs, case_inputs, env)
        request = render_tree((case.get("case_content") or {}).get("request") or {}, resolve)
        if not request.get("url"):
            raise RunnerError(f"用例 {source_id} 的 request.url 是空的")

        if self.dry_run:
            print(f"[DRY] {title} -> {request.get('method', 'GET')} {request['url']}")
            return TaskResult(title, task_type, "pass", int((time.monotonic() - started) * 1000))

        status_code, parsed, text = self.client(
            str(request.get("method") or "GET"),
            str(request["url"]),
            dict(request.get("headers") or {}),
            request.get("body"),
        )
        for check in case.get("expected") or []:
            self._assert(check, status_code, parsed, source_id)
        for spec in output_specs:
            name = str(spec.get("name") or "")
            expr = str(spec.get("value") or "")
            value = pick_json(parsed, expr) if expr.startswith("$") else render(expr, resolve)
            pool.put(name, value)
        return TaskResult(
            title,
            task_type,
            "pass",
            int((time.monotonic() - started) * 1000),
            response_excerpt=(text or "")[:200],
        )

    def _assert(self, check: dict[str, Any], status_code: int, parsed: Any, source_id: str) -> None:
        if "status" in check:
            expected = int(check["status"])
            if status_code != expected:
                raise TaskError(f"用例 {source_id}：expected status {expected}, got {status_code}")
        if "json_path" in check:
            value = pick_json(parsed, str(check["json_path"]))
            if "equals" in check and value != check["equals"]:
                raise TaskError(f"用例 {source_id}：{check['json_path']} 期望 {check['equals']!r}，实际 {value!r}")
            if check.get("non_empty") and not value:
                raise TaskError(f"用例 {source_id}：{check['json_path']} 是空的")


# ---------------------------------------------------------------- CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ch46_runner.py",
        description="按 AIQE 规约执行一份测试计划（最小实现：api + dynamic-function）。",
        epilog=(
            "实现范围：读 meta.yaml → 串行跑 flows → 按 type 分发；变量优先级 "
            "池 > task.input_datas > case.input_datas > env；output_datas 写回池；"
            "一条失败即中止；报告写到 AI-自动化测试计划/<plan>/result-<时间>.yaml。"
            "web/app 两类不在本进程跑，交给 shenle-web-cli / shenle-android-cli。"
        ),
    )
    parser.add_argument("--project", required=True, help="项目根目录（含 5 个 AI-自动化测试* 目录）")
    parser.add_argument("--plan", required=True, help="计划目录名，如 plan-api-demo")
    parser.add_argument("--dry-run", action="store_true", help="只渲染请求，不发网络、不写报告")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = Runner(Path(args.project), dry_run=args.dry_run).run(args.plan)
    except RunnerError as exc:
        print(f"[CONFIG] {exc}", file=sys.stderr)
        return EXIT_CONFIG
    for flow in report["flows"]:
        print(f"[flow] {flow['case_flow']} -> {flow['status']}")
        for task in flow["tasks"]:
            mark = "PASS" if task["status"] == "pass" else "FAIL"
            print(f"  [{mark}] {task['title']} ({task['duration_ms']}ms)")
            if task.get("error"):
                print(f"         {task['error'].splitlines()[0]}")
    print(f"结论：{report['status']}")
    if report.get("report_path"):
        print(f"报告：{report['report_path']}")
    return EXIT_OK if report["status"] == "pass" else EXIT_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
