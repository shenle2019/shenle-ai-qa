"""第 28 章补充实验：不接手机，用纯标准库把「用例数据 -> 参数表 -> N 条用例 -> 假执行器 -> 报告」跑通。

跑法::

    .\\.venv\\Scripts\\python.exe labs\\ch28-data-driven\\ch28_extras.py

依赖只有标准库（csv / json / itertools / unicodedata）。本章的 ``app_runner`` 要 import PyYAML，
所以本文件不把它当依赖；第 7 段会在 PyYAML 装好时顺带验证真实 runner，装不上就打印「跳过」。

七段各自回答一个问题：

1) 一张内联 CSV 怎么变成参数表，空列读成了什么；
2) JSON 里的「动作 × 账号」怎么展开成 N 条，展开出来的东西有几条是冗余的；
3) 假执行器跑全量，哪条过、哪条挂、挂在哪句话上；
4) 中文、空值、重复 key 三种「数据本身的坑」；
5) expect 太短导致的假阳性；
6) action 拼错为什么会让结果条数少于用例条数；
7) 真实 ``app_runner`` 的加载与分派（有 PyYAML 才跑）。
"""

from __future__ import annotations

import csv
import io
import itertools
import json
import sys
from pathlib import Path
from unicodedata import east_asian_width

HERE = Path(__file__).resolve().parent

# 内联 CSV：一张表就是一批用例。空单元格用两个逗号表示，读进来是空字符串，不是 None。
LOGIN_CSV = """id,title,action,username,password,expect
login-ok,正确密码登录成功,login_ok,justin,123,登录成功
login-wrong,错误密码被拒绝,login_bad,justin,999,用户名或密码错误
login-expect-typo,预期和动作不匹配（故意留一条挂的）,login_ok,justin,999,登录成功
login-cn,中文账号也能登录,login_ok,张三,123,登录成功
photo,网络图片能渲染,photo,,,ImageView
title,首屏标题可见,title,,,登录联调 Demo
"""

# 少写一列：表头有 expect，最后一行只有 5 个值，DictReader 给的是 None 而不是空串。
MISSING_COL_CSV = """id,title,action,username,password,expect
login-no-expect,少写一列,login_ok,justin,123
"""

# JSON 矩阵：动作和账号分开写，展开靠 itertools.product，不在数据里复制粘贴。
MATRIX_JSON = """{
  "actions": ["login_ok", "login_bad"],
  "accounts": [["justin", "123"], ["zhangsan", "999"]],
  "expects": {"login_ok": "登录成功", "login_bad": "用户名或密码错误"}
}"""


def title(n: int, text: str) -> None:
    print(f"\n=== {n}) {text} ===")


# ---------- 假执行器：一张动作表，和 app_runner.handlers() 同形 ----------


def _login_ok(username: str, password: str) -> str:
    """假 App 的「登录（正确密码）」路径。

    真实 App 里这个按钮自带密码，``username``/``password`` 其实不进请求；这里故意让假执行器
    读它们，是为了让 CSV 里的参数列有可见的效果。
    """

    if password == "":
        return "请输入密码"
    return "登录成功" if password == "123" else "用户名或密码错误"


HANDLERS = {
    "login_ok": _login_ok,
    "login_bad": lambda username, password: "用户名或密码错误",
    "photo": lambda username, password: "ImageView 1080x1920",
    "title": lambda username, password: "登录联调 Demo",
}


def run_one(case: dict[str, str]) -> dict[str, str | bool]:
    """复刻 app_runner.run_case 的顺序：先查表（不在 try 里），再执行、再比字符串。"""

    handler = HANDLERS.get(case["action"])
    if handler is None:
        # app_runner.py:90-91 的 raise 也在 try 之前，属于「整批配置错」，不该降级成一条 FAIL
        raise KeyError(f"未知 action：{case['action']}")
    expected = case.get("expect")
    if expected is None:
        return dict(case, ok=False, detail="expect 缺失（None），拒绝断言")
    try:
        actual = handler(case.get("username") or "", case.get("password") or "")
    except Exception as exc:  # noqa: BLE001 - 失败要留在结果里，不能中断整批
        return dict(case, ok=False, detail=f"{type(exc).__name__}: {exc}")
    ok = expected in actual
    detail = "" if ok else f"期望包含 {expected!r}，实际 {actual!r}"
    return dict(case, ok=ok, detail=detail)


def stats(results: list[dict]) -> dict[str, int]:
    passed = sum(1 for r in results if r["ok"])
    return {"total": len(results), "passed": passed, "failed": len(results) - passed}


# ---------- 1) CSV -> 参数表 ----------


