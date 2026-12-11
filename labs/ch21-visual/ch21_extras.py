"""第 21 章补充实验：不装 Pillow、不装 Playwright 也能跑的三件事。

跑法::

    .\\.venv\\Scripts\\python.exe labs\\ch21-visual\\ch21_extras.py

为什么要单独写这个文件：

- `visual.py` 的 `diff_ratio` 依赖 Pillow，`a11y.py` 依赖 Playwright。
  初学者的机器上常常只装了一半，于是「笔记里的数字」没法复现。
- 这里用标准库把两件事各做一遍：读 PNG 像素算差异比例、用 html.parser
  复刻那五条可访问性规则。跑完你会看到，核心口径只有几十行。

它不是 `visual.py` 的替代品：没有浏览器，就没有「JS 插入后的 DOM」，
也没有抗锯齿、字体渲染、滚动高度这些真实变量。它只是把口径摊开给你看。
"""

from __future__ import annotations

import struct
import sys
import tempfile
import zlib
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, build_opener

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ---------------------------------------------------------------- PNG 读写
# 最小 PNG：8 位、RGB（color type 2）、每行 filter=0。只够本文件自己用。
def write_png(path: Path, width: int, height: int, pixel_at) -> Path:
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter type 0: None
        for x in range(width):
            raw.extend(pixel_at(x, y))

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n"
    data += chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    Path(path).write_bytes(data)
    return Path(path)


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def read_png(path: Path) -> tuple[int, int, bytes, int]:
    """返回 (宽, 高, 逐行 RGB 字节, 每像素字节数)。支持 filter 0–4。"""
    blob = Path(path).read_bytes()
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"不是 PNG：{path}")
    pos, idat, width, height, color = 8, b"", 0, 0, 2
    while pos < len(blob):
        length = struct.unpack(">I", blob[pos:pos + 4])[0]
        tag, payload = blob[pos + 4:pos + 8], blob[pos + 8:pos + 8 + length]
        if tag == b"IHDR":
            width, height, depth, color = struct.unpack(">IIBB", payload[:10])
            if depth != 8 or color not in (0, 2):
                raise ValueError("只支持 8 位灰度或 RGB")
        elif tag == b"IDAT":
            idat += payload
        elif tag == b"IEND":
            break
        pos += 12 + length

    bpp = 3 if color == 2 else 1
    stride = width * bpp
    raw = zlib.decompress(idat)
    rows, prev, offset = [], bytearray(stride), 0
    for _ in range(height):
        kind = raw[offset]
        offset += 1
        line = bytearray(raw[offset:offset + stride])
        offset += stride
        if kind == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif kind == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif kind == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif kind == 4:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                upleft = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(left, prev[i], upleft)) & 0xFF
        elif kind != 0:
            raise ValueError(f"未知 filter：{kind}")
        rows.append(bytes(line))
        prev = line
    return width, height, b"".join(rows), bpp


def _luma(r: int, g: int, b: int) -> int:
    """BT.601 亮度，Pillow 的 convert("L") 走的是同一套权重。"""
    return (299 * r + 587 * g + 114 * b) // 1000


def diff_stats(baseline: Path, current: Path, tolerance: int = 16, mode: str = "luma") -> dict:
    """复刻 visual.diff_ratio 的口径，额外返回 changed / total / max 通道口径。"""
    w1, h1, p1, bpp1 = read_png(baseline)
    w2, h2, p2, bpp2 = read_png(current)
    if (w1, h1) != (w2, h2):
        raise ValueError(f"尺寸不一致：{(w1, h1)} vs {(w2, h2)}，请先统一 viewport 和 full_page")

    total = w1 * h1
    changed = 0
    min_x, min_y, max_x, max_y = total, total, -1, -1
    for y in range(h1):
        row1 = y * w1 * bpp1
        row2 = y * w2 * bpp2
        for x in range(w1):
            i1 = row1 + x * bpp1
            i2 = row2 + x * bpp2
            if bpp1 == 3:
                r1, g1, b1 = p1[i1], p1[i1 + 1], p1[i1 + 2]
                r2, g2, b2 = p2[i2], p2[i2 + 1], p2[i2 + 2]
            else:
                r1 = g1 = b1 = p1[i1]
                r2 = g2 = b2 = p2[i2]
            if mode == "max":
                delta = max(abs(r1 - r2), abs(g1 - g2), abs(b1 - b2))
            else:
                delta = abs(_luma(r1, g1, b1) - _luma(r2, g2, b2))
            if delta > tolerance:
                changed += 1
                min_x, min_y = min(min_x, x), min(min_y, y)
                max_x, max_y = max(max_x, x), max(max_y, y)

    box = None if max_x < 0 else (min_x, min_y, max_x + 1, max_y + 1)
    return {
        "changed": changed,
        "total": total,
        "ratio": round(changed / total, 6),
        "box": box,
        "tolerance": tolerance,
        "mode": mode,
    }


