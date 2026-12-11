"""第 23 章补充实验：把「分层 + CLI + 退出码」压成一份不依赖 Playwright 的实现。

跑法::

    .\.venv\Scripts\python.exe labs/ch23-framework/ch23_extras.py
    .\.venv\Scripts\python.exe labs/ch23-framework/ch23_extras.py --only login
    .\.venv\Scripts\python.exe labs/ch23-framework/ch23_extras.py --env nope      # 退出码 2
    .\.venv\Scripts\python.exe labs/ch23-framework/ch23_extras.py --break-search  # 退出码 1
    .\.venv\Scripts\python.exe labs/ch23-framework/ch23_extras.py --demo          # 四个教学演示

分层和 fw_runner.py 一样：配置（本文件顶部的 ENVS/CASES）→ 执行器（run_case/execute）
→ 页面对象（LoginPage/TodoPage/SearchPage）→ 报告（to_markdown/to_junit）。

区别只在驱动：这里用标准库 urllib 直接打自带的迷你站，所以不需要装 Playwright、
不需要起浏览器，也能真跑、真发请求、真拿到耗时。页面对象的调用面
（open/submit/add/search/count）与 fw_pages.py 完全一致——这正是「换驱动不改页面」的证据。
"""

from __future__ import annotations

import argparse
import re
import sys
from contextlib import nullcontext
from dataclasses import dataclass, field
from http.cookiejar import CookieJar
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, build_opener
from xml.etree import ElementTree as ET

# Windows 上 stdout 被重定向时默认按 GBK 编码，中文报告会变成乱码；统一按 UTF-8 输出。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from labs._shared.mini_site import serve  # noqa: E402

# --- 配置层：纯数据。换环境、挑用例都只动这里，不碰代码。 -------------------

ENVS = {
    "local": {"base_url": "http://127.0.0.1:8000", "timeout": 5},
    "staging": {"base_url": "https://staging.example.com", "timeout": 10},
}
DEFAULT_ENV = "local"

CASES = [
    {"id": "login-ok", "title": "正确账号能登录", "action": "login",
     "params": {"username": "alice", "password": "secret"}, "expect": {"user": "alice"}},
    {"id": "login-wrong-password", "title": "密码错误停在登录页", "action": "login",
     "params": {"username": "alice", "password": "nope"}, "expect": {"error": "用户名或密码错误"}},
    {"id": "add-todo", "title": "新增待办后出现在列表", "action": "add_todo",
     "params": {"login": True, "title": "框架加的一条"}, "expect": {"contains": "框架加的一条"}},
    {"id": "search-hit", "title": "搜索能命中", "action": "search",
     "params": {"keyword": "测试"}, "expect": {"min_results": 1}},
    {"id": "guard-anonymous", "title": "未登录访问待办会被拦截", "action": "guard",
     "params": {}, "expect": {"path": "/login"}},
]


class ConfigError(ValueError):
    """配置不合法：环境名、用例 id、action 之一不对。"""


# 只做计数，用来证明「配置错误时没有构造驱动」。
DRIVERS = {"count": 0}


def pick_env(name: str | None) -> tuple[str, dict]:
    """环境解析。先查表，再决定要不要连——顺序就是「校验先于启动」。"""
    chosen = name or DEFAULT_ENV
    if chosen not in ENVS:
        raise ConfigError(f"环境 {chosen!r} 不存在，可选：{sorted(ENVS)}")
    return chosen, ENVS[chosen]


def select_cases(only: list[str] | None) -> list[dict]:
    """按 id 子串过滤。故意保持简单：`login` 会同时命中两条 login 用例。"""
    seen: set[str] = set()
    for case in CASES:
        case_id = case.get("id")
        if not case_id:
            raise ConfigError("每条用例都要有 id")
        if case_id in seen:
            raise ConfigError(f"用例 id 重复：{case_id}")
        seen.add(case_id)
        if case.get("action") not in HANDLERS:
            raise ConfigError(f"用例 {case_id} 的 action 未知：{case.get('action')!r}")
    if not only:
        return list(CASES)
    picked = [case for case in CASES if any(token in case["id"] for token in only)]
    if not picked:
        raise ConfigError(f"没有用例匹配 {only}")
    return picked


# --- 驱动层：唯一的「脏」地方。换 Playwright 只要换这一个类。 ----------------


class HttpDriver:
    """最小的 HTTP 驱动：cookie 自动带走，401 也把页面正文读出来。"""

    def __init__(self, base_url: str, timeout: float = 5):
        DRIVERS["count"] += 1
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self.final_url = ""
        self.body = ""
        self.requests = 0

    def _open(self, path: str, data: dict | None = None) -> "HttpDriver":
        self.requests += 1
        payload = urlencode(data).encode("utf-8") if data is not None else None
        try:
            with self.opener.open(self.base_url + path, data=payload, timeout=self.timeout) as resp:
                self.final_url, self.body = resp.geturl(), resp.read().decode("utf-8")
        except HTTPError as exc:  # 401 也要读正文，否则拿不到错误提示
            self.final_url, self.body = exc.geturl(), exc.read().decode("utf-8")
        return self

    def get(self, path: str) -> "HttpDriver":
        return self._open(path)

    def post(self, path: str, data: dict) -> "HttpDriver":
        return self._open(path, data)


