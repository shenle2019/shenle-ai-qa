"""第 16 章补充实验：同一元素六种定位的稳定性对照 + 文本定位的歧义。

跑法::

    .\.venv\Scripts\python.exe labs\ch16-web-basics\ch16_extras.py

实验对象是两段写死在脚本里的 HTML 片段，用 ``page.set_content()`` 塞进真实
Chromium，不依赖 mini_site 的 HTTP 服务。每一轮只改一处，其余保持原样，
这样才能看清「哪种定位是被什么改动打掉的」。

脚本自带断言，任何一条不成立就以非零码退出，不会打印假的 PASS。
"""

from __future__ import annotations

import os
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BROWSERS = ROOT / ".pw-browsers"
if BROWSERS.is_dir():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(BROWSERS))

from playwright.sync_api import sync_playwright  # noqa: E402

# 基准 DOM：一个表单、一个输入框、一个「保存」按钮。
BASE = """<!doctype html>
<html lang="zh-CN"><body>
<form id="edit-form" class="form">
  <label for="title">标题</label>
  <input id="title" name="title" data-testid="title-input">
  <button id="save" class="btn btn-primary" type="button"
          data-testid="save-btn">保存</button>
</form>
</body></html>"""

# 每次只改一处：文案、class、层级 + 前置按钮、id。
_WRAPPED = BASE.replace(
    '<button id="save"',
    '<div class="row"><button type="button">取消</button>'
    '<button id="save"',
).replace("</form>", "</div></form>")

# 第五行是「四处一起改」，用来看极端情况下还剩谁。
_ALL = (
    _WRAPPED.replace(">保存<", ">保存并提交<")
    .replace("btn btn-primary", "btn btn-main")
    .replace('id="save"', 'id="save-v2"')
)

VARIANTS = {
    "原始 DOM": BASE,
    "改文案": BASE.replace(">保存<", ">保存并提交<"),
    "改 class": BASE.replace("btn btn-primary", "btn btn-main"),
    "加 div + 前置按钮": _WRAPPED,
    "改 id": BASE.replace('id="save"', 'id="save-v2"'),
    "四处一起改": _ALL,
}

# 六种定位 + 一个对照列（role 默认子串匹配）。
LOCATORS = {
    "id": lambda p: p.locator("#save"),
    "css": lambda p: p.locator("button.btn-primary"),
    "xpath": lambda p: p.locator("xpath=//form/button[1]"),
    "text": lambda p: p.get_by_text("保存", exact=True),
    "role": lambda p: p.get_by_role("button", name="保存", exact=True),
    "testid": lambda p: p.get_by_test_id("save-btn"),
    "role(子串)": lambda p: p.get_by_role("button", name="保存"),
}

ROW_HTML = """<!doctype html>
<html lang="zh-CN"><body>
<ul data-testid="rows">
  <li data-testid="row">写测试
    <button data-testid="del" onclick="this.closest('li').dataset.done='1'">删除</button>
  </li>
  <li data-testid="row">跑通构建
    <button data-testid="del" onclick="this.closest('li').dataset.done='1'">删除</button>
  </li>
</ul>
</body></html>"""


def measure(page, html: str) -> dict[str, int]:
    """把片段塞进页面，返回每一种定位的命中数量。"""
    page.set_content(html)
    return {name: build(page).count() for name, build in LOCATORS.items()}


