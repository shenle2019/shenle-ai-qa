"""第 18 章补充演示：定位配置的解析、校验、回退与歧义。

只用标准库，不启动浏览器。脚本自己带两样东西：

1. 一个 YAML 子集解析器，只认 locators.yaml 用到的「两级缩进 + 行内 {}」；
2. 一个内存 DOM 和定位器，count/first/nth/strict 的行为对齐 Playwright。

四个演示：

    A 解析并校验真实的 locators.yaml，再拿一份写坏的配置做对照；
    B 优先级回退：primary 落空后用 fallback，以及它为什么会静默改判；
    C 命中多个元素：strict 直接报错，first/nth 各取一个；
    D 同一个按钮的三种写法，用三次「改版」看谁还活着。

跑法::

    .\\venv\\Scripts\\python.exe labs\\ch18-locators\\ch18_extras.py

末尾统一断言，任何一条不满足抛 AssertionError，退出码非 0。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Windows 控制台默认编码不一定是 UTF-8；先固定，避免中文输出报 UnicodeEncodeError。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "locators.yaml"

# 与 registry.py 的 ALLOWED 保持一致：白名单是配置和代码之间唯一的契约。
ALLOWED_BY = {"testid", "role", "label", "text", "placeholder", "css"}
SPEC_FIELDS = {"by", "value", "role", "name", "exact"}


class ConfigError(ValueError):
    """配置本身写错了（语法、字段、类型）。"""


class AmbiguousLocator(LookupError):
    """命中多个元素，而这一步要求唯一。"""


# ------------------------------------------------------------------ YAML 子集
#
# 不引 PyYAML 有两个原因：一是本章要求只用标准库；二是解析器自己写一遍，
# 才能看见「重复 key 被默默覆盖」这种事发生在哪一行。


class Issue:
    def __init__(self, lineno: int, level: str, message: str) -> None:
        self.lineno = lineno
        self.level = level
        self.message = message

    def __str__(self) -> str:
        return f"第 {self.lineno:>2} 行 [{self.level}] {self.message}"


class Parsed:
    def __init__(self) -> None:
        self.data: dict[str, dict | None] = {}
        self.lines: dict[tuple[str, str], int] = {}
        self.page_line: dict[str, int] = {}
        self.issues: list[Issue] = []
        # 重复 key 的后一次出现：不写进 data，但留在这里给演示用。
        self.duplicates: list[tuple[str, str, int, dict]] = []


def strip_comment(line: str) -> str:
    """去掉行尾注释，但别把引号里的 # 当注释（css 的 '#id' 很常见）。"""
    out: list[str] = []
    quote = ""
    for index, char in enumerate(line):
        if quote:
            out.append(char)
            if char == quote:
                quote = ""
            continue
        if char in "'\"":
            quote = char
            out.append(char)
            continue
        if char == "#" and (index == 0 or line[index - 1].isspace()):
            break
        out.append(char)
    return "".join(out)


def split_top(text: str, sep: str = ",") -> list[str]:
    """按 sep 切分，但跳过引号和括号内部。"""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote = ""
    for char in text:
        if quote:
            buf.append(char)
            if char == quote:
                quote = ""
            continue
        if char in "'\"":
            quote = char
            buf.append(char)
            continue
        if char in "{[(":
            depth += 1
        elif char in "}])":
            depth -= 1
        if char == sep and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(char)
    if buf:
        parts.append("".join(buf))
    return [part.strip() for part in parts if part.strip()]


def scalar(raw: str):
    """复刻 YAML 1.1 的标量规则：on/off/yes/no 是布尔，纯数字是整数。

    这一条不是洁癖：locators.yaml 里写 `value: on`，读回来就是 True，
    后面 f"text={value}" 会拼出 'True'，定位必然落空。
    """
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        return raw[1:-1]
    low = raw.lower()
    if low in {"true", "on", "yes"}:
        return True
    if low in {"false", "off", "no"}:
        return False
    if low in {"null", "~", ""}:
        return None
    if raw.lstrip("-").isdigit():
        return int(raw)
    return raw


