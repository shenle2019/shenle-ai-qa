"""第 25 章补充实验：一段 dump 上的三级回退、同名节点与坐标换算。

不连真机、不装第三方库，只用标准库和仓库里的 `labs/_shared/ui_tree.py`。
样例 XML 是按 Android 真实层级手写的：FrameLayout -> LinearLayout -> RecyclerView
-> 行容器 -> TextView / Button，属性名与 uiautomator dump 一致。

用法（在仓库根目录）::

    .\.venv\Scripts\python.exe labs\ch25-locators\ch25_extras.py
"""

from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # Windows 终端默认 GBK，统一成 UTF-8

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labs._shared.app import App, AppError  # noqa: E402
from labs._shared.ui_tree import Bounds, Node, parse_dump  # noqa: E402

# 两个「加入购物车」按钮在视觉上分别是第 2 行和第 1 行，但 XML 里 index=0 的那行
# 排在下面（倒序列表、动画帧、复用都会出现这种顺序）。用来演示「按 y 排序」。
SAMPLE_DUMP = """<hierarchy rotation="0">
  <node index="0" text="" resource-id="" class="android.widget.FrameLayout" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[0,0][1080,1920]">
    <node index="0" text="" resource-id="com.shop.demo:id/toolbar" class="android.widget.LinearLayout" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[0,0][1080,180]">
      <node index="0" text="购物车" resource-id="" class="android.widget.TextView" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[420,60][660,120]" />
      <node index="1" text="" resource-id="com.shop.demo:id/back" class="android.widget.ImageButton" package="com.shop.demo" content-desc="返回" checkable="false" checked="false" clickable="true" enabled="true" focusable="true" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[24,48][120,144]" />
    </node>
    <node index="1" text="耳机" resource-id="com.shop.demo:id/search_bar" class="android.widget.EditText" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="true" enabled="true" focusable="true" focused="false" scrollable="false" long-clickable="true" password="false" selected="false" bounds="[48,200][900,320]" />
    <node index="2" text="搜索" resource-id="" class="android.widget.Button" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="true" enabled="true" focusable="true" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[920,200][1056,320]" />
    <node index="3" text="" resource-id="com.shop.demo:id/list" class="androidx.recyclerview.widget.RecyclerView" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="true" long-clickable="false" password="false" selected="false" bounds="[0,360][1080,1700]">
      <node index="0" text="" resource-id="com.shop.demo:id/row" class="android.widget.LinearLayout" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="true" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="true" password="false" selected="false" bounds="[0,660][1080,960]">
        <node index="0" text="降噪耳机" resource-id="com.shop.demo:id/name" class="android.widget.TextView" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[72,700][480,770]" />
        <node index="1" text="￥599" resource-id="com.shop.demo:id/price" class="android.widget.TextView" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[72,800][300,860]" />
        <node index="2" text="加入购物车" resource-id="com.shop.demo:id/cart" class="android.widget.Button" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="true" enabled="true" focusable="true" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[700,770][1032,890]" />
      </node>
      <node index="1" text="" resource-id="com.shop.demo:id/row" class="android.widget.LinearLayout" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="true" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="true" password="false" selected="false" bounds="[0,360][1080,660]">
        <node index="0" text="无线耳机" resource-id="com.shop.demo:id/name" class="android.widget.TextView" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[72,400][480,470]" />
        <node index="1" text="￥299" resource-id="com.shop.demo:id/price" class="android.widget.TextView" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[72,500][300,560]" />
        <node index="2" text="加入购物车" resource-id="com.shop.demo:id/cart" class="android.widget.Button" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="true" enabled="true" focusable="true" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[700,470][1032,590]" />
      </node>
    </node>
    <node index="4" text="合计 ￥898" resource-id="com.shop.demo:id/total" class="android.widget.TextView" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="false" enabled="true" focusable="false" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[72,1640][480,1700]" />
    <node index="5" text="结算" resource-id="" class="android.widget.Button" package="com.shop.demo" content-desc="" checkable="false" checked="false" clickable="true" enabled="true" focusable="true" focused="false" scrollable="false" long-clickable="false" password="false" selected="false" bounds="[72,1740][1008,1884]" />
  </node>
</hierarchy>"""


def rule(text: str) -> None:
    print(f"\n=== {text} ===")


def bounds_text(b: Bounds) -> str:
    return f"[{b.x1},{b.y1}][{b.x2},{b.y2}]"


