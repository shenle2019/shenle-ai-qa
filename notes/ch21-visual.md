# 第 21 章 · 视觉回归与可访问性

本章目标：让「样式被改了」和「键盘用户用不了」这两类问题能被自动发现。做完你能说清像素比对为什么必须带阈值。

## 1. 视觉回归在测什么

它不测「好不好看」，测的是**「和上一版比有没有意外变化」**。

```python
def diff_ratio(baseline, current, tolerance=16):
    left, right = Image.open(baseline).convert("RGB"), Image.open(current).convert("RGB")
    if left.size != right.size:
        raise ValueError(f"尺寸不一致：{left.size} vs {right.size}")
    diff = ImageChops.difference(left, right).convert("L")
    mask = diff.point(lambda v: 255 if v > tolerance else 0)
    return round(sum(1 for v in mask.getdata() if v) / (left.size[0] * left.size[1]), 6)
```

三个设计点：

| 设计 | 为什么 |
| --- | --- |
| 只比同尺寸 | 尺寸不同比出来是 100%，没有信息量，直接报错 |
| 单像素容差 16/255 | 压掉抗锯齿、字体渲染抖动，否则同一页面两次截图也会「不一致」 |
| 输出比例而不是布尔 | 「差 0.03%」和「差 40%」是完全不同的结论 |

阈值经验：**0.2% 以内算通过**；整页重构时先更新基线，再让人 review 截图 diff。

## 1.1 为什么是 0.2%：先算像素预算

「0.2%」听起来很小，落到 1280×900 上就是 2304 个像素。阈值合不合理，先把这块面积算出来再谈。`labs/ch21-visual/ch21_extras.py:166` 的演示只做这一件事：

```python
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
```

实测（`.\.venv\Scripts\python.exe labs\ch21-visual\ch21_extras.py`）：

```text
== 1. 0.2% 的像素预算 ==
1280x900: 总像素 1,152,000，0.2% = 2,304 px
1024x374: 总像素 382,976，0.2% = 765 px
16x16 图标: 256 px -> 0.0222%（未超 0.2%）
64x64 头像: 4,096 px -> 0.3556%（超 0.2%）
整宽 40px 横条: 51,200 px -> 4.4444%（超 0.2%）
```

三个结论：

- **阈值是面积的函数，不是固定的「0.2%」**。1024×374 的 0.2% 只有 765 px，同样一条 1px 横线在窄页面上占比更大；
- **一个头像换图就能越过阈值**：64×64 = 4096 px = 0.3556%，这类「局部内容变化」应该遮罩，而不是放宽阈值；
- **整宽横条（banner、错误提示条）永远超阈值**：它一出现就是 4.44%，属于「必然失败」的用例，得单独给它基线。

判断标准：先写出「我能接受的最小真实变化」是多少像素，再反推百分比。写不出这个数，0.2% 就只是抄来的。

## 1.2 为什么注释说「取三通道最大值」，代码却是 convert("L")

`labs/ch21-visual/visual.py:31` 的注释写着「每个像素取三通道最大值」，`labs/ch21-visual/visual.py:32` 实际用的是 `diff.convert("L")`。两者不是一回事：`convert("L")` 按 BT.601 加权（0.299R + 0.587G + 0.114B），蓝色通道只占 0.114。用真实 Pillow 跑一次：

```python
from PIL import Image, ImageChops
a = Image.new("RGB", (10, 10), (0, 0, 0))
b = Image.new("RGB", (10, 10), (0, 0, 60))
d = ImageChops.difference(a, b)
print("RGB diff pixel:", d.getpixel((0, 0)))
print("L diff pixel  :", d.convert("L").getpixel((0, 0)))
```

输出：

```text
RGB diff pixel: (0, 0, 60)
L diff pixel  : 7
changed@16    : 0
changed@0     : 100
maxchannel    : 60
blue255 L    : 29
```

纯蓝加 60 级，三通道口径下每个像素都变了（max=60），加权之后只剩 7，被 `tolerance=16` 整段吃掉；就算加到满值 255，L 也只有 29。绿色权重 0.587、红色 0.299，所以「蓝紫色系的 hover / 错误态」是最容易漏的一类。

