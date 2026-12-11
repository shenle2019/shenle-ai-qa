"""第 31 章补充实验：一条命令的四层数据（纯标准库，不连真机）。

为什么要有这个文件
    本章主体 app_framework.py 要连真机：没有手机就只剩一句「没有可用设备」。
    但「框架」的价值恰恰在设备之外——配置怎么解析、计划怎么生成、结果怎么汇总、
    退出码怎么算，这四件事都能离线跑完、打印出来、断言死。
    这里用假设备把四层各跑一遍，每一步都打印中间结构，证明「分层发生在数据里」。

四层（与 labs/ch31-framework/app_framework.py 一一对应）
    1. 配置层  config.yaml --load_config--> dict           app_framework.py:73-85
    2. 计划层  dict + cases.yaml --build_plan--> [PlanItem] 本章新增
    3. 执行层  [PlanItem] --run_case--> [RunRecord]         app_runner.py:88-101
    4. 汇总层  [RunRecord] --summarize/render--> 报告 + 退出码  main:133-139

跑法::

    .\\.venv\\Scripts\\python.exe labs\\ch31-framework\\ch31_extras.py
    .\\.venv\\Scripts\\python.exe labs\\ch31-framework\\ch31_extras.py --check

边界（先说清楚，免得被当成框架本体）
    - 只解析本章两个 YAML 文件用到的子集（一层键值 + 一层列表），不是通用 YAML；
      语义照 app_framework.load_config 实现，包括「配置问题抛 ConfigError」。
    - 假时钟给的耗时（1.5/1.5/2.0/0.5 秒）是写死的，不要当实测；真机数字在
      labs/ch31-framework/out/report.md。
"""

from __future__ import annotations

import sys
from dataclasses import asdict, dataclass
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):  # Windows 控制台默认 GBK，中文会炸
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.yaml"
REQUIRED = ("package", "activity", "cases")

# 每个动作的超时，抄自 labs/ch28-data-driven/app_runner.py:71 / 75 / 79 / 83
ACTION_TIMEOUT = {"login_ok": 25, "login_bad": 25, "photo": 25, "title": 10}

# 假时钟：故意与真机值（out/report.md 里的 5.6/5.6/5.4/2.3 秒）不同，防止被当实测
FAKE_SECONDS = {"login_ok": 1.5, "login_bad": 1.5, "photo": 2.0, "title": 0.5}

DEVICE_SERIAL = "FAKE-0001"


class ConfigError(ValueError):
    """配置问题。对应 app_framework.ConfigError（:24），不该走「用例失败」那条路。"""


class DeviceError(RuntimeError):
    """设备不可用。对应 labs/_shared/adb.py 的 AdbError（:22）。"""


# --------------------------------------------------------------------------
# 1. 配置层
# --------------------------------------------------------------------------
def _scalar(text: str):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    return int(text) if text.isdigit() else text


def parse_yaml_subset(text: str) -> dict:
    """只认这两个文件用到的写法；多一层嵌套就报错，不猜。"""
    data: dict = {}
    pending: list | None = None  # 正在收集的列表
    item: dict | None = None  # 当前列表项
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        body = line.strip()
        if not body or body.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if body.startswith("- "):
            if pending is None:
                raise ConfigError(f"第 {lineno} 行：列表项前面没有键")
            item = {}
            pending.append(item)
            key, sep, value = body[2:].partition(":")
            if not sep:
                raise ConfigError(f"第 {lineno} 行：不是 key: value")
            item[key.strip()] = _scalar(value)
            continue
        key, sep, value = body.partition(":")
        if not sep:
            raise ConfigError(f"第 {lineno} 行：不是 key: value")
        if indent == 0:
            item = None
            if value.strip():
                data[key.strip()] = _scalar(value)
                pending = None
            else:
                pending = []
                data[key.strip()] = pending
            continue
        if item is None:
            raise ConfigError(f"第 {lineno} 行：缩进对不上（父键没写？）")
        item[key.strip()] = _scalar(value)
    return data


def normalize(raw: dict, base_dir: Path) -> dict:
    """校验 + 补默认值。对应 app_framework.load_config 的 :75-84 那几行。"""
    for key in REQUIRED:
        if not raw.get(key):
            raise ConfigError(f"配置缺少 {key}")
    cases = Path(str(raw["cases"]))
    if not cases.is_absolute():  # 相对 config 文件，不是相对 cwd
        cases = (base_dir / cases).resolve()
    if not cases.is_file():
        raise ConfigError(f"用例文件不存在：{cases}")
    raw["cases"] = str(cases)
    raw.setdefault("device_timeout", 10)
    return raw


