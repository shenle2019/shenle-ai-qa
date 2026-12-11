"""第 26 章补充实验：用一台「假设备」把页面对象与页面栈跑一遍（纯标准库）。

真机在第 26 章只做一件事：证明三条断言能过。页面栈反而不好在真机上观察——
要复现「栈里多了一层」，得先让 App 跳到一个中间页，再想办法留下现场。
本文件把设备换成记录器，栈的行为就变成可以直接读的输出：

- 每次调用都 append 进 `FakeDevice.calls`，打印出来就是逐条调用记录；
- Activity 栈用一个普通 list 模拟：`start` 入栈，`press_back` / `finish` 出栈，
  `force_stop` 清空（真机上 `am force-stop` 会连任务一起收掉，`open()` 靠的就是这个）；
- 界面内容用「每个 Activity 一段文字」表示，够 `wait_text` 用；
- 三个页面类照 `labs/ch26-page-object/login_page.py` 的约定写：
  定位在类里、动作返回下一页、状态判断问设备。

栈里三个页面刻意共用一个标题「记事本」：这样 `wait_text("记事本")` 在每一页都通过，
只有 `current_activity()` 能分出「到底在栈顶哪一层」。演示 4、5 就是拿这一点做的反例。

跑法::

    .\\venv\\Scripts\\python.exe labs\\ch26-page-object\\ch26_extras.py
    .\\venv\\Scripts\\python.exe labs\\ch26-page-object\\ch26_extras.py --check

`--check` 只跑断言、不打印过程；失败退出码 1。
"""

from __future__ import annotations

import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import cast

# Windows 终端默认 GBK，本文件输出全是中文；统一成 UTF-8 再打印。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _path in (HERE, ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from labs._shared.adb import AdbError  # noqa: E402
from labs._shared.app import App, AppError  # noqa: E402

from login_page import ACTIVITY as LOGIN_ACTIVITY  # noqa: E402
from login_page import LoginDemoPage  # noqa: E402

PACKAGE = "com.demo.notes"

# 三个页面的界面文字。标题「记事本」三页都有，是故意的——见文件头。
SCREENS = {
    "ListActivity": ["记事本", "第 1 条", "第 2 条", "第 3 条"],
    "DetailActivity": ["记事本", "第 3 条", "编辑"],
    "EditActivity": ["记事本", "第 3 条", "保存"],
}


# --- 调用记录 -----------------------------------------------------------------


@dataclass(frozen=True)
class Call:
    """一条调用记录。seq 从 1 开始，who 区分是设备调用还是页面类调用。"""

    seq: int
    who: str
    method: str
    detail: str = ""

    def __str__(self) -> str:
        args = f"({self.detail})" if self.detail else "()"
        return f"#{self.seq:02d} {self.who:<6} {self.method}{args}"


# --- 假设备：栈 + 调用记录 -----------------------------------------------------


