# 第 18 章 · 定位集中管理：把选择器搬进配置文件

本章目标：让「改一个元素」只改一行 YAML，不改代码。做完你能说清什么该进配置、什么不该进；也能说清配置化之后多出来的三类风险——解析、回退、歧义。

`labs/ch18-locators/` 里的代码能直接跑。其中 `ch18_extras.py` 不需要浏览器：它自带一个 YAML 子集解析器和一个内存 DOM，把「配置 → 定位规格 → 命中元素」这条链路完整跑一遍。

## 1. 页面类还不够吗

第 17 章把定位收进了页面类，但定位仍然写死在 Python 里。真实项目里会遇到两种新情况：

1. 同一个「登录按钮」在 Web 端、H5 端、不同皮肤下定位不同；
2. 测试同学不会改代码，但能改 YAML。

第一种情况在代码里的样子，是同一个动作被抄了三遍：

```python
class LoginPage(BasePage):
    def login(self, username, password):
        self.page.get_by_label("用户名").fill(username)   # 换一端就要改这行
        self.page.get_by_label("密码").fill(password)
        self.page.get_by_role("button", name="登录").click()
```

第二种情况更麻烦：改一行代码要走 review、要发版、要等 CI；改一行 YAML 只需要一个编辑器。两件事叠加，就有了把选择器抽成数据的动机。

抽完之后，`labs/ch18-locators/locator_pages.py:27-29` 只剩 key：

```python
self.at("login.username").fill(username)
self.at("login.password").fill(password)
self.at("login.submit").click()
```

选择器全部挪进 `labs/ch18-locators/locators.yaml:3-7`：

```yaml
login:
  username: { by: label, value: 用户名 }
  password: { by: label, value: 密码 }
  submit: { by: role, role: button, name: 登录 }
  error: { by: testid, value: error }
```

抽得干不干净，有一个很硬的判据：**页面类里只要还出现 `#id`、`.class`、`//div` 这类字符串，就说明没抽干净**。key 是业务语言（`login.submit`），选择器是实现细节；业务语言稳定，实现细节不稳定。

抽出来之后页面类并没有变空，它剩下的是三类东西：

- **业务动作**：`login()` 是「填账号 → 填密码 → 提交」的组合，不是三个选择器；
- **等待与同步**：`labs/ch18-locators/locator_pages.py:49-52` 的 `start_async()` 里，`expect(...).to_be_visible(timeout=3000)` 等的是业务结果，不是元素位置；
- **断言**：断言什么算成功，属于用例的期望。

这三类都不该进 YAML。YAML 只回答「元素在哪」，回答不了「点完之后应该发生什么」。判断一个页面类抽得对不对，看它删掉 `Registry` 之后还剩不剩业务逻辑——如果只剩一行行 `self.at(...)`，那是把页面类写成了配置的转发层。

## 2. 解析器怎么写

```python
ALLOWED = {"testid", "role", "label", "text", "placeholder", "css"}

def resolve(page, spec):
    by, value = spec["by"], spec["value"]
    if by not in ALLOWED:
        raise LocatorError(f"不支持的定位方式：{by}")
    if by == "testid":
        return page.get_by_test_id(value)
    if by == "role":
        return page.get_by_role(value, name=spec.get("name"))
    if by == "label":
        return page.get_by_label(value)
    if by == "text":
        return page.get_by_text(value)
    if by == "placeholder":
        return page.get_by_placeholder(value)
    return page.locator(value)
```

教学版把六个分支摊平了。仓库里的 `labs/ch18-locators/registry.py:49-64` 是同一套逻辑的成品：多传了 `exact`（`role` / `label` / `text` 支持精确匹配），`role` 用的是 `spec["role"]` 而不是 `value`。

六个 `by` 与 Playwright 调用的对应关系如下，白名单就是这张表：

