# 第 25 章 · 元素定位与窗口树

界面上每个控件都有属性：文字、id、类型、坐标。定位就是「用哪几个属性把唯一一个控件挑出来」。

浏览器里还能打开 DevTools 看实时 DOM；APP 里没有这个东西。你能拿到的只有 `adb shell uiautomator dump` 导出的一帧 XML——它是**快照**，不是活的树。点一下、滑一下、等一个动画，这一帧就过期了。

本章代码都在 `labs/ch25-locators/`：`locate.py` 是六个定位函数，`test_locate.py` 是 7 条离线用例加 1 条真机用例，`ch25_extras.py` 不连真机——它自带一段按 Android 真实层级手写的 dump，把「三级回退 → 命中节点 → bounds 换算点击坐标 → 同名节点排序」整条链路跑一遍。下面引用的输出都来自这三个文件。

## 1. 窗口树长什么样

`adb shell uiautomator dump /sdcard/w.xml` 会输出当前界面的一棵树：根节点是 `FrameLayout`，下面按层级挂 `TextView`、`Button`、`EditText`、`RecyclerView`。

```bash
adb shell uiautomator dump /sdcard/w.xml
adb pull /sdcard/w.xml .
```

`/sdcard/w.xml` 可以换成任意路径；不传路径时默认写到 `/sdcard/window_dump.xml`。拉回本地用浏览器或编辑器打开，就是一棵带缩进的 XML。

每个节点带这些关键属性：

| 属性 | 用途 | 注意 |
| --- | --- | --- |
| `text` | 可见文字 | 文案会改，密码框显示成掩码 |
| `resource-id` | 开发给的稳定标识 | 最有价值，但第三方 App 可能为空 |
| `content-desc` | 无障碍描述 | 图标按钮通常只有它 |
| `class` | 控件类型 | 常用来兜底或做数量断言 |
| `bounds` | `[x1,y1][x2,y2]` | 点击坐标取中心点 |
| `clickable` | 是否可点 | 文字节点常常不可点，要点它的父节点 |
| `package` | 所属应用包名 | 混入系统弹窗时用来区分 |
| `scrollable` | 是否可滚动 | 判断该不该上滑，比盲滑可靠 |
| `index` | 同级里的序号 | 只保证布局顺序，不保证视觉顺序 |

`labs/_shared/fixtures/sample_login.xml:11` 的登录按钮，只留本章用到的属性长这样（原文件是一整行）：

```xml
<node index="4" text="登录" resource-id="com.demo.app:id/login"
      class="android.widget.Button" package="com.demo.app"
      content-desc="立即登录" clickable="true" enabled="true"
      bounds="[72,780][1008,900]" />
```

### 1.1 从 XML 到 Node：只做三件事

`labs/_shared/ui_tree.py` 把「读 dump」拆成三层：`parse_dump()` 把文本变成树，`Node.find()/find_all()` 在树里找，`Bounds` 负责算坐标。`parse_dump()` 的实现只有十二行（`labs/_shared/ui_tree.py:191-202`）：

```python
def parse_dump(xml_text: str) -> Node:
    """把 dump 文本解析成根节点。空文本/坏 XML 抛 ValueError。"""
    if not xml_text or "<hierarchy" not in xml_text:
        raise ValueError("不是有效的 uiautomator dump")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"dump XML 解析失败：{exc}") from exc
    first = root.find("node")
    if first is None:
        raise ValueError("dump 里没有节点")
    return _node(first)
```

两个细节值得注意。第一，它先检查 `"<hierarchy"` 再交给 `ElementTree`：`uiautomator dump` 失败时经常返回一句 `ERROR: could not get idle state`，直接 `fromstring` 会抛一个和定位无关的解析错。第二，它只取第一个 `node` 当根（`root.find("node")`），因为 dump 的外层永远是 `<hierarchy>`，真正的界面根节点是它的第一个子节点。

`Node`（`labs/_shared/ui_tree.py:55-71`）把属性拆成十五个字段，另外在解析时给每个子节点回填 `parent`（`labs/_shared/ui_tree.py:186-187`），后面找可点祖先就靠它。派生出三个常用属性：`id_short` 把 `com.demo.app:id/login` 切成 `login`（`labs/_shared/ui_tree.py:76-78`），`center` 直接转给 `bounds.center`，`label` 按 `text > content-desc > id_short > class` 取一个短名字用于日志（`labs/_shared/ui_tree.py:85-87`）。

`ch25_extras.py:30` 里那段样例 dump 解析完，`Node.dumps()` 打出来是：

```text
节点总数：17；根节点：FrameLayout
-E- <FrameLayout> 1080x1920 @0,0
  -E- <toolbar> 1080x180 @0,0
    -E- <购物车> 240x60 @420,60
    CE- <返回> 96x96 @24,48
  CE- <耳机> 852x120 @48,200
  CE- <搜索> 136x120 @920,200
  -ES <list> 1080x1340 @0,360
    CE- <row> 1080x300 @0,660
      -E- <降噪耳机> 408x70 @72,700
      -E- <￥599> 228x60 @72,800
      CE- <加入购物车> 332x120 @700,770
    CE- <row> 1080x300 @0,360
      -E- <无线耳机> 408x70 @72,400
      -E- <￥299> 228x60 @72,500
      CE- <加入购物车> 332x120 @700,470
  -E- <合计 ￥898> 408x60 @72,1640
  CE- <结算> 936x144 @72,1740
```