def parse_flow(body: str, lineno: int) -> dict:
    """解析 `{ by: label, value: 用户名 }` 这种行内映射。"""
    body = body.strip()
    if not (body.startswith("{") and body.endswith("}")):
        raise ConfigError(f"第 {lineno} 行：定位器要写成行内映射 {{ by: ..., value: ... }}")
    result: dict = {}
    for part in split_top(body[1:-1]):
        name, sep, value = part.partition(":")
        if not sep:
            raise ConfigError(f"第 {lineno} 行：{part!r} 缺少冒号")
        result[name.strip()] = scalar(value)
    return result


def parse(text: str) -> Parsed:
    """只认两种结构：`页面:` 顶格，`名称: { ... }` 缩进两格。"""
    parsed = Parsed()
    page: str | None = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = strip_comment(raw).rstrip()
        if not line.strip():
            continue
        if line[0] not in " \t":
            name, sep, rest = line.partition(":")
            name = name.strip()
            if not sep or not name:
                raise ConfigError(f"第 {lineno} 行：页面行要写成「页面名:」")
            if name in parsed.data:
                parsed.issues.append(Issue(lineno, "错误", f"页面 {name!r} 重复定义（首次在第 {parsed.page_line[name]} 行）"))
                page = None
                continue
            page = name
            parsed.page_line[name] = lineno
            parsed.data[name] = None
            if rest.strip():
                raise ConfigError(f"第 {lineno} 行：页面名后面不该有内容 {rest.strip()!r}")
            continue

        if page is None:
            raise ConfigError(f"第 {lineno} 行：缩进行出现在任何页面之前（或跟在重复页面上）")
        name, sep, rest = line.strip().partition(":")
        name = name.strip()
        if not sep or not name:
            raise ConfigError(f"第 {lineno} 行：定位器行要写成「名称: { ... }」")
        spec = parse_flow(rest, lineno)
        bucket = parsed.data[page]
        if bucket is None:
            bucket = parsed.data[page] = {}
        if name in bucket:
            parsed.issues.append(
                Issue(lineno, "错误", f"{page}.{name} 重复定义（首次在第 {parsed.lines[(page, name)]} 行）")
            )
            parsed.duplicates.append((page, name, lineno, spec))
            continue
        bucket[name] = spec
        parsed.lines[(page, name)] = lineno
    return parsed


def count_locators(parsed: Parsed) -> int:
    return sum(len(items) for items in parsed.data.values() if items)


# ------------------------------------------------------------------ 校验规则


def validate(parsed: Parsed) -> list[Issue]:
    """把「能读进来」升级成「能放心用」：缺字段、拼错、类型不对都算问题。"""
    issues = list(parsed.issues)
    for page, items in parsed.data.items():
        if items is None:
            issues.append(Issue(parsed.page_line[page], "错误", f"页面 {page!r} 下面没有任何定位器"))
            continue
        for name, spec in items.items():
            lineno = parsed.lines[(page, name)]
            where = f"{page}.{name}"
            for field in sorted(set(spec) - SPEC_FIELDS):
                issues.append(Issue(lineno, "警告", f"{where} 有未知字段 {field!r}（拼错了？）"))
            by = spec.get("by")
            if by is None:
                issues.append(Issue(lineno, "错误", f"{where} 缺少 by"))
            elif by not in ALLOWED_BY:
                issues.append(Issue(lineno, "错误", f"{where}.by={by!r} 不在白名单 {sorted(ALLOWED_BY)}"))
            if by == "role":
                if "role" not in spec:
                    issues.append(Issue(lineno, "错误", f"{where} 用 by=role 却没写 role"))
                if "value" in spec:
                    issues.append(Issue(lineno, "警告", f"{where} 用 by=role 时 value 不参与定位"))
            elif by in ALLOWED_BY:
                if "value" not in spec:
                    issues.append(Issue(lineno, "错误", f"{where} 缺少 value"))
                else:
                    value = spec["value"]
                    if isinstance(value, bool) or not isinstance(value, str):
                        issues.append(
                            Issue(lineno, "错误", f"{where}.value 必须是字符串，实际 {type(value).__name__} {value!r}")
                        )
                    elif not value.strip():
                        issues.append(Issue(lineno, "错误", f"{where}.value 是空字符串"))
                if "role" in spec:
                    issues.append(Issue(lineno, "警告", f"{where} 写了 role 但 by={by}，role 会被忽略"))
            if "exact" in spec and not isinstance(spec["exact"], bool):
                issues.append(Issue(lineno, "错误", f"{where}.exact 必须是 true/false，实际 {spec['exact']!r}"))
    return issues