`labs/ch21-visual/ch21_extras.py:140` 起是逐通道版本，只改一个 delta 的算法：

```python
            if mode == "max":
                delta = max(abs(r1 - r2), abs(g1 - g2), abs(b1 - b2))
            else:
                delta = abs(_luma(r1, g1, b1) - _luma(r2, g2, b2))
            if delta > tolerance:
                changed += 1
                min_x, min_y = min(min_x, x), min(min_y, y)
                max_x, max_y = max(max_x, x), max(max_y, y)
```

同一对图，两种口径的实测：

```text
改动 (0,0,0) -> (0,0,60)，tolerance=16
  亮度口径 luma: ratio=0.000000 changed=0（查不出）
  逐通道 max  : ratio=1.000000 changed=400（查得出）
  luma((0,0,60)) = 6，蓝色权重只有 0.114
```

（extras 里的整数近似算出 6，Pillow 实测 7，差在取整；结论不变。）

判断标准：设计稿里的强调色如果是蓝紫系，要么把 `convert("L")` 换成逐通道 max，要么在用例里显式断言这个颜色，别指望比例能发现它。

## 1.3 比例回答「多少」，bbox 回答「哪里」

`diff_ratio` 的第二个返回值是 `mask.getbbox()`，`labs/ch21-visual/ch21_extras.py:149` 用同样的口径复刻了它：

```python
    box = None if max_x < 0 else (min_x, min_y, max_x + 1, max_y + 1)
```

实测一块 40×20 的矩形：

```text
300x200 上画一块 40x20 的黑矩形：changed=800 ratio=0.013333
box=(100, 50, 140, 70)（右、下是开区间：140 和 70 不在框内）
```

box 是「右、下开区间」，宽 = 140-100 = 40，高 = 70-50 = 20；`None` 表示一个像素都没变。真实用例里注入红底卡片后拿到的是 `box=(8, 194, 1272, 329)`，一眼能看出变化横跨整个内容区——这比「差异 14.6887%」有用得多。

判断标准：断言消息里必须同时带比例和 box；只报比例，排障的人还得自己写脚本找位置。

## 2. 基线怎么管

- 基线进 Git（`baseline/`），和代码一起 review；
- 更新基线要单独一次提交，信息写清「为什么变」（改字体/改布局/修 bug）；
- 基线数量别贪多：首页 + 关键流程页 + 一个空态，5–10 张够了。

## 3. 可访问性检查

不引 axe-core，先查五类硬伤：

| 规则 | 问题 | 用户感知 |
| --- | --- | --- |
| `img-alt` | 图片没有 alt | 读屏用户听到「图片」 |
| `field-name` | 输入框没有可访问名 | 不知道要填什么 |
| `control-name` | 按钮/链接没有文本 | 读屏只念「按钮」 |
| `heading-order` | h1 直接跳 h3 | 大纲导航错乱 |
| `duplicate-id` | id 重复 | label 关联错元素 |

```python
issues = page.evaluate(AUDIT_JS)
assert_clean(page)   # 有问题就带上 rule / detail / html 三要素
```

## 3.1 为什么把 JS 塞进页面，而不是解析 HTML 字符串

静态解析很好写：`labs/ch21-visual/ch21_extras.py:281` 用 `html.parser` 复刻了同样的五条规则，核心只有十几行：

```python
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
```

对真实迷你站跑出来的结果：

```text
== 5. 纯标准库审计真实迷你站（对比浏览器端） ==
/login   静态审计：0 条
/profile 静态审计：0 条
注入 5 处硬伤后：5 条 -> ['control-name', 'duplicate-id', 'field-name', 'heading-order', 'img-alt']
节点由 JS 插入时，静态审计：0 条；浏览器端 AUDIT_JS 会看到 field-name
```

最后一行是分水岭：节点是 JS 插进 DOM 的，服务端返回的 HTML 里只有一个 `<div id="mount">` 和一段 `<script>`，静态解析当然 0 条。用真浏览器复算同一条规则：

```text
dynamic audit rules: ['field-name']
dynamic html: ['<input type="text">']
```