每行开头的三个标记来自 `Node.dumps()`（`labs/_shared/ui_tree.py:152-162`）：`C` 表示 `clickable=true`，`E` 表示 `enabled=true`，`S` 表示 `scrollable=true`，`-` 表示否。所以 `CE- <加入购物车>` 是「可点、可用、不可滚」，`-ES <list>` 是「不可点、可用、可滚」。这行输出比原始 XML 好读，排查「为什么点不到」时先看 `C`。

### 1.2 bounds 怎么变成点击坐标

`bounds` 是四个整数：左上角 `(x1,y1)`、右下角 `(x2,y2)`，解析靠一条正则（`labs/_shared/ui_tree.py:22`）：

```python
BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
```

`Bounds` 的宽高和中心点都是纯算术（`labs/_shared/ui_tree.py:32-42`）：

```python
@property
def width(self) -> int:
    return self.x2 - self.x1

@property
def height(self) -> int:
    return self.y2 - self.y1

@property
def center(self) -> tuple[int, int]:
    return (self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2
```

注意是 `//` 不是 `round()`。`ch25_extras.py:204` 的 `demo_bounds()` 把三种 bounds 并排打出来：

```text
[0,240][1080,420]  宽高=1080x180  ->  (540, 330)
[0,240][1081,421]  宽高=1081x181  ->  (540, 330)
[72,780][1008,900]  宽高=936x120  ->  (540, 840)
```

第二行是关键：宽 1081 的中心是 540，不是 541；高 181 的中心是 330，不是 331。原因就是向下取整。差 1px 对点击通常没影响，但**不要自己写 `round()`**——测试里断言 `device.taps[-1] == node.center`（`labs/ch25-locators/test_locate.py:78-81`），实现和测试必须走同一个函数，否则会在「差一像素」上吵半天。

`Bounds.contains()`（`labs/_shared/ui_tree.py:44-45`）判断某个点是否落在矩形里，滚动查找时用它确认「目标是否已经进入可视区域」，比凭感觉上滑靠谱。

### 1.3 这棵树是快照，不是实时 DOM

每次调用 `App.tree()` 都会重新 dump 一次（`labs/_shared/app.py:27-36`），而不是缓存上一帧。这是刻意的：点击之后界面已经变了，旧树里的坐标可能指向新界面的另一个控件。`Node.parent` 指向的是**解析时**的父节点，它不会跟着界面更新；拿旧 Node 去点，等于拿旧地图找新路。

判断标准很简单：**一次操作一帧树**。同一个动作内部（找节点 → 算坐标 → 点）可以复用同一帧；两个动作之间必须重新取。需要「等界面」时不要 `sleep(3)`，用下一节的 `wait_for()`。

## 2. 定位优先级

1. `resource-id`：最稳。开发改布局时通常不会动它。
2. `content-desc`：图标按钮首选。
3. 文字：可读性好，但最容易随文案变。
4. 类型 + 下标：能跑通，但界面一改顺序就错。
5. 绝对坐标：只在「反正就这一个按钮」时用，且要按分辨率换算比例。

把这五级摊开，稳定性、唯一性和失效场景并不一样：

| 级别 | 稳定性 | 唯一性 | 典型失效场景 |
| --- | --- | --- | --- |
| `resource-id` | 高 | 列表里会重复 | 第三方 App 为空；列表行共用 `row` |
| `content-desc` | 中高 | 通常唯一 | 开发没写；多语言会变 |
| `text` | 低 | 经常重复 | 文案改版；数据显示；密码掩码 |
| `class` + `index` | 低 | 靠位置 | 插入一行、排序变化、改版加控件 |
| 坐标 | 最低 | 天然唯一 | 换分辨率、状态栏高度、字体缩放 |

### 2.1 id 稳定，不等于 id 唯一

`labs/_shared/fixtures/sample_list.xml` 是一份真实的列表 dump：三行待办共用同一个 `row`（第 5、9、13 行），每行的名称共用 `name`（第 6、10、14 行），每行的勾选框共用 `done`（第 7、11、15 行）。`ch25_extras.py:187` 的 `demo_duplicate_id()` 直接读这份文件：

```text
  labs\_shared\fixtures\sample_list.xml
    id_short=row: 3 个
    id_short=name: 3 个
    id_short=done: 3 个
    find(id_short='row') -> 匹配到 3 个节点，请加条件：<row@Bounds(x1=0, y1=240, x2=1080, y2=420)>, <row@Bounds(x1=0, y1=420, x2=1080, y2=600)>, <row@Bounds(x1=0, y1=600, x2=1080, y2=780)>
    CheckBox 3 个；第 1 个（下标从 0 起）checked=True
```

这就是「id 最稳」容易被误读的地方：**稳是「改名风险低」，不是「天然唯一」**。列表、RecyclerView、重复的表单项，id 一定重复。遇到这种情况，id 仍然是最好的第一级，但必须再加一个条件把它收窄——比如「在某一行的容器里找 `done`」，或者「先按标题文字找到行，再取行里的按钮」。