def load_config(path: Path = CONFIG_PATH) -> dict:
    path = Path(path)
    return normalize(parse_yaml_subset(path.read_text(encoding="utf-8")), path.parent)


def load_cases(path) -> list[dict]:
    data = parse_yaml_subset(Path(path).read_text(encoding="utf-8"))
    rows = data.get("cases") or []
    if not rows:
        raise ConfigError("用例清单为空")
    seen: set[str] = set()
    for row in rows:
        for key in ("id", "title", "action", "expect"):
            if not row.get(key):
                raise ConfigError(f"用例缺少 {key}：{row}")
        if row["id"] in seen:
            raise ConfigError(f"用例 id 重复：{row['id']}")
        seen.add(str(row["id"]))
    return rows


# --------------------------------------------------------------------------
# 2. 计划层
# --------------------------------------------------------------------------
@dataclass
class PlanItem:
    order: int
    case_id: str
    title: str
    action: str
    expect: str
    serial: str
    timeout: int


def discover(device_timeout) -> str:
    """找设备。真实现是 labs/_shared/adb.py:117 的 Device.first_online(timeout=...)。"""
    if not isinstance(device_timeout, int) or device_timeout <= 0:
        raise DeviceError(f"device_timeout 必须是正整数，拿到 {device_timeout!r}")
    return DEVICE_SERIAL


def build_plan(config: dict, cases: list[dict], *, only: str | None = None) -> list[PlanItem]:
    """把「配置 + 用例」压成一张执行计划：哪些用例、哪个设备、每步超时。

    `only` 的语义照抄 app_framework.run:95 —— 子串匹配，不是精确匹配，也不是 glob。
    """
    serial = discover(config["device_timeout"])
    plan: list[PlanItem] = []
    for case in cases:
        case_id = str(case["id"])
        if only and only not in case_id:  # 空字符串在这里等于「不过滤」
            continue
        action = str(case["action"])
        if action not in ACTION_TIMEOUT:  # 计划阶段就拦，不等到执行到一半才炸
            raise ConfigError(f"未知动作 {action}")
        plan.append(
            PlanItem(
                order=len(plan) + 1,
                case_id=case_id,
                title=str(case["title"]),
                action=action,
                expect=str(case["expect"]),
                serial=serial,
                timeout=ACTION_TIMEOUT[action],
            )
        )
    return plan


# --------------------------------------------------------------------------
# 3. 执行层（假设备）
# --------------------------------------------------------------------------
@dataclass
class RunRecord:
    case_id: str
    title: str
    ok: bool
    detail: str = ""
    seconds: float = 0.0
    actual: str = ""


class FakePage:
    """假页面：记录被调的方法，按 expect 回一段文本。真实现见 labs/ch26-page-object/login_page.py。"""

    def __init__(self, override: dict | None = None) -> None:
        self.calls: list[str] = []
        self.responses = {
            "登录成功": "登录成功",
            "用户名或密码错误": "用户名或密码错误",
            "ImageView": "ImageView 1080x1920",
            "登录联调 Demo": "登录联调 Demo",
        }
        self.responses.update(override or {})

    def open(self) -> "FakePage":
        self.calls.append("open()")
        return self

    def tap_correct(self) -> None:
        self.calls.append("tap_correct()")

    def tap_wrong(self) -> None:
        self.calls.append("tap_wrong()")

    def tap_photo(self) -> None:
        self.calls.append("tap_photo()")

    def wait_result(self, keyword: str, timeout: int) -> str:
        self.calls.append(f"wait_result({keyword!r}, timeout={timeout})")
        return self.responses.get(keyword, f"<未匹配 {keyword}>")

    def wait_text(self, keyword: str, timeout: int) -> str:
        self.calls.append(f"wait_text({keyword!r}, timeout={timeout})")
        return self.responses.get(keyword, f"<未匹配 {keyword}>")