这就是 `AUDIT_JS` 必须跑在页面里、`assert_clean` 必须拿 `Page` 的原因：可访问性是**渲染后的 DOM** 的属性，不是源码字符串的属性。静态版本可以留在构建期当兜底（快、不用浏览器），但验收关口必须在浏览器里。

判断标准：如果页面是服务端直出、没有 JS 改 DOM，静态检查够用；只要用了组件库或前端路由，静态结果只能算「没查到」，不能算「没问题」。

## 4. 本章实操

`labs/ch21-visual/`：

| 文件 | 作用 |
| --- | --- |
| `visual.py` | `shot` / `diff_ratio` / `assert_visual` |
| `a11y.py` | `AUDIT_JS` + `audit` / `assert_clean` |
| `test_visual.py` | 9 条：同页两次截图字节一致、基线比对为 0、注入红底后差异 > 0.1% 且断言失败、尺寸不一致报错、profile/login 无 a11y 问题、三类注入问题能被检出 |

跑法：

```powershell
.\.venv\Scripts\python.exe -m pytest labs/ch21-visual -q
```

**踩坑**：页面高度不足一屏时，`full_page` 截图和 viewport 截图尺寸相同，「尺寸不一致」这条用例测不出来。改成先截 1280×900，再改 viewport 到 1024×320 截第二张，才有尺寸差异。

## 4.1 为什么尺寸不一致要报错，而不是缩放到同尺寸

`labs/ch21-visual/visual.py:17` 的 `shot` 固定 `full_page=True`，`labs/ch21-visual/visual.py:24` 的 `diff_ratio` 一上来就比尺寸：

```python
def shot(page: Page, path: Path | str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(target), full_page=True)
    return target


def diff_ratio(baseline: Path | str, current: Path | str, tolerance: int = 16) -> tuple[float, tuple[int, int, int, int] | None]:
    left = Image.open(baseline).convert("RGB")
    right = Image.open(current).convert("RGB")
    if left.size != right.size:
        raise ValueError(f"尺寸不一致：{left.size} vs {right.size}，请先统一 viewport 和 full_page")
```

实测：同一个 `/profile`，1280×900 视口截出来是 1280×900；把 viewport 改成 1024×320 再截，得到的是 1024×374——`full_page` 量的是 `scrollHeight`，内容比视口高时它不会只有 320。

```text
profile png size: (1280, 900)
short size: (1024, 374)
```

那「先缩放到同尺寸再比」行不行？把 1024×374 拉到 1280×900 再跟原图比：

```text
nearest resize->diff: (0.031207, (8, 28, 170, 876))
bicubic resize->diff: (0.03353, (8, 28, 170, 877))
```

3.1% 和 3.35% 是缩放插值和重排叠出来的伪影：同一份内容什么都没改，最近邻得到 3.12%，双三次得到 3.35%，都远超 0.2%。这个数字既不是「样式变了」也不是「布局回归」，只是插值算法在猜像素、浏览器在按新宽度重排。

判断标准：要覆盖响应式，就给 1280 / 768 / 375 三档各存一套基线；缩放比对只能用来做「肉眼预览」，不能进断言。

## 4.2 九条用例各守什么

| 用例 | 守的风险 | 失败先看 |
| --- | --- | --- |
| `test_same_page_has_zero_diff`（`labs/ch21-visual/test_visual.py:16`） | 渲染是否确定性 | 两次截图字节不同，先查动画、时间戳、随机数 |
| `test_baseline_then_compare`（`labs/ch21-visual/test_visual.py:25`） | 基线自身能否 0 差异 | 基线是不是上一轮的旧图 / 截了不同页面 |
| `test_visual_diff_detects_change`（`labs/ch21-visual/test_visual.py:32`） | 比对能否发现真变化 | 注入的样式没生效（选择器写错）或容差过大 |
| `test_size_mismatch_is_rejected`（`labs/ch21-visual/test_visual.py:45`） | 尺寸守卫是否生效 | viewport 改完没等重排；页面本来就不足一屏 |
| `test_profile_is_accessible`（`labs/ch21-visual/test_visual.py:54`） | profile 页五条规则 | 新增图片忘写 alt、卡片链接没文本 |
| `test_login_page_is_accessible`（`labs/ch21-visual/test_visual.py:59`） | 登录页五条规则 | label 的 `for` 和 input 的 `id` 对不上 |
| `test_audit_catches_missing_field_name`（`labs/ch21-visual/test_visual.py:64`） | field-name 规则本身 | `AUDIT_JS` 里漏了某个控件类型 |
| `test_audit_catches_missing_alt`（`labs/ch21-visual/test_visual.py:75`） | img-alt 规则本身 | `hasAttribute` 写成 `getAttribute`（空 alt 会误判） |
| `test_audit_catches_heading_jump`（`labs/ch21-visual/test_visual.py:85`） | heading-order 规则本身 | 页面原先就有 h2，跳级判断被前序标题干扰 |