| `by` | 实际调用 | 必填字段 | 备注 |
| --- | --- | --- | --- |
| `testid` | `page.get_by_test_id(value)` | `value` | 默认找 `data-testid` |
| `role` | `page.get_by_role(role, name=name, exact=exact)` | `role`，`name` 可选 | `name` 是可访问名 |
| `label` | `page.get_by_label(value, exact=exact)` | `value` | 表单控件优先用它 |
| `text` | `page.get_by_text(value, exact=exact)` | `value` | 默认子串匹配 |
| `placeholder` | `page.get_by_placeholder(value)` | `value` | 输入框没有 label 时的退路 |
| `css` | `page.locator(value)` | `value` | 最后的退路，不是首选 |

key 的命名约定，比 `by` 的选择更容易吵起来。本章的四组配置用了四条规则，可以直接抄：

1. **`页面.元素` 两级，不再往下分**。`todos.item` 够用；写成 `todos.list.item.title` 只会在改结构时多改几处。
2. **元素用名词，动作用方法名**。`submit` / `add_button` 是元素，`login` / `add` 是页面类里的方法；配置里出现 `click_submit` 这种 key，说明它把动作也写进来了。
3. **集合用单数**。`todos.item` 指「一条待办」，命中多个是正常的，由调用方 `nth` / `filter` 收窄；写成 `items` 会让人以为它天然唯一。
4. **多端差异用后缀，不用新文件**。`login.submit` 和 `login.submit_h5` 放在同一组，改的时候一眼能看见两端的关系；拆成 `locators_web.yaml` / `locators_h5.yaml` 之后，同一个元素的两次改动会分散在两个文件里。

配置读进来之后，第一件事是确认结构对不对。`labs/ch18-locators/test_locators.py:21-24` 就是这么做的：

```python
def test_yaml_has_three_pages():
    data = load(YAML)
    assert set(data) == {"login", "todos", "profile", "table"}
    assert data["login"]["submit"]["by"] == "role"
```

函数名还叫 `three_pages`，断言已经是四个页面——名字过期比代码过期更常见，review 时顺手改掉。

顺带一提读文件的次数：`registry.py:33-35` 的构造函数每次都 `load()`，一个页面对象读一次盘，四个页面就是四次。这点 I/O 可以忽略，换来的是「改完配置，新建页面对象就生效」的直觉，划算。

三件事值得强调。

- **白名单**：不写白名单，`by` 最后会变成「把任意 Python 拼进配置」的入口，等于给配置文件开了后门。`labs/ch18-locators/ch18_extras.py:36` 把同一组取值抄了一份，就是为了在校验阶段先拦一遍——配置写错了，应该在读文件时红，而不是在第三十条用例里红。
- **错误要早**：key 不存在时报 `LocatorError`，别让它静默返回 `None`，否则报错会晚三条用例。`registry.py:37-44` 的 `spec()` 就是干这个的：先按 `.` 拆成「页面.名称」，拆不出来直接报「key 要写成『页面.名称』」。
- **错误要带位置**：只说「`login.error` 有问题」，人得自己去 25 行里找；带上行号，问题就是可修的。`ch18_extras.py:211` 的 `validate()` 给每个问题都记了 `lineno`，输出长这样：

```text
  第  3 行 [错误] login.password.by='labe' 不在白名单 ['css', 'label', 'placeholder', 'role', 'testid', 'text']
  第  4 行 [错误] login.submit 用 by=role 却没写 role
  第  5 行 [警告] login.error 有未知字段 'valeu'（拼错了？）
  第  5 行 [错误] login.error 缺少 value
  第  6 行 [错误] login.error 重复定义（首次在第 5 行）
```

这段输出来自一份故意写坏的配置（`ch18_extras.py:503`），一共 8 个问题、7 错误 1 警告。注意 `labe` 这种拼写错误：没有白名单时，它会被当成一个合法的方法名去找，最后报的是 `AttributeError`，跟「你把 label 拼错了」隔着三层调用栈。

## 3. 什么该进配置，什么不该