def demo_csv_table() -> list[dict[str, str]]:
    title(1, "内联 CSV -> 参数表：6 列、6 行，空列读成空字符串")
    rows = list(csv.DictReader(io.StringIO(LOGIN_CSV)))
    print(f"  列：{list(rows[0])}")
    print(f"  数据行：{len(rows)}")
    for index, row in enumerate(rows, 1):
        print(
            f"  {index}. {row['id']:<18} action={row['action']:<10}"
            f" username={row['username']!r:<9} password={row['password']!r:<6} expect={row['expect']!r}"
        )
    empty_cells = sum(1 for row in rows for value in row.values() if value == "")
    print(f"  空字符串单元格 {empty_cells} 个（'' 不是 None，见第 4 段）")
    return rows


# ---------- 2) JSON 矩阵 -> 笛卡尔积 ----------


def demo_matrix() -> list[dict[str, str]]:
    title(2, "JSON 矩阵 -> 笛卡尔积：2 个动作 × 2 个账号 = 4 条")
    matrix = json.loads(MATRIX_JSON)
    pairs = list(itertools.product(matrix["actions"], matrix["accounts"]))
    cases = [
        {
            "id": f"{action}-{username}",
            "title": f"{action} / {username}",
            "action": action,
            "username": username,
            "password": password,
            "expect": matrix["expects"][action],
        }
        for action, (username, password) in pairs
    ]
    print(f"  {len(matrix['actions'])} 个 action × {len(matrix['accounts'])} 个账号 = {len(cases)} 条")
    for case in cases:
        print(f"  {case['id']:<18} username={case['username']} expect={case['expect']}")
    ids = [case["id"] for case in cases]
    print(f"  id 由 action-username 拼出来，唯一 id {len(set(ids))} / {len(cases)} 个")
    distinct = {(case["action"], case["expect"]) for case in cases}
    print(f"  不同 (action, expect) 组合 {len(distinct)} 组，实际铺开 {len(cases)} 条"
          f" -> 冗余 {len(cases) - len(distinct)} 条")
    print("  冗余不一定是错：要的就是「动作 × 账号」的覆盖，但报告里要说清一行代表哪个组合")
    assert len(cases) == 4
    return cases


# ---------- 3) 跑全量 ----------


def demo_run_all(rows: list[dict[str, str]]) -> dict[str, int]:
    title(3, "假执行器跑全量：一条挂，其余照跑")
    results = [run_one(row) for row in rows]
    for result in results:
        flag = "PASS" if result["ok"] else "FAIL"
        print(f"  [{flag}] {result['id']:<18} {result['title']}")
        if result["detail"]:
            print(f"         +-- {result['detail']}")
    tail = stats(results)
    print(f"  summary = {tail}")
    assert tail["failed"] == 1, tail
    return tail


# ---------- 4) 中文 / 空值 / 重复 key ----------