def report(node: Node, *, indent: str = "    ") -> tuple[int, int]:
    """打印命中节点、bounds、换算出的点击坐标。"""
    cls = node.class_name.rsplit(".", 1)[-1]
    x, y = node.center
    print(f"{indent}命中 {cls}  id={node.id_short or '-'}  text={node.text or '-'}  desc={node.content_desc or '-'}")
    print(f"{indent}bounds={bounds_text(node.bounds)}  宽高={node.bounds.width}x{node.bounds.height}")
    print(f"{indent}点击坐标=({x}, {y})  ->  adb shell input tap {x} {y}")
    return x, y


def locate(
    tree: Node,
    *,
    id_short: str | None = None,
    text: str | None = None,
    class_name: str | None = None,
) -> tuple[Node, list[tuple[str, str, int]], int]:
    """三级回退：resource-id -> text -> class。

    每一级只接受「恰好 1 个」；0 个才继续回退，多个直接报错（歧义不是落空）。
    返回 (节点, 实际尝试过的级别, 总级数)。
    """
    plan: list[tuple[str, dict[str, str], str]] = []
    if id_short is not None:
        plan.append(("resource-id", {"id_short": id_short}, id_short))
    if text is not None:
        plan.append(("text", {"text": text}, text))
    if class_name is not None:
        plan.append(("class", {"class_name": class_name}, class_name))
    if not plan:
        raise ValueError("至少给一个条件")

    attempts: list[tuple[str, str, int]] = []
    for name, criteria, value in plan:
        hits = tree.find_all(**criteria)
        attempts.append((name, value, len(hits)))
        if len(hits) == 1:
            return hits[0], attempts, len(plan)
        if len(hits) > 1:
            labels = " / ".join(f"<{n.label}@{bounds_text(n.bounds)}>" for n in hits[:3])
            raise LookupError(f"{name}={value!r} 命中 {len(hits)} 个，不是落空：{labels}")
    summary = "；".join(f"{name}={value!r} {count} 个" for name, value, count in attempts)
    raise LookupError(f"三级回退都没命中：{summary}")


def row_title(node: Node) -> str:
    """从行容器里取商品名；用于「按内容选，不按位置选」。"""
    row = node.parent
    if row is None:
        return ""
    for child in row.children:
        if child.text and child.text != node.text:
            return child.text
    return ""


def demo_tree(tree: Node) -> bool:
    rule("1. 解析后的一帧窗口树")
    print(f"节点总数：{len(tree.walk())}；根节点：{tree.class_name.rsplit('.', 1)[-1]}")
    print(tree.dumps())
    return len(tree.walk()) == 17


def demo_fallback(tree: Node) -> bool:
    rule("2. 三级回退：resource-id -> text -> class")
    cases: list[tuple[str, dict[str, str]]] = [
        ("id 命中，后两级不执行", {"id_short": "search_bar", "text": "耳机", "class_name": "android.widget.EditText"}),
        ("id 落空，text 命中", {"id_short": "checkout", "text": "结算", "class_name": "android.widget.Button"}),
        ("id/text 都落空，class 命中", {"id_short": "nope", "text": "不存在的文案", "class_name": "android.widget.ImageButton"}),
    ]
    ok = True
    for title, kwargs in cases:
        print(f"\n[{title}] {kwargs}")
        try:
            node, attempts, total = locate(tree, **kwargs)
        except LookupError as exc:
            print(f"    失败：{exc}")
            ok = False
            continue
        for level, (name, value, count) in enumerate(attempts, 1):
            print(f"    [{level}/{total}] {name}={value!r} -> {count} 个")
        print(f"    采用第 {len(attempts)} 级")
        report(node)

    print("\n[全部落空]")
    try:
        locate(tree, id_short="nope", text="不存在", class_name="android.widget.SeekBar")
    except LookupError as exc:
        print(f"    失败：{exc}")

    print("\n[id 命中 2 个：歧义不是落空]")
    try:
        locate(tree, id_short="cart", text="加入购物车", class_name="android.widget.Button")
    except LookupError as exc:
        print(f"    失败：{exc}")
    return ok