反过来说，`index` 也不是不能用。`test_locate.py:64-68` 就是按类型取第 2 个 CheckBox，并断言它的 `checked is True`；后面还断言取第 10 个会抛 `AppError`：

```python
def test_by_type_uses_index() -> None:
    app, _ = make_app("sample_list.xml")
    assert by_type(app, "android.widget.CheckBox", index=1).checked is True
    with pytest.raises(AppError):
        by_type(app, "android.widget.CheckBox", index=9)
```

这条测试的价值不在「能取到」，而在「越界会报错」。`by_type()`（`labs/ch25-locators/locate.py:29-34`）先过滤出所有同类型节点，再判断 `index >= len(nodes)`，报的是「只找到 3 个，取不到第 9 个」，比 `IndexError: list index out of range` 多了一句人能读懂的话。

### 2.2 优先级是顺序，不是信仰

优先级回答的是「先试哪个」，不是「只许用哪个」。真实页面的情况经常是：id 为空、desc 为空、文字重复，只剩 class。这时候正确的做法不是硬套优先级，而是**换一个能证明唯一性的条件组合**。

`locate.py:12-21` 只有两个函数，却把「首选」和「兜底」的分工写得很清楚：

```python
def by_id(app: App, id_short: str) -> Node:
    """首选：resource-id。开发改布局时最容易保持稳定的一类。"""
    return app.find(id_short=id_short)


def by_text(app: App, text: str, *, exact: bool = True) -> Node:
    """兜底：可见文字。文案一改就失效，所以只当兜底。"""
    if exact:
        return app.find(text=text)
    return app.find(text_contains=text)
```

`exact=False` 走的是 `text_contains`，这是给「文案后面带了角标/省略号」准备的：`test_locate.py:52-55` 用 `by_text(app, "遇到问题", exact=False)` 命中了 `遇到问题？`，而精确匹配 `"登录"` 命中的是按钮 `login`。

`content-desc` 在两者之间，`locate.py:24-26` 只有一行 `app.find(content_desc=desc)`。图标按钮（返回、分享、更多）往往没有文字，只有 desc，这一级不能省。

判断标准：**每往下一级，就要多补一个能证明唯一性的条件**。只降级、不补条件，等于把「找不到」换成「可能点错」。

## 3. 歧义比找不到更麻烦

`find()` 找不到会抛 `LookupError`；匹配到多个也抛，并列出前几个候选。这一条是刻意设计的：自动化里最危险的是「顺手点了第一个」，它不会报错，只会在某天悄悄点错。

实现只有八行（`labs/_shared/ui_tree.py:102-109`）：

```python
def find(self, **criteria) -> "Node":
    found = self.find_all(**criteria)
    if not found:
        raise LookupError(f"找不到节点：{criteria}")
    if len(found) > 1:
        names = ", ".join(f"<{n.label}@{n.bounds}>" for n in found[:5])
        raise LookupError(f"匹配到 {len(found)} 个节点，请加条件：{names}")
    return found[0]
```

报错里带的是 `label` 和 `bounds`，不是内部对象 id。`label` 的优先级是 `text > content-desc > id_short > class`，所以列表行会显示成 `<row@Bounds(...)>`，按钮会显示成 `<加入购物车@[...]>`——一眼能看出「撞的是哪几个」。

`ch25_extras.py:162` 的 `demo_same_text()` 把「两个节点同 text」单独跑了一遍。样例里两个「加入购物车」在 XML 中的顺序和视觉顺序相反：

```text
text='加入购物车' 命中 2 个，按 XML 顺序：
    #0 y1=770 行标题=降噪耳机
    #1 y1=470 行标题=无线耳机
按 (y1, x1) 视觉顺序重排：
    #0 y1=470 行标题=无线耳机
    #1 y1=770 行标题=降噪耳机
```

如果代码写的是 `hits[0]`，拿到的是「降噪耳机」那一行的按钮；用户眼里排第一的却是「无线耳机」。两种都不报错，点下去都「成功」。这就是歧义的可怕之处：它不是异常，是一个**看起来正常的错误结果**。

`ch25_extras.py:74` 的 `locate()` 对这种情况直接停：

```text
    失败：resource-id='cart' 命中 2 个，不是落空：<加入购物车@[700,770][1032,890]> / <加入购物车@[700,470][1032,590]>
```

「多个」不走下一级回退。因为下一级（text/class）只会更宽，不可能把两个变成一个；继续回退等于用一个更模糊的条件掩盖上一级的歧义。

正确的收窄方式有两种，都比 `first()` 好：

1. **按内容收窄**：先找行标题「降噪耳机」，再在它的父容器里找 `cart`。`ch25_extras.py:109` 的 `row_title()` 就是干这个的。
2. **按视觉顺序收窄**：`sorted(hits, key=lambda n: (n.bounds.y1, n.bounds.x1))`，明确「我要最上面那个」，并把「为什么是最上面」写进注释。

判断标准：**如果一条定位必须靠 `first()` 才能跑，说明它本来就不唯一，该修的是定位，不是加 `first()`**。

## 4. 等界面出现，而不是 sleep

固定 `sleep(3)` 在快设备上浪费时间，在慢设备上直接失败。`wait_for()` 轮询窗口树，直到条件成立或超时；超时的时候把当前界面的前几个文字节点带进异常，一眼能看出卡在哪。

