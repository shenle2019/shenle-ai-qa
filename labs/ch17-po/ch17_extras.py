"""第 17 章实测：同一个「登录 → 搜索 → 断言」流程，三种写法对照。

仓库自带的 Chromium 在 `.pw-browsers/`，`labs/conftest.py` 会把它设成
`PLAYWRIGHT_BROWSERS_PATH`，所以 `test_po.py` 的 7 条真浏览器用例是能跑的。
这里另外用一个纯标准库的 FakePage 再实现一遍，不是为了替代真浏览器，
而是因为真 `Page` 不会把调用序列暴露成可数的列表：要比较「三种写法到底
发出了几次操作、定位器写在哪」，FakePage 比真浏览器更好测量。
真实渲染与定位是否命中，由 `test_po.py` 负责。
"""

from __future__ import annotations

import inspect
import re

BASE = "http://fake.local"
SELECTOR = re.compile(r"#[a-z][a-z0-9-]*")


class FakePage:
    """只记录调用、只模拟三个页面状态，不渲染任何 HTML。

    `goto/fill/click/inner_text` 的签名刻意贴近 Playwright 的 sync API，
    这样三种写法搬去真浏览器时，要改的只有「谁创建 page」，不是业务代码。
    """

    def __init__(self) -> None:
        self.url = "about:blank"
        self.calls: list[tuple[str, ...]] = []
        self._fields: dict[str, str] = {}
        self._results: list[str] = []

    def goto(self, url: str) -> None:
        self.calls.append(("goto", url))
        self.url = url

    def fill(self, selector: str, value: str) -> None:
        self.calls.append(("fill", selector, value))
        self._fields[selector] = value

    def click(self, selector: str) -> None:
        self.calls.append(("click", selector))
        if selector == "#login-submit":
            ok = (
                self._fields.get("#username") == "alice"
                and self._fields.get("#password") == "secret"
            )
            self.url = "/app" if ok else "/login?error=1"
        elif selector == "#search-submit":
            keyword = self._fields.get("#search-input", "")
            self._results = (
                [] if keyword == "没有这种东西"
                else [f"{keyword} 的结果 1", f"{keyword} 的结果 2"]
            )

    def inner_text(self, selector: str) -> str:
        self.calls.append(("inner_text", selector))
        if selector == "#result-list":
            return "\n".join(self._results) if self._results else "没有找到结果"
        if selector == "#error":
            return "用户名或密码错误"
        return ""


# ---------------------------------------------------------------- 写法一：脚本式
# 每条用例都把登录的五步抄一遍。这就是第 1 节说的「三处重复」的原样。

def script_case_notebook() -> FakePage:
    page = FakePage()
    page.goto(BASE + "/login")
    page.fill("#username", "alice")
    page.fill("#password", "secret")
    page.click("#login-submit")
    page.goto(BASE + "/search")
    page.fill("#search-input", "笔记本")
    page.click("#search-submit")
    assert "笔记本" in page.inner_text("#result-list")
    return page


def script_case_keyboard() -> FakePage:
    page = FakePage()
    page.goto(BASE + "/login")
    page.fill("#username", "alice")
    page.fill("#password", "secret")
    page.click("#login-submit")
    page.goto(BASE + "/search")
    page.fill("#search-input", "键盘")
    page.click("#search-submit")
    assert "键盘" in page.inner_text("#result-list")
    return page


def script_case_empty() -> FakePage:
    page = FakePage()
    page.goto(BASE + "/login")
    page.fill("#username", "alice")
    page.fill("#password", "secret")
    page.click("#login-submit")
    page.goto(BASE + "/search")
    page.fill("#search-input", "没有这种东西")
    page.click("#search-submit")
    assert page.inner_text("#result-list") == "没有找到结果"
    return page


# ---------------------------------------------------------------- 写法二：函数式
# 把重复动作提成函数。定位器只写一次，但「登录后去 /search」仍然散在用例里。

def login(page: FakePage, username: str = "alice", password: str = "secret") -> None:
    page.goto(BASE + "/login")
    page.fill("#username", username)
    page.fill("#password", password)
    page.click("#login-submit")


def search(page: FakePage, keyword: str) -> str:
    page.goto(BASE + "/search")
    page.fill("#search-input", keyword)
    page.click("#search-submit")
    return page.inner_text("#result-list")


def function_case_notebook() -> FakePage:
    page = FakePage()
    login(page)
    assert "笔记本" in search(page, "笔记本")
    return page


def function_case_keyboard() -> FakePage:
    page = FakePage()
    login(page)
    assert "键盘" in search(page, "键盘")
    return page


def function_case_empty() -> FakePage:
    page = FakePage()
    login(page)
    assert search(page, "没有这种东西") == "没有找到结果"
    return page