class FakeDevice:
    """只做三件事：维护 Activity 栈、按栈顶返回界面文字、把每次调用记下来。

    对应真机的 `Device`（`labs/_shared/adb.py`）：`start` / `force_stop` /
    `keyevent` / `current_activity` 的语义都按 adb 那层来，只是不碰 USB。
    """

    def __init__(self, screens: dict[str, list[str]] | None = None):
        self.calls: list[Call] = []
        self.stack: list[str] = []
        self.screens = {name: list(texts) for name, texts in (screens or SCREENS).items()}

    # ---------- 记录 ----------

    def _log(self, method: str, detail: str = "") -> None:
        self.calls.append(Call(len(self.calls) + 1, "device", method, detail))

    # ---------- 栈 ----------

    def start(self, activity: str) -> None:
        """`am start -n` 的模型：压一层。真机上是新 Activity 入栈。"""
        self._log("start", activity)
        self.stack.append(activity)

    def finish(self) -> None:
        """页面上点了「保存」后自己结束：弹掉栈顶。"""
        top = self.stack[-1] if self.stack else ""
        self._log("finish", top)
        if self.stack:
            self.stack.pop()

    def press_back(self) -> None:
        """返回键：弹掉栈顶。键盘弹起时真机第一次 BACK 会被输入法吃掉，模型不模拟这点。"""
        self._log("press_back")
        if self.stack:
            self.stack.pop()

    def force_stop(self, package: str) -> None:
        """`am force-stop` 的模型：进程和任务一起收掉，栈清空。"""
        self._log("force_stop", package)
        self.stack.clear()

    def current_activity(self) -> str:
        """栈顶的 `包名/Activity`；空栈返回空串（对应 adb 读不到焦点）。"""
        self._log("current_activity")
        return f"{PACKAGE}/{self.stack[-1]}" if self.stack else ""

    # ---------- 界面 ----------

    def texts(self) -> list[str]:
        """当前屏幕上能 wait 到的文字。"""
        return self.screens.get(self.stack[-1], []) if self.stack else []

    def tap(self, label: str) -> None:
        """点一个带文字的控件。坐标在这里不重要，重要的是「点了谁」。"""
        self._log("tap", repr(label))

    def set_note(self, title: str) -> None:
        """把详情页/编辑页里的旧标题换成新标题，模拟保存后的界面。"""
        self._log("set_note", repr(title))
        for activity in ("DetailActivity", "EditActivity"):
            self.screens[activity] = [title if t == "第 3 条" else t for t in self.screens[activity]]

    def snapshot(self, *, verbose: bool = False) -> str:
        """栈快照。不写进 calls：它读的是模型，不是设备。"""
        if not self.stack:
            return "（空栈）"
        if not verbose:
            return " > ".join(f"[{activity}]" for activity in self.stack)
        lines = [
            f"  {index}: {PACKAGE}/{activity}" + ("  <- 栈顶" if index == len(self.stack) - 1 else "")
            for index, activity in enumerate(self.stack)
        ]
        return "\n".join(lines)


class FakeApp:
    """页面类看到的 `App`：只实现这一章用到的 wait / tap / current_activity。"""

    def __init__(self, device: FakeDevice):
        self.device = device

    def _log(self, method: str, detail: str = "") -> None:
        self.device.calls.append(Call(len(self.device.calls) + 1, "app", method, detail))

    def wait_text(self, text: str, *, timeout: float = 10):
        self._log("wait_text", repr(text))
        if text not in self.device.texts():
            raise ElementGone(f"{timeout}s 内没等到 {text!r}；当前界面：{self.device.texts()}")
        return text

    def tap_text(self, text: str, *, timeout: float = 10):
        self._log("tap_text", repr(text))
        if text not in self.device.texts():
            raise ElementGone(f"点不到 {text!r}；当前界面：{self.device.texts()}")
        self.device.tap(text)
        return text

    def current_activity(self) -> str:
        return self.device.current_activity()


# --- 页面对象 -----------------------------------------------------------------


class PageError(RuntimeError):
    """页面类的错误基类：这些错都是「用例结构写错了」，不是元素找不到。"""


class NotOnTop(PageError):
    """页面对象不在栈顶。刻意不复用 AppError：调用栈和排查方向都不一样。"""


class ElementGone(PageError):
    """界面上没有要等的文字。"""