| 适合进配置 | 不适合 |
| --- | --- |
| 选择器、`by` 方式、`name` 过滤 | 断言文本（随业务变，放用例） |
| 等待上限、重试次数 | 业务流程顺序 |
| 环境地址、账号（脱敏） | 造数据的逻辑 |

判断标准：**「换一个前端实现就要改的东西」进配置**；「换一条业务规则才改的东西」留在代码。

这条标准能挡掉大部分争论。比如「登录成功后跳到 /todos」——换前端实现也可能变，但它描述的是业务结果，不是元素位置；写进 YAML 会让配置承担两件事，改一处要动两个文件。

再比如断言文案 `expect(page).to_have_text("欢迎回来")`：它随运营文案变，和元素定位无关。放进 YAML 的后果是「改一句文案」变成「改测试基础设施」，而且改的人不知道有多少条用例依赖这个 key。

反例再补一个：**超时时间**。它经常被塞进 YAML，理由是「不同页面加载速度不一样」。但超时描述的是「这个业务动作最多等多久」，不是「元素在哪」；放进配置之后，同一个元素在两条用例里可能带着两个超时值，排查抖动时根本对不上。

真要放，就放「元素级的等待上限」而不是「用例级的超时」：前者和元素绑定（这个下拉框展开慢），后者和场景绑定（这条用例整体给 30 秒）。`locator_pages.py:51` 把 `timeout=3000` 写在 `start_async()` 里，就是元素级——它等的是「完成」这个状态出现，不是整条用例。

## 4. 本章实操

`labs/ch18-locators/`：

| 文件 | 作用 |
| --- | --- |
| `locators.yaml` | 四个分组：`login/todos/profile/table`，共 16 个定位器 |
| `registry.py` | `load()` + `Registry.at(key)` + `resolve()`，含白名单与错误类型 |
| `locator_pages.py` | 页面类里只出现 key，不出现选择器 |
| `test_locators.py` | 7 条：每个 key 能命中、未知 key 报错、非法 `by` 报错、换 YAML 换行为 |
| `ch18_extras.py` | 补充演示：解析校验、优先级回退、歧义处理、三种写法取舍（纯标准库） |

其中 `test_swapping_yaml_swaps_behaviour` 用 `tmp_path` 生成一份 `by: css` 的配置，证明「配置真的生效」，而不是照着页面类又写了一遍。

`ch18_extras.py` 的四个演示各自独立，读真实配置、打印真实结果：

```text
A. 解析与校验：先读真文件，再读一份写坏的
B. 优先级回退：primary 落空之后用 fallback
C. 命中多个元素：strict 报错，还是取第一个
D. 同一个按钮，三种写法
```

`ch18_extras.py:517` 的 A 段先把真实配置读出来，输出是：

```text
文件 labs/ch18-locators/locators.yaml
  login    (4) username=label:用户名  password=label:密码  submit=role:button[登录]  error=testid:error
  todos    (6) current_user=testid:current-user  new_title=label:新任务  add_button=testid:add-submit  item=testid:todo-item  start=testid:start  done=testid:done
  profile  (3) name=testid:profile-name  role=testid:profile-role  avatar=testid:avatar
  table    (3) rows=testid:row  cell_title=testid:cell-title  pick=testid:pick
  汇总：4 个页面 / 16 个定位器
  校验：0 错误 0 警告
```

跑法：

```powershell
.\.venv\Scripts\python.exe labs\ch18-locators\ch18_extras.py
.\.venv\Scripts\python.exe -m pytest labs\ch18-locators -q
```

第一个命令末尾会打印 10 条断言的汇总，任何一条不满足就抛 `AssertionError`、退出码非 0。第二个命令的 7 条用例需要浏览器。

第三个命令检查笔记里每个 `labs/....py:NN` 引用是否指向真实存在的行。它会漏掉「行号对但不指向那行代码」的情况，所以两者的顺序是：先改 extras、再复跑检查器、最后人工核一遍新增引用的行号。

从「写死在页面类」迁到「配置化」，按这个顺序做，返工最少：