def show_issues(issues: list[Issue]) -> tuple[int, int]:
    errors = sum(1 for item in issues if item.level == "错误")
    warnings = len(issues) - errors
    for item in sorted(issues, key=lambda issue: issue.lineno):
        print("  " + str(item))
    print(f"  合计 {len(issues)} 个问题（{errors} 错误 / {warnings} 警告）")
    return errors, warnings


def fmt_spec(spec: dict) -> str:
    by = spec.get("by")
    if by == "role":
        return f"role:{spec.get('role')}[{spec.get('name', '*')}]"
    return f"{by}:{spec.get('value')}"


# ------------------------------------------------------------------ 内存 DOM


class Node:
    def __init__(self, tag: str, text: str = "", children: list["Node"] | None = None, **attrs) -> None:
        self.tag = tag
        self.text = text
        self.attrs = attrs
        self.children = list(children or [])
        self.parent: Node | None = None
        for child in self.children:
            child.parent = self

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def classes(self) -> list[str]:
        return self.attrs.get("class", "").split()


def node(tag: str, text: str = "", cls: str | None = None, children: list[Node] | None = None, **attrs) -> Node:
    if cls:
        attrs["class"] = cls
    return Node(tag, text=text, children=children, **attrs)


def normalize(text: str) -> str:
    return " ".join(text.split())


def text_matches(haystack: str, needle: str, exact: bool) -> bool:
    haystack, needle = normalize(haystack), normalize(needle)
    return haystack == needle if exact else needle.casefold() in haystack.casefold()


IMPLIED_ROLE = {
    "button": "button",
    "a": "link",
    "input": "textbox",
    "textarea": "textbox",
    "select": "combobox",
    "li": "listitem",
    "ul": "list",
    "h1": "heading",
    "h2": "heading",
}


def role_of(target: Node) -> str:
    explicit = target.attrs.get("role")
    if explicit:
        return explicit
    if target.tag == "input":
        return {"checkbox": "checkbox", "radio": "radio"}.get(target.attrs.get("type", "text"), "textbox")
    return IMPLIED_ROLE.get(target.tag, target.tag)


def accessible_name(target: Node) -> str:
    return target.attrs.get("aria-label") or target.attrs.get("label") or target.text


_SIMPLE = re.compile(r"^(?P<tag>[a-zA-Z][\w-]*)?(?P<rest>(?:[.#][\w-]+|\[[^\]]+\])*)$")
_PART = re.compile(r"[.#]([\w-]+)|\[([^\]]+)\]")


def selector_chain(selector: str) -> list[tuple[str | None, str]]:
    """把 `div.a > form button` 拆成 [(None,'div.a'), ('>','form'), (' ','button')]。"""
    tokens: list[tuple[str | None, str]] = []
    buf = ""
    combinator: str | None = None
    index = 0
    while index < len(selector):
        char = selector[index]
        if char == ">":
            tokens.append((combinator, buf.strip()))
            buf, combinator = "", ">"
        elif char.isspace():
            ahead = index
            while ahead < len(selector) and selector[ahead].isspace():
                ahead += 1
            if ahead < len(selector) and selector[ahead] == ">":
                index = ahead
                continue
            if buf.strip():
                tokens.append((combinator, buf.strip()))
                buf, combinator = "", " "
        else:
            buf += char
        index += 1
    if buf.strip():
        tokens.append((combinator, buf.strip()))
    return [token for token in tokens if token[1]]


