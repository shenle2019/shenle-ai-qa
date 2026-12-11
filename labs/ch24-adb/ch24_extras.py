"""第 24 章补充实验：把 adb 的「文本输出」变成结构化结果（纯标准库，不需要真机）。

跑法::

    .\.venv\Scripts\python.exe labs/ch24-adb/ch24_extras.py
    .\.venv\Scripts\python.exe labs/ch24-adb/ch24_extras.py --check   # 断言，失败退出码 1

真机在这里只提供「文本」：`adb devices -l` 打印一张表，`wm size` 打印两行，
`dumpsys window` 打印一大段，`uiautomator dump` 打印一段 XML。把这些文本变成结构化结果
这一步不碰 USB、不碰 adb.exe，所以可以在没有手机的机器上反复跑；等真连上了，
要排查的只剩「设备到底在不在」这一层。

本文件七个纯函数，输入是字符串，输出是 dataclass / list / tuple：

    parse_devices(text)        -> list[DeviceRow]       `adb devices -l`
    build_adb(*args, serial=)  -> list[str]             拼命令，不拼字符串
    escape_input_text(text)    -> str                   `input text` 的空格转义
    parse_wm_size(text)        -> (physical, override)  Override 优先
    parse_focus(text)          -> str                   `dumpsys window` → 包名/Activity
    parse_dump(xml_text)       -> list[TapTarget]       dump XML → 可点元素
    classify_error(stderr)     -> (kind, advice)        报错归因

文件顶部的 SAMPLE_* 是样例字符串（不是本机实测），实测的部分单独标注了「本机实测」。
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass

# Windows 上 stdout 被重定向时默认按 GBK 编码，中文会变成乱码；统一按 UTF-8 输出。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


# --- 样例：本机跑 `adb devices -l` 拿到的原文（0 台设备也是一种有效结果） -------

MEASURED_EMPTY = "List of devices attached\n\n"


# --- 样例：三种典型状态。真实设备的序列号/型号各不相同，格式与字段是一致的。 -----

SAMPLE_DEVICES = """List of devices attached
emulator-5554\tdevice product:sdk_gphone64_x86_64 model:Pixel_5 device:generic_x86_64 transport_id:1
R58M123ABC\tunauthorized usb:1-2 transport_id:2
192.168.1.7:5555\toffline transport_id:3
"""

SAMPLE_WM_SIZE = "Physical size: 1080x2340\nOverride size: 720x1560\n"
SAMPLE_WM_DENSITY = "Physical density: 440\nOverride density: 320\n"

SAMPLE_DUMPSYS = """  mCurrentFocus=Window{1 u0 com.demo.app/com.demo.app.TodoList}
  mFocusedApp=ActivityRecord{2 u0 com.demo.app/.TodoList t12}
"""

# 下拉通知栏时 mCurrentFocus 不是 Activity（没有 包/Activity 这一段），只剩窗口名。
SAMPLE_DUMPSYS_SHADE = """  mCurrentFocus=Window{2f5 u0 NotificationShade}
  mFocusedApp=ActivityRecord{3 u0 com.demo.app/.TodoList t12}
"""

SAMPLE_DUMP_XML = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
  <node index="0" text="" resource-id="" class="android.widget.FrameLayout" package="com.demo.app" clickable="false" enabled="true" bounds="[0,0][1080,2340]">
    <node index="0" text="待办" resource-id="com.demo.app:id/title" class="android.widget.TextView" package="com.demo.app" clickable="false" enabled="true" bounds="[48,120][360,204]" />
    <node index="1" text="新增" resource-id="com.demo.app:id/add" class="android.widget.Button" package="com.demo.app" clickable="true" enabled="true" bounds="[840,2100][1020,2260]" />
    <node index="2" text="" resource-id="com.demo.app:id/root_box" class="android.widget.LinearLayout" package="com.demo.app" clickable="true" enabled="true" bounds="[0,240][1080,2100]" />
    <node index="3" text="已禁用" resource-id="com.demo.app:id/disabled" class="android.widget.Button" package="com.demo.app" clickable="true" enabled="false" bounds="[100,100][200,200]" />
  </node>
</hierarchy>
"""


# --- 1. `adb devices -l` 的文本 → 设备行 --------------------------------------


# `adb devices` 会把这些词放在第二列；不在表里的，说明整句都是状态描述。
KNOWN_STATES = (
    "device",
    "offline",
    "unauthorized",
    "recovery",
    "bootloader",
    "sideload",
    "unknown",
)