def run_case(item: PlanItem, page: FakePage) -> RunRecord:
    """执行一条计划。判据照抄 app_runner.run_case:96 —— `expect in actual`。"""
    if item.action == "login_ok":
        page.tap_correct()
        actual = page.wait_result(item.expect, item.timeout)
    elif item.action == "login_bad":
        page.tap_wrong()
        actual = page.wait_result(item.expect, item.timeout)
    elif item.action == "photo":
        page.tap_photo()
        actual = page.wait_result(item.expect, item.timeout)
    elif item.action == "title":
        actual = page.wait_text(item.expect, item.timeout)
    else:  # 计划层已经拦过，这里只是兜底
        raise ConfigError(f"未知动作 {item.action}")
    ok = item.expect in actual
    detail = "" if ok else f"期望包含 {item.expect!r}，实际 {actual[:80]!r}"
    return RunRecord(item.case_id, item.title, ok, detail, FAKE_SECONDS[item.action], actual)


# --------------------------------------------------------------------------
# 4. 汇总层
# --------------------------------------------------------------------------
def summarize(records: list[RunRecord]) -> dict:
    passed = sum(1 for r in records if r.ok)
    return {"total": len(records), "passed": passed, "failed": len(records) - passed}


def render_markdown(summary: dict, records: list[RunRecord], serial: str, started_at: str) -> str:
    """照抄 Report.to_markdown（app_framework.py:55-70）：只做格式化，不做判断。"""
    lines = [
        "# APP 自动化执行报告",
        "",
        f"- 设备：{serial or '未知'}",
        f"- 开始时间：{started_at}",
        f"- 结果：共 {summary['total']} 条，通过 {summary['passed']}，失败 {summary['failed']}",
        "",
        "| 用例 | 标题 | 结果 | 耗时 | 说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for record in records:
        mark = "通过" if record.ok else "失败"
        detail = (record.detail or "").replace("|", "/")[:80]
        lines.append(
            f"| {record.case_id} | {record.title} | {mark} | {record.seconds:.1f}s | {detail} |"
        )
    return "\n".join(lines) + "\n"


def exit_code(summary: dict) -> int:
    """与 app_framework.main:139 同构。注意：0 条也返回 0。"""
    return 0 if summary["failed"] == 0 else 1


def exit_code_strict(summary: dict) -> int:
    """本章建议补上的那一行：一条都没跑不是通过。"""
    if summary["total"] == 0:
        return 2
    return 0 if summary["failed"] == 0 else 1


# --------------------------------------------------------------------------
# 编排：跑一层打一层
# --------------------------------------------------------------------------
def execute(config: dict, cases: list[dict], *, only=None, override=None):
    plan = build_plan(config, cases, only=only)
    page = FakePage(override).open()
    records = [run_case(item, page) for item in plan]
    return plan, page, records, summarize(records)


def rule(title: str) -> None:
    print()
    print(f"=== {title} ===")


def _width(text: str) -> int:
    """中文字符在终端占两格，用它对齐表格（str.ljust 只数字符，不数显示宽度）。"""
    return sum(2 if ord(ch) > 0x2E80 else 1 for ch in text)


def pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _width(text))


def print_plan(plan: list[PlanItem]) -> None:
    if not plan:
        print("  （计划为空：一条用例都不会执行）")
        return
    print(f"  {pad('#', 3)}{pad('用例', 16)}{pad('动作', 12)}{'超时':>4}  设备")
    for item in plan:
        print(
            f"  {pad(str(item.order), 3)}{pad(item.case_id, 16)}"
            f"{pad(item.action, 12)}{item.timeout:>3}s  {item.serial}"
        )
    print("  计划第一条的完整结构：")
    print(f"    {asdict(plan[0])}")


def print_records(records: list[RunRecord]) -> None:
    for record in records:
        mark = "PASS" if record.ok else "FAIL"
        line = f"  [{mark}] {record.case_id} {record.seconds:.1f}s actual={record.actual!r}"
        if record.detail:
            line += f"  {record.detail}"
        print(line)