这张表反过来用：哪条用例红了，先看它守的风险有没有真的发生，再怀疑用例。

## 4.3 补充实验怎么跑

`ch21_extras.py` 只依赖标准库，没装 Pillow / Playwright 也能跑，用来核对本文里的每个数字：

```powershell
.\.venv\Scripts\python.exe labs\ch21-visual\ch21_extras.py
```

它依次打印像素预算、容差实验、通道盲区、bbox 和静态 a11y 审计，最后一行是「全部自检通过」。文中的数字对不上时，先跑它，再怀疑环境。

## 5. 什么时候不该用视觉回归

- 内容频繁变的区域（时间戳、推荐位、随机文案）——要么遮罩，要么别截这块；
- 动画过渡中截图——每次都是不同帧；
- 跨操作系统字体渲染——同一页面在 Win/Mac 上像素本来就不同，基线要按平台分目录。

## 5.1 常见坑（8 条）

**1. 报「尺寸不一致」，但两次都写了同一个 viewport**

症状：`ValueError: 尺寸不一致：(1024, 374) vs (1280, 900)`。
原因：`full_page=True` 截的是 `scrollHeight`，高度随内容变；宽度变了还会重排，高度跟着再变。
怎么查：打印 PNG 的真实尺寸（`Image.open(p).size`），不要读代码里的 viewport 参数。

**2. 明明改了颜色，差异却是 0.000000**

症状：把按钮从深灰改成深蓝，`ratio` 一点没动。
原因：`labs/ch21-visual/visual.py:32` 走的是加权亮度，蓝色权重只有 0.114；差 60 级只剩 7，被 `tolerance=16` 吃掉。
怎么查：用 `labs/ch21-visual/ch21_extras.py:118` 的 `diff_stats(..., mode="max")` 对同一对图复算，或临时把 tolerance 设 0 看 changed 是否非 0。

**3. 本机全绿，CI 全红**

症状：同一份基线，Windows 上 0.00%，Linux CI 上 0.3%–1%。
原因：字体渲染（hinting、subpixel）和 GPU 合成不同，同一页面本来就不是同一堆像素。
怎么查：先在同一台机器连截两次，确认本机是 0；再按平台分目录存基线，别共用一套图。

**4. 每天都被时间戳、推荐位弄红**

症状：每天第一次跑必失败，`box` 总是右上角或侧栏。
原因：动态内容进了截图区域，而 `labs/ch21-visual/visual.py:20` 只传了 `full_page`，没做遮罩。
怎么查：连续截两张基线互比，ratio 非 0 的区域就是动态区；用 `page.screenshot(mask=[...])` 涂掉再存基线。

**5. 动画还没停就截图**

症状：同一页面连续两次截图差异 0.1%–0.5%，等一秒又变成 0。
原因：CSS transition / 骨架屏还在跑，抓到了中间帧。
怎么查：截图前后各加一次 `page.wait_for_timeout(300)` 对比；稳定后改用 `page.screenshot(animations="disabled", caret="hide")`。

**6. placeholder 被当成了可访问名**

症状：输入框只有 placeholder，`audit` 却给了 0 条。
原因：`labs/ch21-visual/a11y.py:33` 把 `placeholder` 也算作可访问名；读屏对它的处理并不一致，输入后提示还会消失。
怎么查：用 `page.get_by_label("...")` 反查——label 定位不到、placeholder 能填，就说明只有 placeholder。

**7. 静态审计 0 条，浏览器里却有 5 条**