class TraceDriver(HttpDriver):
    """包一层记录调用：用来看「页面对象到底发了哪些请求、用例有没有越层」。"""

    def __init__(self, base_url: str, timeout: float = 5):
        super().__init__(base_url, timeout)
        self.trace: list[tuple[str, str]] = []

    def get(self, path: str) -> "HttpDriver":
        self.trace.append(("GET", path))
        return super().get(path)

    def post(self, path: str, data: dict) -> "HttpDriver":
        self.trace.append(("POST", path))
        return super().post(path, data)


# --- 页面对象层：只暴露业务动作，用例里看不到 URL 与方法名。 -----------------


class LoginPage:
    path = "/login"

    def __init__(self, driver: HttpDriver):
        self.driver = driver

    def open(self) -> "LoginPage":
        self.driver.get(self.path)
        return self

    def submit(self, username: str, password: str) -> "LoginPage":
        self.driver.post("/login", {"username": username, "password": password})
        return self

    @property
    def error(self) -> str:
        match = re.search(r'data-testid="error"[^>]*>([^<]*)<', self.driver.body)
        return (match.group(1) if match else "").strip()

    def logged_in_as(self, name: str) -> bool:
        return f'data-testid="current-user">{name}<' in self.driver.body


class TodoPage:
    path = "/todos"

    def __init__(self, driver: HttpDriver):
        self.driver = driver

    def open(self) -> "TodoPage":
        self.driver.get(self.path)
        return self

    def add(self, title: str) -> "TodoPage":
        self.driver.post("/todos", {"title": title})
        return self

    def titles(self) -> list[str]:
        return [t.strip() for t in re.findall(r'data-testid="todo-item">([^<]*)<', self.driver.body)]


class SearchPage:
    path = "/search"

    def __init__(self, driver: HttpDriver):
        self.driver = driver

    def search(self, keyword: str) -> "SearchPage":
        self.driver.get(f"{self.path}?{urlencode({'q': keyword})}")
        return self

    def count(self) -> int:
        return len(re.findall(r'data-testid="result-item"', self.driver.body))


# --- 执行器：分派 action、收集 Result、汇总 Report。 -----------------------


@dataclass
class Result:
    case_id: str
    title: str
    ok: bool
    detail: str
    duration_ms: int = 0


@dataclass
class Report:
    env: str
    base_url: str
    results: list[Result] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for item in self.results if item.ok)

    @property
    def failed(self) -> int:
        return self.total - self.passed

    @property
    def ok(self) -> bool:
        return self.failed == 0


def do_login(driver, params, expect_spec) -> str:
    page = LoginPage(driver).open().submit(params["username"], params["password"])
    if expect_spec.get("error"):
        if expect_spec["error"] not in page.error:
            raise AssertionError(f"错误提示是 {page.error!r}")
        return "停在登录页并提示错误"
    if not page.logged_in_as(expect_spec["user"]):
        raise AssertionError(f"没看到用户 {expect_spec['user']!r}")
    return "登录成功"


def _ensure_login(driver: HttpDriver) -> None:
    """和 fw_runner._ensure_login 同款：需要登录态的用例先登录，别让用例自己拼 URL。"""
    LoginPage(driver).open().submit("alice", "secret")


def do_add_todo(driver, params, expect_spec) -> str:
    if params.get("login"):
        _ensure_login(driver)
    todo = TodoPage(driver).add(params["title"])
    if expect_spec["contains"] not in "\n".join(todo.titles()):
        raise AssertionError(f"列表里没有 {expect_spec['contains']!r}")
    return f"列表里有「{params['title']}」"


def do_search(driver, params, expect_spec) -> str:
    count = SearchPage(driver).search(params["keyword"]).count()
    if count < expect_spec.get("min_results", 0):
        raise AssertionError(f"只命中 {count} 条")
    return f"命中 {count} 条"


def do_guard(driver, params, expect_spec) -> str:
    driver.get("/todos")
    if expect_spec["path"] not in driver.final_url:
        raise AssertionError(f"停在 {driver.final_url}")
    return "被拦截回登录页"


HANDLERS = {
    "login": do_login,
    "add_todo": do_add_todo,
    "search": do_search,
    "guard": do_guard,
}


def run_case(driver, case: dict) -> Result:
    start = perf_counter()
    try:
        detail = HANDLERS[case["action"]](driver, case.get("params") or {}, case.get("expect") or {})
        ok = True
    except Exception as exc:  # noqa: BLE001
        ok = False
        detail = f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}"
    finally:
        driver.opener = build_opener(HTTPCookieProcessor(CookieJar()))  # 每条用例都从干净会话开始
    return Result(case["id"], case.get("title", ""), ok, detail, int((perf_counter() - start) * 1000))