轮询的主体在 `labs/_shared/app.py:53-66`：

```python
def wait_for(self, predicate: Callable[[Node], bool], *, timeout: float = 10) -> Node:
    """轮询直到树里出现满足条件的节点，超时抛 AppError 并附上最后一帧的关键节点。"""
    deadline = time.time() + timeout
    last: Node | None = None
    while time.time() < deadline:
        try:
            last = self.tree()
        except AppError:
            time.sleep(self.poll)
            continue
        for node in last.walk():
            if predicate(node):
                return node
        time.sleep(self.poll)
```

三个设计点：

- **按谓词等，不按时间等**。`predicate` 收一个 `Node`，返回 bool；等文字、等 id、等「某个按钮可点」都是同一个函数。
- **dump 失败不算超时**。`self.tree()` 自己会重试三次（`labs/_shared/app.py:27-36`），三次都失败才抛 `AppError`；`wait_for` 捕获它、睡一个 `poll` 再试，不会因为一次动画抖动就整条用例失败。
- **超时带现场**。`labs/_shared/app.py:67-71` 取最后一帧里前 8 个非空 `label`，拼成「当前界面：…」。

`ch25_extras.py:234` 用一个假设备把超时路径跑了出来：

```text
    等待 0.05s 仍未出现目标节点；当前界面：FrameLayout / toolbar / 购物车 / 返回 / 耳机 / 搜索 / list / row
```

看到这行，就知道 App 没崩、也没跳走，只是停在购物车页，目标文字确实不在。比 `TimeoutError` 四个字有用得多。

这条行为还有测试兜底。`test_locate.py:84-88` 故意点一个不存在的按钮，断言异常文本里有「当前界面」：

```python
def test_missing_node_message_has_current_screen() -> None:
    app, _ = make_app("sample_login.xml")
    with pytest.raises(AppError) as exc:
        app.tap(text="不存在的按钮", timeout=0.2)
    assert "当前界面" in str(exc.value)
```

`wait_gone()`（`labs/_shared/app.py:81-92`）是反方向：等某个文字从树里消失，用于「提交后 loading 消失」「弹窗关闭」。它同样轮询，不会在第一次没看到时就返回成功。

`App.tap()`（`labs/_shared/app.py:96-100`）把「等」和「点」连起来：先 `wait_for` 到节点，再取 `node.center` 调 `device.tap(x, y)`，最后把节点返回给调用方做断言。这也是为什么点击不需要自己算坐标——等到的那个 Node 自带 `bounds`。

判断标准：**等待的终点必须是一个可观察的界面状态**，不是「过了几秒」。如果写不出谓词，说明还没想清楚「成功长什么样」。

## 5. 本章实操

`labs/ch25-locators/locate.py`：`by_id` / `by_text` / `by_desc` / `by_type` / `first_tappable` / `describe`。

| 函数 | 行号 | 作用 | 失败时 |
| --- | --- | --- | --- |
| `by_id` | `labs/ch25-locators/locate.py:12-14` | 按 `id_short` 找 | `LookupError` |
| `by_text` | `labs/ch25-locators/locate.py:17-21` | 精确或包含文字 | `LookupError` |
| `by_desc` | `labs/ch25-locators/locate.py:24-26` | 按无障碍描述找 | `LookupError` |
| `by_type` | `labs/ch25-locators/locate.py:29-34` | 同类型第 N 个 | `AppError` |
| `first_tappable` | `labs/ch25-locators/locate.py:37-42` | 第一个可点且可见 | `AppError` |
| `describe` | `labs/ch25-locators/locate.py:45-51` | 压成一行日志 | 无 |
| `tap_all_texts` | `labs/ch25-locators/locate.py:54-60` | 依次点一串文字 | 透传 |

`by_type` 和 `first_tappable` 是「最后手段」，代码也最短（`labs/ch25-locators/locate.py:29-42`）：

```python
def by_type(app: App, class_name: str, *, index: int = 0) -> Node:
    """按控件类型取第 N 个，最不稳，最后才用。"""
    nodes = [n for n in app.tree().walk() if n.class_name == class_name]
    if index >= len(nodes):
        raise AppError(f"{class_name} 只找到 {len(nodes)} 个，取不到第 {index} 个")
    return nodes[index]


def first_tappable(app: App) -> Node:
    """第一个可点且可见的节点，用来兜底「随便点一下」的场景。"""
    for node in app.tree().walk():
        if node.clickable and node.bounds.width > 0 and node.bounds.height > 0:
            return node
    raise AppError("界面上没有可点的节点")
```

`first_tappable()` 多了两个条件：`clickable` 和「宽高大于 0」。后一个条件是在排除 `[0,0][0,0]` 的不可见节点——dump 里经常有这种占位节点，只判 `clickable` 会点到空气。

```bash
.\.venv\Scripts\python.exe -m pytest labs/ch25-locators -q
```

离线部分用 `labs/_shared/fixtures/sample_login.xml`，真机部分用 `login_app` 夹具连真机点真实按钮。本机没有设备时，真机那条自动 skip，实测结果是：

```text
7 passed, 1 skipped
```

### 5.1 离线实验：三级回退

`ch25_extras.py` 不依赖真机，直接跑：

```bash
.\.venv\Scripts\python.exe labs\ch25-locators\ch25_extras.py
```

