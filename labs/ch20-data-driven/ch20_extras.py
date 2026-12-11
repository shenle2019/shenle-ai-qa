"""第 20 章补充实验：不启动浏览器，验证数据驱动最容易错的七处。

跑法::

    .\\venv\\Scripts\\python.exe labs\\ch20-data-driven\\ch20_extras.py

依赖：标准库 + 本章 runner。runner 自己会 import playwright / yaml，但本文件不启动浏览器，
所以不需要 .pw-browsers 里的 Chromium。
"""

from __future__ import annotations

import inspect
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import runner  # noqa: E402


def title(n: int, text: str) -> None:
    print(f"\n=== {n}) {text} ===")


def demo_distribution(cases: list[dict]) -> None:
    title(1, "用例分布：多少条数据、多少个处理器")
    actions = Counter(case["action"] for case in cases)
    print(f"cases = {len(cases)}, handlers = {len(runner.HANDLERS)}")
    for action, count in sorted(actions.items()):
        print(f"  {action:<15} {count}")
    reused = sorted(a for a, n in actions.items() if n > 1)
    single = sorted(a for a, n in actions.items() if n == 1)
    print(f"被两条以上用例复用的动作：{reused}")
    print(f"一条动作只有一条用例：{single}")


def demo_id_prefix(cases: list[dict]) -> None:
    title(2, "id 前缀 vs action：谁不符合「动作-场景」命名")
    bad = []
    for case in cases:
        want = case["action"].split("_")[0]
        got = case["id"].split("-")[0]
        flag = "ok" if want == got else "MISMATCH"
        print(f"  {case['id']:<20} action={case['action']:<15} 前缀={got:<8} -> {flag}")
        if want != got:
            bad.append(case["id"])
    print(f"不一致 {len(bad)} 条：{bad}")


def demo_signatures() -> None:
    title(3, "处理器签名一致性（run_case 用同一个调用式）")
    shapes: dict[tuple[str, ...], list[str]] = {}
    for name, fn in runner.HANDLERS.items():
        sig = inspect.signature(fn)
        print(f"  {name:<15} {fn.__name__}{sig}")
        shapes.setdefault(tuple(sig.parameters), []).append(name)
    verdict = "一致" if len(shapes) == 1 else "不一致"
    print(f"不同签名 {len(shapes)} 种 -> {verdict}")


def demo_load_cases_rejects() -> None:
    title(4, "load_cases 的两种拒绝：顶层不是 list / id 重复")
    with tempfile.TemporaryDirectory() as tmp:
        not_list = Path(tmp) / "not_list.yaml"
        not_list.write_text("id: login-ok\naction: login\n", encoding="utf-8")
        try:
            runner.load_cases(not_list)
        except ValueError as exc:
            print(f"  顶层是 dict -> ValueError: {exc}")

        dup = Path(tmp) / "dup.yaml"
        dup.write_text(
            "- {id: a, action: login}\n- {id: a, action: login}\n", encoding="utf-8"
        )
        try:
            runner.load_cases(dup)
        except ValueError as exc:
            print(f"  id 重复     -> ValueError: {exc}")


def demo_batch() -> None:
    title(5, "批量执行：一条炸了，后面的照跑（走真实 run_all）")

    def ok(page, site, params, expect_spec):
        return f"收到 params={params}"

    def boom(page, site, params, expect_spec):
        return 1 / 0

    runner.HANDLERS.update({"demo_ok": ok, "demo_boom": boom})
    batch = [
        {"id": "demo-ok", "title": "第一条正常", "action": "demo_ok", "params": {"n": 1}},
        {"id": "demo-boom", "title": "第二条炸", "action": "demo_boom", "params": {}},
        {"id": "demo-tail", "title": "第三条照跑", "action": "demo_ok", "params": {"n": 3}},
    ]
    results = runner.run_all(None, "http://stub", batch)
    for result in results:
        print("  " + str(result))
    print(f"  结果条数 {len(results)} / 用例条数 {len(batch)}")
    print(f"  summary = {runner.summary(results)}")


class FakeLocator:
    """只记录调用、不做真实断言，用来观察处理器到底碰了哪些元素。"""

    def __init__(self, page: "FakePage", name: str) -> None:
        self.page = page
        self.name = name

    def fill(self, value: str) -> None:
        self.page.calls.append(f"fill:{self.name}={value}")

    def click(self) -> None:
        self.page.calls.append(f"click:{self.name}")

    def to_have_text(self, expected: str) -> None:
        self.page.calls.append(f"expect_text:{self.name}={expected}")


class FakePage:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def goto(self, url: str) -> None:
        self.calls.append(f"goto:{url}")

    def wait_for_load_state(self, state: str) -> None:
        self.calls.append(f"wait:{state}")

    def get_by_label(self, name: str) -> FakeLocator:
        return FakeLocator(self, name)

    def get_by_role(self, role: str, name: str | None = None) -> FakeLocator:
        return FakeLocator(self, f"{role}/{name}")


def demo_empty_expect() -> None:
    title(6, "expect 为空：一个断言都没跑，却返回 PASS")
    fake = FakePage()
    detail = runner.do_login(
        fake, "http://stub", {"username": "alice", "password": "secret"}, {}
    )
    print(f"  do_login 返回：{detail!r}")
    print(f"  page 实际调用：{fake.calls}")
    print("  path / error / current_user 三个 if 全部没命中 -> 没有任何断言")


def demo_smoke(cases: list[dict]) -> None:
    title(7, "冒烟子集：每个 action 取第一条")
    seen: set[str] = set()
    smoke: list[str] = []
    for case in cases:
        if case["action"] not in seen:
            seen.add(case["action"])
            smoke.append(case["id"])
    rest = [case["id"] for case in cases if case["id"] not in smoke]
    print(f"  smoke = {len(smoke)} / {len(cases)}: {smoke}")
    print(f"  夜间回归 = {len(rest)}: {rest}")


def main() -> int:
    cases = runner.load_cases()
    print(f"cases.yaml: {runner.DEFAULT_CASES}")
    demo_distribution(cases)
    demo_id_prefix(cases)
    demo_signatures()
    demo_load_cases_rejects()
    demo_batch()
    demo_empty_expect()
    demo_smoke(cases)
    print("\n全部检查完成：exit 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