1. **先冻结页面类**：把现有 `get_by_*` 调用原样留着，只把选择器字符串抽成模块级常量，确认用例全绿——这一步不改行为，只改存放位置。
2. **再抽 key**：给每个常量起一个 `页面.元素` 的 key，写进 YAML，页面类改成 `self.at(key)`。这一步最容易出错的是「一个常量被两个页面共用」，先合并再拆。
3. **补元测试**：遍历 YAML 里所有 key，断言 `count() == 1`。这一步会立刻暴露「同一个 testid 用在两个元素上」这类历史问题。
4. **加校验**：把 `ch18_extras.py:211` 的规则搬进 `load()`，让配置错误在启动时红。先只报 warning，跑一周确认没有误报，再升级成错误。
5. **最后删旧常量**：确认没有引用之后删掉，避免两套定位并存——并存期越长，改一处漏一处的概率越高。

## 为什么一：配置文件不是把 Python 搬进 YAML

配置化的第一反应往往是「把 `page.get_by_role(...)` 这行原样写进 YAML」。这条路一旦走通，配置就从「数据」变成了「代码」，而且是没人 review、没有类型检查、没有 IDE 补全的代码。

区别在一个地方：**配置描述「这是什么元素」，代码描述「怎么找到它」**。前者是人能肉眼核对的事实（这个按钮的 testid 叫 `login-submit`），后者是可以任意复杂的程序（先试 testid，失败再按文案，文案有多个就取最后一个）。把后者塞进 YAML，等于要求每个改配置的人都得会写程序。

`ch18_extras.py:159` 的 `parse()` 只有 44 行，能读完整个 `locators.yaml`，原因是它只认两种结构：顶格的「页面名」，和缩进两格的「名称 + 行内映射」。这不是偷懒，是刻意的约束——结构越少，能写出的错误越少。`ch18_extras.py:124` 的 `scalar()` 也守着同一条线：只认字符串、数字、布尔、null 四种标量，不认表达式。

既然有 PyYAML，为什么不直接 `yaml.safe_load`？因为它有两个行为会和本章的校验目标打架：

- **隐式类型**：YAML 1.1 把 `on/off/yes/no` 当布尔，`123` 当整数。`value: 123` 读出来是 `int` 而不是 `"123"`，传给 Playwright 会在更深的地方报类型错——`ch18_extras.py:240` 那条规则就是拦这个的。实测见下文「常见坑」第一条。
- **重复 key 静默覆盖**：`safe_load` 对同一个 dict 里重复的 key 不报错，直接后者赢。而「两个同名 key」恰恰是合并冲突最典型的产物，正是要在读取阶段喊出来的东西。

所以 extras 自己写了一个 200 行的子集解析器，不是为了替代 PyYAML，是为了**把「读」和「判」放在同一个能看到行号的地方**——报错能指到具体哪一行，才算可操作的报错。

反过来试一次就明白。假如 `by` 不做白名单，`resolve()` 会退化成这样：

```python
method = getattr(page, f"get_by_{by}")     # by 来自配置
return method(value)
```

那么 `by: locator` 能过，`by: evaluate` 也能过，`by: __class__` 一样能过。配置文件从「描述元素」变成「调用任意方法」，而写配置的人以为自己在填一个下拉框。

实测的边界在这里：`ch18_extras.py:211` 的 `validate()` 对那份坏配置报出 8 个问题，其中 3 个是「结构不合法」而不是「值不对」——`by='labe'` 不在白名单、`by=role` 却没写 `role`、`login.error` 重复定义。这三类都必须在「读文件」阶段拦住，因为它们导致的运行时报错离现场太远。

判断标准：**配置里的每个值，都应该是一句人能复核的话**。如果你需要「在脑子里执行一遍」才能判断它对不对，那它就不该在 YAML 里。

## 为什么二：优先级回退是「静默改判」

「primary 找不到就用 fallback」听起来是稳定性措施，实际更像一次静默的判决：元素没找到，测试不红，改用另一个元素继续跑。

