"""第 19 章补充演示：作用域、yield 清理、失败也清理、storage_state 快照。

本文件自身只 import 标准库。所有 pytest 证据都由 subprocess 起真实进程跑出来，
再把输出读回来打印；脚本不 mock pytest 的行为。直接运行：

    .\.venv\Scripts\python.exe labs\ch19-fixtures\ch19_extras.py

四个演示各自断言关键数字，任何一条不符都会抛 AssertionError（退出码非 0）。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Windows 控制台默认不一定是 UTF-8；先固定输出编码，避免中文打印报错。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(tempfile.mkdtemp(prefix="ch19_extras_"))

# ---------------------------------------------------------------- 演示 1 的用例

SCOPE_CONFTEST = '''\
import pytest


@pytest.fixture(scope="session")
def db():
    print("\\n[setup] db 构造（session 级）")
    yield {"rows": []}
    print("[teardown] db 销毁（session 级）")


@pytest.fixture()
def conn(db):
    print("[setup] conn 构造（function 级）")
    yield db
    print("[teardown] conn 销毁（function 级）")
'''

SCOPE_TEST = '''\
def test_one(conn):
    print("[case] test_one")


def test_two(conn):
    print("[case] test_two")


def test_three(conn):
    print("[case] test_three")
'''

# ---------------------------------------------------------------- 演示 2 的用例

ORDER_CONFTEST = '''\
import pytest


@pytest.fixture()
def traced():
    print("\\n[1] yield 之前：准备资源")
    yield "resource"
    print("[2] yield 之后：清理（用例结束后才执行）")
'''

ORDER_TEST = '''\
def test_body_runs_between(traced):
    print("[test] 用例正文")
    assert traced == "resource"
'''

# ---------------------------------------------------------------- 演示 3 的用例

FAIL_CONFTEST = '''\
import os
from pathlib import Path

import pytest

LOG = Path(os.environ["CH19_TEARDOWN_LOG"])


def _append(line):
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\\n")


@pytest.fixture()
def tracked():
    _append("setup:tracked")
    try:
        yield "ok"
    finally:
        _append("teardown:tracked")


@pytest.fixture()
def setup_boom():
    _append("setup:boom")
    try:
        raise RuntimeError("夹具在 yield 之前就失败")
        yield None
    finally:
        _append("teardown:boom")


@pytest.fixture()
def setup_boom_unsafe():
    _append("setup:boom_unsafe")
    raise RuntimeError("同样在 yield 之前失败，但没写 try/finally")
    yield None
'''

FAIL_TEST = '''\
import os
from pathlib import Path

LOG = Path(os.environ["CH19_TEARDOWN_LOG"])


def _append(line):
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\\n")


def test_fails_on_purpose(tracked):
    _append("body:test_fails_on_purpose")
    assert 1 == 2, "故意失败：验证清理仍然执行"


def test_second_passes(tracked):
    _append("body:test_second_passes")


def test_setup_failure(setup_boom):
    _append("body:test_setup_failure")


def test_setup_failure_unsafe(setup_boom_unsafe):
    _append("body:test_setup_failure_unsafe")
'''

# ---------------------------------------------------------------- 通用工具


def _title(text: str) -> None:
    print("\n" + "=" * 74)
    print(text)
    print("=" * 74)


def _new_suite(name: str, files: dict[str, str]) -> Path:
    """在临时目录里建一个自带 pytest.ini 的独立用例集。"""
    suite = WORK / name
    suite.mkdir(parents=True, exist_ok=True)
    (suite / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    for filename, source in files.items():
        (suite / filename).write_text(source, encoding="utf-8")
    return suite


def _env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"          # 子进程输出固定 UTF-8
    env["PYTHONDONTWRITEBYTECODE"] = "1"       # 不在临时目录留 __pycache__
    env.pop("PYTEST_ADDOPTS", None)            # 避免外部 addopts 干扰计数
    if extra:
        env.update(extra)
    return env


def _run(suite: Path, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """在 suite 内部跑 pytest；用 -c 指死本目录的 ini，避免继承仓库配置。"""
    command = [
        sys.executable, "-m", "pytest", "-q", "-s", "--color=no",
        "-p", "no:cacheprovider",
        "-c", str(suite / "pytest.ini"),
        f"--rootdir={suite}",
        *args,
    ]
    return subprocess.run(
        command,
        cwd=str(suite),
        env=_env(extra_env),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )


def _markers(output: str, prefixes: tuple[str, ...]) -> list[str]:
    """只留下被测用例自己 print 的行，去掉 pytest 的头部与统计。

    pytest 的进度点会和 print 挤在同一行（例如 `.[2] 清理`），先剥掉行首的点。
    """
    lines = []
    for raw in output.splitlines():
        line = raw.strip().lstrip(".")
        if line.startswith(prefixes):
            lines.append(line)
    return lines


def _summary_line(output: str) -> str:
    for line in reversed([item.strip() for item in output.splitlines() if item.strip()]):
        if " passed" in line or " failed" in line or " error" in line:
            return line
    return output.strip().splitlines()[-1] if output.strip() else ""


# ---------------------------------------------------------------- 演示 1


def demo_scope_counts() -> None:
    _title("演示 1：session 级只构造 1 次，function 级每条用例 1 次")
    suite = _new_suite("scope", {"conftest.py": SCOPE_CONFTEST, "test_scope.py": SCOPE_TEST})

    full = _run(suite)
    db_full = full.stdout.count("[setup] db 构造")
    conn_full = full.stdout.count("[setup] conn 构造")
    print(f"跑全部 3 条用例：db 构造 {db_full} 次，conn 构造 {conn_full} 次")

    subset = _run(suite, "-k", "test_one or test_two")
    db_sub = subset.stdout.count("[setup] db 构造")
    conn_sub = subset.stdout.count("[setup] conn 构造")
    print(f"只跑 2 条用例（-k 过滤）：db 构造 {db_sub} 次，conn 构造 {conn_sub} 次")

    print("第一次运行里夹具打印的事件：")
    for line in _markers(full.stdout, ("[setup]", "[teardown]", "[case]")):
        print("    " + line)

    assert (db_full, conn_full) == (1, 3), "session 级应只构造 1 次，function 级应构造 3 次"
    assert (db_sub, conn_sub) == (1, 2), "只跑 2 条时 function 级应构造 2 次"
    print(f"结论：session 级与用例条数无关（两次都是 1），function 级等于本轮用例条数。"
          f"汇总：{_summary_line(full.stdout)}")


# ---------------------------------------------------------------- 演示 2


def demo_teardown_order() -> None:
    _title("演示 2：yield 之后的清理一定在用例正文之后执行")
    suite = _new_suite("order", {"conftest.py": ORDER_CONFTEST, "test_order.py": ORDER_TEST})

    cp = _run(suite)
    marks = _markers(cp.stdout, ("[1]", "[test]", "[2]"))
    print("实际输出顺序：")
    for index, line in enumerate(marks, 1):
        print(f"    {index}. {line}")

    assert len(marks) == 3, f"应该恰好看到 3 行事件，实际 {len(marks)} 行"
    assert marks[0].startswith("[1]"), marks
    assert marks[1].startswith("[test]"), marks
    assert marks[2].startswith("[2]"), marks
    print("结论：准备 → 用例正文 → 清理；清理不是用例自己写的，是 pytest 在用例结束后推进生成器。"
          f"汇总：{_summary_line(cp.stdout)}")


# ---------------------------------------------------------------- 演示 3


def demo_failure_cleanup() -> None:
    _title("演示 3：用例失败、夹具 setup 失败时，try/finally 决定清理是否发生")
    suite = _new_suite("failure", {"conftest.py": FAIL_CONFTEST, "test_fail.py": FAIL_TEST})
    log = suite / "teardown.log"

    cp = _run(suite, extra_env={"CH19_TEARDOWN_LOG": str(log)})
    lines = log.read_text(encoding="utf-8").splitlines()
    print(f"pytest 退出码 {cp.returncode}（有一条用例故意失败）；汇总：{_summary_line(cp.stdout)}")
    print("夹具与用例写下的日志：")
    for index, line in enumerate(lines, 1):
        print(f"    {index:>2}. {line}")

    teardown_tracked = lines.count("teardown:tracked")
    teardown_boom = lines.count("teardown:boom")
    teardown_unsafe = lines.count("teardown:boom_unsafe")
    print(f"统计：tracked 清理 {teardown_tracked} 次（2 条用例各 1 次），"
          f"boom 清理 {teardown_boom} 次，unsafe 清理 {teardown_unsafe} 次")

    assert cp.returncode == 1, "故意失败的用例应让 pytest 返回 1"
    assert teardown_tracked == 2, "失败用例的 teardown 也必须执行"
    assert teardown_boom == 1, "yield 之前抛异常时，try/finally 仍要清理"
    assert teardown_unsafe == 0, "没写 try/finally 的夹具在 yield 之前失败，清理不会发生"
    assert "body:test_setup_failure" not in lines, "setup 失败后用例正文不应执行"
    print("结论：pytest 只保证「夹具推进到 yield 之后」的清理；yield 之前拿到的资源要靠 try/finally。")


# ---------------------------------------------------------------- 演示 4


class SnapshotContext:
    """40 行模型：复刻 storage_state 的两块结构与「快照」语义。

    只用于解释结构，不对应本站点的真实实现；真实快照由下面的 pytest 跑出来。
    """

    ORIGIN = "http://127.0.0.1:8000"

    def __init__(self) -> None:
        self.cookies: list[dict] = []
        self.local_storage: dict[str, str] = {}

    def login(self, user: str, token: str) -> None:
        self.cookies = [
            {"name": "sid", "value": f"sid-{token}", "domain": "127.0.0.1",
             "path": "/", "httpOnly": True}
        ]
        self.local_storage = {"token": token, "user": user}

    def storage_state(self, path: Path) -> None:
        payload = {
            # 深拷贝：存完之后再改 context，文件里的值不会跟着变
            "cookies": json.loads(json.dumps(self.cookies)),
            "origins": [
                {
                    "origin": self.ORIGIN,
                    "localStorage": [
                        {"name": name, "value": value}
                        for name, value in self.local_storage.items()
                    ],
                }
            ] if self.local_storage else [],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def from_state(cls, path: Path) -> "SnapshotContext":
        payload = json.loads(path.read_text(encoding="utf-8"))
        context = cls()
        context.cookies = list(payload["cookies"])
        for origin in payload["origins"]:
            if origin["origin"] == cls.ORIGIN:
                context.local_storage = {
                    item["name"]: item["value"] for item in origin["localStorage"]
                }
        return context

    def whoami(self) -> str | None:
        has_sid = any(cookie["name"] == "sid" for cookie in self.cookies)
        return self.local_storage.get("user") if has_sid else None


def _real_state_file() -> Path:
    """跑本章真实用例，把 auth_state 落盘的 state.json 留下来。"""
    state_dir = WORK / "real_state"
    command = [
        sys.executable, "-m", "pytest", "labs/ch19-fixtures", "-q", "--color=no",
        "-p", "no:cacheprovider",
        "-k", "state_file_has_session_cookie",
        f"--basetemp={state_dir}",
    ]
    cp = subprocess.run(
        command, cwd=str(ROOT), env=_env(),
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
    )
    assert cp.returncode == 0, f"真实用例没跑过：\n{cp.stdout}\n{cp.stderr}"
    print(f"真实用例：{_summary_line(cp.stdout)}")
    candidates = sorted(state_dir.glob("*/state.json"))
    assert candidates, f"没找到 state.json：{list(state_dir.glob('**/*'))}"
    return candidates[0]


def demo_storage_state() -> None:
    _title("演示 4：storage_state 是快照；新 context 套上它就能恢复登录")
    real = _real_state_file()
    payload = json.loads(real.read_text(encoding="utf-8"))
    print(f"真实快照文件：{real}")
    print(f"顶层键：{sorted(payload)}")
    for cookie in payload["cookies"]:
        print(f"    cookie {cookie['name']}={cookie['value'][:8]}… "
              f"domain={cookie['domain']} path={cookie['path']} httpOnly={cookie['httpOnly']}")
    print(f"    origins={payload['origins']}（本章 SUT 只把登录态放 cookie）")
    assert sorted(payload) == ["cookies", "origins"]
    assert payload["origins"] == []

    first = WORK / "snapshot-1.json"
    second = WORK / "snapshot-2.json"
    context = SnapshotContext()
    context.login("alice", "token-1")
    context.storage_state(first)
    before = first.read_text(encoding="utf-8")

    context.login("alice", "token-2")          # 又登录了一次，context 内的值变了
    context.storage_state(second)
    after = first.read_text(encoding="utf-8")
    print(f"\n模型：存盘之后再次登录，旧文件是否变化 = {before != after}")
    assert before == after, "storage_state 是快照，后续登录不应改动已存文件"

    def _token(path: Path) -> str:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {item["name"]: item["value"] for item in data["origins"][0]["localStorage"]}["token"]

    print(f"    旧文件 token={_token(first)}，新文件 token={_token(second)}（快照停在存盘那一刻）")

    restored = SnapshotContext.from_state(first)
    print(f"模型：新 context 只拿 state 文件恢复 → whoami = {restored.whoami()}")
    assert restored.whoami() == "alice"

    stripped = SnapshotContext.from_state(first)
    stripped.local_storage.clear()
    print(f"模型：只恢复 cookie、丢掉 localStorage → whoami = {stripped.whoami()}")
    assert stripped.whoami() is None

    print("\nstate 文件的前 12 行：")
    for line in before.splitlines()[:12]:
        print("    " + line)


def main() -> int:
    print("第 19 章补充演示：fixture 作用域 / yield 清理 / 失败清理 / storage_state")
    print(f"临时工作目录：{WORK}")
    try:
        demo_scope_counts()
        demo_teardown_order()
        demo_failure_cleanup()
        demo_storage_state()
    finally:
        shutil.rmtree(WORK, ignore_errors=True)
    print("\n四个演示全部通过：以上每个数字都来自本轮真实 pytest 输出。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