# ---------------------------------------------------------------- 写法三：PO 式
# 页面类自己知道路径、自己知道登录后该返回哪个页面；用例里没有 URL、没有选择器。

class LoginPage:
    path = "/login"

    def __init__(self, page: FakePage, base_url: str = BASE) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")

    def open(self) -> "LoginPage":
        self.page.goto(self.base_url + self.path)
        return self

    def login(self, username: str, password: str) -> "SearchPage":
        self.open()
        self.page.fill("#username", username)
        self.page.fill("#password", password)
        self.page.click("#login-submit")
        return SearchPage(self.page, self.base_url)


class SearchPage:
    path = "/search"

    def __init__(self, page: FakePage, base_url: str = BASE) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")

    def open(self) -> "SearchPage":
        self.page.goto(self.base_url + self.path)
        return self

    def search(self, keyword: str) -> str:
        self.open()
        self.page.fill("#search-input", keyword)
        self.page.click("#search-submit")
        return self.page.inner_text("#result-list")


def po_case_notebook() -> FakePage:
    page = FakePage()
    assert "笔记本" in LoginPage(page).login("alice", "secret").search("笔记本")
    return page


def po_case_keyboard() -> FakePage:
    page = FakePage()
    assert "键盘" in LoginPage(page).login("alice", "secret").search("键盘")
    return page


def po_case_empty() -> FakePage:
    page = FakePage()
    assert LoginPage(page).login("alice", "secret").search("没有这种东西") == "没有找到结果"
    return page


STYLES = {
    "脚本式": [script_case_notebook, script_case_keyboard, script_case_empty],
    "函数式": [function_case_notebook, function_case_keyboard, function_case_empty],
    "PO 式": [po_case_notebook, po_case_keyboard, po_case_empty],
}

# 统计「全文件定位器」时，除了用例，还要把助手函数/页面类算进去。
STYLE_SOURCES = {
    "脚本式": STYLES["脚本式"],
    "函数式": [login, search, *STYLES["函数式"]],
    "PO 式": [LoginPage, SearchPage, *STYLES["PO 式"]],
}


def changed_lines(source: str, literal: str) -> int:
    """把这个字面量换掉，要改几行——一行里出现两次只算一行。"""
    return sum(1 for line in source.splitlines() if literal in line)


def measure(style: str) -> dict[str, int]:
    cases = STYLES[style]
    pages = [case() for case in cases]
    case_source = "\n".join(inspect.getsource(case) for case in cases)
    whole_source = "\n".join(inspect.getsource(src) for src in STYLE_SOURCES[style])
    return {
        "每例调用数": len(pages[0].calls),
        "三例代码行": len(case_source.splitlines()),
        "用例内定位器": len(SELECTOR.findall(case_source)),
        "全文件定位器": len(SELECTOR.findall(whole_source)),
        "改登录按钮": changed_lines(whole_source, "#login-submit"),
        "改搜索路径": changed_lines(whole_source, "/search"),
    }


def main() -> None:
    print("=== 三种写法，同一条流程的调用序列 ===")
    for style, cases in STYLES.items():
        page = cases[0]()
        print(f"\n[{style}] {len(page.calls)} 次调用")
        for call in page.calls:
            print("   ", call)

    metrics = {style: measure(style) for style in STYLES}
    keys = list(next(iter(metrics.values())))
    print("\n=== 结构指标（三条用例合计）===")
    print("指标".ljust(14), *[style.ljust(8) for style in STYLES])
    for key in keys:
        print(key.ljust(14), *[str(metrics[style][key]).ljust(8) for style in STYLES])

    # 自检：三种写法的调用序列必须一模一样，否则对照不成立。
    first = STYLES["脚本式"][0]().calls
    for style, cases in STYLES.items():
        assert cases[0]().calls == first, f"{style} 的调用序列和脚本式不一致"
    assert all(metrics[s]["每例调用数"] == 8 for s in STYLES)

    print("\n=== 怎么读这张表 ===")
    print(f"1. 每例调用数三家都是 {metrics['脚本式']['每例调用数']}："
          "PO 不减少页面操作，只挪走定位器与流程知识。")
    print(f"2. 脚本式 {metrics['脚本式']['用例内定位器']} 个定位器全在用例里；"
          f"函数式、PO 式用例内是 {metrics['PO 式']['用例内定位器']}。")
    print(f"3. 登录按钮改名：脚本式改 {metrics['脚本式']['改登录按钮']} 行，"
          f"函数式与 PO 式各改 {metrics['PO 式']['改登录按钮']} 行。")
    print("4. 函数式在「定位器集中」这一项和 PO 打平，差别在流程知识：")
    print("   PO 的 login() 直接返回 SearchPage，用例写不出「登录完忘了去搜索页」。")


if __name__ == "__main__":
    main()
