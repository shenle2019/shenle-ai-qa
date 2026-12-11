# -*- coding: utf-8 -*-
"""ch46 课后演示脚本（纯标准库）：把笔记里讲的四件事变成可复现的输出。

    python labs/ch46-toolchain/ch46_extras.py            # 三段全跑
    python labs/ch46-toolchain/ch46_extras.py --section structure
    python labs/ch46-toolchain/ch46_extras.py --section priority
    python labs/ch46-toolchain/ch46_extras.py --section fail401

三段分别对应笔记里的三处结论：

1. structure：计划 → 编排 → 用例/动态函数/环境变量，五类目录是怎么串起来的；
2. priority：变量优先级 池 > task.input_datas > case.input_datas > env，用真 runner 的
   ``--dry-run`` 打印渲染后的 URL 来证；
3. fail401：起一个只回 401 的替身登录服务，让真 runner 跑一遍，贴真实的 ``error`` 文本、
   退出码，并确认第三条任务没有执行。

脚本本身只用标准库；它不 import ch46_runner，而是用 ``sys.executable`` 起子进程跑
真 runner（RUNNER），所以看到的是 runner 的真实行为，不是本脚本复刻的假象。
所有临时项目都建在系统临时目录，跑完即删，不往仓库里写东西。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNER = HERE / "ch46_runner.py"
PROJECT = HERE / "examples" / "project_data"
PLAN = "plan-api-demo"

PLAN_DIR = "AI-自动化测试计划"
FLOW_DIR = "AI-自动化测试编排"
CASE_DIR = "AI-自动化测试用例"
FUNC_DIR = "AI-动态函数管理"
ENV_DIR = "AI-环境变量"

TASK_HEAD = re.compile(r"^\s*-\s+title:\s*(.+?)\s*$")
KV = re.compile(r"^\s*(?:-\s+)?([A-Za-z_]+):\s*(.*?)\s*$")


# ---------------------------------------------------------------- 小工具


def say(title: str) -> None:
    print()
    print(f"== {title} ==")


def rel(path: Path) -> str:
    """相对仓库根显示，输出短一点。"""
    try:
        return str(path.resolve().relative_to(HERE.parent.parent))
    except ValueError:
        return str(path)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def scalar(text: str, key: str) -> str:
    """取第一处 ``key: value`` 的值；只为演示，不做完整 YAML 解析。"""
    for line in text.splitlines():
        m = KV.match(line)
        if m and m.group(1) == key:
            return m.group(2).strip().strip('"').strip("'")
    return ""


def run_runner(project: Path, *extra: str) -> subprocess.CompletedProcess:
    """用当前解释器跑真 runner，返回带 stdout/stderr 的完成结果。"""
    cmd = [sys.executable, str(RUNNER), "--project", str(project), "--plan", PLAN, *extra]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"},
    )


def case_path(project: Path, case_id: str) -> Path | None:
    """按 case_id 找用例文件（和 runner 的匹配方式一致：不看文件名）。"""
    for path in sorted((project / CASE_DIR / "api").rglob("*.yaml")):
        if scalar(read(path), "case_id") == case_id:
            return path
    return None


def function_path(project: Path, code: str) -> tuple[Path | None, dict]:
    """按 META 头里的 function_code 找动态函数。"""
    for path in sorted((project / FUNC_DIR).rglob("*.py")):
        first = read(path).splitlines()[:1]
        if not first or "AIQE_DYNAMIC_FUNCTION_META" not in first[0]:
            continue
        meta = json.loads(first[0].split("AIQE_DYNAMIC_FUNCTION_META", 1)[1])
        if str(meta.get("function_code")) == code:
            return path, meta
    return None, {}


# ---------------------------------------------------------------- 1. 目录链路


def section_structure() -> None:
    say("1/3 五类目录怎么串起来")
    print(f"项目根：{rel(PROJECT)}")

    plan_dir = PROJECT / PLAN_DIR / PLAN
    meta = read(plan_dir / "meta.yaml")
    env_key = scalar(meta, "environmentKey")
    flow_file = scalar(meta, "sourceFlowFile")
    print(f"[计划]   {rel(plan_dir / 'meta.yaml')}")
    print(f"         environmentKey={env_key}  sourceFlowFile={flow_file}")
    print("         （计划只声明「用什么环境、跑哪些编排」，不写用例细节）")

    flow = read(PROJECT / FLOW_DIR / flow_file)
    name = scalar(flow, "name")
    print(f"[编排]   {rel(PROJECT / FLOW_DIR / flow_file)}")
    print(f"         case_flow={name}，任务按顺序执行：")
    task: dict[str, str] = {}
    for line in flow.splitlines():
        m = TASK_HEAD.match(line)
        if m:
            task = {"title": m.group(1), "type": "", "source_id": ""}
            continue
        m = KV.match(line)
        if m and m.group(1) in {"type", "source_id"} and task:
            task[m.group(1)] = m.group(2).strip().strip('"')
            if task["type"] and task["source_id"]:
                _print_task(PROJECT, task)

    print(f"[用例]   {rel(PROJECT / CASE_DIR)}/api/ 下按 case_id 匹配，文件名不参与匹配")
    print(f"[函数]   {rel(PROJECT / FUNC_DIR)}/ 下按首行 META 的 function_code 匹配，enabled=false 会被拒绝")
    env = read(PROJECT / ENV_DIR / env_key / "env_var.yaml")
    keys = [k for k in (KV.match(line) for line in env.splitlines()) if k]
    print(f"[环境]   {rel(PROJECT / ENV_DIR / env_key / 'env_var.yaml')}  keys={','.join(m.group(1) for m in keys)}")
    print("         （这 5 个目录名是 runner 里的常量，不是约定俗成）")


def _print_task(project: Path, task: dict[str, str]) -> None:
    label = f"  -> {task['title']}  [{task['type']}]"
    if task["type"] == "api":
        path = case_path(project, task["source_id"])
        where = rel(path) if path else "（找不到）"
        label += f"  {where}"
    else:
        path, meta = function_path(project, task["source_id"])
        where = rel(path) if path else "（找不到）"
        flag = "enabled=true" if meta.get("enabled", True) else "enabled=false"
        label += f"  {where}  function_code={meta.get('function_code')} {flag}"
    print(label)


# ---------------------------------------------------------------- 2. 变量优先级

META_TPL = """\
plan_id: p
environmentKey: 演示
executionStrategy: serial
flows:
  - sourceFlowFile: f.yaml