症状：CI 里跑 HTML 检查全绿，手工打开页面读屏一堆问题。
原因：节点是 JS 插入的，服务端 HTML 里根本没有；extras 的实测就是「静态 0 条，浏览器端 `['field-name']`」。
怎么查：`curl` 一份 HTML 和 `page.content()` 对比；只在渲染后的 DOM 上跑 `assert_clean`。

**8. 列表组件一复用，`duplicate-id` 就爆**

症状：同一页面出现 3 个 `id="username"`，`labs/ch21-visual/a11y.py:50` 报 3 条。
原因：组件里把 id 写死，列表渲染时复制了多份；`<label for>` 只会命中第一个。
怎么查：`document.querySelectorAll('[id]')` 统计重复；组件内改用 `useId()` / 自增后缀，或直接用 `aria-label` 不上 id。

## 6. 自测

1. 为什么像素比对一定要容差？
2. 差异 0.05% 和 5% 分别意味着什么？
3. `duplicate-id` 为什么算可访问性问题？
4. 视觉基线多久更新一次？
5. 1280×900 的页面上，0.2% 是多少个像素？一个 64×64 的头像换图会不会触发？
6. 断言消息里的 `box=(8, 194, 1272, 329)` 四个数分别是什么？这块区域多宽多高？
7. 把 `(0,0,0)` 改成 `(0,0,60)`，为什么 `tolerance=16` 下查不出来？怎么验证？
8. `<img alt="">` 和 `<img>` 在这套规则下有什么区别？哪种该报？
9. `full_page=True`、viewport 1024×320，为什么截图是 1024×374？
10. 静态 HTML 审计 0 条，能说明页面没有可访问性问题吗？

## 附：自测答案

1. 因为渲染不是确定性的：抗锯齿、字体 hinting、GPU 合成都会让同一页面两次截图有几个像素不同。没容差会把「噪声」当「回归」，用例变成噪声源。
2. 0.05% 通常是局部元素位移或文案微调，值得看一眼但不一定阻断；5% 基本是布局变了或整块没渲染，要阻断并人工确认。
3. `<label for="x">` 只能命中第一个 `id="x"`。id 重复会让「点标签聚焦输入框」失效，读屏也会念错控件。
4. 不按时间，按变更：只有「有意改样式」时才更新，并且和改样式的代码同一次提交。定期无脑更新会把真实回归一起洗掉。
5. 1,152,000 × 0.2% = 2304 个像素。64×64 = 4096 px = 0.3556%，超过 0.2%，会触发；这类「内容变化」应该遮罩而不是放宽阈值。
6. `(left, top, right, bottom)`，右和下是开区间：区域是 x∈[8,1272)、y∈[194,329)，宽 1264、高 135。`None` 表示零差异。
7. `convert("L")` 按 BT.601 加权，蓝色只占 0.114，60×0.114≈7，小于 16 就被当成噪声。验证：同一对图用 `labs/ch21-visual/ch21_extras.py:118` 的 `diff_stats(mode="max")`，changed 是 400/400；Pillow 侧 `d.convert("L").getpixel((0,0))` 是 7。
8. 规则用 `hasAttribute('alt')`（`labs/ch21-visual/a11y.py:25`）：`alt=""` 通过，`<img>` 不通过。空 alt 表示「装饰图，读屏跳过」，是合法写法；缺 alt 才让读屏念出文件名或「图片」。
9. `full_page` 截的是 `scrollHeight`，不是 viewport 高度；内容有 374px 高，所以即使 viewport 只有 320，图还是 374。断言尺寸要看 PNG，不看 viewport 参数。
10. 不能。静态解析只看到服务端返回的 HTML；JS 插入的节点它看不到。实测同一页面静态 0 条、浏览器端 `['field-name']`。验收要在渲染后的 DOM 上跑。

## 学生常问

**Q：视觉回归和人工 UI 走查冲突吗？**

A：不冲突，互补。视觉回归只能回答「有没有变」，「变得对不对」还得人看。它的价值是把「每天扫 20 页」压缩成「只扫有 diff 的 3 页」。

**Q：a11y 检查要不要上 axe-core？**