@dataclass(frozen=True)
class DeviceRow:
    """一行设备。state 是 adb 的原话，usable 才是「能不能发命令」。"""

    serial: str
    state: str
    model: str = ""
    product: str = ""
    transport_id: str = ""
    raw: str = ""

    @property
    def usable(self) -> bool:
        return self.state == "device"


def parse_devices(text: str) -> list[DeviceRow]:
    """解析 `adb devices -l`。空列表、表头、adb 自己的提示行都跳过。"""
    rows: list[DeviceRow] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            raise ValueError(f"无法解析的设备行：{raw!r}")
        serial, state, rest = parts[0], parts[1], parts[2:]
        if state not in KNOWN_STATES:
            # Linux 上权限不足时整句都是状态：`no permissions (user in plugdev group ...)`
            state = " ".join(parts[1:]).split("(", 1)[0].strip()
            rest = []
        extra: dict[str, str] = {}
        for token in rest:
            if ":" in token:
                key, value = token.split(":", 1)
                extra[key] = value
        rows.append(
            DeviceRow(
                serial=serial,
                state=state,
                model=extra.get("model", ""),
                product=extra.get("product", ""),
                transport_id=extra.get("transport_id", ""),
                raw=line,
            )
        )
    return rows


def summarize_devices(rows: list[DeviceRow]) -> str:
    """一行汇总：总数 + 各状态计数。给日志用，比「有/没有」信息量大。"""
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.state] = counts.get(row.state, 0) + 1
    detail = "，".join(f"{state} {count}" for state, count in sorted(counts.items())) or "无"
    return f"合计 {len(rows)} 台：{detail}"


def render_devices(rows: list[DeviceRow]) -> str:
    """人读的表。不做列宽对齐：中文宽度在不同终端里算得不一样，宁可错开也别错行。"""
    if not rows:
        return "（空列表）"
    lines = ["序列号｜状态｜型号｜能不能发命令"]
    for row in rows:
        lines.append(f"{row.serial}｜{row.state}｜{row.model or '-'}｜{'能' if row.usable else '不能'}")
    return "\n".join(lines)


# --- 2. 命令构造：列表进，列表出 ----------------------------------------------


def build_adb(*args: str, serial: str | None = None, adb: str = "adb") -> list[str]:
    """拼一条 adb 命令。serial 给了就插 `-s`，参数原样保留、不经过 shell。

    和 `labs/_shared/adb.py:64` 的 `_base()` 是同一个决定：`-s` 只在一个地方拼，
    下面所有子命令都从它长出来，多设备时才不会串台。
    """
    if not args:
        raise ValueError("至少要给一个子命令")
    if "" in args:
        raise ValueError("空字符串会被 adb 丢掉，等于少传一个参数")
    cmd = [adb]
    if serial:
        if any(ch.isspace() for ch in serial):
            raise ValueError(f"serial 不该含空白：{serial!r}")
        cmd += ["-s", serial]
    return cmd + [str(arg) for arg in args]


def escape_input_text(text: str) -> str:
    """`input text` 的空格要写成 `%s`；非 ASCII 直接拒绝，不假装能发。

    这一步对应 `labs/_shared/adb.py:191`：`text.replace(" ", "%s")`。
    中文在 shell 里会被二次解码，结果不是原字；要发中文只能走输入法或 base64 转发。
    """
    if not text:
        raise ValueError("空文本不用发")
    if any(ord(ch) > 127 for ch in text):
        raise ValueError("input text 只保证 ASCII；中文走输入法或 base64 转发")
    return text.replace(" ", "%s")


# --- 3. `wm size` / `wm density`：Override 优先 -------------------------------

_SIZE_RE = re.compile(r"(Physical|Override) size:\s*(\d+)x(\d+)")
_DENSITY_RE = re.compile(r"(Physical|Override) density:\s*(\d+)")


def parse_wm_size(text: str) -> tuple[tuple[int, int], tuple[int, int] | None]:
    """返回 (物理分辨率, Override 或 None)。和 `labs/_shared/adb.py:150` 同一条正则。"""
    found = {kind: (int(w), int(h)) for kind, w, h in _SIZE_RE.findall(text)}
    if "Physical" not in found:
        raise ValueError(f"wm size 输出里没有 Physical size：{text.strip()!r}")
    return found["Physical"], found.get("Override")


