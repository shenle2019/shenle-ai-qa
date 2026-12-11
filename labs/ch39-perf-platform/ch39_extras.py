"""第 39 章补充实验：阈值、门禁消息、退出码、levels 与 --only 的真实行为。

只用标准库；配置全部写在临时目录，不碰同目录的 config.yaml。
运行：python labs/ch39-perf-platform/ch39_extras.py
"""

from __future__ import annotations

import contextlib
import io
import tempfile
from pathlib import Path

from perf_platform import Report, Result, ScenarioSpec, gate, load_config, main, to_markdown

HERE = Path(__file__).resolve().parent


def section(title: str) -> None:
    print()
    print("=" * 64)
    print(title)
    print("=" * 64)


def run_main(argv: list[str], runner=None) -> tuple[int, str, str]:
    """跑 main()，把 stdout/stderr 收起来，只返回退出码与文本。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv, runner=runner)
    return code, out.getvalue(), err.getvalue()


def write_config(directory: Path, body: str, name: str = "config.yaml") -> Path:
    path = directory / name
    path.write_text(body, encoding="utf-8")
    return path


def explain(result: Result, spec: ScenarioSpec) -> list[str]:
    """把 passed() 的布尔值拆成人能读的原因。"""
    reasons = []
    if result.p95_ms > spec.p95_limit_ms:
        over = result.p95_ms - spec.p95_limit_ms
        ratio = result.p95_ms / spec.p95_limit_ms
        reasons.append(f"P95 {result.p95_ms}ms > 上限 {spec.p95_limit_ms}ms（超 {over:.0f}ms，{ratio:.2f} 倍）")
    if result.error_rate > spec.error_limit:
        over_pp = (result.error_rate - spec.error_limit) * 100
        reasons.append(
            f"错误率 {result.error_rate:.2%} > 上限 {spec.error_limit:.2%}（超 {over_pp:.2f} 个百分点）"
        )
    return reasons


def exp0_report_preview() -> None:
    section("实验 0：配置 + 结果 -> gate -> Markdown")
    specs = {
        "健康检查": ScenarioSpec("健康检查", levels=[2], p95_limit_ms=200, error_limit=0.01),
        "列表查询": ScenarioSpec("列表查询", levels=[4], p95_limit_ms=300, error_limit=0.0),
    }
    results = [
        Result("健康检查", 2, 52.3, 180.0, 0.0),
        Result("列表查询", 4, 88.1, 420.0, 0.02),
    ]
    report = gate(Report(env="local", results=results), specs)
    print(to_markdown(report, "local"), end="")


def exp1_threshold_follows_scenario() -> None:
    section("实验 1：同一份 250ms 结果，两个场景两种结论")
    specs = {
        "健康检查": ScenarioSpec("健康检查", levels=[2], p95_limit_ms=200, error_limit=0.01),
        "列表查询": ScenarioSpec("列表查询", levels=[4], p95_limit_ms=300, error_limit=0.0),
    }
    results = [
        Result("健康检查", 2, 48.0, 250.0, 0.0),
        Result("列表查询", 4, 96.0, 250.0, 0.0),
    ]
    for item in results:
        spec = specs[item.name]
        verdict = "PASS" if item.passed(spec) else "FAIL"
        print(
            f"{item.name:<6} 并发={item.concurrency} P95={item.p95_ms}ms "
            f"上限={spec.p95_limit_ms}ms -> {verdict}"
        )
    report = gate(Report(env="local", results=results), specs)
    print("gate().failures =", report.failures)

    print("\n边界值（passed 用的是 <=，不是 <）：")
    boundary = [
        ("健康检查", Result("健康检查", 2, 10, 200.0, 0.0), specs["健康检查"]),
        ("健康检查", Result("健康检查", 2, 10, 200.1, 0.0), specs["健康检查"]),
        ("健康检查", Result("健康检查", 2, 10, 100.0, 0.01), specs["健康检查"]),
        ("健康检查", Result("健康检查", 2, 10, 100.0, 0.0101), specs["健康检查"]),
    ]
    for name, item, spec in boundary:
        print(
            f"  p95={item.p95_ms:>6} err={item.error_rate:<7} "
            f"limit=({spec.p95_limit_ms}, {spec.error_limit}) -> {item.passed(spec)}"
        )


def exp2_gate_message() -> None:
    section("实验 2：gate 只收集结论，不解释是哪条阈值不过")
    spec = ScenarioSpec("下单", levels=[8], p95_limit_ms=200, error_limit=0.01)
    both = Result("下单", 8, 42.5, 520.0, 0.012)
    only_error = Result("下单", 8, 50.0, 150.0, 0.02)

    for label, item in [("两条都越", both), ("只有错误率越", only_error)]:
        report = gate(Report(env="local", results=[item]), {"下单": spec})
        print(f"\n{label}：")
        print("  gate 写入:", report.failures[0])
        print("  真实原因:")
        for reason in explain(item, spec):
            print("   -", reason)
        if not explain(item, spec):
            print("   - （无，passed 为 True）")


def exp3_exit_codes() -> None:
    section("实验 3：退出码 0 / 1 / 2 的语义")
    calls: list[str] = []

    def fast(spec: ScenarioSpec) -> Result:
        calls.append(spec.name)
        return Result(spec.name, 1, 10.0, 20.0, 0.0)

    def slow(spec: ScenarioSpec) -> Result:
        calls.append(spec.name)
        return Result(spec.name, 1, 10.0, 900.0, 0.0)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        ok_cfg = write_config(
            tmp_path,
            "default_env: local\nenvs: {local: {}}\nscenarios:\n"
            "  - {name: 快, levels: [1], p95_limit_ms: 100}\n",
            "ok.yaml",
        )
        slow_cfg = write_config(
            tmp_path,
            "default_env: local\nenvs: {local: {}}\nscenarios:\n"
            "  - {name: 慢, levels: [1], p95_limit_ms: 100}\n",
            "slow.yaml",
        )
        bad_cfg = write_config(tmp_path, "envs: {local: {}}\nscenarios: []\n", "bad.yaml")

        code, out, err = run_main(["--config", str(ok_cfg)], runner=fast)
        print(f"\n[0] 全部通过 -> code={code}，报告首行={out.splitlines()[0]}")
        print(f"     runner 调用 {len(calls)} 次")

        calls.clear()
        code, out, err = run_main(["--config", str(slow_cfg)], runner=slow)
        print(f"[1] 有结果未达标 -> code={code}，未达标行={[x for x in out.splitlines() if x.startswith('- 慢')]}")
        print(f"     runner 调用 {len(calls)} 次（失败也跑完了）")

        calls.clear()
        code, out, err = run_main(["--config", str(bad_cfg)], runner=fast)
        print(f"[2] 配置错误 -> code={code}，stderr={err.strip()}")
        print(f"     runner 调用 {len(calls)} 次（压根没起压）")

        code, out, err = run_main(["--config", str(ok_cfg), "--env", "prod"], runner=fast)
        print(f"[2] 环境不存在 -> code={code}，stderr={err.strip()}，runner 调用 {len(calls)} 次")


def exp4_levels_not_forwarded() -> None:
    section("实验 4：levels 只决定调用几次 runner，没有把档位传进去")
    seen: list[tuple[int, ...]] = []

    def fixed_level(spec: ScenarioSpec) -> Result:
        seen.append(tuple(spec.levels))
        return Result(spec.name, spec.levels[0], 80.0, 60.0, 0.0)

    with tempfile.TemporaryDirectory() as tmp:
        cfg = write_config(
            Path(tmp),
            "default_env: local\nenvs: {local: {}}\nscenarios:\n"
            "  - {name: 档位, levels: [2, 4], p95_limit_ms: 100}\n",
        )
        code, out, _ = run_main(["--config", str(cfg)], runner=fixed_level)
        rows = [line for line in out.splitlines() if line.startswith("| 档位")]
        print("runner 收到几次 spec：", len(seen), seen)
        print("报告数据行：")
        for row in rows:
            print("  ", row)
        print("结论：调了 2 次，但两次拿到的是同一个 spec；Result 里的并发全是 2，档位 4 没出现。")
        print("退出码：", code)


def exp5_only_typo() -> None:
    section("实验 5：--only 拼错 -> 0 个结果，退出码 0")
    calls = []

    def runner(spec: ScenarioSpec) -> Result:
        calls.append(spec.name)
        return Result(spec.name, 1, 10.0, 20.0, 0.0)

    with tempfile.TemporaryDirectory() as tmp:
        cfg = write_config(
            Path(tmp),
            "default_env: local\nenvs: {local: {}}\nscenarios:\n"
            "  - {name: 健康检查, levels: [1], p95_limit_ms: 100}\n",
        )
        code, out, _ = run_main(["--config", str(cfg), "--only", "健康检查-拼错"], runner=runner)
        counts = [line for line in out.splitlines() if line.startswith("- 场景数") or line.startswith("- 失败")]
        print("runner 调用：", len(calls), "退出码：", code)
        print("报告计数：", counts)
        print("结论：没有命中任何场景时，gate 空转，CI 会误判为通过。")


def exp6_report_dirs() -> None:
    section("实验 6：--report 会自动创建父目录")
    with tempfile.TemporaryDirectory() as tmp:
        cfg = write_config(
            Path(tmp),
            "default_env: local\nenvs: {local: {}}\nscenarios:\n"
            "  - {name: 快, levels: [1], p95_limit_ms: 100}\n",
        )
        target = Path(tmp) / "nested" / "a" / "report.md"
        code, out, _ = run_main(
            ["--config", str(cfg), "--report", str(target)],
            runner=lambda spec: Result(spec.name, 1, 10.0, 20.0, 0.0),
        )
        text = target.read_text(encoding="utf-8")
        print("退出码：", code)
        print("文件存在：", target.exists(), "行数：", len(text.splitlines()))
        print("首行：", text.splitlines()[0])


def exp7_no_runner_counts() -> None:
    section("实验 7：没有 runner 时，失败数可以大于场景数")
    code, out, _ = run_main(["--config", str(HERE / "config.yaml")])
    keep = [line for line in out.splitlines() if line.startswith("- 场景数") or line.startswith("- 通过") or line.startswith("- 失败")]
    print("退出码：", code)
    print("报告计数：", keep)
    raw = load_config(HERE / "config.yaml")
    print("配置里的场景数：", len(raw["scenarios"]), "-> 每个场景各记一条执行器错误")


def main_extras() -> int:
    print(f"实验脚本：{Path(__file__).name}")
    raw = load_config(HERE / "config.yaml")
    print(f"默认环境：{raw['default_env']}；场景：{[item['name'] for item in raw['scenarios']]}")
    exp0_report_preview()
    exp1_threshold_follows_scenario()
    exp2_gate_message()
    exp3_exit_codes()
    exp4_levels_not_forwarded()
    exp5_only_typo()
    exp6_report_dirs()
    exp7_no_runner_counts()
    print("\n全部实验跑完（脚本本身不返回失败，便于反复阅读输出）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main_extras())