def demo_same_text(tree: Node) -> bool:
    rule("3. 两个节点同 text：先排序，再选择")
    hits = tree.find_all(text="加入购物车")
    print(f"text='加入购物车' 命中 {len(hits)} 个，按 XML 顺序：")
    for i, node in enumerate(hits):
        print(f"    #{i} y1={node.bounds.y1} 行标题={row_title(node)}")

    ordered = sorted(hits, key=lambda n: (n.bounds.y1, n.bounds.x1))
    print("按 (y1, x1) 视觉顺序重排：")
    for i, node in enumerate(ordered):
        print(f"    #{i} y1={node.bounds.y1} 行标题={row_title(node)}")

    print(f"取视觉第 0 个（{row_title(ordered[0])}）：")
    report(ordered[0])
    print(f"取视觉第 1 个（{row_title(ordered[1])}）：")
    report(ordered[1])

    target = next(n for n in hits if row_title(n) == "降噪耳机")
    print("按行标题选「降噪耳机」，与它在 XML 里排第几无关：")
    report(target)

    same = ordered[0].bounds.y1 < ordered[1].bounds.y1 and row_title(ordered[0]) == "无线耳机"
    return len(hits) == 2 and same and target.bounds.y1 == 770


def demo_duplicate_id() -> bool:
    rule("4. 真实 fixture：列表里的 id 本来就会重复")
    path = ROOT / "labs" / "_shared" / "fixtures" / "sample_list.xml"
    tree = parse_dump(path.read_text(encoding="utf-8"))
    counts = {key: len(tree.find_all(id_short=key)) for key in ("row", "name", "done")}
    print(f"  {path.relative_to(ROOT)}")
    for key, count in counts.items():
        print(f"    id_short={key}: {count} 个")
    try:
        tree.find(id_short="row")
    except LookupError as exc:
        print(f"    find(id_short='row') -> {exc}")
    boxes = [n for n in tree.walk() if n.class_name == "android.widget.CheckBox"]
    print(f"    CheckBox {len(boxes)} 个；第 1 个（下标从 0 起）checked={boxes[1].checked}")
    return counts == {"row": 3, "name": 3, "done": 3} and boxes[1].checked is True


def demo_bounds() -> bool:
    rule("5. bounds 换算：整除（向下取整），不是四舍五入")
    cases = [
        Bounds(0, 240, 1080, 420),
        Bounds(0, 240, 1081, 421),
        Bounds(72, 780, 1008, 900),
    ]
    for b in cases:
        x, y = b.center
        print(f"    {bounds_text(b)}  宽高={b.width}x{b.height}  ->  ({x}, {y})")
    return cases[0].center == (540, 330) and cases[1].center == (540, 330) and cases[2].center == (540, 840)


class FakeDevice:
    """把 App 需要的最小接口假装出来：一帧固定 dump + 记录点击。"""

    def __init__(self, xml: str):
        self.xml = xml
        self.taps: list[tuple[int, int]] = []

    def dump_ui(self) -> str:
        return self.xml

    def tap(self, x: int, y: int) -> None:
        self.taps.append((x, y))

    def size(self) -> tuple[int, int]:
        return (1080, 1920)


def demo_wait_timeout(tree: Node) -> bool:
    rule("6. 等不到时的报错：带上当前界面的文字")
    device = FakeDevice(SAMPLE_DUMP)
    app = App(device, poll=0.01)
    try:
        app.wait_for(lambda n: n.text == "不存在的按钮", timeout=0.05)
    except AppError as exc:
        print(f"    {exc}")
        return "当前界面" in str(exc) and "购物车" in str(exc)
    return False


def demo_id_vs_text() -> bool:
    rule("7. text 会随数据变，id 不会")
    path = ROOT / "labs" / "_shared" / "fixtures" / "sample_login.xml"
    original = path.read_text(encoding="utf-8")
    changed = original.replace('text="alice"', 'text="bob"')
    ok = True
    for label, xml in (("alice 登录", original), ("bob 登录", changed)):
        tree = parse_dump(xml)
        by_id_hits = tree.find_all(id_short="username")
        by_text_hits = tree.find_all(text="alice")
        print(f"  {label}: by_id('username')={len(by_id_hits)} 个 text={by_id_hits[0].text}；"
              f"by_text('alice')={len(by_text_hits)} 个")
        ok = ok and len(by_id_hits) == 1
    return ok


def main() -> int:
    print("ch25 extras：一段 dump 上的三级回退与同名节点选择")
    tree = parse_dump(SAMPLE_DUMP)
    checks = [
        demo_tree(tree),
        demo_fallback(tree),
        demo_same_text(tree),
        demo_duplicate_id(),
        demo_bounds(),
        demo_wait_timeout(tree),
        demo_id_vs_text(),
    ]
    print(f"\n自检 {sum(checks)}/{len(checks)} 通过")
    print("结论：id 优先，text 兜底，class 最后；同名节点先按 bounds 排序，再按内容收窄。")
    return 0 if all(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