`ch18_extras.py:594` 的 `resolve_with_fallback()` 按顺序试每一级，第一个有命中的就采用。`ch18_extras.py:608` 的 B 段跑了两个场景，输出如下：

```text
场景 1：testid 改名了，placeholder 还是同一个元素
  [1/2] by='testid' value='search-input'         → 命中 0，落空
  [2/2] by='placeholder' value='搜索任务'        → 命中 1，采用
  落在第 2 级：get_by_placeholder('搜索任务')
  元素 = <input placeholder=搜索任务>

场景 2：testid 被删了，fallback 只剩一句文案
  [1/2] by='testid' value='task-submit'          → 命中 0，落空
  [2/2] by='text' value='保存'                   → 命中 1，采用
  落在第 2 级：get_by_text('保存')
  元素 = <button> 保存草稿
  ！它不是「提交任务」，用例却会继续往下跑
```

两个场景的差别不在「有没有命中」，在「命中的是不是同一个元素」。场景 1 里，`placeholder=搜索任务` 是同一个输入框的另一个稳定属性，回退成立。场景 2 里，`text=保存` 命中的是「保存草稿」——另一个表单的另一个按钮。用例点下去不会报错，只是点错了地方。

这就是回退的真正代价：**它把「元素没了」翻译成「点到了别处」**。前者是一条明确的失败，后者是一条可能通过的假成功。失败可以修，假成功会一直留在回归里。

所以回退链的准入条件不是「能找到东西」，而是「能证明这还是同一个元素」。配置里写 fallback 时，每一级都要能回答这个问题：

```yaml
todos:
  search:
    by: testid
    value: search-input
    fallback:
      - { by: placeholder, value: 搜索任务 }   # 同一个输入框的另一个稳定属性，成立
```

`registry.py` 目前还不支持 fallback（`resolve()` 只收一个 spec），上面是本章建议的扩展形状。真要加，读取端要补一层列表解析，校验端要加一条新规则：**fallback 的 `by` 不能是 `text`**。文案是业务语言，两个按钮共用一个词是常态；testid 和 placeholder 是结构语言，撞车的概率低得多。

判断标准：**回退只允许在「同一元素的多个稳定锚点」之间发生，不允许在「同一句话」上发生**。前者是冗余，后者是猜测。

回退链最多两级，不要三级以上。三级开始，review 的人已经无法凭肉眼判断「最后一层会不会命中错的东西」；而且每加一层，「静默改判」的面积就翻一倍。两级的好处很朴素：你还记得住第一级长什么样。

## 为什么三：strict 模式是免费的断言

一条定位命中三个元素，是「找不到」的反面，也是更难查的那种。Playwright 默认开了 strict：动作类 API 在命中数不等于 1 时直接报错，不会自己挑一个。

`ch18_extras.py:424` 的 `FakeLocator.click()` 复刻了这个行为，`ch18_extras.py:648` 的 C 段拿三个待办项跑了一遍：

```text
  get_by_test_id('todo-item') → 3 个：写测试 | 跑测试 | 写文档

  动作                      结果      说明
  locator.click()           报错      strict mode violation: get_by_test_id('todo-item') resolved to 3 elements (写测试 | 跑测试 | 写文档)
  locator.first().click()   点到了    「写测试」
  locator.nth(1).click()    点到了    「跑测试」
  locator.all()             3 个      写测试 / 跑测试 / 写文档
```

注意 `count()` 没有报错——它返回 3，因为查询本身是合法的。strict 只在「你要对它做动作」时生效。这个分工很重要：查询可以多，动作必须唯一。

真正危险的是 `.first` 和 `.nth`。它们让代码「跑得下去」，同时把「唯一性」这个前提悄悄删掉了。C 段接着演示了后果：

```text
  列表顺序变了（新任务置顶）之后，同一行 nth(0) 指向谁：
    改版前 nth(0) = 写测试
    改版后 nth(0) = 写文档
```