它用 `locate()`（`labs/ch25-locators/ch25_extras.py:74-106`）按 `resource-id → text → class` 依次尝试。核心循环是 `labs/ch25-locators/ch25_extras.py:96-106`：

```python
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
```

第一级就命中的输出：

```text
[id 命中，后两级不执行] {'id_short': 'search_bar', 'text': '耳机', 'class_name': 'android.widget.EditText'}
    [1/3] resource-id='search_bar' -> 1 个
    采用第 1 级
    命中 EditText  id=search_bar  text=耳机  desc=-
    bounds=[48,200][900,320]  宽高=852x120
    点击坐标=(474, 260)  ->  adb shell input tap 474 260
```

id 和 text 都落空、靠 class 兜底：

```text
[id/text 都落空，class 命中] {'id_short': 'nope', 'text': '不存在的文案', 'class_name': 'android.widget.ImageButton'}
    [1/3] resource-id='nope' -> 0 个
    [2/3] text='不存在的文案' -> 0 个
    [3/3] class='android.widget.ImageButton' -> 1 个
    采用第 3 级
    命中 ImageButton  id=back  text=-  desc=返回
    bounds=[24,48][120,144]  宽高=96x96
    点击坐标=(72, 96)  ->  adb shell input tap 72 96
```

三级都落空时，异常会把每一级的命中数写出来：

```text
    失败：三级回退都没命中：resource-id='nope' 0 个；text='不存在' 0 个；class='android.widget.SeekBar' 0 个
```

### 5.2 同名节点：排序之后再选

`demo_same_text()`（`labs/ch25-locators/ch25_extras.py:162-184`）演示了两个「加入购物车」的排序。按视觉顺序取第一个：

```text
取视觉第 0 个（无线耳机）：
    命中 Button  id=cart  text=加入购物车  desc=-
    bounds=[700,470][1032,590]  宽高=332x120
    点击坐标=(866, 530)  ->  adb shell input tap 866 530
```

按行标题选，不依赖位置：

```text
按行标题选「降噪耳机」，与它在 XML 里排第几无关：
    命中 Button  id=cart  text=加入购物车  desc=-
    bounds=[700,770][1032,890]  宽高=332x120
    点击坐标=(866, 830)  ->  adb shell input tap 866 830
```

`row_title()`（`labs/ch25-locators/ch25_extras.py:109-117`）取的是父容器里第一个「不是按钮自身文字」的文本，所以拿到的是商品名。它比 `parent.children[0]` 稳一点，但仍然是「按结构假设」——如果行里先放价格再放名称，就会取错。真要稳，应该给商品名一个独立的 id，而不是靠「第一个文本」。

### 5.3 text 会变，id 不会

`demo_id_vs_text()`（`labs/ch25-locators/ch25_extras.py:246-259`）拿真实的 `sample_login.xml` 改了一个字：

```text
  alice 登录: by_id('username')=1 个 text=alice；by_text('alice')=1 个
  bob 登录: by_id('username')=1 个 text=bob；by_text('alice')=0 个
```

同一个输入框，账号从 alice 换成 bob，`by_id("username")` 仍然命中，`by_text("alice")` 直接落到 0 个。这不是假设，是 `sample_login.xml:8` 的 `text="alice"` 被替换成 `text="bob"` 之后跑出来的。

### 5.4 笔记引用自检

```bash
.\.venv\Scripts\python.exe scripts\_check_notes_links.py
```

它只检查 `labs/....py:NN` 的文件是否存在、行号是否越界，不检查「这一行是不是你说的那个函数」。所以顺序是：先改代码、再跑检查器、最后人工把新增引用的行号核一遍。

## 为什么一：resource-id 是契约，text 是文案

先看 `locate.py:12-21` 这十行。两个函数并排放，注释已经把答案写了一半：id 是「开发改布局时最容易保持稳定的一类」，text 是「文案一改就失效」。

```python
def by_id(app: App, id_short: str) -> Node:
    """首选：resource-id。开发改布局时最容易保持稳定的一类。"""
    return app.find(id_short=id_short)


def by_text(app: App, text: str, *, exact: bool = True) -> Node:
    """兜底：可见文字。文案一改就失效，所以只当兜底。"""
    if exact:
        return app.find(text=text)
    return app.find(text_contains=text)
```

动机不是「id 看起来更专业」，而是两者在**变更来源**上不同。`resource-id` 是开发在布局文件里写的锚点，改它要动代码、要 review、要发版；`text` 是产品/运营/接口数据决定的，改文案不需要通知测试。一个输入框的 `text` 是「alice」还是「bob」，取决于当前登录的人；它的 `resource-id` 是 `username`，取决于开发有没有改布局。

`ch25_extras.py:246` 的实测把这件事量化了：同一份 dump，只把 `text="alice"` 换成 `text="bob"`，`by_id` 两次都命中，`by_text("alice")` 第二次 0 个。代码没改、界面没改、控件也没动，只是数据变了，文字定位就失效了。

这也不是说 text 一无是处。它有两个 id 替代不了的场景：

- **断言**：验证「页面上确实显示了 alice」，这时 text 就是被测内容，必须用它。
- **没有 id 的第三方页面**：只能退到 text/desc，同时在报告里标注「这条定位依赖文案」。