def match_simple(target: Node, selector: str) -> bool:
    matched = _SIMPLE.match(selector)
    if not matched:
        raise ConfigError(f"模拟器不支持的选择器：{selector!r}")
    tag, rest = matched.group("tag"), matched.group("rest") or ""
    if tag and target.tag != tag:
        return False
    for part in _PART.finditer(rest):
        mark, name = part.group(0)[0], part.group(1)
        if mark == "#":
            if target.attrs.get("id") != name:
                return False
        elif mark == ".":
            if name not in target.classes():
                return False
        else:
            field, _, want = (part.group(2) or "").partition("=")
            if target.attrs.get(field.strip()) != want.strip().strip("'\""):
                return False
    return True


def match_chain(target: Node, tokens: list[tuple[str | None, str]]) -> bool:
    combinator, simple = tokens[-1]
    if not match_simple(target, simple):
        return False
    if len(tokens) == 1:
        return True
    if combinator == ">":
        return target.parent is not None and match_chain(target.parent, tokens[:-1])
    ancestor = target.parent
    while ancestor is not None:
        if match_chain(ancestor, tokens[:-1]):
            return True
        ancestor = ancestor.parent
    return False


class FakeLocator:
    def __init__(self, nodes: list[Node], desc: str) -> None:
        self.nodes = nodes
        self.desc = desc

    def count(self) -> int:
        return len(self.nodes)

    def all(self) -> list[Node]:
        return list(self.nodes)

    def first(self) -> "FakeLocator":
        return FakeLocator(self.nodes[:1], f"{self.desc}.first")

    def nth(self, index: int) -> "FakeLocator":
        return FakeLocator(self.nodes[index : index + 1], f"{self.desc}.nth({index})")

    def filter_text(self, needle: str) -> "FakeLocator":
        return FakeLocator([item for item in self.nodes if needle in item.text], f"{self.desc}.filter(has_text={needle!r})")

    def texts(self) -> list[str]:
        return [item.text for item in self.nodes]

    def click(self) -> Node:
        """对齐 Playwright：strict 模式下命中数不等于 1 就报错，不会自己挑一个。"""
        if len(self.nodes) != 1:
            detail = " | ".join(item.text or item.tag for item in self.nodes)
            raise AmbiguousLocator(f"strict mode violation: {self.desc} resolved to {len(self.nodes)} elements ({detail})")
        return self.nodes[0]


class FakePage:
    def __init__(self, root: Node) -> None:
        self.root = root

    def locate(self, spec: dict) -> FakeLocator:
        by = spec.get("by")
        if by not in ALLOWED_BY:
            raise ConfigError(f"不支持的定位方式 {by!r}")
        if by == "testid":
            nodes = [item for item in self.root.walk() if item.attrs.get("data-testid") == spec.get("value")]
            desc = f"get_by_test_id({spec.get('value')!r})"
        elif by == "role":
            name = spec.get("name")
            exact = spec.get("exact", False)
            nodes = [
                item
                for item in self.root.walk()
                if role_of(item) == spec.get("role")
                and (name is None or text_matches(accessible_name(item), name, exact))
            ]
            desc = f"get_by_role({spec.get('role')!r}, name={name!r})"
        elif by == "label":
            nodes = [item for item in self.root.walk() if item.attrs.get("label") == spec.get("value")]
            desc = f"get_by_label({spec.get('value')!r})"
        elif by == "text":
            # 近似：只认没有子元素的节点，避免父 div 把整段文字也算一次命中。
            exact = spec.get("exact", False)
            nodes = [
                item
                for item in self.root.walk()
                if not item.children and item.text and text_matches(item.text, spec.get("value", ""), exact)
            ]
            desc = f"get_by_text({spec.get('value')!r})"
        elif by == "placeholder":
            nodes = [item for item in self.root.walk() if item.attrs.get("placeholder") == spec.get("value")]
            desc = f"get_by_placeholder({spec.get('value')!r})"
        else:
            nodes = [item for item in self.root.walk() if match_chain(item, selector_chain(spec.get("value", "")))]
            desc = f"locator({spec.get('value')!r})"
        return FakeLocator(nodes, desc)