def parse_wm_density(text: str) -> tuple[int, int | None]:
    """返回 (物理密度, Override 或 None)。取错会让 dp→px 换算整体偏一档。"""
    found = {kind: int(value) for kind, value in _DENSITY_RE.findall(text)}
    if "Physical" not in found:
        raise ValueError(f"wm density 输出里没有 Physical density：{text.strip()!r}")
    return found["Physical"], found.get("Override")


def effective_size(text: str) -> tuple[int, int]:
    """App 实际拿到的尺寸：有 Override 就用 Override。"""
    physical, override = parse_wm_size(text)
    return override or physical


# --- 4. `dumpsys window` → 前台是哪个界面 -------------------------------------

# 两个正则都要求 `包名/Activity` 这一段：通知栏、锁屏只有窗口名，匹配不上就该退化。
_FOCUS_RE = re.compile(r"mCurrentFocus=Window\{[^}]*?\s([\w.]+)/([\w.$]+)\}")
_APP_RE = re.compile(r"mFocusedApp=ActivityRecord\{[^}]*?\s([\w.]+)/([\w.$]+)")


def _join_activity(package: str, activity: str) -> str:
    """`.TodoList` 补成 `com.demo.app.TodoList`；已经全名就不动。"""
    if activity.startswith("."):
        activity = package + activity
    return f"{package}/{activity}"


def parse_focus(text: str) -> str:
    """优先 mCurrentFocus，退化到 mFocusedApp，都没有就返回空串。

    与 `labs/_shared/adb.py:219` 的 `current_activity()` 同一套规则：下拉通知栏时
    mCurrentFocus 只剩 `NotificationShade`，没有 `包/Activity`，这时必须看 mFocusedApp。
    """
    match = _FOCUS_RE.search(text)
    if match:
        return _join_activity(match.group(1), match.group(2))
    match = _APP_RE.search(text)
    if match:
        return _join_activity(match.group(1), match.group(2))
    return ""


# --- 5. uiautomator dump 的 XML → 可点元素 ------------------------------------

_BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


@dataclass(frozen=True)
class TapTarget:
    """一个可点元素。坐标是 dump 里写的屏幕坐标，center 是 tap 要用的点。"""

    label: str
    resource_id: str
    class_name: str
    bounds: tuple[int, int, int, int]

    @property
    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return (x1 + x2) // 2, (y1 + y2) // 2

    @property
    def area(self) -> int:
        x1, y1, x2, y2 = self.bounds
        return max(0, x2 - x1) * max(0, y2 - y1)

    @property
    def short_id(self) -> str:
        return self.resource_id.split("/", 1)[-1] if self.resource_id else ""


def parse_bounds(raw: str) -> tuple[int, int, int, int]:
    """`[48,120][360,204]` → (48, 120, 360, 204)；解析不了抛 ValueError。"""
    match = _BOUNDS_RE.search(raw or "")
    if not match:
        raise ValueError(f"bounds 格式不对：{raw!r}")
    x1, y1, x2, y2 = (int(group) for group in match.groups())
    return x1, y1, x2, y2


def parse_dump(xml_text: str) -> list[TapTarget]:
    """把 dump 里的 node 压成「可点且启用」的清单，按面积从大到小排。

    只留 clickable=true 且 enabled=true：dump 动辄上百个节点，其中大部分是纯文本，
    真能 tap 的往往个位数。按面积排序是为了让「不小心点了大容器」这种情况排在前面，
    一眼能看见。
    """
    if "<hierarchy" not in xml_text:
        raise ValueError("不是有效的 uiautomator dump（缺 <hierarchy>）")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"dump XML 解析失败：{exc}") from exc
    targets: list[TapTarget] = []
    for element in root.iter("node"):
        if element.get("clickable") != "true" or element.get("enabled", "true") != "true":
            continue
        resource_id = element.get("resource-id", "")
        text = element.get("text", "")
        class_name = element.get("class", "")
        label = text or element.get("content-desc", "") or resource_id.split("/", 1)[-1] or class_name.rsplit(".", 1)[-1]
        targets.append(
            TapTarget(
                label=label,
                resource_id=resource_id,
                class_name=class_name,
                bounds=parse_bounds(element.get("bounds", "")),
            )
        )
    targets.sort(key=lambda item: item.area, reverse=True)
    return targets


