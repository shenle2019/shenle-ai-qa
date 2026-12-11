"""第 17 章的纯标准库用例：不启动浏览器，验证三种写法的结构差异。"""

from __future__ import annotations

from ch17_extras import (
    FakePage,
    LoginPage,
    SearchPage,
    STYLES,
    measure,
    po_case_notebook,
    script_case_notebook,
)


def test_three_styles_issue_same_calls():
    """三种写法只是组织方式不同，落到 page 上的调用必须完全一样。"""
    sequences = [cases[0]().calls for cases in STYLES.values()]
    assert sequences[0] == sequences[1] == sequences[2]
    assert len(sequences[0]) == 8


def test_selectors_are_out_of_test_bodies():
    assert measure("脚本式")["用例内定位器"] == 18
    assert measure("函数式")["用例内定位器"] == 0
    assert measure("PO 式")["用例内定位器"] == 0


def test_selector_change_is_localized():
    """登录按钮改名：脚本式要动 3 行，函数式与 PO 式各 1 行。"""
    assert measure("脚本式")["改登录按钮"] == 3
    assert measure("函数式")["改登录按钮"] == 1
    assert measure("PO 式")["改登录按钮"] == 1


def test_login_returns_search_page():
    page = FakePage()
    search_page = LoginPage(page).login("alice", "secret")
    assert isinstance(search_page, SearchPage)
    assert page.url == "/app"


def test_failed_login_stays_on_login():
    page = FakePage()
    LoginPage(page).login("alice", "oops")
    assert page.url == "/login?error=1"
    assert page.inner_text("#error") == "用户名或密码错误"


def test_po_case_uses_one_line():
    page = po_case_notebook()
    assert page.url == "http://fake.local/search"
    assert "#search-submit" in [call[1] for call in page.calls]
    assert script_case_notebook().calls == page.calls
