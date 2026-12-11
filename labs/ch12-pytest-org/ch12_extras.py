"""第 12 章补充实验：夹具与参数化的四个边界。

只用标准库；pytest 用本章 venv 里已装的那份。每个边界都在临时目录里真起
一次 pytest，把真实输出截出来，结论由断言校验，不靠嘴说。

跑法：.\.venv\Scripts\python.exe labs\ch12-pytest-org\ch12_extras.py
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable


def run_pytest(cwd: Path, *args: str) -> tuple[int, str]:
    """在 cwd 里跑一次 pytest，返回 (退出码, stdout+stderr)。"""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(
        [PY, "-m", "pytest", *args, "-p", "no:cacheprovider"],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8", newline="\n")


def excerpt(text: str, needle: str, *, before: int = 0, after: int = 3, limit: int = 14) -> str:
    """截取包含 needle 的那几行，用来贴真实输出。"""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if needle in line:
            chunk = lines[max(0, i - before) : i + after + 1]
            return "\n".join(chunk[:limit])
    return f"(没有找到: {needle})"


def banner(num: str, title: str) -> None:
    print(f"\n{'=' * 68}\n边界 {num}：{title}\n{'=' * 68}")


def ok(name: str, passed: bool) -> bool:
    print(f"[{'通过' if passed else '失败'}] {name}")
    return passed


# ---------------------------------------------------------------- 边界 0

def case0_real_markers() -> bool:
    """本章真跑：全量 / smoke / not slow 三种筛选。"""
    banner("0", "标记筛选——同一套 23 条用例，三种跑法")
    plans = {
        "全量": ("labs/ch12-pytest-org", "-q"),
        "仅 smoke": ("labs/ch12-pytest-org", "-q", "-m", "smoke"),
        "排除 slow": ("labs/ch12-pytest-org", "-q", "-m", "not slow"),
    }
    tails = {}
    for label, args in plans.items():
        code, out = run_pytest(ROOT, *args)
        tail = out.strip().splitlines()[-1] if out.strip() else ""
        tails[label] = tail
        print(f"  {label:<10} exit={code}  {tail}")
    passed = (
        "23 passed" in tails["全量"]
        and "3 passed" in tails["仅 smoke"]
        and "22 passed" in tails["排除 slow"]
    )
    print("  说明：smoke 3 条 = 列表 + CRUD 回环 + 下单金额；slow 只有重复名冲突 1 条。")
    return ok("全量 23 / smoke 3 / not slow 22", passed)


# ---------------------------------------------------------------- 边界 1

CONFTEST_BUCKET = """
import pytest

@pytest.fixture(scope="session")
def bucket():
    return []

@pytest.fixture
def clean_bucket():
    return []
"""

TEST_BUCKET = """
def test_a_writes(bucket):
    bucket.append("a")
    assert bucket == ["a"]


def test_b_writes(bucket):
    bucket.append("b")
    assert bucket == ["b"]


def test_c_function_scoped(clean_bucket):
    clean_bucket.append("c")
    assert clean_bucket == ["c"]
"""


def case1_session_state() -> bool:
    """session 夹具里的 list 会被下一条用例看到。"""
    banner("1", "session 夹具里的可变状态，跨用例串味")
    with tempfile.TemporaryDirectory(prefix="ch12-case1-") as tmp:
        tmp = Path(tmp)
        write(tmp / "pytest.ini", "[pytest]")
        write(tmp / "conftest.py", CONFTEST_BUCKET)
        write(tmp / "test_bucket.py", TEST_BUCKET)
        code, out = run_pytest(tmp, "-q")
        print(f"  pytest -q  ->  exit={code}")
        print(excerpt(out, "assert ['a', 'b'] == ['b']", before=1, after=2))
        print(excerpt(out, "short test summary info", after=3))
        passed = (
            code == 1
            and "1 failed, 2 passed" in out
            and "assert ['a', 'b'] == ['b']" in out
            and "test_c_function_scoped" not in out.split("short test summary info")[-1]
        )
        print("  读法：test_a 往 session 级的 bucket 里塞了 'a'，test_b 拿到的是同一只桶；")
        print("        test_c 换成 function 级夹具，每次新建，所以它永远是干净的。")
        return ok("session 夹具污染 1 败 2 过；function 夹具不受影响", passed)


# ---------------------------------------------------------------- 边界 2

TEST_IDS = """
import pytest

CASES = [{"name": "ok"}, {"name": ""}, {"name": "x" * 200}]


@pytest.mark.parametrize("payload", CASES)
def test_create_user(payload):
    assert payload["name"], f"payload={payload}"


@pytest.mark.parametrize("payload", CASES, ids=["ok", "empty", "long"])
def test_create_user_with_ids(payload):
    assert payload["name"], f"payload={payload}"