# ---------------------------------------------------------------- 演示一：像素预算
def pixel_budget(width: int, height: int, percent: float) -> int:
    """percent 是百分数，0.2 表示 0.2%。返回允许变化的像素个数（向下取整）。"""
    return int(width * height * percent / 100)


def demo_pixel_budget() -> None:
    print("== 1. 0.2% 的像素预算 ==")
    cases = [(1280, 900), (1024, 374)]
    for width, height in cases:
        total = width * height
        print(f"{width}x{height}: 总像素 {total:,}，0.2% = {pixel_budget(width, height, 0.2):,} px")
    blocks = [(16, 16, "16x16 图标"), (64, 64, "64x64 头像"), (1280, 40, "整宽 40px 横条")]
    total = 1280 * 900
    for width, height, label in blocks:
        ratio = width * height / total
        print(f"{label}: {width * height:,} px -> {ratio:.4%}（{'超' if ratio > 0.002 else '未超'} 0.2%）")
    assert pixel_budget(1280, 900, 0.2) == 2304
    assert 64 * 64 / (1280 * 900) > 0.002


# ---------------------------------------------------------------- 演示二：容差压噪
def demo_tolerance() -> None:
    print("\n== 2. 容差压掉的是噪声，还是真变化 ==")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "base.png"
        noisy = Path(tmp) / "noisy.png"

        write_png(base, 200, 200, lambda x, y: (240, 240, 240))

        def noisy_pixel(x: int, y: int) -> tuple[int, int, int]:
            index = y * 200 + x
            if index < 120:  # 模拟抗锯齿：每像素 +3
                return (243, 243, 243)
            if index < 150:  # 模拟字体 hinting：每像素 +9
                return (249, 249, 249)
            if index < 250:  # 真变化：100 个像素变黑
                return (0, 0, 0)
            return (240, 240, 240)

        write_png(noisy, 200, 200, noisy_pixel)
        for tolerance in (0, 8, 16, 32, 250):
            stats = diff_stats(base, noisy, tolerance=tolerance)
            verdict = "阻断" if stats["ratio"] > 0.002 else "通过"
            print(f"tolerance={tolerance:>3}: changed={stats['changed']:>3} ratio={stats['ratio']:.4%} -> {verdict}")
        assert diff_stats(base, noisy, tolerance=16)["changed"] == 100
        assert diff_stats(base, noisy, tolerance=250)["changed"] == 0


# ---------------------------------------------------------------- 演示三：通道盲区
def demo_channel_gap() -> None:
    print("\n== 3. 同一处改动，两种口径给出的结论 ==")
    with tempfile.TemporaryDirectory() as tmp:
        black = write_png(Path(tmp) / "black.png", 20, 20, lambda x, y: (0, 0, 0))
        blue60 = write_png(Path(tmp) / "blue60.png", 20, 20, lambda x, y: (0, 0, 60))
        luma = diff_stats(black, blue60, tolerance=16, mode="luma")
        maxed = diff_stats(black, blue60, tolerance=16, mode="max")
        print("改动 (0,0,0) -> (0,0,60)，tolerance=16")
        print(f"  亮度口径 luma: ratio={luma['ratio']:.6f} changed={luma['changed']}（查不出）")
        print(f"  逐通道 max  : ratio={maxed['ratio']:.6f} changed={maxed['changed']}（查得出）")
        print(f"  luma((0,0,60)) = {_luma(0, 0, 60)}，蓝色权重只有 0.114")
        assert luma["changed"] == 0 and maxed["changed"] == 400


# ---------------------------------------------------------------- 演示四：bbox
def demo_bbox() -> None:
    print("\n== 4. 差异比例告诉你「多少」，bbox 告诉你「哪里」 ==")
    with tempfile.TemporaryDirectory() as tmp:
        base = write_png(Path(tmp) / "base.png", 300, 200, lambda x, y: (255, 255, 255))

        def with_block(x: int, y: int) -> tuple[int, int, int]:
            return (0, 0, 0) if 100 <= x < 140 and 50 <= y < 70 else (255, 255, 255)

        changed = write_png(Path(tmp) / "changed.png", 300, 200, with_block)
        stats = diff_stats(base, changed, tolerance=16)
        print(f"300x200 上画一块 40x20 的黑矩形：changed={stats['changed']} ratio={stats['ratio']:.6f}")
        print(f"box={stats['box']}（右、下是开区间：140 和 70 不在框内）")
        assert stats["box"] == (100, 50, 140, 70)