判断标准：**拿 id 找控件，拿 text 断结果**。把两者混用，最常见的后果是「为了断言一句文案，顺手把整条定位也建在文案上」，文案一改，用例全红。

## 为什么二：class + index 是「按位置猜」

`locate.py:29-42` 这十四行把两种兜底放在一起：`by_type` 按类型取第 N 个，`first_tappable` 取第一个可点的。两个函数的共同点是——它们都不回答「这是哪个控件」，只回答「按某种顺序数到它」。

```python
def by_type(app: App, class_name: str, *, index: int = 0) -> Node:
    """按控件类型取第 N 个，最不稳，最后才用。"""
    nodes = [n for n in app.tree().walk() if n.class_name == class_name]
    if index >= len(nodes):
        raise AppError(f"{class_name} 只找到 {len(nodes)} 个，取不到第 {index} 个")
    return nodes[index]


def first_tappable(app: App) -> Node:
    """第一个可点且可见的节点，用来兜底「随便点一下」的场景。"""
    for node in app.tree().walk():
        if node.clickable and node.bounds.width > 0 and node.bounds.height > 0:
            return node
    raise AppError("界面上没有可点的节点")
```

`by_type` 的顺序是 `walk()` 的先序：根 → 第一个子节点 → 它的子树 → 第二个子节点。它和视觉顺序**不一定一致**。`ch25_extras.py:30` 的样例就是故意把视觉第一行放在 `index=1`、视觉第二行放在 `index=0`：倒序列表、动画中间帧、RecyclerView 复用都会出现这种「结构顺序 ≠ 视觉顺序」。

`first_tappable` 更直接：它不关心你要点哪个，只保证「有个东西能点」。它适合「随便点一下让页面响应」的探针，不适合业务动作。`test_locate.py:71-75` 也只敢断言「命中的 id 在 username/password/login 三个之一」，不敢断言具体是哪个——因为它的语义就是「第一个」。

判断标准：**兜底定位必须带一个额外的判别条件**。`by_type(..., index=1)` 的判别是「第 2 个」，`first_tappable` 的判别是「第一个可点的」；如果这个条件本身不是业务语义（比如「第二个 CheckBox 就是已完成」），那它只是把不确定性换了个位置。

## 为什么三：同名节点要先排序，再按内容选

`ch25_extras.py:162-184` 的 `demo_same_text()` 只有二十来行，但它把「同名节点」的完整判断跑了一遍：

```python
hits = tree.find_all(text="加入购物车")
print(f"text='加入购物车' 命中 {len(hits)} 个，按 XML 顺序：")
for i, node in enumerate(hits):
    print(f"    #{i} y1={node.bounds.y1} 行标题={row_title(node)}")

ordered = sorted(hits, key=lambda n: (n.bounds.y1, n.bounds.x1))
print("按 (y1, x1) 视觉顺序重排：")
for i, node in enumerate(ordered):
    print(f"    #{i} y1={node.bounds.y1} 行标题={row_title(node)}")
```

它先承认「XML 顺序」和「视觉顺序」是两件事，再把排序键写成 `(y1, x1)`：先按上边距，再按左边距。对同一行的两个按钮，`y1` 相同，`x1` 决定左右；对不同行，`y1` 决定上下。这个键不依赖 `index`，也不依赖 `walk()` 的先序。

然后才是选择。`demo_same_text()` 演示了两种选法：

- **按位置选**：`ordered[0]` 是视觉第一行的按钮，坐标 `(866, 530)`；
- **按内容选**：`row_title(n) == "降噪耳机"`，坐标 `(866, 830)`，与它在 XML 里排第几无关。

排序解决了「顺序不确定」，但没有解决「选哪个」。真正稳的是第二种：用行标题（内容）锁定容器，再在容器里找按钮。`row_title()` 仍然依赖「行里第一个非按钮文本是商品名」这个结构假设，所以它只能算「比 `first()` 好」，不算「绝对稳」。

判断标准：**排序只负责让「第几个」有意义，选择必须回答「为什么是它」**。如果答案只是「它在第一个」，那和 `first()` 没有区别，只是把随机换成了「看起来有顺序的随机」。

## 常见坑

1. **dump 拿到的是上一个界面**：动画没结束就 dump 了，套一层 `wait_for` 再取树。

   - 症状：明明点了「登录」，dump 里还是登录页；或者树里同时有旧页和新页的节点。
   - 原因：`uiautomator dump` 取的是调用那一刻的窗口；Activity 切换、Fragment 动画、RecyclerView 布局都没完成时，拿到的是中间帧。`App.tree()` 的重试（`labs/_shared/app.py:27-36`）只处理「dump 解析失败」，不处理「解析成功但内容是旧的」。
   - 怎么查：先 `wait_for` 一个**新页面独有**的节点（不是「登录按钮还在」，而是「首页标题出现」），再取树；或者连续 dump 两次，比较根节点/关键节点是否变化。

2. **`text` 里带空格导致匹配失败**：用 `text_contains`，别硬拼全串。

   - 症状：肉眼看到「遇到问题？」，`find(text="遇到问题？")` 却 0 个。
   - 原因：文案里可能有 NBSP、全角空格、换行，或者前后有不可见字符；dump 的 `text` 属性会原样保留。
   - 怎么查：把命中的 `text` 打成 `repr()` 看转义；匹配时先 `strip()`，或者用 `text_contains="遇到问题"`（`test_locate.py:52-55` 就是这么命中 `遇到问题？` 的）。输入框另说：`input text` 里空格要写成 `%s`（`labs/_shared/app.py:105-112` 的注释）。