"""


def case2_ids() -> bool:
    """不写 ids 时，报告里到底显示什么。"""
    banner("2", "ids= 缺失时，失败信息长什么样")
    with tempfile.TemporaryDirectory(prefix="ch12-case2-") as tmp:
        tmp = Path(tmp)
        write(tmp / "pytest.ini", "[pytest]")
        write(tmp / "test_ids.py", TEST_IDS)
        code, out = run_pytest(tmp, "-q")
        print(f"  pytest -q  ->  exit={code}")
        for line in out.splitlines():
            if line.startswith("FAILED"):
                print("  " + line)
        has_auto = "test_create_user[payload1]" in out
        has_named = "test_create_user_with_ids[empty]" in out
        print("  读法：不写 ids 时 pytest 用 payload1（对象按下标）或 101-200（多参数拼值）；")
        print("        写了 ids 才是 empty 这种业务语言。")
        print("  注意：本机 pytest 8.3.4 不会出现旧文里说的 [2]，按下标时是 payload1。")
        return ok("无 ids -> payload1；有 ids -> empty", code == 1 and has_auto and has_named)


# ---------------------------------------------------------------- 边界 3

TEST_MARK = """
import pytest


@pytest.mark.smoke
def test_ok():
    assert True
"""


def case3_unknown_mark() -> bool:
    """没注册的 marker 到底报哪一句。"""
    banner("3", "pytest.ini 未注册 marker 的真实告警")
    with tempfile.TemporaryDirectory(prefix="ch12-case3-") as tmp:
        tmp = Path(tmp)
        write(tmp / "pytest.ini", "[pytest]")
        write(tmp / "test_mark.py", TEST_MARK)
        code1, out1 = run_pytest(tmp, "-q")
        print(f"  未注册：exit={code1}")
        print(excerpt(out1, "PytestUnknownMarkWarning", after=2))
        write(
            tmp / "pytest.ini",
            "[pytest]\nmarkers =\n    smoke: 冒烟用例，提交前必跑",
        )
        code2, out2 = run_pytest(tmp, "-q")
        print(f"  注册后：exit={code2}  {out2.strip().splitlines()[-1]}")
        passed = (
            code1 == 0
            and "PytestUnknownMarkWarning: Unknown pytest.mark.smoke" in out1
            and "1 passed, 1 warning" in out1
            and code2 == 0
            and "PytestUnknownMarkWarning" not in out2
            and "1 passed" in out2
        )
        return ok("未注册有告警、注册后干净", passed)


# ---------------------------------------------------------------- 边界 4

TEST_ONE = """
def test_once():
    assert True
"""

TEST_THREE = """
import pytest


@pytest.mark.parametrize("_run", range(3))
def test_three_times(_run):
    assert True
"""


def case4_count() -> bool:
    """没有 pytest-repeat 时，--count 不可用，怎么跑三遍。"""
    banner("4", "同一用例跑两遍：--count 缺失时怎么绕")
    has_repeat = importlib.util.find_spec("pytest_repeat") is not None
    print(f"  pytest-repeat 已安装：{has_repeat}")
    with tempfile.TemporaryDirectory(prefix="ch12-case4-") as tmp:
        tmp = Path(tmp)
        write(tmp / "pytest.ini", "[pytest]")
        write(tmp / "test_repeat.py", TEST_ONE)
        code1, out1 = run_pytest(tmp, "--count=3", "-q")
        print(f"  pytest --count=3  ->  exit={code1}")
        print(excerpt(out1, "unrecognized arguments", after=1))
        write(tmp / "test_repeat.py", TEST_THREE)
        code2, out2 = run_pytest(tmp, "-q")
        print(f"  参数化 _run=range(3)  ->  exit={code2}  {out2.strip().splitlines()[-1]}")
        loop_tails = []
        for _ in range(3):
            code3, out3 = run_pytest(tmp, "-q")
            loop_tails.append(out3.strip().splitlines()[-1])
        print("  外层循环跑三次：" + " | ".join(loop_tails))
        passed = (
            code1 == 4
            and "unrecognized arguments: --count=3" in out1
            and code2 == 0
            and "3 passed" in out2
            and all("3 passed" in tail for tail in loop_tails)
        )
        if has_repeat:
            print("  本机装了 pytest-repeat，--count 那条应该成功；按未安装分支判失败。")
            passed = False
        return ok("--count 报错退出 4；parametrize(range(3)) 真跑 3 条", passed)


def main() -> int:
    results = []
    for name, fn in [
        ("边界 0 标记筛选", case0_real_markers),
        ("边界 1 session 状态", case1_session_state),
        ("边界 2 ids 缺失", case2_ids),
        ("边界 3 未注册 marker", case3_unknown_mark),
        ("边界 4 --count 缺失", case4_count),
    ]:
        try:
            results.append((name, fn()))
        except Exception as exc:  # 真跑失败就如实报，不吞
            print(f"[失败] {name} 抛异常：{type(exc).__name__}: {exc}")
            results.append((name, False))
    passed = sum(1 for _, good in results if good)
    print(f"\n{'=' * 68}\n汇总：{passed}/{len(results)} 通过")
    for name, good in results:
        print(f"  {'OK ' if good else '!! '}{name}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