def taps_inside(targets: list[TapTarget], width: int, height: int) -> tuple[list[TapTarget], list[TapTarget]]:
    """按「有效分辨率」筛一遍，返回 (屏幕内, 屏幕外)。

    屏幕外的点 `input tap` 不会报错，只会安静地没反应——所以点之前先筛，
    比点完再猜为什么没反应便宜。
    """
    inside, outside = [], []
    for target in targets:
        x, y = target.center
        (inside if 0 <= x < width and 0 <= y < height else outside).append(target)
    return inside, outside


def parse_dump_result(output: str) -> tuple[bool, str]:
    """解析 `uiautomator dump` 自己打印的那一行。返回 (成功?, 路径或错误)。"""
    text = output.strip()
    if not text:
        return False, "空输出"
    if text.upper().startswith("ERROR") or "ERROR:" in text:
        return False, text.splitlines()[0]
    match = re.search(r"dumped to:\s*(\S+)", text)
    if match:
        return True, match.group(1)
    return False, text.splitlines()[0]


# --- 6. 报错归因：stderr 一句话 → 该去查什么 ----------------------------------

# 顺序有意义：`device 'X' not found` 和 `device offline` 都含 device，先匹配更具体的。
ERROR_RULES: tuple[tuple[str, str, str], ...] = (
    ("device '", "serial-not-found", "核对 serial：adb devices -l 里那一列"),
    ("more than one device", "ambiguous", "加 -s serial，或设 ANDROID_SERIAL"),
    ("no permissions", "udev-permission", "Linux 的 udev 规则 / 换一个 USB 口"),
    ("unauthorized", "unauthorized", "点亮屏幕，点「允许 USB 调试」"),
    ("device offline", "offline", "重插线，或 adb kill-server 后重来"),
    ("no devices/emulators found", "no-device", "查线、USB 调试开关、驱动"),
    ("closed", "connection-closed", "USB 松了或 adb 服务重启过"),
)


def classify_error(stderr: str) -> tuple[str, str]:
    """返回 (类别, 下一步)。认不出就返回 ('unknown', 原始首行)，不硬猜。"""
    first = (stderr or "").strip().splitlines()[0] if (stderr or "").strip() else ""
    for needle, kind, advice in ERROR_RULES:
        if needle in first:
            return kind, advice
    return "unknown", first or "（stderr 为空）"


# --- 演示 ---------------------------------------------------------------------


def demo() -> int:
    print("== 1. `adb devices -l`：0 台也是有效结果 ==")
    print(f"[本机实测] repr = {MEASURED_EMPTY!r}")
    empty = parse_devices(MEASURED_EMPTY)
    print(f"[解析] {len(empty)} 台；{summarize_devices(empty)}")
    print("[判断] 空列表不是异常，是「没有任何设备被 adb 看见」这一事实。")

    print("\n== 2. 三种状态：device / unauthorized / offline ==")
    rows = parse_devices(SAMPLE_DEVICES)
    print(render_devices(rows))
    print(summarize_devices(rows))
    print(f"[可用] {[row.serial for row in rows if row.usable]}")

    print("\n== 3. 拼命令：列表参数，不经过 shell ==")
    single = build_adb("shell", "getprop", "ro.product.model")
    multi = build_adb("shell", "wm", "size", serial="emulator-5554")
    print(f"[单设备] {single}")
    print(f"[多设备] {multi}")
    print(f"[转义] {'hello world'!r} -> {escape_input_text('hello world')!r}")
    try:
        escape_input_text("你好")
    except ValueError as exc:
        print(f"[拒绝] {exc}")

    print("\n== 4. wm size：Override 优先 ==")
    physical, override = parse_wm_size(SAMPLE_WM_SIZE)
    print(f"[物理] {physical[0]}x{physical[1]}")
    print(f"[覆盖] {override[0]}x{override[1]}" if override else "[覆盖] 无")
    print(f"[有效] {effective_size(SAMPLE_WM_SIZE)}  <- 坐标换算按这个算")
    print(f"[密度] 物理 {parse_wm_density(SAMPLE_WM_DENSITY)[0]}dpi，有效 {parse_wm_density(SAMPLE_WM_DENSITY)[1]}dpi")

    print("\n== 5. dumpsys window：前台界面 ==")
    print(f"[正常] {parse_focus(SAMPLE_DUMPSYS)}")
    print(f"[通知栏] {parse_focus(SAMPLE_DUMPSYS_SHADE)}  <- mCurrentFocus 不是 Activity，退到 mFocusedApp")
    print(f"[空] {parse_focus('')!r}")

    print("\n== 6. dump XML：可点元素与 tap 点 ==")
    targets = parse_dump(SAMPLE_DUMP_XML)
    for target in targets:
        print(f"[可点] {target.label} id={target.short_id} 面积={target.area} center={target.center}")
    print(f"[统计] {len(targets)} 个可点元素（clickable=true 且 enabled=true）")
    big = targets[0]
    print(f"[提醒] 面积最大的是 {big.label!r}（{big.short_id}），点它等于点一大片空白")
    inside, outside = taps_inside(targets, 720, 1560)
    print(f"[按 720x1560 筛] 屏内 {len(inside)} 个，屏外 {len(outside)} 个：{[t.label for t in outside]}")

    print("\n== 7. dump 命令自己的输出 ==")
    for line in (
        "UI hierchary dumped to: /sdcard/window_dump.xml",
        "ERROR: could not get idle state.",
        "",
    ):
        ok, detail = parse_dump_result(line)
        print(f"[{ok}] {line!r} -> {detail}")

    print("\n== 8. 报错归因 ==")
    for stderr in (
        "adb.exe: no devices/emulators found",
        "adb.exe: device 'FAKE1234' not found",
        "error: device unauthorized.",
        "error: device offline",
        "error: more than one device/emulator",
        "error: closed",
    ):
        kind, advice = classify_error(stderr)
        print(f"[{kind:<16}] {stderr:<42} -> {advice}")
    return 0