def execute(driver, cases: list[dict]) -> list[Result]:
    return [run_case(driver, case) for case in cases]


# --- 报告层：同一份 Report，两种渲染。不引第三方库。 -----------------------


def to_markdown(report: Report) -> str:
    lines = [
        f"# 执行报告 · {report.env}",
        "",
        f"- 合计：{report.total} 条，通过 {report.passed}，失败 {report.failed}",
        "",
        "| 用例 | 结果 | 耗时 | 说明 |",
        "| --- | --- | --- | --- |",
    ]
    for item in report.results:
        lines.append(f"| {item.case_id} | {'通过' if item.ok else '失败'} | {item.duration_ms} ms | {item.detail} |")
    return "\n".join(lines) + "\n"


def to_junit(report: Report) -> str:
    suite = ET.Element("testsuite", {
        "name": f"web-{report.env}",
        "tests": str(report.total),
        "failures": str(report.failed),
        "errors": "0",
    })
    for item in report.results:
        case = ET.SubElement(suite, "testcase", {
            "classname": f"web.{report.env}",
            "name": item.case_id,
            "time": f"{item.duration_ms / 1000:.3f}",
        })
        if not item.ok:
            ET.SubElement(case, "failure", {"message": item.detail[:200]})
    return ET.tostring(suite, encoding="unicode")


def write_report(report: Report, path: str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(to_junit(report) if target.suffix.lower() == ".xml" else to_markdown(report), encoding="utf-8")
    return target


# --- CLI 层：参数解析 → 校验 → 起驱动 → 跑 → 退出码。 ----------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="跑 Web 用例（urllib 版，不需要 Playwright）")
    parser.add_argument("--env", default=None, help="默认取 DEFAULT_ENV")
    parser.add_argument("--only", nargs="*", default=None, help="只跑 id 命中这些关键字的用例")
    parser.add_argument("--base-url", default=None, help="覆盖环境里的 base_url")
    parser.add_argument("--report", default=None, help="写报告，.xml 结尾写 JUnit，其它写 Markdown")
    parser.add_argument("--break-search", action="store_true", help="故意让搜索用例失败，用来看退出码 1")
    parser.add_argument("--show-reports", action="store_true", help="把两种报告都打到屏幕上")
    parser.add_argument("--quiet", action="store_true", help="只打汇总，不打每条用例")
    parser.add_argument("--demo", action="store_true", help="跑四个教学演示（分层/退出码/报告/--only）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.demo:
        return demo()
    try:
        env_name, env_conf = pick_env(args.env)
        cases = select_cases(args.only)
        if args.break_search:
            cases = [dict(case) for case in cases]
            for case in cases:
                if case["id"] == "search-hit":
                    case["params"] = {"keyword": "不会命中的词"}
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    with (nullcontext(args.base_url) if args.base_url else serve()) as base_url:
        driver = HttpDriver(base_url, env_conf["timeout"])
        report = Report(env=env_name, base_url=driver.base_url, results=execute(driver, cases))

    for item in report.results:
        if args.quiet:
            continue
        print(f"[{'PASS' if item.ok else 'FAIL'}] {item.case_id:<22} {item.duration_ms:>4} ms  {item.detail}")
    print(f"\n合计 {report.total} 条，通过 {report.passed}，失败 {report.failed}（环境 {report.env} · {report.base_url}）")

    if args.show_reports:
        print("\n--- Markdown ---")
        print(to_markdown(report), end="")
        print("\n--- JUnit XML ---")
        print(to_junit(report)[:400])
    if args.report:
        print(f"报告已写入：{write_report(report, args.report)}")
    return 0 if report.ok else 1


def demo() -> int:
    print("== 1. 五条用例，一条命令 ==")
    first = main(["--show-reports"])

    print("\n== 2. 配置校验发生在构造驱动之前 ==")
    before = DRIVERS["count"]
    bad = main(["--env", "nope"])
    print(f"[证明] 这次失败没有构造驱动：构造次数 {DRIVERS['count'] - before}")

    print("\n== 3. 退出码 ==")
    print(f"[exit] 全通过        -> {first}")
    print(f"[exit] 配置错误      -> {bad}")
    print(f"[exit] 有用例失败    -> {main(['--break-search', '--quiet'])}")

    print("\n== 4. --only 是子串匹配 ==")
    for token in ("login", "login-ok"):
        ids = [case['id'] for case in select_cases([token])]
        print(f"[only] {token!r:<12} 命中 {len(ids)} 条：{ids}")

    print("\n== 5. 换驱动：页面对象一行不改，只多发了一层 trace ==")
    with serve() as base_url:
        driver = TraceDriver(base_url)
        LoginPage(driver).open().submit("alice", "secret")
        TodoPage(driver).add("再记一条")
    print("[trace] " + " -> ".join(f"{method} {path}" for method, path in driver.trace))
    print("[trace] 页面对象里没有 action 分支，用例里没有 URL 和请求方法——两边各管一层")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