3. **WebView / 游戏引擎界面 dump 不到内容**：整块只有一个 `SurfaceView`，只能走坐标或图像识别。

   - 症状：页面明明有按钮，dump 里只有一个 `android.webkit.WebView` 或 `android.view.SurfaceView`，没有子节点。
   - 原因：WebView 的无障碍树默认不一定暴露给 uiautomator；游戏/Flutter/Unity 自绘界面根本没有原生控件。`uiautomator dump` 只能看到 Android 原生 View 层级。
   - 怎么查：先看 dump 里该区域的 `class`；如果只有一层容器、`bounds` 却覆盖整个内容区，基本可以判定。再试 `--compressed` 排除空节点干扰；仍然没有，就只能截图 + 图像匹配/坐标，并在报告里标注「非原生控件，定位不稳定」。

4. **中文匹配不上**：XML 是 UTF-8，但终端显示是 GBK，看到的乱码不代表数据错。

   - 症状：Python 里 `print(node.text)` 是乱码，但 `len(node.text)` 正常；或者终端里 grep 不到中文。
   - 原因：Windows 控制台默认代码页是 936（GBK），Python 输出按控制台编码走；XML 本身是 UTF-8。显示乱码是「解码端」的问题，不是「数据端」。
   - 怎么查：读文件统一 `encoding="utf-8"`；终端临时 `$env:PYTHONIOENCODING="utf-8"`；脚本里 `sys.stdout.reconfigure(encoding="utf-8")`（`ch25_extras.py:17-18` 就是这么做的）。判断数据对不对，看 `repr()` 或长度，不看终端字形。

5. **`clickable=false` 的文字节点，点它没反应**：往上找最近的 `clickable=true` 祖先。

   - 症状：`app.tap(text="登录")` 命中了 `TextView`，`device.tap` 也发了，但页面没动。
   - 原因：可点的是包着文字的父容器（`LinearLayout`/`Button`），文字节点本身不接收点击。`Node.clickable_ancestor()`（`labs/_shared/ui_tree.py:141-148`）就是为这个准备的：从 `parent` 往上找第一个 `clickable`。
   - 怎么查：看 `Node.dumps()` 里的 `C` 标记；文字节点是 `-E-`，父节点是 `CE-`，就点父节点。`first_tappable()` 只返回 `clickable` 的节点，也是同一个道理。

6. **同一个 `text` / `id` 出现多次，代码顺手取了第一个**：先 `find_all` 看数量，再决定收窄方式。

   - 症状：列表页点「加入购物车」，今天加的是第一件，明天加的是第三件；用例不红。
   - 原因：`find_all()` 按 `walk()` 先序返回，顺序是结构顺序，不是视觉顺序；`hits[0]` 看起来确定，其实依赖布局。`ch25_extras.py:162` 的实测里，XML 第 0 个是 y=770，视觉第 0 个是 y=470。
   - 怎么查：先打印 `len(hits)` 和每个 `bounds`；用 `(y1, x1)` 排序得到视觉顺序；再按行标题/容器 id 收窄。`find()` 对多个会直接抛错，别用 `try/except` 吞掉后自己取 `[0]`。

7. **`resource-id` 为空或重复，就以为「这个 App 没法定位」**：先分清楚是「没有 id」还是「id 不唯一」。

   - 症状：第三方 App 的节点 `resource-id=""`；或者列表里所有行都叫 `row`。
   - 原因：前者是开发没写（或混淆掉了），后者是列表模板复用。两种情况的解法不同：没有 id 要退到 `content-desc`/文字/类型；id 重复要加容器或内容条件。
   - 怎么查：`tree.find_all(id_short="row")` 数一下；`sample_list.xml` 里 `row/name/done` 各 3 个（第 5-7、9-11、13-15 行），这不是 bug，是列表的正常结构。先找行标题，再在行里找控件。

8. **`bounds` 是 `[0,0][0,0]` 或负坐标，点到了屏幕外**：先判可见，再换算。

   - 症状：`node.center` 是 `(0, 0)`，`adb shell input tap 0 0` 点到了状态栏/左上角；或者 x/y 超出 `device.size()`。
   - 原因：不可见节点、被滚出屏幕的列表项、`View.GONE` 但仍在树里的占位，`bounds` 都可能是零或负值。`first_tappable()` 用 `width > 0 and height > 0` 排除了零尺寸，但没有排除负坐标/越界。
   - 怎么查：点击前断言 `0 <= x < width`、`0 <= y < height`；滚动查找时用 `Bounds.contains()` 判断目标是否进入可视区。真机状态栏/导航栏的高度不要写死，用 `device.size()` 和实际 `bounds` 算。

## 自测