def _width(text: str) -> int:
    """按终端显示宽度算：中日韩全角字符占两列。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _width(text))


def _rpad(text: str, width: int) -> str:
    return " " * max(0, width - _width(text)) + text


def print_table(rows: dict[str, dict[str, int]]) -> None:
    names = list(LOCATORS)
    head = _pad("阶段", 22) + "".join(_rpad(n, 11) for n in names)
    print(head)
    print("-" * _width(head))
    for stage, counts in rows.items():
        print(_pad(stage, 22) + "".join(str(counts[n]).rjust(11) for n in names))


def main() -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        print("== 实验一：同一元素，六种定位，逐个改版 ==")
        rows = {stage: measure(page, html) for stage, html in VARIANTS.items()}
        print_table(rows)

        base = rows["原始 DOM"]
        assert all(v == 1 for v in base.values()), f"基准 DOM 有定位没命中：{base}"

        # 改文案：精确 text / 精确 role 失效，默认子串的 role 仍然命中。
        assert rows["改文案"]["text"] == 0
        assert rows["改文案"]["role"] == 0
        assert rows["改文案"]["role(子串)"] == 1
        # 改 class：只有 css 失效。
        assert rows["改 class"]["css"] == 0
        # 加一层 div 并前置按钮：xpath 的 button[1] 指向了「取消」。
        assert rows["加 div + 前置按钮"]["xpath"] == 0
        # 改 id：只有 id 失效。
        assert rows["改 id"]["id"] == 0
        # 四处一起改：只剩 testid（和默认子串的 role）还站着。
        assert rows["四处一起改"]["testid"] == 1
        assert rows["四处一起改"]["role(子串)"] == 1
        for name in ("id", "css", "xpath", "text", "role"):
            assert rows["四处一起改"][name] == 0, f"极端改版下 {name} 不该还命中"
        # testid 在每一轮里都存活。
        assert all(r["testid"] == 1 for r in rows.values()), "testid 不该被这些改动打掉"

        survived = {
            name: sum(1 for r in rows.values() if r[name] == 1) for name in LOCATORS
        }
        total = len(rows)
        print(f"\n存活轮次（共 {total} 轮，含原始 DOM）：")
        for name, n in survived.items():
            print(f"  {name:<10} {n}/{total}")
        assert survived["testid"] == total
        assert max(survived[n] for n in ("id", "css", "xpath", "text", "role")) <= total - 2

        print("\n== 实验二：文本定位遇到同名文案 ==")
        page.set_content(ROW_HTML)
        del_by_role = page.get_by_role("button", name="删除")
        del_by_text = page.get_by_text("删除", exact=True)
        print("role 命中数：", del_by_role.count())
        print("text 命中数：", del_by_text.count())
        assert del_by_role.count() == 2 and del_by_text.count() == 2

        try:
            del_by_role.click()
        except Exception as exc:  # noqa: BLE001 - 就是要抓 strict mode 报错
            first = str(exc).splitlines()[0]
            print("直接 click() 报错：", first)
            assert "strict mode violation" in str(exc)
        else:
            raise AssertionError("两个「删除」按钮居然直接点下去了，strict mode 没生效")

        # 修法一：限定到某一行，再在这一行里找按钮。
        row = page.get_by_test_id("row").filter(has_text="写测试")
        row.get_by_role("button", name="删除").click()
        assert row.get_attribute("data-done") == "1"
        print("限定到行后点击成功，写测试行 data-done =", row.get_attribute("data-done"))

        # 修法二：显式取第一个（能跑，但语义模糊，只适合确实无所谓点哪个）。
        page.set_content(ROW_HTML)
        page.get_by_test_id("row").first.get_by_role("button", name="删除").click()
        assert page.get_by_test_id("row").first.get_attribute("data-done") == "1"
        print("用 .first 也能点，但点的是哪一行由 DOM 顺序决定")

        print("\n== 实验三：xpath 只命中 1 个，却已经不是那个按钮 ==")
        page.set_content(
            '<form id="f"><button type="button">取消</button>'
            '<button id="save" data-testid="save-btn">保存</button></form>'
        )
        shifted = page.locator("xpath=//form/button[1]")
        print("命中数：", shifted.count(), "实际文本：", shifted.inner_text())
        assert shifted.count() == 1 and shifted.inner_text() == "取消"
        print("count=1 让人以为没事，点下去触发的是「取消」——这比报错更难查")

        context.close()
        browser.close()

    print(f"\n全部断言通过：testid {total}/{total} 存活；同名文案 2 命中并触发 strict mode。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