# ------------------------------------------------------------------ 输出工具


def section(title: str) -> None:
    print()
    print("=" * 74)
    print(title)
    print("=" * 74)


def width(text: str) -> int:
    return sum(2 if ord(char) > 127 else 1 for char in text)


def pad(text: str, size: int) -> str:
    return text + " " * max(size - width(text), 0)


CHECKS: list[tuple[str, bool]] = []


def check(label: str, ok: bool) -> None:
    CHECKS.append((label, ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")


# ------------------------------------------------------------------ A 解析与校验


BROKEN = """\
login:
  username: { by: label, value: 用户名 }
  password: { by: labe, value: 密码 }
  submit: { by: role, name: 登录 }
  error: { by: testid, valeu: error }
  error: { by: css, value: '#err' }
todos:
  add: { by: text, value: on }
  pick: { by: css, value: 123 }
profile:
"""


def demo_parse() -> None:
    section("A. 解析与校验：先读真文件，再读一份写坏的")

    parsed = parse(CONFIG.read_text(encoding="utf-8"))
    print(f"文件 {CONFIG.relative_to(HERE.parent.parent).as_posix()}")
    for page, items in parsed.data.items():
        keys = "  ".join(f"{name}={fmt_spec(spec)}" for name, spec in (items or {}).items())
        print(f"  {pad(page, 9)}({len(items or {})}) {keys}")
    print(f"  汇总：{len(parsed.data)} 个页面 / {count_locators(parsed)} 个定位器")

    real_issues = validate(parsed)
    print(f"  校验：{'0 错误 0 警告' if not real_issues else str(len(real_issues)) + ' 个问题'}")
    if real_issues:
        show_issues(real_issues)

    print()
    print("同一套规则跑一份写坏的配置（只在内存里，不落盘）：")
    broken = parse(BROKEN)
    issues = validate(broken)
    show_issues(issues)
    check("真配置 16 个定位器、0 问题", count_locators(parsed) == 16 and not real_issues)
    check("坏配置至少报出 6 个问题", len(issues) >= 6)

    # 重复 key 是这里最阴的一条：普通 dict 更新只会留下最后一个，谁都不吭声。
    naive: dict[str, dict] = {}
    for page, items in broken.data.items():
        naive[page] = dict(items or {})
    for page, name, _lineno, spec in broken.duplicates:
        naive[page][name] = spec
    print()
    print("重复 key 的两种处理：")
    print(f"  朴素 dict 覆盖后      login.error = {naive['login']['error']}")
    print(f"  保留首次并报错        login.error = {broken.data['login']['error']}")
    print("  同一份文件，读出来的定位器不是同一个——这就是为什么校验要报行号，而不是只报 key。")
    check("重复定义被记录且指向第 6 行", broken.duplicates and broken.duplicates[0][2] == 6)


# ------------------------------------------------------------------ B 优先级回退


def build_workspace() -> Node:
    search_panel = node(
        "div",
        cls="panel",
        id="search-panel",
        children=[
            node("input", id="search-box", placeholder="搜索任务"),
            node("button", "搜索"),
        ],
    )
    task_form = node(
        "div",
        cls="panel",
        id="task-form",
        children=[
            node("label", "任务名"),
            node("input", id="task-title"),
            node("button", "保存草稿"),
            node("button", "提交"),
        ],
    )
    return node("div", id="app", children=[search_panel, task_form])


GOOD_FALLBACK = {
    "by": "testid",
    "value": "search-input",
    "fallback": [{"by": "placeholder", "value": "搜索任务"}],
}

BAD_FALLBACK = {
    "by": "testid",
    "value": "task-submit",
    "fallback": [{"by": "text", "value": "保存"}],
}


def resolve_with_fallback(page: FakePage, spec: dict) -> tuple[FakeLocator, dict, int]:
    """按顺序试 primary、fallback[0]、fallback[1]……第一个有命中的就用。"""
    rungs = [{key: spec[key] for key in ("by", "value", "role", "name", "exact") if key in spec}]
    rungs.extend(spec.get("fallback", []))
    for index, rung in enumerate(rungs, 1):
        locator = page.locate(rung)
        hit = locator.count()
        detail = " ".join(f"{key}={value!r}" for key, value in rung.items())
        print(f"  [{index}/{len(rungs)}] {pad(detail, 40)} → 命中 {hit}，{'采用' if hit else '落空'}")
        if hit:
            return locator, rung, index
    raise ConfigError(f"primary 和 fallback 都没命中：{spec!r}")


def demo_fallback() -> None:
    section("B. 优先级回退：primary 落空之后用 fallback")
    page = FakePage(build_workspace())
    print("  registry.py 现在只认单个 spec；下面是本章建议的扩展形状：")
    for line in (
        "  todos.search:",
        "    by: testid",
        "    value: search-input",
        "    fallback:",
        "      - { by: placeholder, value: 搜索任务 }",
    ):
        print(line)

    print()
    print("场景 1：testid 改名了，placeholder 还是同一个元素")
    good, rung, level = resolve_with_fallback(page, GOOD_FALLBACK)
    print(f"  落在第 {level} 级：{good.desc}")
    print(f"  元素 = <{good.all()[0].tag} placeholder={good.all()[0].attrs.get('placeholder')}>")

    print()
    print("场景 2：testid 被删了，fallback 只剩一句文案")
    bad, _rung, bad_level = resolve_with_fallback(page, BAD_FALLBACK)
    element = bad.all()[0]
    print(f"  落在第 {bad_level} 级：{bad.desc}")
    print(f"  元素 = <{element.tag}> {element.text}")
    print(f"  ！它不是「提交任务」，用例却会继续往下跑")
    check("场景 1 回退到同一个搜索框", level == 2 and good.all()[0].attrs.get("id") == "search-box")
    check("场景 2 回退命中的是保存草稿而不是提交", element.text == "保存草稿")
    print()
    print("回退链不会让用例变红，它只会把「元素没了」翻译成「点到了别处」。")


# ------------------------------------------------------------------ C 命中多个


def build_todos(order: list[str]) -> Node:
    items = [node("li", title, **{"data-testid": "todo-item"}) for title in order]
    return node("ul", children=items)


def demo_ambiguity() -> None:
    section("C. 命中多个元素：strict 报错，还是取第一个")
    page = FakePage(build_todos(["写测试", "跑测试", "写文档"]))
    locator = page.locate({"by": "testid", "value": "todo-item"})
    print(f"  get_by_test_id('todo-item') → {locator.count()} 个：{' | '.join(locator.texts())}")
    print()
    print(f"  {pad('动作', 26)}{pad('结果', 10)}说明")
    strict_raised = False
    try:
        locator.click()
        print(f"  {pad('locator.click()', 26)}{pad('没报错', 10)}不应该走到这里")
    except AmbiguousLocator as exc:
        strict_raised = True
        print(f"  {pad('locator.click()', 26)}{pad('报错', 10)}{exc}")
    first = locator.first().click()
    second = locator.nth(1).click()
    print(f"  {pad('locator.first().click()', 26)}{pad('点到了', 10)}「{first.text}」")
    print(f"  {pad('locator.nth(1).click()', 26)}{pad('点到了', 10)}「{second.text}」")
    print(f"  {pad('locator.all()', 26)}{pad(str(len(locator.all())) + ' 个', 10)}{' / '.join(locator.texts())}")

    print()
    print("  列表顺序变了（新任务置顶）之后，同一行 nth(0) 指向谁：")
    before = FakePage(build_todos(["写测试", "跑测试", "写文档"])).locate({"by": "testid", "value": "todo-item"})
    after = FakePage(build_todos(["写文档", "写测试", "跑测试"])).locate({"by": "testid", "value": "todo-item"})
    print(f"    改版前 nth(0) = {before.nth(0).texts()[0]}")
    print(f"    改版后 nth(0) = {after.nth(0).texts()[0]}")

    filtered = locator.filter_text("跑测试")
    print()
    print(f"  按内容过滤：filter(has_text='跑测试') → 命中 {filtered.count()} 个，「{filtered.texts()[0]}」")
    check("strict 对 3 个命中报错", strict_raised)
    check("nth 指向位置，所以排序后会换成另一个任务", before.nth(0).texts()[0] != after.nth(0).texts()[0])
    check("按内容过滤能落到唯一元素", filtered.count() == 1 and filtered.texts()[0] == "跑测试")


# ------------------------------------------------------------------ D 三种写法


CSS = "div.login-panel > form > button.btn-primary"
ROLE = 'get_by_role("button", name="登录")'
TESTID = 'get_by_test_id("login-submit")'
VARIANTS = {
    "A css 结构": {"by": "css", "value": CSS},
    "B role+name": {"by": "role", "role": "button", "name": "登录"},
    "C testid": {"by": "testid", "value": "login-submit"},
}


def build_login(*, button_class: str = "btn-primary", wrap_form: bool = False, submit_text: str = "登录") -> Node:
    submit = node("button", submit_text, cls=button_class, **{"data-testid": "login-submit"})
    form = node(
        "form",
        children=[
            node("label", "用户名"),
            node("input", id="username"),
            node("label", "密码"),
            node("input", id="password", type="password"),
            submit,
        ],
    )
    if wrap_form:
        form = node("div", cls="form-wrap", children=[form])
    return node("div", cls="login-panel", children=[node("h1", "登录"), form])


MUTATIONS = {
    "换 class 名": lambda: build_login(button_class="btn-submit"),
    "form 里多包一层 div": lambda: build_login(wrap_form=True),
    "文案改成「登 录」": lambda: build_login(submit_text="登 录"),
}


def demo_variants() -> None:
    section("D. 同一个按钮，三种写法")
    print(f"  {pad('写法', 14)}{pad('字符串', 10)}依赖的外部约定")
    rows = (
        ("A css 结构", CSS, "3 个 tag/class + 3 层父子关系"),
        ("B role+name", ROLE, "角色 + 可见文案"),
        ("C testid", TESTID, "1 个 data-testid 属性"),
    )
    for label, text, depends in rows:
        print(f"  {pad(label, 14)}{pad(str(len(text)), 10)}{depends}")
    print()
    print(f"  {pad('改版动作', 22)}{pad('A css', 9)}{pad('B role', 9)}C testid")
    survival: dict[str, int] = {name: 0 for name in VARIANTS}
    for action, builder in MUTATIONS.items():
        page = FakePage(builder())
        cells = []
        for name, spec in VARIANTS.items():
            hit = page.locate(spec).count()
            survival[name] += 1 if hit == 1 else 0
            cells.append(pad("活" if hit == 1 else "断", 9))
        print(f"  {pad(action, 22)}{cells[0]}{cells[1]}{cells[2]}")
    print()
    print(f"  三次改版后存活：A {survival['A css 结构']}/3，B {survival['B role+name']}/3，C {survival['C testid']}/3")
    print("  A 死在结构，B 死在文案，C 只死在「前端把 testid 也改了」——那是唯一该找前端协商的改版。")
    check("testid 三次改版都命中", survival["C testid"] == 3)
    check("css 结构两次改版都落空", survival["A css 结构"] == 1)


# ------------------------------------------------------------------ main


def main() -> int:
    print("第 18 章补充演示：定位配置的解析、校验、回退与歧义")
    print(f"配置文件：{CONFIG}")
    demo_parse()
    demo_fallback()
    demo_ambiguity()
    demo_variants()

    section("断言汇总")
    failed = [label for label, ok in CHECKS if not ok]
    for label, ok in CHECKS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if failed:
        raise AssertionError(f"{len(failed)} 条断言失败：{failed}")
    print(f"  全部 {len(CHECKS)} 条断言通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