`nth` 认的是位置，不是元素。列表排序、分页、插入一条数据，都会让同一行代码指向另一个东西——而且不会报错。这就是「用例全绿但测错了」的典型来源。

正确的收窄方式是按内容过滤，而不是按位置取第一个：

```text
  按内容过滤：filter(has_text='跑测试') → 命中 1 个，「跑测试」
```

判断标准：**如果一条定位必须靠 `first` 才能跑，说明它本来就不唯一，该修的是定位而不是加 `first`**。strict 报错是免费的断言，关掉它等于把断言删了还留着绿色。

## 5. 常见坑

- **`value: on` 被 YAML 当成布尔**
  现象：配置里写 `{ by: text, value: on }`，跑起来在找 `True`，一直落空。
  根因：YAML 1.1 把 `on/off/yes/no` 当布尔。实测（PyYAML 6.0.2）：`safe_load("a: on")` 返回 `{'a': True}`，`safe_load("a: 123")` 返回 `{'a': 123}`，`safe_load("a: 用户名")` 才是字符串。`ch18_extras.py:124` 的 `scalar()` 复刻了同一套规则，所以离线也能复现。
  处理：所有可能被误判的值统一加引号；校验阶段直接拒绝非字符串的 `value`（`ch18_extras.py:240` 报的是 `todos.add.value 必须是字符串，实际 bool True`）。

- **重复 key 静默覆盖**
  现象：同一个页面里写了两遍 `error`，改前一个怎么都不生效。
  根因：dict 后写的赢，解析器不吭声。`ch18_extras.py:517` 的 A 段把两种结果并排打了出来：朴素覆盖后 `login.error = {'by': 'css', 'value': '#err'}`，保留首次并报错则是 `{'by': 'testid', 'valeu': 'error'}`——同一份文件，读出来的定位器不是同一个。
  处理：解析时记录每个 key 的行号，重复就报「第 6 行重复定义（首次在第 5 行）」。缺 key 会立刻报错，重复 key 不会，所以后者更危险。

- **`by: role` 忘了写 `role`**
  现象：`{ by: role, name: 登录 }`，运行到 `registry.py:57` 时抛 `KeyError: 'role'`。
  根因：`role` 分支取的是 `spec["role"]`，不是 `spec["value"]`；这是六个分支里唯一不按 `value` 走的一个。
  处理：校验阶段单独判一条（`ch18_extras.py:230`），报「用 by=role 却没写 role」。顺带把「写了 `value` 但用不到」也报成警告，省得两个人对同一份配置有不同理解。

- **`get_by_role("button", name="登录")` 的 name 是可访问名**
  现象：按钮里加了图标之后，`name="登录"` 突然找不到了。
  根因：`name` 匹配的是可访问名（accessibility name），来源可能是 `aria-label`、`<label>`、按钮文本，优先级由浏览器算。图标按钮的可见文本可能是空的。`labs/ch18-locators/locators.yaml:6` 的 `submit` 就是这种写法，它成立的前提是按钮文本确实是「登录」。
  处理：图标按钮让前端补 `aria-label`，或者退回 `data-testid`；不要用 `text=` 去猜。

- **配置热加载的边界在「页面对象」而不是「进程」**
  现象：改完 YAML 重跑，同一进程里的旧页面对象还在用旧选择器。
  根因：`locator_pages.py:16` 在 `BasePage.__init__` 里 `Registry(page)`，而 `registry.py:33-35` 的构造函数每次都 `load()`。所以新建一个页面对象就会重读文件；已经建好的对象不会。
  处理：把「每次新建页面对象」当成刷新点，别指望改文件后旧对象自动变。要真正热加载，就在 `at()` 里按 mtime 判断，代价是每次定位多一次 stat。