class Page:
    """页面基类：栈顶校验 + 返回。子类只声明 ACTIVITY 和 PARENT。"""

    ACTIVITY = ""
    PARENT: type["Page"] | None = None
    TITLE = "记事本"

    def __init__(self, app: FakeApp):
        self.app = app

    @property
    def device(self) -> FakeDevice:
        return self.app.device

    @property
    def name(self) -> str:
        return type(self).__name__

    @property
    def activity(self) -> str:
        return f"{PACKAGE}/{self.ACTIVITY}"

    def is_on_top(self) -> bool:
        """只问设备，不在对象里记 `self.depth`——自己记账一定会和真实栈漂移。"""
        return self.app.current_activity() == self.activity

    def require_top(self, action: str = "操作") -> "Page":
        actual = self.app.current_activity()
        if actual != self.activity:
            raise NotOnTop(
                f"{self.name}.{action}() 不在栈顶：要求 {self.activity}，"
                f"实际 {actual or '（空栈）'}；当前栈：{self.device.snapshot()}。"
                f"先回到 {self.name} 再操作。"
            )
        return self

    def wait_title(self) -> "Page":
        """只等标题。三个页面标题相同，所以这个方法在每一页都会通过——故意留的坑。"""
        self.app.wait_text(self.TITLE)
        return self

    def wait_loaded(self) -> "Page":
        """等标题 + 确认栈顶。少了后一半，就是演示 4 的假阳性。"""
        self.wait_title()
        self.require_top("wait_loaded")
        return self

    def back(self, action: str = "back") -> "Page":
        """当前页负责返回，并返回它声明的上一页。用例不碰 press_back。

        `action` 只为了让报错说清楚「是哪次调用不在栈顶」：子类传业务方法名。
        """
        self.require_top(action)
        if self.PARENT is None:
            raise PageError(f"{self.name} 是栈底页面：back() 会退出 App，要回首屏请重新 open()")
        self.device.press_back()
        return self.PARENT(self.app).wait_loaded()


class NotesListPage(Page):
    ACTIVITY = "ListActivity"

    def open(self) -> "NotesListPage":
        """冷启动：先 force_stop 清栈，再 start。这是「保证从首屏开始」唯一可靠的写法。"""
        self.device.force_stop(PACKAGE)
        self.device.start(self.ACTIVITY)
        self.wait_loaded()
        return self

    def notes(self) -> list[str]:
        self.require_top("notes")
        return [text for text in self.device.texts() if text.startswith("第 ")]

    def open_note(self, title: str) -> "NoteDetailPage":
        self.require_top("open_note")
        self.app.tap_text(title)
        self.device.start("DetailActivity")
        return NoteDetailPage(self.app).wait_loaded()


class NoteDetailPage(Page):
    ACTIVITY = "DetailActivity"
    PARENT = NotesListPage

    def tap_edit(self) -> "NoteEditPage":
        self.require_top("tap_edit")
        self.app.tap_text("编辑")
        self.device.start("EditActivity")
        return NoteEditPage(self.app).wait_loaded()

    def back_to_list(self) -> NotesListPage:
        """方法名写业务意图（回列表），不写控件（按左上角箭头）。"""
        return cast(NotesListPage, self.back("back_to_list"))


class NoteEditPage(Page):
    ACTIVITY = "EditActivity"
    PARENT = NoteDetailPage

    def save(self, title: str) -> NoteDetailPage:
        """保存：点按钮 → 写数据 → 这一页 finish，自己弹出去。"""
        self.require_top("save")
        self.app.tap_text("保存")
        self.device.set_note(title)
        self.device.finish()
        return NoteDetailPage(self.app).wait_loaded()

    def cancel(self) -> NoteDetailPage:
        return cast(NoteDetailPage, self.back("cancel"))


# --- 演示 ---------------------------------------------------------------------


def rule(text: str) -> None:
    print(f"\n=== {text} ===")


def demo_walk() -> bool:
    rule("1. 进入 -> 操作 -> 返回：每一步之后的栈快照")
    device = FakeDevice()
    app = FakeApp(device)
    page = NotesListPage(app).open()
    print(f"[open]        {page.name:<14} 栈：{device.snapshot()}")
    detail = page.open_note("第 3 条")
    print(f"[open_note]   {detail.name:<14} 栈：{device.snapshot()}")
    edit = detail.tap_edit()
    print(f"[tap_edit]    {edit.name:<14} 栈：{device.snapshot()}")
    detail = edit.save("第 3 条（已改）")
    print(f"[save]        {detail.name:<14} 栈：{device.snapshot()}")
    back = detail.back_to_list()
    print(f"[back_to_list] {back.name:<13} 栈：{device.snapshot()}")
    print(f"[核对] 返回对象={back.name}；current_activity={app.current_activity()}；列表={back.notes()}")
    return device.stack == ["ListActivity"] and back.is_on_top() and "第 3 条（已改）" in device.screens["DetailActivity"]