def display_width(text: str) -> int:
    """终端里中文占两格：east_asian_width 为 W/F 的字符按 2 算。"""

    return sum(2 if east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def pad(text: str, width: int) -> str:
    return text + " " * (width - display_width(text))


def demo_chinese_width() -> None:
    title(4.1, "中文：len() 数的是字符，终端对齐要数显示宽度")
    sample = "登录成功"
    print(f"  len({sample!r}) = {len(sample)}，显示宽度 = {display_width(sample)}")
    print("  用 f-string 的 :<12 补空格（按字符数补）：")
    for text in ("login-ok", "登录成功", "login-cn"):
        print(f"    |{text:<12}|")
    print("  按显示宽度补同样的 12 格：")
    for text in ("login-ok", "登录成功", "login-cn"):
        print(f"    |{pad(text, 12)}|")
    for text in ("login-ok", "登录成功"):
        assert display_width(pad(text, 12)) == 12


def demo_empty_value() -> None:
    title(4.2, "空值：空字符串、缺失列、以及「空 expect 恒真」")
    rows = list(csv.DictReader(io.StringIO(LOGIN_CSV)))
    photo = next(row for row in rows if row["id"] == "photo")
    print(f"  photo 行的 username={photo['username']!r} password={photo['password']!r}（空串，合法）")

    missing = list(csv.DictReader(io.StringIO(MISSING_COL_CSV)))[0]
    print(f"  少写一列时 expect={missing['expect']!r}（None，不是空串）")

    print(f"  '' in '任意文字' -> {'' in '任意文字'}   空 expect 会让每条用例都 PASS")
    try:
        None in "任意文字"  # type: ignore[operator]
    except TypeError as exc:
        print(f"  None in '任意文字' -> TypeError: {exc}")
    print("  app_runner 在 load_cases 里用 if not item.get(key) 把这两种都挡在加载期")


def demo_duplicate_key() -> None:
    title(4.3, "重复 key：json 默认后者覆盖，要自己用钩子拦")
    raw = '{"id": "a", "expect": "登录成功", "expect": "首页"}'
    print(f"  json.loads 默认 -> {json.loads(raw)}  （前一个 expect 悄悄没了）")

    def no_dup(pairs: list[tuple[str, object]]) -> dict[str, object]:
        seen: dict[str, object] = {}
        for key, value in pairs:
            if key in seen:
                raise ValueError(f"重复 key：{key}")
            seen[key] = value
        return seen

    try:
        json.loads(raw, object_pairs_hook=no_dup)
    except ValueError as exc:
        print(f"  object_pairs_hook -> ValueError: {exc}")

    rows = list(csv.DictReader(io.StringIO(LOGIN_CSV)))
    duplicated = rows + [dict(rows[0])]
    ids = [row["id"] for row in duplicated]
    print(f"  CSV 里复制一行：{len(duplicated)} 条用例，唯一 id {len(set(ids))} 个"
          f" -> 重复 {len(duplicated) - len(set(ids))} 条")
    print("  app_runner.load_cases 遇到重复 id 直接抛 CaseError，不让它进报告")


# ---------- 5) expect 太短 ----------


def demo_short_expect() -> None:
    title(5, "expect 太短：'登录' 会命中 '登录失败'")
    for expect, actual in (("登录", "登录失败，请重试"), ("登录成功", "登录失败，请重试")):
        print(f"  expect={expect!r:<8} actual={actual!r:<14} -> {expect in actual}")
    print("  片段越短越稳、也越容易假阳性；判断标准是「这句话能不能区分成功和失败」")


# ---------- 6) action 拼错 ----------


def demo_action_typo() -> None:
    title(6, "action 拼错：整批停在第 2 条，结果条数少于用例条数")
    batch = [
        {"id": "a-ok", "title": "第 1 条正常", "action": "title", "expect": "登录联调 Demo"},
        {"id": "b-typo", "title": "第 2 条 action 拼错", "action": "login", "expect": "登录成功"},
        {"id": "c-ok", "title": "第 3 条本该照跑", "action": "title", "expect": "登录联调 Demo"},
    ]
    done: list[dict] = []
    try:
        for case in batch:
            result = run_one(case)
            done.append(result)
            print(f"  第 {len(done)} 条 {case['id']:<8} -> {'PASS' if result['ok'] else 'FAIL'}")
    except KeyError as exc:
        print(f"  第 {len(done) + 1} 条 {batch[len(done)]['id']:<8} -> KeyError: {exc.args[0]}")
    print(f"  结果条数 {len(done)} / 用例条数 {len(batch)}")
    print("  结果条数小于用例条数 = 异常从批处理里穿透了，先查 action 有没有注册")


# ---------- 7) 真实 app_runner ----------


def demo_real_runner() -> None:
    title(7, "真实 app_runner：加载 cases.yaml，再用假动作表跑一遍")
    sys.path.insert(0, str(HERE))
    try:
        import app_runner  # noqa: PLC0415 - 故意放在函数里，缺 PyYAML 时只跳过这一段
    except Exception as exc:  # noqa: BLE001
        print(f"  跳过：{type(exc).__name__}: {exc}（没装 PyYAML）")
        return

    cases = app_runner.load_cases(HERE / "cases.yaml")
    print(f"  cases.yaml -> {len(cases)} 条：{[(case.id, case.action) for case in cases]}")

    canned = {
        "login_ok": 'HTTP 200\n{"code": 100, "msg": "登录成功"}',
        "login_bad": 'HTTP 401\n{"code": 401, "msg": "用户名或密码错误"}',
        "photo": "ImageView 1080x1920",
        "title": "登录联调 Demo",
    }
    table = {name: (lambda case, text=text: text) for name, text in canned.items()}
    results = app_runner.run_all(cases, None, table)
    for result in results:
        print(f"  [{'PASS' if result.ok else 'FAIL'}] {result.case_id:<15} {result.title}")
    print(f"  summary = {app_runner.summary(results)}")

    broken = dict(table)
    broken["title"] = lambda case: "首页"
    result = app_runner.run_case(cases[3], None, broken)
    print(f"  首屏换成「首页」: ok={result.ok} detail={result.detail!r}")

    short = app_runner.Case("x", "t", "title", "登录")
    result = app_runner.run_case(short, None, table)
    print(f"  expect='登录' 对 '登录成功' -> ok={result.ok}（第 5 段的假阳性在真实 runner 上同样成立）")


def main() -> int:
    print(f"第 28 章补充实验：{Path(__file__).name}")
    rows = demo_csv_table()
    demo_matrix()
    demo_run_all(rows)
    demo_chinese_width()
    demo_empty_value()
    demo_duplicate_key()
    demo_short_expect()
    demo_action_typo()
    demo_real_runner()
    print("\n全部检查完成：exit 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