- **用 `nth` 定位列表项**
  现象：`self.at("todos.item").nth(0)` 今天点「写测试」，明天点「写文档」。
  根因：`nth` 是位置，不是元素；列表排序、插入、分页都会改变位置。`ch18_extras.py:648` 的 C 段实测：改版前 `nth(0)` 是「写测试」，新任务置顶后变成「写文档」，全程不报错。
  处理：用 `filter(has_text=...)` 或更具体的 testid 收窄到唯一元素；确实要按位置操作时，先断言这一项的内容。

- **把回退当稳定性的万能药**
  现象：加了 fallback 之后，用例通过率上去了，线上问题反而漏了。
  根因：回退把「元素没了」变成「点到了别处」，失败信号被吞掉。`ch18_extras.py:608` 的场景 2 就是实例：`text=保存` 命中「保存草稿」，用例继续跑。
  处理：只允许在「同一元素的多个稳定锚点」之间回退，并给回退加日志；回退命中时至少打一行 warning，让它在报告里可见。

- **`exact` 默认是 `False`，`text=登录` 会命中「登录成功」**
  现象：页面上多了一句「登录成功」之后，原来稳定的 `by: text, value: 登录` 突然 strict 报错；没开 strict 的用例则悄悄点到别处。
  根因：`registry.py:57-63` 里 `role` / `label` / `text` 三个分支的 `exact` 都写成 `spec.get("exact", False)`，默认是子串匹配，而「登录」是「登录成功」的子串。这个默认值是为了让配置短，代价是精度低。
  处理：需要整串相等时显式写 `exact: true`；更稳的做法是换成语义定位（`role` + `name`）或 testid，别在文案上做精确匹配——文案是产品经理的阵地，不是你的。

## 6. 自测

1. 为什么 `by` 一定要白名单？
2. `Registry` 该不该缓存 locator 对象？
3. 断言文本为什么不适合放 YAML？
4. 配置里放账号密码，风险在哪？
5. 重复 key 为什么比缺 key 更危险？
6. `by: role` 时 `value` 为什么不参与定位？
7. fallback 命中了元素，为什么还可能是错的？
8. strict 模式下 `count()` 为什么还能返回 3？
9. 列表项该用 `nth` 还是 `filter`？
10. 既然有 PyYAML，为什么本章的示例要自己写解析器？

## 附：自测答案

1. 因为 `by` 会被拼进 Playwright 调用；没有白名单，配置就能指定任意方法名，等于让配置文件执行代码，且报错信息会变成难以理解的 `AttributeError`。`ch18_extras.py:36` 把白名单抄了一份，是为了在解析阶段就拦住，而不是等调用栈第三层。
2. locator 对象可以直接缓存：Locator 每次动作都重新解析 DOM，重渲染后仍命中新节点；会「指向旧节点」的是 ElementHandle。把「定位规格」放配置里只是换一种写法，不是必须。
3. 断言文本随业务规则变（今天「登录成功」，明天「欢迎回来」），它属于用例的期望，不属于元素定位。放 YAML 会让「改文案」变成「改测试基础设施」。
4. 明文进仓库等于泄露；即使脱敏，也会诱导把真实账号写进测试。正确做法是环境变量注入，YAML 里只放占位符。
5. 缺 key 会立刻抛 `LocatorError`，重复 key 不会——后写的静默覆盖先写的，改的人以为改的是生效的那条。`ch18_extras.py:517` 的实测里，两种读法得到的是两个不同的定位器。
6. 因为 `role` 分支的签名是 `get_by_role(role, name=..., exact=...)`，第一个参数是角色（button/link/textbox），`value` 在这个分支里没有位置。其余五个分支才按 `value` 走。
7. 因为「命中」只证明有元素匹配，不证明是同一个元素。文案、placeholder 都可能被别的控件共用；`ch18_extras.py:608` 的场景 2 里，`text=保存` 命中的是「保存草稿」。
8. 因为 strict 约束的是「动作」，不是「查询」。`count()` 返回命中数，3 是合法答案；`click()`/`fill()` 这类动作要求唯一，命中 3 个才报错。
9. 用 `filter`。`nth` 认位置，列表一排序就换人；`filter(has_text=...)` 认内容，列表怎么排都还是那一项。只有在「确认位置本身就是业务语义」时才用 `nth`。
10. 因为 PyYAML 有两个行为会和校验目标打架：`on/no/123` 被隐式转成 bool/int（`value` 必须保成字符串），重复 key 静默覆盖（恰恰是要报出来的错）。示例里的子集解析器保留了行号，能让每条错误指到具体哪一行；生产环境用 PyYAML 也没问题，但要在它上面再包一层类型与重复 key 的检查。