# ---------------------------------------------------------------- 演示五：纯标准库 a11y 审计
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _Collector(HTMLParser):
    """把 DOM 拍平成节点列表：tag / attrs / 累积文本。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.nodes: list[dict] = []
        self.stack: list[dict] = []

    def _node(self, tag: str, attrs) -> dict:
        node = {"tag": tag, "attrs": {k: (v or "") for k, v in attrs}, "text": ""}
        self.nodes.append(node)
        return node

    def handle_starttag(self, tag: str, attrs) -> None:
        node = self._node(tag, attrs)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs) -> None:
        self._node(tag, attrs)

    def handle_data(self, data: str) -> None:
        for node in self.stack:
            node["text"] += data

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                return


def _outer(node: dict) -> str:
    attrs = "".join(f' {k}="{v}"' for k, v in node["attrs"].items())
    return f"<{node['tag']}{attrs}>"


def audit_html(html: str) -> list[dict[str, str]]:
    """复刻 a11y.AUDIT_JS 的五条规则，但只看服务端返回的静态 HTML。"""
    collector = _Collector()
    collector.feed(html)
    collector.close()
    nodes = collector.nodes
    issues: list[dict[str, str]] = []

    def push(rule: str, node: dict, detail: str) -> None:
        issues.append({"rule": rule, "detail": detail, "html": _outer(node)})

    labels_for = {n["attrs"]["for"] for n in nodes if n["tag"] == "label" and n["attrs"].get("for")}
    for node in nodes:
        if node["tag"] == "img" and "alt" not in node["attrs"]:
            push("img-alt", node, "图片缺少 alt")
        if node["tag"] in ("input", "select", "textarea") and node["attrs"].get("type") != "hidden":
            attrs = node["attrs"]
            named = (
                attrs.get("id", "") in labels_for
                or "aria-label" in attrs
                or "aria-labelledby" in attrs
                or "placeholder" in attrs
            )
            if not named:
                push("field-name", node, "表单控件没有可访问名")
        if node["tag"] in ("button", "a"):
            named = "aria-label" in node["attrs"] or "aria-labelledby" in node["attrs"]
            if not node["text"].strip() and not named:
                push("control-name", node, "按钮或链接没有可读文本")

    last_level = 0
    for node in nodes:
        if node["tag"] in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = int(node["tag"][1])
            if last_level and level - last_level > 1:
                push("heading-order", node, f"标题从 h{last_level} 跳到 h{level}")
            last_level = level

    seen: set[str] = set()
    for node in nodes:
        node_id = node["attrs"].get("id", "")
        if node_id and node_id in seen:
            push("duplicate-id", node, f"id 重复：{node_id}")
        if node_id:
            seen.add(node_id)
    return issues


def _fetch_page(opener, url: str) -> str:
    with opener.open(url, timeout=5) as response:
        return response.read().decode("utf-8")


def demo_static_audit() -> None:
    print("\n== 5. 纯标准库审计真实迷你站（对比浏览器端） ==")
    from labs._shared.mini_site import serve

    with serve() as site:
        opener = build_opener(HTTPCookieProcessor(CookieJar()))
        login_html = _fetch_page(opener, f"{site}/login")
        body = urlencode({"username": "alice", "password": "secret"}).encode()
        with opener.open(f"{site}/login", data=body, timeout=5):
            pass
        profile_html = _fetch_page(opener, f"{site}/profile")

        print(f"/login   静态审计：{len(audit_html(login_html))} 条")
        print(f"/profile 静态审计：{len(audit_html(profile_html))} 条")

        injected = login_html.replace(
            "</main>",
            """
      <h3>跳级标题</h3>
      <img src="/avatar.svg">
      <input type="text">
      <button></button>
      <div id="username"></div>
    </main>""",
        )
        rules = sorted(item["rule"] for item in audit_html(injected))
        print(f"注入 5 处硬伤后：{len(rules)} 条 -> {rules}")

        dynamic = login_html.replace(
            "</main>", '<div id="mount"></div><script>mount.innerHTML = "<input type=\'text\'>"</script></main>'
        )
        print(f"节点由 JS 插入时，静态审计：{len(audit_html(dynamic))} 条；浏览器端 AUDIT_JS 会看到 field-name")
        assert len(audit_html(login_html)) == 0
        assert len(audit_html(profile_html)) == 0
        assert rules == ["control-name", "duplicate-id", "field-name", "heading-order", "img-alt"]
        assert len(audit_html(dynamic)) == 0


def main() -> int:
    demo_pixel_budget()
    demo_tolerance()
    demo_channel_gap()
    demo_bbox()
    demo_static_audit()
    print("\n全部自检通过：口径、阈值、盲区、bbox、五条 a11y 规则都与浏览器端一致（静态部分）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