A：先跑通这五条内置规则，能覆盖最常见的问题；需要更细（对比度、ARIA 组合）再引 axe，避免一上来被几百条告警淹掉。

**Q：截图存哪？进 Git 吗？**

A：基线进 Git（小、需要 review）；每次运行的截图存 `artifacts/`，不进 Git，只在失败时作为附件上传到 CI。

**Q：差异只有 0.05%，但用户说页面明显变了，怎么回事？**

A：先看 `box`，别只看比例。细线、下划线、文字颜色这类变化面积很小，比例天然低；如果改的是蓝色系，还可能撞上 `convert("L")` 的盲区（`labs/ch21-visual/visual.py:32`）。把 diff 图导出来看一眼，比盯比例快。

**Q：为什么不直接用 pixelmatch / resemble.js？**

A：它们能做抗锯齿感知的比对，但要引入 Node 依赖；当前 43 行的方案（`labs/ch21-visual/visual.py`）加上容差和遮罩，已经能压住大部分误报。真到了「字体渲染差异天天红」的程度再换，别一开始就上重武器。

**Q：a11y 自动检查能替代人工吗？**

A：不能。这五条只能覆盖「结构性硬伤」；键盘 Tab 顺序是否合理、焦点是否可见、对比度是否达标、读屏念出来的句子是否通顺，都要人实际用一遍。自动化的价值是保证这五条永远不回归。

## 面试题

**Q：你们有做视觉回归吗？怎么控制误报？**

A：做了，三个手段：单像素容差（16/255）、区域遮罩（时间戳、随机推荐）、阈值分级（0.2% 内忽略，0.2%–2% 警告，>2% 阻断）。不控制误报的视觉回归，两周就会被团队关掉。

**Q：Web 可访问性你们测哪些？**

A：最小集合是图片 alt、表单可访问名、控件可读文本、标题层级、id 唯一；再往上是键盘可达（Tab 顺序、焦点可见）、对比度（4.5:1）、ARIA 语义正确。前五条能自动查，后三条需要工具 + 人工。

**Q：UI 测试的稳定性你一般怎么提升？**

A：定位用 testid、等待用 expect 而非 sleep、状态用夹具隔离、失败留证据（截图 + trace）、把环境依赖降到最低（本章的迷你站就是本地起、无外网）。

**Q：怎么判断一个 UI 用例该删？**

A：三个信号：半年没失败过且覆盖的是静态内容、失败总是环境原因、维护成本超过它拦住的问题。删之前先看它守的是什么风险，别把「唯一守着支付流程」的用例删了。

## 延伸知识

- **`ImageChops.difference` 的替代**：`pixelmatch` 能做抗锯齿感知的比对，代价是要 Node 或额外依赖；纯 Python 场景用当前方案够用。
- **遮罩（mask）**：Playwright 截图支持 `mask=[locator]`，把动态区域涂成粉色再比对，比事后裁图省事。
- **可访问性也是可测的接口**：`get_by_role` 能用，说明页面语义没坏；「role 定位不到」往往就是 a11y 问题。
- **对比度速算**：正文 4.5:1、大字 3:1 是 WCAG AA 的线；把品牌色算一遍，很多「看起来还行」的灰字其实不达标。
- **PNG 里的像素不是文件字节**：`labs/ch21-visual/ch21_extras.py:63` 的 `read_png` 用 zlib 解压再逐行反 filter，30 多行就能读回 RGB；知道这层，才明白「字节相同」和「像素相同」是两件事。
- **截图稳定化参数是现成的**：`page.screenshot` 支持 `animations="disabled"`、`caret="hide"`，`labs/ch21-visual/visual.py:20` 只传了 `full_page`，动画页要自己补。
- **`tolerance` 是比例不是像素数**：`labs/ch21-visual/visual.py:38` 的默认值 0.002 是 0.2%，分母随截图尺寸变；1024×374 下 0.2% 只有 765 px。
- **可访问名和 role 定位同源**：`labs/ch21-visual/a11y.py:37` 判断按钮文本的规则，和 Playwright 计算 accessible name 的方向一致（都优先看文本和 `aria-label`），只是我们的版本更粗；`get_by_role("button", name=...)` 定位不到，先怀疑页面没给名字。
