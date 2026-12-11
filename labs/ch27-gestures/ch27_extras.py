"""第 27 章扩展：把手势意图编译成 adb 命令，再用假执行器判定 fling。

不连真机、不依赖第三方库：

    python labs/ch27-gestures/ch27_extras.py
    python labs/ch27-gestures/ch27_extras.py --check

演示四件事：

1. `input swipe` 的起点、终点、时长怎么拼，以及每个参数的单位；
2. `input text` 的空格（%s）、引号（设备侧 shell）与中文（KeyCharacterMap 映射不了）；
3. 长按为什么是「原地 swipe」，以及 700ms 和系统 500ms 阈值的关系；
4. 同一段 864px 的滑动，只改时长，fling 判定会在 6283ms → 6284ms 之间翻转。

第 4 条里的数字是模型算出来的，不是真机抓包：模型只回答「按 Android
ViewConfiguration 的默认阈值，这笔事件像不像 fling」，不回答「某台手机上
ScrollView 实际滚了多远」。真机行为仍要用 `adb shell getevent` 或截图验证。
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass

# Windows 控制台默认 GBK，中文和箭头会炸；先固定成 UTF-8。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------
# 常量：全部能在 Android 源码或 labs 里对上
# ---------------------------------------------------------------------------

SCREEN_WIDTH = 1080
SCREEN_HEIGHT = 1920

# 一台 440dpi 的手机：density = dpi / 160 = 2.75
DENSITY_DPI = 440
DENSITY = DENSITY_DPI / 160

# ViewConfiguration 的默认值（单位都是 dp，不是 px）
TOUCH_SLOP_DP = 8          # getScaledTouchSlop()
MIN_FLING_DP_S = 50        # getScaledMinimumFlingVelocity()
MAX_FLING_DP_S = 8000      # getScaledMaximumFlingVelocity()
LONG_PRESS_TIMEOUT_MS = 500  # getLongPressTimeout()

KEYCODE_BACK = 4
KEYCODE_HOME = 3
KEYCODE_ENTER = 66


class GestureError(ValueError):
    """手势参数不合法，调用方应该改参数而不是重试。"""


class NonAsciiTextError(GestureError):
    """`input text` 只保证 ASCII，中文必须换通道。"""


# ---------------------------------------------------------------------------
# 命令对象
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AdbCommand:
    """一条 adb 命令。

    `args` 是 `adb` 之后的参数，**已经按设备侧 shell 的规则加过引号**。
    之所以不在这里再 quote 一次：`adb shell` 会把参数用空格拼成一条字符串，
    交给设备上的 sh 再解析一遍；主机侧用列表只挡住了主机 shell，挡不住设备
    shell。含空格或引号的文本必须在 `args` 里就带引号。
    """

    args: tuple[str, ...]
    notes: tuple[str, ...] = ()

    @property
    def argv(self) -> tuple[str, ...]:
        return ("adb", *self.args)

    @property
    def line(self) -> str:
        return " ".join(self.argv)


def _check_point(x: int, y: int, *, label: str) -> None:
    if not (0 <= x < SCREEN_WIDTH):
        raise GestureError(f"{label} x={x} 超出 0..{SCREEN_WIDTH - 1}")
    if not (0 <= y < SCREEN_HEIGHT):
        raise GestureError(f"{label} y={y} 超出 0..{SCREEN_HEIGHT - 1}")


def _check_duration(duration_ms: int) -> None:
    if not isinstance(duration_ms, int):
        raise GestureError(f"时长必须是整数毫秒，收到 {type(duration_ms).__name__}")
    if not (1 <= duration_ms <= 60_000):
        raise GestureError(f"时长 {duration_ms}ms 不在 1..60000 内")


def build_tap(x: int, y: int) -> AdbCommand:
    """点按：两个参数，单位是屏幕像素。"""
    _check_point(x, y, label="tap")
    return AdbCommand(
        ("shell", "input", "tap", str(x), str(y)),
        (
            f"x={x}, y={y}：绝对像素，不是 dp；换分辨率就会点偏",
            "tap 没有时长参数，按下与抬起由 input 命令自己补",
        ),
    )


def build_swipe(x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> AdbCommand:
    """滑动：四个坐标 + 一个时长，单位分别是 px 和 ms。"""
    _check_point(x1, y1, label="swipe 起点")
    _check_point(x2, y2, label="swipe 终点")
    _check_duration(duration_ms)
    dx, dy = x2 - x1, y2 - y1
    distance = math.hypot(dx, dy)
    notes = (
        f"起点 ({x1}, {y1})、终点 ({x2}, {y2})，位移 {distance:.1f}px",
        f"时长 {duration_ms}ms；同样是 864px，300ms 和 6284ms 的判定相反（见第 5 节）",
        "坐标超出屏幕不会报错，只会点到屏幕外；这里先替 adb 挡掉",
    )
    return AdbCommand(("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms)), notes)


def build_long_press(x: int, y: int, duration_ms: int = 800) -> AdbCommand:
    """长按：起终点重合的 swipe，没有独立的 `input longpress` 子命令。"""
    _check_point(x, y, label="long_press")
    _check_duration(duration_ms)
    if duration_ms < LONG_PRESS_TIMEOUT_MS:
        suffix = f"低于系统长按阈值 {LONG_PRESS_TIMEOUT_MS}ms，多数控件不会触发长按"
    else:
        suffix = f"≥ 系统长按阈值 {LONG_PRESS_TIMEOUT_MS}ms"
    return AdbCommand(
        ("shell", "input", "swipe", str(x), str(y), str(x), str(y), str(duration_ms)),
        (
            f"起终点都是 ({x}, {y})，位移 0px",
            f"{duration_ms}ms {suffix}",
            "控件要注册长按监听才会响应；没注册时它只是一次「按住」",
        ),
    )


def build_keyevent(code: int | str) -> AdbCommand:
    """按键：字符串名或数字 keycode 都行，数字更稳。"""
    raw = str(code).strip()
    if not raw:
        raise GestureError("keyevent 不能为空")
    return AdbCommand(("shell", "input", "keyevent", raw), ("BACK=4、HOME=3、ENTER=66",))


def sh_quote(value: str) -> str:
    """按 POSIX sh 的单引号规则引用一个参数。

    安全字符直接返回；其余用单引号包住，内部的单引号写成 `'\\''`。
    例：`it's` -> `'it'\\''s'`
    """
    safe = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./:@%+=,-")
    if value and all(ch in safe for ch in value):
        return value
    return "'" + value.replace("'", "'\\''") + "'"


def build_text(text: str) -> AdbCommand:
    """输入 ASCII 文本：空格转 %s，引号按设备 shell 规则转义。

    这里只做「编译」，不做「输入」。编译期能挡住的错误（中文、换行、字面量
    %s）必须在编译期抛，不能等到真机上静默丢字。
    """
    if not text:
        raise GestureError("空字符串不用发 input text，省一次往返")
    if "%s" in text:
        raise GestureError("文本里含字面量 %s：input 会把它替换成空格，语义变了")
    bad = [ch for ch in text if not (0x20 <= ord(ch) <= 0x7E)]
    if bad:
        printable = "、".join(repr(ch) for ch in bad[:5])
        raise NonAsciiTextError(
            f"input text 只支持可打印 ASCII，收到 {printable}；中文没有对应的 KeyCharacterMap 键值"
        )
    payload = text.replace(" ", "%s")
    quoted = sh_quote(payload)
    notes = (
        "空格写成 %s，这是 Android input 命令的约定（源码里做 text.replace(\"%s\", \" \")）",
        "整个参数按设备侧 sh 规则加引号；主机侧列表参数挡不住设备侧 sh",
        f"设备上真正收到的文本是 {payload!r}",
    )
    return AdbCommand(("shell", "input", "text", quoted), notes)


def chinese_fallback(text: str) -> str:
    """中文的替代通道：ADBKeyBoard 输入法广播（需另装 APK，不属于本章 labs）。"""
    return f"adb shell am broadcast -a ADB_INPUT_TEXT --es msg {sh_quote(text)}"


def build_submit(text: str) -> tuple[AdbCommand, AdbCommand]:
    """输入后回车：两条命令，不是一条。`input text` 不会自动提交。"""
    return build_text(text), build_keyevent(KEYCODE_ENTER)


# ---------------------------------------------------------------------------
# 假执行器：只回答「按默认阈值像不像 fling」
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SwipeVerdict:
    distance_px: float
    duration_ms: int
    velocity_px_s: float
    velocity_dp_s: float
    kind: str
    detail: str

    @property
    def is_fling(self) -> bool:
        return self.kind == "fling"


def classify_swipe(distance_px: float, duration_ms: int) -> SwipeVerdict:
    """把位移与时长换算成速度，再按 ViewConfiguration 默认阈值分类。

    分类顺序很重要：先看位移是否小于触摸容差（点击/长按），再看速度
    （fling/drag）。位移 20px、按住 700ms 的「滑动」实际上是长按，不是 drag。
    """
    if duration_ms <= 0:
        raise GestureError("时长必须大于 0")
    distance = abs(float(distance_px))
    velocity_px_s = distance * 1000.0 / duration_ms
    velocity_dp_s = velocity_px_s / DENSITY
    slop_px = TOUCH_SLOP_DP * DENSITY

    if distance <= slop_px:
        if duration_ms >= LONG_PRESS_TIMEOUT_MS:
            kind = "long_press"
            detail = f"位移 {distance:.0f}px ≤ 容差 {slop_px:.0f}px，且 {duration_ms}ms ≥ {LONG_PRESS_TIMEOUT_MS}ms"
        else:
            kind = "tap"
            detail = f"位移 {distance:.0f}px ≤ 容差 {slop_px:.0f}px，且 {duration_ms}ms < {LONG_PRESS_TIMEOUT_MS}ms"
    elif velocity_dp_s >= MIN_FLING_DP_S:
        kind = "fling"
        detail = f"{velocity_dp_s:.3f}dp/s ≥ 下限 {MIN_FLING_DP_S}dp/s"
        if velocity_dp_s > MAX_FLING_DP_S:
            detail += f"；超过上限 {MAX_FLING_DP_S}dp/s，控件通常会截断"
    else:
        kind = "drag"
        detail = f"{velocity_dp_s:.3f}dp/s < 下限 {MIN_FLING_DP_S}dp/s"

    return SwipeVerdict(distance, duration_ms, velocity_px_s, velocity_dp_s, kind, detail)


def fling_cutoff_ms(distance_px: float) -> float:
    """位移固定时，低于这个时长是 fling，高于它就不是。"""
    return abs(distance_px) * 1000.0 / (MIN_FLING_DP_S * DENSITY)


def ratio_point(
    x_ratio: float,
    y_ratio: float,
    width: int = SCREEN_WIDTH,
    height: int = SCREEN_HEIGHT,
) -> tuple[int, int]:
    """按屏幕比例取点：0.5, 0.5 是屏幕正中；宽高由调用方传入。"""
    if not (0.0 <= x_ratio <= 1.0) or not (0.0 <= y_ratio <= 1.0):
        raise GestureError("比例必须在 0..1")
    return int(width * x_ratio), int(height * y_ratio)


# ---------------------------------------------------------------------------
# demo：打印命令并逐参数解释
# ---------------------------------------------------------------------------


def _print_command(cmd: AdbCommand) -> None:
    print(f"[命令] {cmd.line}")
    for note in cmd.notes:
        print(f"  - {note}")


def demo_swipe() -> None:
    print("== 1. 滑动：起点、终点、时长 ==")
    cmd = build_swipe(540, 1440, 540, 576, 300)
    _print_command(cmd)
    verdict = classify_swipe(864, 300)
    print(f"[换算] 864px / 300ms = {verdict.velocity_px_s:.1f}px/s = {verdict.velocity_dp_s:.1f}dp/s")
    print(f"[判定] {verdict.kind}（{verdict.detail}）")
    print("  - 540 是屏宽的一半；1440/576 是屏高 1920 的 75%/30%，和 app.py:114-118 一致")
    print()


def demo_long_press() -> None:
    print("== 2. 长按：原地按下再抬起 ==")
    cmd = build_long_press(540, 840, 700)
    _print_command(cmd)
    print(f"[判定] {classify_swipe(0, 700).kind}：位移 0px，按住 700ms")
    print("  - adb 没有 input longpress；labs/_shared/adb.py:186-187 就是用同点 swipe 实现的")
    print()


def demo_text() -> None:
    print("== 3. 输入文本：空格、引号、中文 ==")
    for sample in ("qa user", "it's 50%"):
        cmd = build_text(sample)
        print(f"[文本] {sample!r} -> {cmd.line}")
        for note in cmd.notes:
            print(f"  - {note}")
    try:
        build_text("你好")
    except NonAsciiTextError as exc:
        print(f"[文本] '你好' -> [拒绝] {exc}")
        print(f"[替代] {chinese_fallback('你好')}")
        print("  - 这条广播要求设备已安装并启用 ADBKeyBoard，本章 labs 不包含它")
    try:
        build_text("100%s")
    except GestureError as exc:
        print(f"[文本] '100%s' -> [拒绝] {exc}")
    print()


def demo_submit() -> None:
    print("== 4. 组合：输入后回车 ==")
    text_cmd, enter_cmd = build_submit("qa user")
    _print_command(text_cmd)
    _print_command(enter_cmd)
    print("  - 两条命令之间要等输入法把文本提交完，否则回车可能落在候选词上")
    print()


def demo_verdicts() -> None:
    print("== 5. 假执行器：同一段滑动，只改时长 ==")
    distance = 864
    print(f"[模型] {DENSITY_DPI}dpi -> density {DENSITY:g}；最小 fling {MIN_FLING_DP_S}dp/s；"
          f"触摸容差 {TOUCH_SLOP_DP}dp={TOUCH_SLOP_DP * DENSITY:.0f}px；长按 {LONG_PRESS_TIMEOUT_MS}ms")
    print(f"[几何] 屏 {SCREEN_WIDTH}x{SCREEN_HEIGHT}，y 75%->30%，位移 {distance}px")
    print(f"{'时长ms':>8}  {'px/s':>10}  {'dp/s':>10}  判定")
    for duration in (30, 200, 300, 600, 1200, 3000, 6283, 6284, 6500):
        verdict = classify_swipe(distance, duration)
        print(f"{duration:>8}  {verdict.velocity_px_s:>10.1f}  {verdict.velocity_dp_s:>10.3f}  {verdict.kind}")
    print(f"[翻转] 临界时长 {fling_cutoff_ms(distance):.2f}ms：6283ms 还是 fling，6284ms 变 drag")
    print("  - 50dp/s 的门槛很低，正常快滑几乎必然 fling；想禁 fling 不能只靠「滑慢一点」")
    print()


def demo_shapes() -> None:
    print("== 6. 同一时长、不同位移：分类先看容差 ==")
    for distance, duration in ((20, 300), (864, 300), (864, 6284)):
        verdict = classify_swipe(distance, duration)
        print(f"[{distance:>3}px/{duration:>4}ms] {verdict.kind:<10} {verdict.detail}")
    print("  - 20px 在 22px 容差内，哪怕只按 300ms 也是 tap，不是「很小的 fling」")
    print()


def demo_ratio() -> None:
    print("== 7. 比例坐标：换分辨率不换比例 ==")
    for screen, size in (("1080x1920", (1080, 1920)), ("1440x3200", (1440, 3200))):
        point = ratio_point(0.5, 0.5, *size)
        print(f"[{screen}] 0.5,0.5 -> {point}")
    print("  - 绝对坐标写死 540,960，在 1440x3200 上会偏左偏上")
    print()


def demo() -> int:
    demo_swipe()
    demo_long_press()
    demo_text()
    demo_submit()
    demo_verdicts()
    demo_shapes()
    demo_ratio()
    print("跑完。以上命令都只打印、不执行；真机执行前先 `adb devices` 确认设备在线。")
    return 0


# ---------------------------------------------------------------------------
# check：不连设备也能自检的断言
# ---------------------------------------------------------------------------


def check() -> int:
    swipe = build_swipe(540, 1440, 540, 576, 300)
    assert swipe.args == ("shell", "input", "swipe", "540", "1440", "540", "576", "300")
    assert swipe.line == "adb shell input swipe 540 1440 540 576 300"

    long_press = build_long_press(540, 840, 700)
    assert long_press.args[3:7] == ("540", "840", "540", "840")
    assert long_press.args[-1] == "700"

    assert build_tap(540, 960).args[-2:] == ("540", "960")
    assert build_keyevent(KEYCODE_ENTER).args[-1] == "66"

    text = build_text("qa user")
    assert text.args[-1] == "qa%suser"
    assert build_text("it's 50%").args[-1] == "'it'\\''s%s50%'"
    for bad in ("你好", "line\nbreak", "100%s", ""):
        try:
            build_text(bad)
        except GestureError:
            pass
        else:
            raise AssertionError(f"应当拒绝：{bad!r}")

    assert classify_swipe(864, 300).is_fling
    assert classify_swipe(864, 200).is_fling
    assert not classify_swipe(864, 6284).is_fling
    assert classify_swipe(864, 6283).is_fling
    assert classify_swipe(20, 300).kind == "tap"
    assert classify_swipe(20, 700).kind == "long_press"
    assert classify_swipe(864, 30000).kind == "drag"
    assert classify_swipe(864, 30).velocity_dp_s > MAX_FLING_DP_S
    assert math.isclose(fling_cutoff_ms(864), 6283.6363, rel_tol=1e-4)

    assert ratio_point(0.5, 0.5) == (540, 960)
    print("ch27_extras 自检通过：6 类命令编译、1 个 fling 模型、0 个真机依赖")
    return 0


if __name__ == "__main__":
    raise SystemExit(check() if "--check" in sys.argv[1:] else demo())
