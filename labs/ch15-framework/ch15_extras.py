"""第 15 章补充示例：把「框架收口」拆成四件能被观测的事。

四个演示各回答一个问题：

1. ``demo_config``：同一份代码，凭什么只改一个来源就换环境；
2. ``demo_collect``：pytest 数出来的用例数，是从哪儿数出来的；
3. ``demo_run``：一次真跑，stdout / junitxml / 退出码三份证据怎么对上；
4. ``demo_exit_codes``：0 / 1 / 2 分别意味着什么，以及 1 和 2 为什么会撞车。

只用标准库；pytest 一律走 subprocess，避免把测试框架拖进本文件的导入链。
运行：``.\.venv\Scripts\python.exe labs\ch15-framework\ch15_extras.py``
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable

# 本框架对外承诺的退出码。它和 pytest 自己的 2 不是一回事，见 demo_exit_codes。
EXIT_MEANING = {
    0: "全部用例通过",
    1: "有用例失败（断言失败，或用例里抛了异常）",
    2: "配置/环境装配失败，用例根本没跑起来",
}

COUNT = re.compile(r"(\d+) (passed|failed|errors?|skipped)")


def _utf8_when_piped() -> None:
    """被重定向到管道时按 UTF-8 输出；真控制台保持系统编码，避免 cp936 下乱码。"""
    if sys.stdout.isatty():
        return
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _env(**extra: str) -> dict[str, str]:
    """子进程统一 UTF-8 输出，避免 Windows 控制台代码页把中文打成乱码。"""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env.update(extra)
    return env


def _run(args: list[str], cwd: Path = HERE):
    proc = subprocess.run(args, cwd=str(cwd), capture_output=True, env=_env())
    return proc, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")


def _pytest(*args: str, cwd: Path = HERE):
    # -p no:cacheprovider：临时目录不留 .pytest_cache，重复跑也不污染结果
    return _run([PY, "-m", "pytest", *args, "-p", "no:cacheprovider"], cwd=cwd)


def _tail(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _error_line(text: str) -> str:
    """用法错误时 pytest 会先打用法、再打 rootdir，取真正那行 error。"""
    for line in reversed([ln.strip() for ln in text.splitlines() if ln.strip()]):
        if "error:" in line.lower():
            return line
    return _tail(text)


def demo_config() -> None:
    """配置加载：命令行 > 环境变量 > 默认，三层的实际取值。"""
    print("[1/4] 配置加载：三个来源，谁覆盖谁")
    from fw_config import load

    saved = {key: os.environ.get(key) for key in ("TEST_ENV", "TEST_BASE_URL")}
    rows = []
    try:
        os.environ.pop("TEST_ENV", None)
        os.environ.pop("TEST_BASE_URL", None)
        rows.append(("默认（什么都不给）", load()))
        rows.append(("--env staging（命令行）", load("staging")))

        os.environ["TEST_ENV"] = "ci"
        rows.append(("TEST_ENV=ci（环境变量）", load()))

        os.environ["TEST_BASE_URL"] = "http://127.0.0.1:9999"
        rows.append(("再叠 TEST_BASE_URL=…:9999", load("staging")))

        os.environ.pop("TEST_BASE_URL", None)
        os.environ["TEST_ENV"] = ""
        rows.append(('TEST_ENV=""（空串）', load()))
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    print(f"  {'输入':<28}{'name':<10}{'base_url':<30}{'timeout':<9}retries")
    for label, cfg in rows:
        print(f"  {label:<28}{cfg.name:<10}{cfg.base_url:<30}{cfg.timeout:<9}{cfg.retries}")

    try:
        load("nope")
    except SystemExit as exc:
        print(f"  未知环境 -> SystemExit({exc.code!r})；进程最终退出码见 [4/4]")


def demo_collect() -> int:
    """用例发现：pytest 数出来的条数，取决于「文件名匹配」而不是「函数个数」。"""
    print("[2/4] 用例发现：用例条数是收集器数出来的，不是人眼数的")
    proc, out, _ = _pytest(str(HERE), "-q", "--collect-only")
    nodeids = [line for line in out.splitlines() if "::" in line]
    per_file = Counter(nid.split("::")[0].replace("\\", "/") for nid in nodeids)
    print(f"  --collect-only 退出码={proc.returncode}，末行：{_tail(out)}")
    print(f"  带 :: 的节点行数={len(nodeids)}，按文件分组：")
    for name, count in sorted(per_file.items()):
        print(f"    {count:>2}  {name}")
    hit = any("ch15_extras" in nid for nid in nodeids)
    print(f"  本文件 ch15_extras.py 被收集：{'是' if hit else '否'}（名字不匹配 python_files）")

    tmp = Path(tempfile.mkdtemp(prefix="ch15-collect-", dir=HERE))
    try:
        (tmp / "test_visible.py").write_text(
            "def test_a():\n    assert True\n\n\ndef test_b():\n    assert True\n", encoding="utf-8"
        )
        (tmp / "helper_one.py").write_text("def test_hidden():\n    assert True\n", encoding="utf-8")
        (tmp / "ch99_cases.py").write_text("def test_by_pattern():\n    assert True\n", encoding="utf-8")
        proc2, out2, _ = _pytest(str(tmp), "-q", "--collect-only", cwd=HERE)
        ids = [line for line in out2.splitlines() if "::" in line]
        print(f"  临时目录：3 个文件、4 个 test 函数 -> 收集 {len(ids)} 条，末行：{_tail(out2)}")
        for nid in ids:
            print(f"    {nid.replace(tmp.name, '<tmp>')}")
        print("  helper_one.py 里的 test_hidden 没被收集：文件名不匹配；ch99_cases.py 被收集：pytest.ini 写了 ch*_cases.py")

        param_dir = tmp / "param"
        param_dir.mkdir()
        (param_dir / "test_param.py").write_text(
            "import pytest\n\n\n@pytest.mark.parametrize('n', [1, 2, 3])\ndef test_p(n):\n    assert n\n",
            encoding="utf-8",
        )
        proc3, out3, _ = _pytest(str(param_dir), "-q", "--collect-only", cwd=HERE)
        ids3 = [line for line in out3.splitlines() if "::" in line]
        print(f"  参数化：1 个函数 × 3 组参数 -> 收集 {len(ids3)} 条")
        for nid in ids3:
            print(f"    {nid.replace(tmp.name, '<tmp>')}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return len(nodeids)


def demo_run() -> dict:
    """执行与汇总：真跑一次，然后拿 stdout、junitxml、退出码三份证据对账。"""
    print("[3/4] 执行与汇总：三份证据对账，报告落盘")
    tmp = Path(tempfile.mkdtemp(prefix="ch15-report-"))
    xml = tmp / "report.xml"
    started = time.perf_counter()
    proc, out, err = _pytest(str(HERE), "-q", f"--junitxml={xml}")
    wall = time.perf_counter() - started
    if not xml.exists():
        raise SystemExit(f"pytest 没写出 {xml}：{(err or out)[-300:]}")

    root = ET.parse(xml).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    if suite is None:
        raise SystemExit("junitxml 里没有 testsuite 节点")
    counts = {key: int(suite.get(key, 0) or 0) for key in ("tests", "failures", "errors", "skipped")}

    cases = []
    for case in suite.iter("testcase"):
        failure = case.find("failure")
        if failure is None:
            failure = case.find("error")
        cases.append(
            {
                "class": case.get("classname", ""),
                "name": case.get("name", ""),
                "time": float(case.get("time", 0) or 0),
                "ok": failure is None,
            }
        )

    body = "\n".join(
        f"    <tr><td>{c['class']}</td><td>{c['name']}</td>"
        f"<td>{'PASS' if c['ok'] else 'FAIL'}</td><td>{c['time'] * 1000:.1f} ms</td></tr>"
        for c in cases
    )
    html = (
        '<!doctype html>\n<html lang="zh-CN"><meta charset="utf-8"><title>ch15 report</title>\n'
        "<style>body{font-family:Consolas,monospace}td,th{padding:2px 10px;border-bottom:1px solid #ddd}</style>\n"
        "<h1>ch15 框架用例报告</h1>\n"
        f"<p>退出码 {proc.returncode} · {counts['tests']} 条 · 失败 {counts['failures']} · 错误 {counts['errors']}</p>\n"
        "<table><tr><th>classname</th><th>name</th><th>结果</th><th>耗时</th></tr>\n"
        f"{body}\n</table></html>\n"
    )
    (tmp / "report.html").write_text(html, encoding="utf-8")
    summary = {
        "exit_code": proc.returncode,
        "summary_line": _tail(out),
        "junit": counts,
        "wall_seconds": round(wall, 2),
        "passed": sum(1 for c in cases if c["ok"]),
    }
    (tmp / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"  stdout 末行：{summary['summary_line']}")
    print(
        f"  junitxml：tests={counts['tests']} failures={counts['failures']} "
        f"errors={counts['errors']} skipped={counts['skipped']}"
    )
    print(f"  退出码={proc.returncode}；墙钟={wall:.2f}s（pytest 自报耗时见上一行）")
    print(f"  落盘：report.html {len(html.encode('utf-8'))} 字节；summary.json {len((tmp / 'summary.json').read_bytes())} 字节")
    print("  位置：%TEMP%\\ch15-report-*（本次退出前删除，不污染仓库）")

    stdout_passed = int(m.group(1)) if (m := COUNT.search(summary["summary_line"])) else 0
    consistent = stdout_passed == summary["passed"] == counts["tests"] - counts["skipped"]
    print(f"  三份证据对账：stdout passed={stdout_passed}，junit 通过={summary['passed']}，退出码={proc.returncode} -> {'一致' if consistent else '不一致'}")
    shutil.rmtree(tmp, ignore_errors=True)
    return summary


def demo_exit_codes(run: dict) -> None:
    """退出码语义：0 全过、1 有用例失败、2 配置/装配问题。"""
    print("[4/4] 退出码：0 / 1 / 2 分别意味着什么")
    observed = [("本目录真跑", run["exit_code"], run["summary_line"])]

    fail_dir = Path(tempfile.mkdtemp(prefix="ch15-fail-"))
    try:
        (fail_dir / "test_fail.py").write_text("def test_bad():\n    assert 1 == 2\n", encoding="utf-8")
        # 目录在仓库外，必须显式 --rootdir，否则 pytest 会拿当前仓库当 rootdir 去找配置
        proc, out, _ = _pytest(str(fail_dir), "-q", f"--rootdir={fail_dir}", cwd=HERE)
        observed.append(("造一条断言失败", proc.returncode, _tail(out)))
    finally:
        shutil.rmtree(fail_dir, ignore_errors=True)

    proc, out, err = _run([PY, "-c", "import fw_config; fw_config.load('nope')"], cwd=HERE)
    observed.append(("未知环境（未捕获 SystemExit）", proc.returncode, _tail(err or out)))

    proc, out, err = _pytest("--definitely-not-an-option")
    observed.append(("pytest 用法错误", proc.returncode, _error_line(err or out)))

    empty_dir = Path(tempfile.mkdtemp(prefix="ch15-empty-"))
    try:
        proc, out, _ = _pytest(str(empty_dir), "-q", f"--rootdir={empty_dir}", cwd=HERE)
        observed.append(("一条用例都没收集到", proc.returncode, _tail(out)))
    finally:
        shutil.rmtree(empty_dir, ignore_errors=True)

    print(f"  {'场景':<30}{'退出码':<8}输出末行")
    for label, code, line in observed:
        print(f"  {label:<30}{code:<8}{line}")

    proc, out, _ = _run(
        [PY, "-c", "from _pytest.main import ExitCode; print(' '.join(f'{e.value}={e.name}' for e in ExitCode))"]
    )
    print(f"  pytest 自己的枚举：{out.strip()}")
    print("  本框架约定：")
    for code, meaning in EXIT_MEANING.items():
        print(f"    {code} = {meaning}")
    print("  注意：pytest 的 2 是「被中断」，不是配置错误；配置错误若用 SystemExit('文字') 抛出，")
    print("        实测退出码是 1，会和「用例失败」撞车——所以入口脚本要显式 SystemExit(2)。")


def main() -> int:
    _utf8_when_piped()
    print(f"python {sys.version.split()[0]} | 目录 {HERE}")
    demo_config()
    demo_collect()
    run = demo_run()
    demo_exit_codes(run)
    print("\n小结：配置决定连哪儿，收集决定跑几条，执行产三份证据，退出码决定 CI 红不红。")
    return run["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