# --- 自检：不依赖真机，全绿退出 0 -------------------------------------------


def check() -> int:
    assert parse_devices(MEASURED_EMPTY) == []
    rows = parse_devices(SAMPLE_DEVICES)
    assert [row.state for row in rows] == ["device", "unauthorized", "offline"]
    assert [row.usable for row in rows] == [True, False, False]
    assert rows[0].model == "Pixel_5" and rows[0].transport_id == "1"
    assert rows[1].model == "" and rows[1].serial == "R58M123ABC"
    assert summarize_devices(rows) == "合计 3 台：device 1，offline 1，unauthorized 1"

    assert build_adb("shell", "wm", "size") == ["adb", "shell", "wm", "size"]
    assert build_adb("shell", "wm", "size", serial="S1") == ["adb", "-s", "S1", "shell", "wm", "size"]
    for bad in ((), ("shell", "")):
        try:
            build_adb(*bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"应当拒绝：{bad!r}")

    assert escape_input_text("hello world") == "hello%sworld"
    try:
        escape_input_text("你好")
    except ValueError:
        pass
    else:
        raise AssertionError("中文应当被拒绝")

    assert parse_wm_size(SAMPLE_WM_SIZE) == ((1080, 2340), (720, 1560))
    assert effective_size(SAMPLE_WM_SIZE) == (720, 1560)
    assert effective_size("Physical size: 1080x2340\n") == (1080, 2340)
    assert parse_wm_density(SAMPLE_WM_DENSITY) == (440, 320)

    assert parse_focus(SAMPLE_DUMPSYS) == "com.demo.app/com.demo.app.TodoList"
    assert parse_focus(SAMPLE_DUMPSYS_SHADE) == "com.demo.app/com.demo.app.TodoList"
    assert parse_focus("") == ""

    targets = parse_dump(SAMPLE_DUMP_XML)
    assert [target.short_id for target in targets] == ["root_box", "add"]
    assert targets[0].center == (540, 1170) and targets[0].area == 1080 * 1860
    assert targets[1].center == (930, 2180)
    assert taps_inside(targets, 1080, 2340)[1] == []
    assert [t.label for t in taps_inside(targets, 720, 1560)[1]] == ["新增"]

    assert parse_dump_result("UI hierchary dumped to: /sdcard/window_dump.xml") == (True, "/sdcard/window_dump.xml")
    assert parse_dump_result("ERROR: could not get idle state.")[0] is False
    assert parse_dump_result("") == (False, "空输出")
    assert classify_error("adb.exe: no devices/emulators found")[0] == "no-device"
    assert classify_error("adb.exe: device 'FAKE1234' not found")[0] == "serial-not-found"
    assert classify_error("error: device unauthorized.")[0] == "unauthorized"
    assert classify_error("error: device offline")[0] == "offline"
    assert classify_error("error: more than one device/emulator")[0] == "ambiguous"
    assert classify_error("") == ("unknown", "（stderr 为空）")
    print("ch24_extras 自检通过：7 个纯函数、0 个真机依赖")
    return 0


if __name__ == "__main__":
    raise SystemExit(check() if "--check" in sys.argv[1:] else demo())