def tour() -> int:
    print("四层：配置 → 计划 → 执行 → 汇总。每层都打印结构，看它是不是数据。")

    rule("1. 配置层：config.yaml -> dict")
    config = load_config()
    for key in ("package", "activity", "cases", "device_timeout"):
        print(f"  {key} = {config[key]!r}")
    print(f"  cases 是按 config 文件所在目录解析的绝对路径：{Path(config['cases']).is_absolute()}")
    cases = load_cases(config["cases"])
    print(f"  用例 {len(cases)} 条，id 顺序 = {[c['id'] for c in cases]}")

    rule("2. 计划层：配置 + 用例 -> 执行计划（还不碰设备）")
    plan = build_plan(config, cases)
    print_plan(plan)
    print("  超时来自动作（25/25/25/10），不是 config 里的 device_timeout=10；")
    print("  device_timeout 只用于找设备（app_framework.py:122），两件事别混。")

    rule("3. 执行层：[计划] -> [记录]（假设备；1.5/1.5/2.0/0.5s 是假时钟）")
    plan, page, records, summary = execute(config, cases)
    print_records(records)
    print(f"  假设备被调用的顺序 = {page.calls}")

    rule("4. 汇总层：[记录] -> summary / 报告 / 退出码")
    print(f"  summary = {summary}")
    print(f"  exit_code = {exit_code(summary)}")
    print("  报告前 7 行（假设备 FAKE-0001，只看形状，不是真机结果）：")
    report = render_markdown(summary, records, DEVICE_SERIAL, "2026-12-11 00:00:00")
    for line in report.splitlines()[:7]:
        print(f"    {line}")

    rule("5. 一条失败：photo 返回 TextView 时，退出码从 0 变 1")
    plan, page, records, summary = execute(config, cases, override={"ImageView": "TextView 0x276x0"})
    print_records(records)
    print(f"  summary = {summary}，exit_code = {exit_code(summary)}")
    report = render_markdown(summary, records, DEVICE_SERIAL, "2026-12-11 00:00:00")
    failed_line = next(line for line in report.splitlines() if "| 失败 |" in line)
    print(f"  报告里的失败行 = {failed_line}")

    rule("6. 配置坏掉：不该是退出码 1，应该是 2")
    probes = [
        ("缺 activity", {"package": "x", "cases": "../ch28-data-driven/cases.yaml"}),
        ("cases 文件不存在", {"package": "x", "activity": "y", "cases": "nope.yaml"}),
        ("缺 package", {"activity": "y", "cases": "../ch28-data-driven/cases.yaml"}),
    ]
    for label, raw in probes:
        try:
            normalize(dict(raw), CONFIG_PATH.parent)
        except ConfigError as exc:
            print(f"  [{pad(label, 18)}] -> ConfigError: {exc}  → 退出码 2")
    print("  本章 CLI 目前没接住这条：load_config 在 try 之外（app_framework.py:120），")
    print("  实测是 traceback + 退出码 1，与「用例失败」同码。")

    rule("7. --only 是子串匹配，空计划会假绿")
    for only in ("login", "o", "login-corrct", ""):
        plan = build_plan(config, cases, only=only)
        summary = summarize([RunRecord(i.case_id, i.title, True) for i in plan])
        print(
            f"  --only {only!r:<15} 命中 {len(plan)} 条 {[i.case_id for i in plan]}"
            f"  exit_code={exit_code(summary)}  strict={exit_code_strict(summary)}"
        )

    rule("8. 分层的证据：每层只加字段，不换身份")
    plan = build_plan(config, cases)
    records = [run_case(item, FakePage()) for item in plan]
    summary = summarize(records)
    print(f"  配置层 dict  字段 {sorted(config)}")
    print(f"  计划层 list  {len(plan)} 条，字段 {sorted(asdict(plan[0]))}")
    print(f"  记录层 list  {len(records)} 条，字段 {sorted(asdict(records[0]))}")
    print(f"  汇总层 dict  字段 {sorted(summary)} -> {summary}")
    same_count = len(plan) == len(records) == summary["total"]
    same_id = [i.case_id for i in plan] == [r.case_id for r in records]
    print(f"  条数守恒：plan {len(plan)} == records {len(records)} == total {summary['total']} → {same_count}")
    print(f"  id 守恒：{[i.case_id for i in plan]} → {same_id}")
    print()
    print("  结论：配置、计划、报告、退出码四层都能离线验；只有「actual 从哪来」要真机。")
    return 0