def demo_owner_table() -> bool:
    rule("2. 谁负责返回：每个页面声明自己的上一页")
    print(f"{'页面':<16}{'ACTIVITY':<18}{'PARENT':<16}栈底?")
    for cls in (NotesListPage, NoteDetailPage, NoteEditPage):
        parent = cls.PARENT.__name__ if cls.PARENT else "（无）"
        print(f"{cls.__name__:<16}{cls.ACTIVITY:<18}{parent:<16}{'是' if cls.PARENT is None else '否'}")

    device = FakeDevice()
    app = FakeApp(device)
    NotesListPage(app).open().open_note("第 3 条").tap_edit()
    print(f"\n三层时的栈（栈底在下，栈顶在上）：\n{device.snapshot(verbose=True)}")
    edit = NoteEditPage(app).require_top("save")
    print(f"[返回一次] {edit.save('第 3 条（已改）').name} 负责；栈：{device.snapshot()}")
    return device.stack == ["ListActivity", "DetailActivity"]


def demo_not_on_top() -> bool:
    rule("3. 不在栈顶就操作：抛 NotOnTop，并带上真实栈")
    device = FakeDevice()
    app = FakeApp(device)
    list_page = NotesListPage(app).open()
    detail = list_page.open_note("第 3 条")
    detail.tap_edit()

    print("[场景 a] 手里还留着列表页对象，直接让它开详情：")
    try:
        list_page.open_note("第 1 条")
    except NotOnTop as exc:
        print(f"  {type(exc).__name__}: {exc}")

    print("[场景 b] 在编辑页上，让详情页回列表：")
    try:
        detail.back_to_list()
    except NotOnTop as exc:
        print(f"  {type(exc).__name__}: {exc}")

    print(f"[栈没动] {device.snapshot()}")
    return device.stack == ["ListActivity", "DetailActivity", "EditActivity"]


def demo_text_false_positive() -> bool:
    rule("4. 用文字判断页面：三页都有「记事本」，wait_title 永远通过")
    device = FakeDevice()
    app = FakeApp(device)
    NotesListPage(app).open()
    list_page = NotesListPage(app)
    list_page.open_note("第 3 条").tap_edit()

    probe = list_page.wait_title()
    print(f"[wait_title]        通过（当前界面：{device.texts()}）")
    print(f"[current_activity]  {app.current_activity()}")
    print("[判断] 标题等在编辑页也命中；栈顶是 EditActivity，不是 ListActivity。")
    try:
        probe.require_top("open_note")
    except NotOnTop as exc:
        print(f"[require_top]       {type(exc).__name__}: {exc}")
    return probe.is_on_top() is False


def demo_unguarded_back() -> bool:
    rule("5. 不带守卫的返回：一次 press_back 弹错层，错误被推到下一步")
    device = FakeDevice()
    app = FakeApp(device)

    class UnguardedDetailPage(NoteDetailPage):
        def back_to_list(self) -> NotesListPage:  # type: ignore[override]
            self.device.press_back()  # 不看栈顶，直接按
            return NotesListPage(self.app)  # 自以为到了列表

    list_page = NotesListPage(app).open()
    detail = list_page.open_note("第 3 条")
    detail.tap_edit()
    page = UnguardedDetailPage(app).back_to_list()
    print(f"[back_to_list] 返回 {page.name}；栈：{device.snapshot()}；栈顶={app.current_activity()}")
    print(f"[wait_title]   通过：{device.texts()}")
    print("[判定] 对象说是列表页，Activity 说还在详情页——静默错页。")
    try:
        page.open_note("第 1 条")
    except NotOnTop as exc:
        print(f"[下一步] {type(exc).__name__}: {exc}")
    return device.stack == ["ListActivity", "DetailActivity"] and not page.is_on_top()