"""

FLOW_TPL = """\
case_flows:
  - name: 优先级
    tasks:
{tasks}"""

FUNC_TASK = """\
      - title: 造池变量
        type: dynamic-function
        source_id: put_probe
"""

API_TASK = """\
      - title: 读变量
        type: api
        source_id: c1
{inputs}"""

CASE_TPL = """\
case_id: c1
case_name: 读变量
case_content:
  request:
    url: "{{{{probe}}}}"
    method: GET
input_datas:
{inputs}expected:
  - status: 200
"""

FUNC_TPL = """\
# AIQE_DYNAMIC_FUNCTION_META {"function_code": "put_probe", "function_type": "通用工具", "function_name": "往池里放 probe", "enabled": true, "params": [], "outputs": [{"key": "probe", "name": "probe"}]}
def execute(**_: object) -> dict:
    return {"probe": "pool-value"}
"""


def build_priority_project(root: Path, *, with_func: bool, task_input: bool, case_input: bool) -> Path:
    """按开关造一个最小项目：四个来源同时给 probe 赋值，看谁说话算数。"""
    project = root / "proj"
    plan_dir = project / PLAN_DIR / "p"
    plan_dir.mkdir(parents=True)
    (plan_dir / "meta.yaml").write_text(META_TPL, encoding="utf-8")

    tasks = FUNC_TASK if with_func else ""
    tasks += API_TASK.format(
        inputs=(
            "        input_datas:\n"
            "          - name: probe\n"
            "            value: task-value\n"
        )
        if task_input
        else ""
    )
    (project / FLOW_DIR).mkdir(parents=True)
    (project / FLOW_DIR / "f.yaml").write_text(FLOW_TPL.format(tasks=tasks), encoding="utf-8")

    case_dir = project / CASE_DIR / "api"
    case_dir.mkdir(parents=True)
    (case_dir / "c1.yaml").write_text(
        CASE_TPL.format(
            inputs=(
                "  - name: probe\n"
                "    value: case-value\n"
            )
            if case_input
            else ""
        ),
        encoding="utf-8",
    )

    func_dir = project / FUNC_DIR
    func_dir.mkdir(parents=True)
    if with_func:
        (func_dir / "put_probe.py").write_text(FUNC_TPL, encoding="utf-8")

    env_dir = project / ENV_DIR / "演示"
    env_dir.mkdir(parents=True)
    (env_dir / "env_var.yaml").write_text("probe: env-value\n", encoding="utf-8")
    return project


def section_priority() -> None:
    say("2/3 变量优先级：池 > task.input_datas > case.input_datas > env")
    scenarios = [
        ("四层都给值（池里有前一步的产出）", True, True, True, "pool-value"),
        ("没有池变量，task 与 case/env 都给", False, True, True, "task-value"),
        ("task 不再注入，case 与 env 都给", False, False, True, "case-value"),
        ("只留 env", False, False, False, "env-value"),
    ]
    failures = 0
    with tempfile.TemporaryDirectory(prefix="ch46-priority-") as tmp:
        for index, (label, with_func, task_input, case_input, expected) in enumerate(scenarios, 1):
            project = build_priority_project(
                Path(tmp) / str(index), with_func=with_func, task_input=task_input, case_input=case_input
            )
            done = run_runner(project, "--dry-run")
            line = next((ln for ln in done.stdout.splitlines() if ln.startswith("[DRY]")), "")
            got = line.rsplit(" ", 1)[-1] if line else f"<无 DRY 行，退出码 {done.returncode}>"
            ok = got == expected
            failures += 0 if ok else 1
            print(f"[{'OK ' if ok else 'BAD'}] {label}")
            print(f"      {line or done.stderr.strip()}  => {got}（期望 {expected}）")
    print()
    print("结论：同一层里 task 的值会覆盖 case，case 会覆盖 env；但前一步写进池的同名变量最大。")
    print("      这也是「用例里写 stale-token 也不影响真 token」的原因。")
    if failures:
        raise SystemExit(f"变量优先级演示有 {failures} 个场景不符合预期")


# ---------------------------------------------------------------- 3. 401 演练


class Always401(BaseHTTPRequestHandler):
    """替身登录服务：任何 POST 都回 401，模拟「登录接口挂了/凭证过期」。"""

    def log_message(self, fmt: str, *args: object) -> None:  # 静音
        return

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        body = json.dumps({"code": 401, "message": "token 已过期"}, ensure_ascii=False).encode("utf-8")
        self.send_response(401)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def section_fail401() -> None:
    say("3/3 失败演练：让登录接口回 401，看 runner 怎么收场")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Always401)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    print(f"替身登录服务：http://127.0.0.1:{port}（只回 401，不碰 8765 上的真演示服务）")

    with tempfile.TemporaryDirectory(prefix="ch46-401-") as tmp:
        project = Path(tmp) / "proj"
        shutil.copytree(PROJECT, project, ignore=shutil.ignore_patterns("result-*.yaml"))
        env_file = project / ENV_DIR / "示例-测试" / "env_var.yaml"
        text = read(env_file)
        text = re.sub(r"(?m)^api_project_url:.*$", f"api_project_url: http://127.0.0.1:{port}", text)
        env_file.write_text(text, encoding="utf-8")
        print(f"把临时副本的 api_project_url 指到替身服务：{rel(env_file)}")

        done = run_runner(project)
        print()
        print("--- runner 真实输出 ---")
        print(done.stdout.rstrip())
        print("--- stderr ---")
        print(done.stderr.rstrip() or "（空）")
        print(f"退出码：{done.returncode}（1 = 有用例失败）")

        reports = sorted((project / PLAN_DIR / PLAN).glob("result-*.yaml"))
        if not reports:
            raise SystemExit("没有生成报告，演练无效")
        report = read(reports[-1])
        error_lines = [ln.strip() for ln in report.splitlines() if ln.strip().startswith("error:")]
        print()
        print(f"报告：{reports[-1].name}")
        print(f"报告里的任务数：{report.count('- title:')}（应为 2：第三条不该执行）")
        for line in error_lines:
            print(f"报告 error：{line}")

        checks = [
            (done.returncode == 1, "退出码应为 1"),
            ("expected status 200, got 401" in done.stdout, "stdout 里应有真实断言错误"),
            (report.count("- title:") == 2, "失败即中止：只应留下两条任务"),
            ("结论：fail" in done.stdout, "结论应为 fail"),
        ]
        print()
        for ok, why in checks:
            print(f"[{'OK ' if ok else 'BAD'}] {why}")
        bad = [why for ok, why in checks if not ok]
        if bad:
            raise SystemExit("失败演练不符合预期：" + "；".join(bad))

    server.shutdown()
    thread.join(timeout=2)


# ---------------------------------------------------------------- 入口


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ch46 演示：目录链路、变量优先级、401 失败演练")
    parser.add_argument(
        "--section",
        choices=("all", "structure", "priority", "fail401"),
        default="all",
        help="只跑其中一段（默认 all）",
    )
    args = parser.parse_args(argv)

    chosen = {
        "structure": section_structure,
        "priority": section_priority,
        "fail401": section_fail401,
    }
    names = list(chosen) if args.section == "all" else [args.section]
    for name in names:
        chosen[name]()
    print()
    print("三段演示结束：目录能对上、优先级能证、失败能收场。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