# --------------------------------------------------------------------------
# 自检
# --------------------------------------------------------------------------
def check() -> int:
    checks: list[tuple[str, bool]] = []

    def expect(label: str, ok: bool) -> None:
        checks.append((label, bool(ok)))

    config = load_config()
    expect("配置读到 package", config["package"] == "com.shenjiahang.logindemo")
    expect("activity 原样保留", str(config["activity"]).endswith(".LoginActivity"))
    expect("device_timeout 缺省 10", config["device_timeout"] == 10)
    expect(
        "cases 解析成绝对路径且指向 cases.yaml",
        Path(config["cases"]).is_absolute() and Path(config["cases"]).name == "cases.yaml",
    )
    cases = load_cases(config["cases"])
    expect(
        "用例 4 条且顺序固定",
        [c["id"] for c in cases] == ["login-correct", "login-wrong", "load-photo", "title-visible"],
    )

    plan = build_plan(config, cases)
    expect("计划 4 条", len(plan) == 4 and plan[0].case_id == "login-correct")
    expect("超时来自动作", [p.timeout for p in plan] == [25, 25, 25, 10])
    expect("计划里带着设备号", {p.serial for p in plan} == {DEVICE_SERIAL})
    expect("--only login 命中 2 条", len(build_plan(config, cases, only="login")) == 2)
    expect("--only o 命中 3 条（子串陷阱）", len(build_plan(config, cases, only="o")) == 3)
    expect("--only 空串不过滤", len(build_plan(config, cases, only="")) == 4)
    expect("--only 拼错命中 0 条", len(build_plan(config, cases, only="login-corrct")) == 0)

    _, _, records, summary = execute(config, cases)
    expect("全过 4/4/0", summary == {"total": 4, "passed": 4, "failed": 0})
    expect("全过退出码 0", exit_code(summary) == 0)
    expect("耗时用假时钟", [r.seconds for r in records] == [1.5, 1.5, 2.0, 0.5])

    _, _, records, summary = execute(config, cases, override={"ImageView": "TextView 0x276x0"})
    expect("一条失败 4/3/1", summary == {"total": 4, "passed": 3, "failed": 1})
    expect(
        "失败 detail 带期望与实际",
        "期望包含 'ImageView'" in records[2].detail and "TextView" in records[2].detail,
    )
    expect("一条失败退出码 1", exit_code(summary) == 1)
    report = render_markdown(summary, records, DEVICE_SERIAL, "t")
    expect("报告表头固定", report.splitlines()[6] == "| 用例 | 标题 | 结果 | 耗时 | 说明 |")
    expect("报告失败行有标记", "| load-photo |" in report and "| 失败 |" in report)

    dirty = RunRecord("x", "y", False, "a|b" * 40)
    md = render_markdown({"total": 1, "passed": 0, "failed": 1}, [dirty], DEVICE_SERIAL, "t")
    expect("detail 竖线换斜杠", "a/b" in md)
    expect("detail 截到 80 字", len(dirty.detail.replace("|", "/")[:80]) == 80)

    expect("0 条假绿（本章代码的缺口）", exit_code({"total": 0, "passed": 0, "failed": 0}) == 0)
    expect("0 条按建议判 2", exit_code_strict({"total": 0, "passed": 0, "failed": 0}) == 2)

    bad_configs = [
        ("缺 activity", {"package": "x", "cases": "../ch28-data-driven/cases.yaml"}),
        ("cases 文件不存在", {"package": "x", "activity": "y", "cases": "nope.yaml"}),
        ("缺 package", {"activity": "y", "cases": "../ch28-data-driven/cases.yaml"}),
    ]
    for label, raw in bad_configs:
        try:
            normalize(dict(raw), CONFIG_PATH.parent)
        except ConfigError:
            expect(f"{label} 抛 ConfigError", True)
        else:
            expect(f"{label} 抛 ConfigError", False)
    try:
        build_plan(config, [{"id": "x", "title": "t", "action": "screenshot", "expect": "e"}])
    except ConfigError as exc:
        expect("未知动作在计划层就拦", "未知动作" in str(exc))
    else:
        expect("未知动作在计划层就拦", False)
    try:
        discover(0)
    except DeviceError:
        expect("device_timeout=0 在找设备前就拦", True)
    else:
        expect("device_timeout=0 在找设备前就拦", False)

    for label, ok in checks:
        print(f"  [{'OK' if ok else 'FAIL'}] {label}")
    failed = [label for label, ok in checks if not ok]
    print()
    print(f"自检 {len(checks) - len(failed)}/{len(checks)} 通过")
    return 0 if not failed else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--check" in argv:
        return check()
    return tour()


if __name__ == "__main__":
    raise SystemExit(main())