def demo_real_page_traps() -> bool:
    rule("6. 两个离线能复现的真代码坑：没有 device、dump 失败")
    print(f"[login ACTIVITY] {LOGIN_ACTIVITY}")

    class NoDeviceApp:
        """只实现 wait_text，没有 device：`open()` 会在第一行炸。"""

        def wait_text(self, text: str, *, timeout: float = 10):
            return text

    try:
        LoginDemoPage(NoDeviceApp()).open()
    except AttributeError as exc:
        print(f"[坑 1] AttributeError: {exc}")

    class BrokenDumpDevice:
        """dump 一直失败：App.tree() 重试完抛 AppError。"""

        def dump_ui(self) -> str:
            raise AdbError("device offline")

    app = App(BrokenDumpDevice(), poll=0, dump_retries=2)
    try:
        LoginDemoPage(app).is_loaded()
    except AppError as exc:
        print(f"[坑 2] AppError: {exc}")
    print("[结论] is_loaded() 只捕 LookupError（login_page.py:75），dump 失败抛的是 AppError，会直接漏出去。")
    return True


def demo_call_log() -> bool:
    rule("7. 调用记录：假设备把每次调用都按顺序记下来")
    device = FakeDevice()
    app = FakeApp(device)
    detail = NotesListPage(app).open().open_note("第 3 条").tap_edit().save("第 3 条（已改）")
    detail.back_to_list()
    for call in device.calls:
        print(f"  {call}")
    counts = Counter(call.method for call in device.calls)
    detail_text = "，".join(f"{name} {count}" for name, count in counts.most_common())
    print(f"[统计] 共 {len(device.calls)} 次调用：{detail_text}")
    return len(device.calls) == 27


# --- 自检 ---------------------------------------------------------------------


def check() -> int:
    device = FakeDevice()
    app = FakeApp(device)
    page = NotesListPage(app).open()
    assert device.stack == ["ListActivity"]
    assert page.notes() == ["第 1 条", "第 2 条", "第 3 条"]

    detail = page.open_note("第 3 条")
    assert device.stack == ["ListActivity", "DetailActivity"]
    assert detail.is_on_top()

    edit = detail.tap_edit()
    assert device.stack == ["ListActivity", "DetailActivity", "EditActivity"]
    assert edit.is_on_top()

    try:
        page.open_note("第 1 条")
    except NotOnTop as exc:
        assert "要求 com.demo.notes/ListActivity" in str(exc)
        assert "实际 com.demo.notes/EditActivity" in str(exc)
        assert "[ListActivity] > [DetailActivity] > [EditActivity]" in str(exc)
    else:
        raise AssertionError("不在栈顶的操作应当抛 NotOnTop")

    back = edit.save("第 3 条（已改）")
    assert device.stack == ["ListActivity", "DetailActivity"]
    assert "第 3 条（已改）" in device.screens["DetailActivity"]

    back.back_to_list()
    assert device.stack == ["ListActivity"]

    try:
        NotesListPage(app).back()
    except PageError as exc:
        assert "栈底页面" in str(exc)
    else:
        raise AssertionError("栈底页面 back() 应当抛 PageError")

    assert NotesListPage(app).wait_title().is_on_top()

    device2 = FakeDevice()
    app2 = FakeApp(device2)
    NotesListPage(app2).open()
    NotesListPage(app2).open().open_note("第 3 条").tap_edit()
    assert device2.stack == ["ListActivity", "DetailActivity", "EditActivity"]
    NotesListPage(app2).open()
    assert device2.stack == ["ListActivity"], "open() 里的 force_stop 必须把栈清掉"

    print("ch26_extras 自检通过：7 段演示、0 个真机依赖")
    return 0


def main() -> int:
    print("ch26 extras：用假设备跑一遍页面对象与页面栈（不连真机）")
    checks = [
        demo_walk(),
        demo_owner_table(),
        demo_not_on_top(),
        demo_text_false_positive(),
        demo_unguarded_back(),
        demo_real_page_traps(),
        demo_call_log(),
    ]
    print(f"\n自检 {sum(checks)}/{len(checks)} 通过")
    print("结论：返回由「当前页」负责；判断栈顶只信 current_activity；不在栈顶就抛错，别按下去再说。")
    return 0 if all(checks) else 1


if __name__ == "__main__":
    raise SystemExit(check() if "--check" in sys.argv[1:] else main())