## 学生常问

**Q：YAML 和 JSON，选哪个？**

A：YAML 对人友好（能写注释、少引号），JSON 对机器友好（能直接用 `json.loads`）。测试配置是人改得多，选 YAML；接口响应是机器产得多，选 JSON。

**Q：一份 locators.yaml 管所有页面，还是每页一份？**

A：先一份，按页面分组。只有出现「不同项目要复用不同配置」时才拆多份——拆早了会出现「改一个按钮要开三个文件」。本章的 `locators.yaml` 就是一份四组，25 行。

**Q：key 用英文还是中文？**

A：代码里用英文（`new_title`），注释里写中文。中文 key 在 YAML 里合法，但 IDE 补全、搜索、rename 都会变难。

## 面试题

**Q：你们项目的元素定位是怎么管理的？**

A：三层：YAML 存选择器 → Registry 解析成 locator → 页面类暴露业务动作。改动链路是「改 YAML → 跑冒烟」，不需要改 Python。这样测试同学能自己修定位，开发不用陪着改代码。

**Q：定位方式优先级你怎么排？**

A：`data-testid` > `role + name` > `label` > 文本 > CSS > XPath。前三个跟实现解耦；文本会随文案变；CSS 会随样式重构变；XPath 最容易写出「绝对路径」这种一改就全挂的定位。

这个排序不是凭感觉。`ch18_extras.py:720` 的 D 段用三次改版量过：换 class 名、多包一层 div、文案改成「登 录」，CSS 结构写法三次里只活下来 1 次，`role+name` 活 2 次，testid 3 次全活。

**Q：配置化之后，怎么防止配置写错？**

A：三层防护：启动时校验 schema（必填字段、`by` 白名单）、跑一条「所有 key 都能解析」的元测试、失败信息里带上 key 名而不是选择器。只靠人眼看 YAML 一定会漏。

`test_locators.py` 的 `test_registry_resolves_each_kind` 就是第二层：它遍历一组 key，逐个断言 `count() == 1`。配置里新增一个 key 而忘了加进这组，是最常见的漏网方式，所以这组 key 最好从 YAML 里自动生成。

**Q：配置里能不能写等待时间？**

A：能，但要有默认值。每条用例都写 `timeout` 会让配置变成「调参现场」，正确做法是全局默认 + 个别覆盖，并在注释里写清为什么这条要更长。

## 延伸知识

- **`data-testid` 的约定**：Playwright 默认找 `data-testid`，Python 里用 `test_id_attribute="data-qa"` 换属性名（JS 写 `testIdAttribute`，它指的是属性名不是前缀）；前后端约定一个属性名，比每次协商选择器省事。
- **配置的版本化**：locators.yaml 跟着代码走 Git，页面改版时和前端提同一个 PR，review 时能看见「定位改了什么」。`ch18_extras.py` 的输出可以直接贴进 PR 描述，评审的人不用跑用例就能看出改了哪几个 key。
- **兜底定位的代价**：写「先试 testid 再试 css」看起来稳，实际会把「元素没了」变成「定位到了别的元素」，失败信息更难查。这条在本章「为什么二」里有实测：回退命中的是「保存草稿」，不是「提交任务」。
- **UI 变更的预警**：把 locators.yaml 的 diff 接进 CI 通知，元素频繁变动时能提前发现「前端在重构」，而不是等用例红了再查。更细一层可以统计每个 key 的 fallback 命中次数，命中率高的 key 就是下次改版的高危点。