1. 为什么「找到多个」要报错而不是返回第一个？
2. `bounds` 是 `[0,240][1080,420]`，中心点坐标是多少？
3. `clickable=false` 的文字节点，想点它应该怎么办？
4. `wait_for` 超时后，异常里为什么要带当前界面的文字？
5. `resource-id` 稳定，为什么还会出现「`row` 命中 3 个」？
6. `text` 和 `resource-id` 各自适合用来做什么？
7. 两个节点同 `text`，按什么排序才能得到视觉顺序？
8. 为什么「多个命中」不应该继续走下一级回退？
9. `bounds=[0,240][1081,421]` 的中心点为什么是 `(540, 330)`？
10. 一次操作里能不能缓存窗口树？两次操作之间呢？

## 附：自测答案

1. 返回第一个会让「点错控件」变成静默故障；报错并列出候选，才能在上游修定位。
2. `(540, 330)`：`(0+1080)/2` 与 `(240+420)/2`。
3. 往上找最近的 `clickable=true` 祖先（`clickable_ancestor()`），用它的中心点。
4. 让失败自带上下文：看到「当前界面：登录 / 用户名 / 密码」就知道是停在登录页，而不是 App 崩了。
5. 因为「稳定」说的是改名风险低，不是数量唯一。列表/RecyclerView 的每一行复用同一个 `resource-id`，`labs/_shared/fixtures/sample_list.xml` 里 `row`、`name`、`done` 各出现 3 次（第 5-7、9-11、13-15 行），`find(id_short="row")` 会抛「匹配到 3 个节点」。
6. `resource-id` 用来**找控件**：它是开发契约，改它要动代码；`text` 用来**断结果**：它就是被测内容，文案变了本来就该重新断言。把定位建在 text 上，等于把「数据」当「地址」。
7. 按 `(bounds.y1, bounds.x1)` 排序：先上边距、再左边距。`ch25_extras.py:169` 的 `sorted(hits, key=lambda n: (n.bounds.y1, n.bounds.x1))` 就是这一行；`index` 和 `walk()` 顺序都不保证视觉顺序。
8. 因为下一级只会更宽。上一级命中 2 个，说明「这个条件不够窄」；退到 text/class 只会命中更多，不会变成 1 个。`locate()` 在 `len(hits) > 1` 时直接抛错，注释写的是「不是落空」。
9. 因为 `Bounds.center` 用的是整除 `//`：`(0+1081)//2 = 540`，`(240+421)//2 = 330`。用 `round()` 可能得到 541/331，和 `test_locate.py:78-81` 的断言对不上。
10. 一次操作内部可以复用同一帧（找节点 → 算坐标 → 点）；两次操作之间必须重新 dump。点击后界面已变，旧树的坐标和 `parent` 都可能指向已经不存在的布局。

## 学生常问

**Q：为什么不直接按坐标点？**

A：坐标和分辨率、系统栏高度、字体缩放都相关，换台设备就偏。定位是「按语义找」，坐标只是最后一步的落点。真要用坐标，也只作为最后兜底，并且按 `bounds` 的比例换算，不写死 1080p 的绝对值。

**Q：第三方 App 没有 resource-id 怎么办？**

A：退到 `content-desc` 或文字；再不行用「类型 + 相对位置」（比如第二个 `EditText`）。这类 App 的自动化本身就更脆，要在报告里标出来。如果整块是 WebView/SurfaceView，dump 里根本没有子节点，只能截图 + 图像识别，别硬写 `find()`。

**Q：一个页面要不要缓存窗口树？**

A：同一次操作里可以复用一帧；跨操作必须重新 dump，否则点击后界面已变，旧树会误导。`App.tree()` 每次调用都重新 dump（`labs/_shared/app.py:27-36`），就是为了不让你无意中复用旧帧。

## 面试题

**Q：元素定位不稳定，你会从哪几个方向改？**

A：优先换更稳的属性（id/desc）；给关键控件加上下文条件（在某个容器内查找）；把「等界面」补上；最后才是加兜底定位。

**Q：怎么判断一个定位是「真的稳」？**

A：看它在多台设备、多次冷启动、不同系统版本下是否都能命中；只在自己机器上跑通不算。更具体一点：同一份代码在「列表为空 / 列表 3 条 / 列表 30 条」三种数据下都能命中同一个业务对象，才算稳。

**Q：uiautomator 和 Appium 的定位有什么差别？**

A：同源。Appium 的 `find_element` 底层也是 uiautomator 的 dump 结构，差别在于它多了跨平台抽象与等待策略。Appium 的 `By.id` 对应这里的 `resource-id`，`By.accessibility_id` 对应 `content-desc`；`bounds` 的换算逻辑是一样的。

## 延伸知识

- `adb shell uiautomator dump --compressed`：压缩掉无意义节点，树更小更快；节点少的时候差别不大，节点上千（长列表）时很明显。
- `dumpsys activity top` 能看到当前 Activity 的 View 层级，比 dump 更细；但它输出的是 View 树，不是无障碍树，`resource-id` 的呈现方式不一样。
- `bounds` 可以判断「是否在屏幕内」，滚动查找时很有用：`Bounds.contains(x, y)`（`labs/_shared/ui_tree.py:44-45`）判断点是否落在矩形里，配合 `device.size()` 可以写「滑到目标进入可视区为止」。
- 同一个 `text` 出现多次时，用「父容器 id + text」组合定位最稳。`ch25_extras.py:109-117` 的 `row_title()` 是简化版：先找行，再取行里的标题；生产代码里应该给行容器一个稳定的 id，而不是靠「第一个文本」。
