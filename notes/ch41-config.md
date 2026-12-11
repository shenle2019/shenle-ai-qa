# 第 41 章 · 项目配置与环境上下文

配置不是「读一个 yaml」，而是「让同一份代码在 local / staging / prod 上跑出可解释的差异」。`config.py` 把差异收进三层：`common` 公共段、`envs` 覆盖段、`${VAR}` 环境变量占位符。

## 0. 在这台平台上的位置

平台左侧栏的「环境管理」就是这一章的能力。

- **它负责**：决定这台平台「在哪个环境跑」：同一份用例在 local / staging / prod 上跑出可解释的差异。
- **它不负责**：不做密钥托管、不做配置中心下发、不做多实例广播——那是运维平台的事。
- **在平台上看到的**：平台里点「环境管理」，看到的是一张环境表 + 一组变量；表里每一行就是本章的 `EnvConfig`。

## 1. 知识地图

- 上游：ch40 的 `config_snapshots` 表（`store.py:106-113`）就是给本章落的，快照存脱敏后的结构，不存密钥原文。
- 下游：ch42 的 `base_url`、ch43 执行器的变量池、ch44 计划的 `env` 字段，全部从 `Config` 取。
- 本章只解决四件事：合并、展开、脱敏、快照；热更新只做「探测 + 手动重载」，不做自动生效。
- 判断标准：同一份 yaml 在 `env={}` 与 `env={"API":"https://prod"}` 两种输入下，只有该变的值变，其余字段取值相同。
- 不负责的事：密钥托管、配置中心下发、多实例广播。这些超出「一份 yaml + 环境变量」的边界，硬塞进来会让本章的 `Config` 变成半个配置中心。

## 2. 核心概念

| 概念 | 一句话定义 | 平台里的落点（文件:行号） |
| --- | --- | --- |
| `common` + `envs` | 公共段被每个环境继承，环境段覆盖同名键 | `config.py:63-71`、`config.py:171-189` |
| `${VAR}` 展开 | 读进内存时就替换成最终值，支持 `${VAR:-默认值}` | `config.py:27`、`config.py:77-103` |
| `ConfigError` | 配置/环境层错误，消息必须指到「哪个环境、哪个键、哪个变量」 | `config.py:43-44` |
| `EnvConfig` | 单个环境的 `base_url` / `variables` / `headers` | `config.py:134-147` |
| `Config` | 一份已展开、已校验的配置，可 `for_env` / `snapshot` / `masked` | `config.py:150-189` |
| 配置指纹 | 内容 hash 前 12 位，用于「同一份配置才可比」 | `config.py:205-208` |
| `mask()` | 保留前 2 后 2，中间星号；长度 < 6 直接全遮 | `config.py:114-119` |
| `SECRET_HINTS` | 敏感键名清单，子串匹配 | `config.py:28-39`、`config.py:109-111` |
| `save_snapshot()` | 把脱敏快照写进 `config_snapshots`，返回 `cfg-<指纹>` | `config.py:296-309` |
| `ConfigManager` | 按 `st_mtime_ns` 探测变更，`reload()` 换新对象 | `config.py:274-293` |

合并只发生一次：`common` 是底座，`envs.<name>` 是覆盖层，`deep_merge` 对字典递归、对列表和标量整体替换。所以环境段写 `headers: {Authorization: ...}` 不会把 `common.headers` 整个删掉，而是按键合并；写 `variables: {...}` 同理（`config.py:63-71`）。

### 2.1 为什么占位符要在加载时展开

`expand()` 只有一份实现（`config.py:77-103`），`build_config` 的出口只交终值。三个理由：

1. **展开只有一份实现。** 惰性展开要求每个取配置的地方自己写正则、自己递归列表和字典；漏一处就出现「`base_url` 展开了、`headers.Authorization` 还是 `${API_TOKEN}`」的半展开状态。`expand` 对 str / dict / list 统一递归（`config.py:95-103`），调用方不需要认识 `${}` 语法。
2. **错误位置唯一。** 缺失变量在加载时炸，消息直接带变量名（`config.py:93`）；等发请求时才炸，401 会先被当成权限问题，真正的错因离现场太远。
3. **下游拿到的值可比。** 指纹、快照、执行器读的都是展开后的值，不会出现「两次运行字面量相同、实际地址不同」的情况（`config.py:205-208`）。

代价是「只想跑本地」也必须让默认环境的变量可解析。所以 `Config` 只对默认环境立即展开，其余环境懒展开，等 `for_env()` 真正用到时再校验（`config.py:154-160`、`config.py:243-250`）。

### 2.2 `${VAR}` 的两种写法与三个边界

| 写法 | 变量存在 | 变量不存在 |
| --- | --- | --- |
| `${VAR}` | 用变量的值 | 抛 `ConfigError`，消息带变量名与两种写法 |
| `${VAR:-默认值}` | 用变量的值（空串也算存在） | 用默认值 |

正则只有一行（`config.py:27`）：名字必须是 `[A-Za-z_][A-Za-z0-9_]*`，默认值分段是 `[^}]*`，所以默认值里不能出现 `}`。

实测（`labs/ch41-config/ch41_extras.py` 的演示 1，运行命令见 §7.1）：

```text
== 1. ${VAR} 的两种写法 ==
  变量存在： '${API_BASE}' -> 'https://staging.example.com'
  缺失 + 默认值： '${MISSING:-http://127.0.0.1:8765}' -> 'http://127.0.0.1:8765'
  存在 + 默认值（默认值被忽略）： '${API_BASE:-http://127.0.0.1:8765}' -> 'https://staging.example.com'
  存在但值为空串： '${EMPTY:-fallback}' -> ''
  字符串里嵌占位符： '前缀-${A}-后缀' -> '前缀-a-value-后缀'
  边界①：EMPTY 存在且为 ''，没有走 fallback
  空串 base_url 也能过必填校验： ''
  边界② 嵌套默认 ${A:-${B}}（A 有值） -> 'a-value}'
  边界② 嵌套默认 ${A:-${B}}（A 缺失） -> 'b-value'
  边界③ 6 层纯结构（无占位符） -> 变量展开超过 5 层，疑似循环引用
```

三个边界逐条说：

**① 默认值不是「空值兜底」。** `one()` 判断的是 `name in env`（`config.py:89`），不是值的真假。实测 `EMPTY=""` 时 `${EMPTY:-fallback}` 得到 `''`；`require_keys` 又只查键在不在（`config.py:214-217`），于是空串 `base_url` 一路通过校验（实测输出 `''`），执行器拼出来的就是空地址。要兜空串，先把环境变量归一化（`os.environ.get("API_BASE") or 默认值`）再传进 `expand`。

**② 嵌套默认值只在外层缺失时碰巧可用。** 默认值分段遇到第一个 `}` 就收尾（`config.py:27`）：`${A:-${B}}` 在 A 有值时实测得到 `'a-value}'`，多一个右括号；A 缺失时替换结果是 `${B}`，靠 `config.py:96-98` 的二次展开才拿到 `b-value`。跨变量默认值不要写成嵌套，拆成两个字段，或者让环境变量自己带完整值。

**③ 深度上限把结构层也数进去了。** docstring 说 `_depth` 只数占位符层数、普通嵌套不计（`config.py:80-81`），实现里 dict/list 的每个子节点却都 `_depth + 1`（`config.py:99-103`）。实测一个 6 层、没有任何占位符的 dict 直接抛「变量展开超过 5 层，疑似循环引用」。配置层级超过 5 层时先拍平，别按 docstring 赌。

缺失且没有默认值时，错误消息同时给出两种写法（`config.py:93`，实测）：

```text
环境变量未设置：NOPE_NOT_SET（写法 ${NOPE_NOT_SET} 或 ${NOPE_NOT_SET:-默认值}）
```

### 2.3 为什么是 common 先、envs 后

`build_config` 与 `for_env` 走同一条链（`config.py:240-242`、`config.py:179-181`）：

1. `deep_merge(common, envs.<name>)`：common 是底座，环境段是增量。
2. `expand(merged, env_map)`：合并完再展开。
3. `require_keys(..., ("base_url",))`：在合并 + 展开后的结果上查必填。

顺序反了会出两种错：先校验再展开，`base_url: ${API_BASE}` 在「键存在」这一层是合法的，校验等于放过；先展开再合并，则会对「马上要被环境段覆盖的 common 值」也做展开，本地只配一套变量时白炸一次。

实测（演示 2）：

```text
  deep_merge(common, staging) -> {"headers": {"X-Client": "platform-kit", "X-Trace": "off"}, "timeout_ms": 3000, "variables": {"page_size": 50, "retries": [1, 2]}}
  同名键 X-Trace： off | 未写的 X-Client： platform-kit
  page_size： 50 | retries 原样： [1, 2]
  列表覆盖后 retries -> [9] （不是 [1, 2, 9]）
  common 提供 base_url -> https://common.example.com
  环境段覆盖 base_url -> https://staging.example.com
```

三条规则：

- **字典递归**（`config.py:67`）：环境段只写 `X-Trace: off`，common 的 `X-Client` 保留。
- **列表整体替换**（`config.py:69-70`）：`retries: [9]` 得到 `[9]`，不是 `[1, 2, 9]`；想追加只能写全量。
- **标量同理**：`page_size: 50` 直接盖掉 20，不做类型协商。

`base_url` 也可以只写在 common，环境段不写就继承（实测 `https://common.example.com`）；环境段写了就覆盖。因为必填校验发生在 `deep_merge` 之后，位置在链条末端。

### 2.4 `mask()` 的边界与「为什么按键名」

清单 `SECRET_HINTS` 是 10 个英文词（`config.py:28-39`），匹配方式是小写化后的**子串包含**（`config.py:109-111`），不是相等匹配。实测：

```text
  命中 SECRET_HINTS： password, db_password, API_KEY, access_token, token_count, tokenizer, secretary, authorization, cookie, credential, private_key
  未命中： monkey, base_url, username, db_host, pwd, pass, auth
```

后果一：**误伤**。`token_count`、`tokenizer` 含 `token`，`secretary` 含 `secret`，都会被整值打码；一个计数或分词器名字被打成 `***`，排障时看不出原值。

后果二：**漏检**。`pwd`、`pass`、`auth` 都不含清单里的词，原样输出（实测在未命中一行里）。清单靠人维护，新写法没人登记就漏。

长度规则（`config.py:114-119`）：长度 < 6 全遮成 `***`；≥ 6 保留前 2 后 2。实测：

```text
  mask('') -> '***'
  mask('abc') -> '***'
  mask('12345') -> '***'
  mask('123456') -> '12**56'
  mask('tok-local-123456') -> 'to************56'
```

`mask()` 返回的永远是 `str`：数字密钥也会被转成字符串，快照里原本的 int 类型会跟着变。

嵌套规则（`config.py:122-128`）：只有「键名敏感 **且** 值是标量」的叶子才打码（`:124` 的 `not isinstance(v, (dict, list))`）；值是 dict/list 时改为递归。实测：

```text
  脱敏后整棵树 -> {"base_url": "https://api.example.com", "credentials": {"api_key": "sk**********56", "user": "qa"}, "headers": {"Authorization": "Be*******************56"}, "items": [{"password": "p@****rd"}, "plain"], "token": {"note": "密钥名下面挂了对象", "value": "abcdef123456"}}
  token 对象里的 value 仍是明文： True
  credentials.user 仍是明文： True
```

`token` 键下面挂的 `value`、`note` 都不是敏感键名，原样保留；`credentials` 同理，`user` 是明文、`api_key` 才被打码。结论：密钥必须是叶子字符串，`token: {value: ...}` 这种结构等于没脱敏。

为什么按键名而不是按值（`config.py:109-111`）：按值要先把所有密钥收集起来做替换，新增字段没人登记就漏，值恰好等于密钥的普通字段还会被误伤；按键名是一张可审计的清单，评审能逐条看。代价就是上面的误伤与漏检，所以 `mask()` 只能当兜底，主防线仍是「yaml 里只写占位符」。

## 3. 设计取舍

1. **选加载即展开，否决「用的时候再展开」。** 惰性展开会让每个取配置的地方各写一遍正则，漏一处就出现「有的字段展开了、有的还是占位符」；`build_config` 出口只给终值（`config.py:6-10`、`config.py:220-259`）。
2. **选缺失即抛错，否决空串兜底。** 空 token 发出去的请求得到 401，排查时会被当成权限问题；错误必须在加载配置时炸，而不是在业务请求里炸（`config.py:5-6`、`config.py:87-93`）。
3. **选按键名脱敏，否决按值匹配。** 按值匹配会误伤恰好等于密钥的普通字段，而且新增一个敏感字段时没人登记就漏；按键名是一张可审计的清单（`config.py:109-128`）。
4. **选 mtime 探测 + 手动 reload，否决自动热更新。** 自动生效会让读者以为「改配置随时可用」，掩盖了进程内已缓存的旧值；本章只提供 `changed()` 与 `reload()` 两个落点（`config.py:274-279`）。

这四条的共同取向是：**错误尽量早、值尽量唯一、输出尽量安全**。代价是本地开发要显式给变量，换来的是线上不会带着空密钥跑。

## 4. 契约

| 函数 / 方法 | 参数 | 返回 | 抛什么 |
| --- | --- | --- | --- |
| `load_yaml(path)` | yaml 路径 | `dict` | 文件不存在、语法错、顶层非映射都抛 `ConfigError` |
| `deep_merge(base, override)` | 两个映射 | 新 `dict` | 无；字典递归，其它类型整体替换 |
| `expand(value, env=None)` | 任意结构、环境映射 | 同结构的新对象 | 变量缺失、展开超 5 层抛 `ConfigError` |
| `is_secret_key(key)` | 键名 | `bool` | 无 |
| `mask(value)` | 任意值 | `str` | 无 |
| `mask_tree(node)` | dict/list | 同结构，敏感键的值被替换 | 无 |
| `require_keys(data, keys, where)` | 映射、必填键元组、位置描述 | `None` | 缺键抛 `ConfigError` |
| `build_config(raw, env=None, source="")` | 已合并的 dict | `Config` | 缺 `default_env`/`envs`、`default_env` 不在 `envs`、环境缺 `base_url` |
| `load_config(path, env=None)` | yaml 路径 | `Config` | 同 `load_yaml` + `build_config` |
| `Config.for_env(name=None)` | 环境名 | `EnvConfig` | 环境不存在抛 `ConfigError`，消息列出可用环境 |
| `Config.fingerprint()` | 无 | 12 位十六进制 | 无 |
| `Config.masked()` | 无 | 脱敏后的快照 dict | 无 |
| `ConfigManager(path, env=None)` | 路径 | 管理器 | 首次加载失败抛 `ConfigError` |
| `changed()` / `reload()` | 无 | `bool` / 新 `Config` | 文件被删时 `FileNotFoundError` |
| `save_snapshot(store, config, project_id=None, env_name=None)` | 连接、配置 | `cfg-<指纹>` | `sqlite3.Error` |

最小用法：

```yaml
default_env: local
common:
  headers:
    X-Client: platform-kit
envs:
  local:
    base_url: ${API_BASE:-http://127.0.0.1:8765}
    headers:
      Authorization: Bearer ${API_TOKEN:-tok-local-123456}
  prod:
    base_url: https://api.example.com
```

```python
conf = cfg.load_config("config.yaml")          # 合并 + 展开 + 校验
local = conf.for_env("local")                  # 取单个环境
print(local.base_url, local.headers["X-Client"])
cfg.save_snapshot(store, conf, project_id="p1", env_name="local")
```

热更新不自动，调用方自己决定何时换对象：

```python
mgr = cfg.ConfigManager("config.yaml")
if mgr.changed():
    conf = mgr.reload()      # 新 Config，旧对象不会被原地修改
```

`build_config` 对每个环境做三件事：`deep_merge(common, body)` → `expand(...)` → `require_keys(("base_url",))`，顺序不能换；先校验后展开的话，`${API_BASE}` 会被当成缺失的必填项（`config.py:240-242`）。`base_url` 末尾的 `/` 会被 `rstrip("/")` 去掉，避免执行器拼出 `//orders`（`config.py:246`）。

## 5. 常见坑

- **NEVER** 在 yaml 里写真实密钥再提交 —— 因为快照脱敏只保护 `config_snapshots`，源文件仍会进 git 历史，删不掉（`config.py:296-309`）。
- **NEVER** 让 `${VAR}` 缺失时回退空串 —— 因为 401 会被误判成权限问题，真正的错因离现场太远（`config.py:87-93`）。
- **NEVER** 把超过 5 层的嵌套结构直接交给 `expand` —— 因为 `_depth` 同时数结构层，实测 6 层且没有任何变量也会抛「变量展开超过 5 层」（`config.py:77-103`）。
- **NEVER** 用含 `token` 的普通字段名 —— 因为 `is_secret_key` 是子串匹配，`token_count`、`tokenizer` 也会被打成 `***`（`config.py:109-111`）。
- **NEVER** 同时写 `common:` 和 `defaults:` 并指望都生效 —— 因为 `load_config` 只在没有 `common` 时把 `defaults` 改名，两者并存时 `defaults` 被静默忽略（`config.py:262-268`）。
- **NEVER** 把 `Config` 当深度不可变对象缓存 —— `@dataclass(frozen=True)` 只拦 `Config` 自己的字段赋值，`EnvConfig` 没冻结，`variables` / `headers` 两个 dict 更是可变的，持有者改内容不会报错（`config.py:150`、`config.py:134-139`）。
- **NEVER** 在默认值里再嵌占位符 —— `${A:-${B}}` 在 A 有值时实测得到 `a-value}`，多出一个右括号；跨变量默认值要么拆成两个字段，要么由调用方先算出值（`config.py:27`）。
- **NEVER** 把密钥放进对象里 —— `mask_tree` 只对「敏感键名 + 标量值」打码，`token: {value: ...}` 的 `value` 会原样进快照（`config.py:124`）。

## 6. Skill 封装

- 技能名：`shenle-platform-kit`。
- 触发词：「配置读不到」「多环境怎么切换」「密钥怎么不进日志」「配置快照/线上复现」「改完配置要重启吗」。
- 技能片段：技能正文见 `.claude/skills/shenle-platform-kit/SKILL.md`。该文件当前不存在，正文应覆盖：先 `load_config` 再取 `for_env`，不许绕过 `build_config` 自己读 yaml；`${VAR}` 缺失时补环境变量而不是改代码；输出前统一走 `mask_tree`；排障先比对 `fingerprint()`。
- 关系：技能规定顺序（读 → 校验 → 展开 → 取环境 → 脱敏输出 → 落快照），代码是每一步的执行面（`load_config`、`Config.for_env`、`mask_tree`、`save_snapshot`）。技能里「排障先看指纹」对应 `config.py:205-208`，不是一句口号。

## 7. 本章实操

命令：

```powershell
cd E:\ailearning\shenle-ai-qa; .\.venv\Scripts\python.exe labs\_shared\platform_kit\_smoke_e2e.py
```

真实输出（只摘配置相关的 5 行，其余是资产与执行段）：

```text
[OK] 配置继承 common.headers: platform-kit
[OK] 配置展开 ${API_BASE:-…}: http://127.0.0.1:8765
[OK] 指纹: efdd0350163a
[OK] 快照 id: cfg-efdd0350163a
[OK] 快照已脱敏: True
```

这五行各自证明一件事：`common.headers` 被 `local` 继承到了；`${API_BASE:-http://127.0.0.1:8765}` 在变量缺失时取了默认值；同一份内容算出同一个 12 位指纹；快照 id 直接由指纹拼成，重复保存是 `INSERT OR REPLACE`；`tok-local-123456` 没有出现在 `data_json` 里。

本章自己的测试是 `pytest labs/ch41-config -q` → `14 passed in 0.4s`（继承、覆盖、默认值、嵌套、脱敏、缺 base_url、懒展开、版本不匹配等）。

对应的 pytest 断言在 `test_e2e.py:77-101`：展开默认值、环境变量覆盖、`common` 继承、快照脱敏、缺 `base_url` 被拒，五条各自独立。

`_smoke_e2e.py:44-54` 里那份 `RAW_CONFIG` 只写了一个 `local` 环境，`prod` 是第二个环境时才需要 `prod` 段；`default_env` 写 `local`，所以不传 `env_name` 时快照的 `env` 列也是 `local`（`config.py:307`）。

### 7.1 同一份 yaml 在 staging / prod 下只该变什么

这是本章最该动手对一遍的题：一份 yaml 声明三个环境，跑出来到底哪几格在变。`labs/ch41-config/ch41_extras.py` 的第 4 段用的就是下面这份配置（`defaults` 提供公共值，`envs` 只写差异）：

```yaml
default_env: local
defaults:
  auth: "Bearer ${API_TOKEN}"
  headers:
    X-Client: platform-kit
  variables:
    page_size: 20
envs:
  local:
    base_url: http://127.0.0.1:8765
    db: sqlite:///local.db
  staging:
    base_url: https://staging.example.com
    db: postgres://staging/db
    variables:
      page_size: 50
  prod:
    base_url: https://api.example.com
    db: postgres://prod/db
    variables:
      page_size: 100
```

跑：

```powershell
cd E:\ailearning\shenle-ai-qa; .\.venv\Scripts\python.exe labs\ch41-config\ch41_extras.py
```

第 4 段的真实输出：

```text
== 4. 同一份 yaml 在三个环境下的取值 ==
  yaml 顶层键： ['default_env', 'defaults', 'envs'] | load_config 后 common： ['headers', 'variables']
  默认环境： local | 声明的环境： ['local', 'prod', 'staging']
  local    {"auth": "Be*********************00", "base_url": "http://127.0.0.1:8765", "db": "sqlite:///local.db", "page_size": 20}
  staging  {"auth": "Be*********************00", "base_url": "https://staging.example.com", "db": "postgres://staging/db", "page_size": 50}
  prod     {"auth": "Be*********************00", "base_url": "https://api.example.com", "db": "postgres://prod/db", "page_size": 100}
  staging 与 prod 有差异的列： ['base_url', 'db', 'page_size']
  设置 API_BASE 后 staging.base_url -> https://prod.example.com
  设置 API_BASE 后 prod.base_url    -> https://prod.example.com
  all_envs() 缺 API_TOKEN -> 环境变量未设置：API_TOKEN（写法 ${API_TOKEN} 或 ${API_TOKEN:-默认值}）
  指纹（默认 local）： af3c4cc4b1c5
  local 环境下 masked() 覆盖的环境： ['local']
  只改 prod -> 指纹是否变化： False
  把默认环境换成 prod -> 指纹： a599fc308f18 （与 local 不同）
  快照 env 列： staging | payload 里的环境： ['local']
  payload 里 local.base_url： http://127.0.0.1:8765
```

把 staging 和 prod 并排，只有三列该变：

| 字段 | staging | prod | 判断 |
| --- | --- | --- | --- |
| `base_url` | `https://staging.example.com` | `https://api.example.com` | 该变，被测系统不同 |
| `db` | `postgres://staging/db` | `postgres://prod/db` | 该变，库和主机都不同 |
| `variables.page_size` | `50` | `100` | 该变，压测容量不同 |
| `auth` | 同一行 `Be***…00` | 同一行 `Be***…00` | 脱敏后同形，**看不出**是否同一把密钥 |
| `headers.X-Client` | `platform-kit` | `platform-kit` | 不该变 |

三条结论，每条都能在输出里指到证据：

1. **该变的只有 `envs` 里写下的差异**，`defaults` 段（`auth`、`X-Client`）三个环境共用一份。`staging 与 prod 有差异的列` 只列出三个键，说明其余键都继承自 `defaults`。
2. **共用变量会让环境一起漂移**。`${API_BASE}` 三个环境都引用同一个变量，脚本设置它之后 `staging.base_url` 和 `prod.base_url` 同时变成 `https://prod.example.com`。想要环境隔离，就得让每个环境引用不同的变量名（`${STAGING_API_BASE}` / `${PROD_API_BASE}`），或者在 `envs` 里直接写字面量。这条不是理论：报错时你会看到 staging 的请求打到了 prod 网关。
3. **三个观察面各有盲区**。`fingerprint()` 只看 `default_env`，只改 `prod` 时指纹不变（`False`）；`mask()` 让 `auth` 在三个环境里同形，分不清 staging 是不是误用了 prod 的 token；`save_snapshot` 传 `env_name="staging"` 时只换 `env` 列，`payload` 仍是默认环境 `local` 的 masked 结果（`快照 env 列: staging | payload 里的环境: ['local']`）。

所以「同一份 yaml 只该变什么」的答案要分两层：**结构上**只该变 `envs` 里的值；**观测上**指纹、脱敏、快照都不能替你证明「这次跑的确实是 staging」。要证明，得在报告里同时记录 `env` 与未脱敏的 `base_url`（`base_url` 不是敏感键，脱敏后仍是明文）。

改这份 yaml 时按四条自查：

1. 新增环境只写差异键，别把 `defaults` 整段复制过去——复制会让下次改公共值时漏掉一个环境。
2. 环境私有值用独立变量名（`${STAGING_DB}` / `${PROD_DB}`），共用 `${API_BASE}` 的代价上面已经量过了。
3. `defaults` 里不放任何环境相关的地址或库名，它只该放「三环境完全一样」的东西。
4. 交付前跑 `all_envs()` 把每个环境都 build 一遍，缺 `${API_TOKEN}` 时它会第一个抛，比线上 401 早得多。

一个常见的反面写法是把 `auth` 直接写成字面量 `Bearer <真 token>`，再靠 `mask()` 遮住。这等于把密钥写进 yaml 和 git 历史，脱敏只保护输出、保护不了源文件；正确做法仍是 `auth: "Bearer ${API_TOKEN}"`，让环境变量做唯一来源。

顺带一句：本章的 pytest 覆盖的是单元行为（`labs/ch41-config/ch41_cases.py`，14 条），三环境并排的对照只在 extras 第 4 段里。所以那段的输出要能重复跑出同一份结果，不能靠人肉记。

这也是 extras 里每个断言都写成 `assert` 而不是「打印出来就算完」的原因：输出是给人看的，断言是给 CI 看的。

## 8. 自测问答

**Q1：为什么取不到环境变量要抛错，而不是给一个默认空串？**
A：空串会让请求带一个无效凭证出门，错误在服务端以 401 的形式出现，排查时第一反应是权限而不是配置；在 `expand` 里抛 `ConfigError` 能把错因固定在「哪个变量没设」（`config.py:87-93`）。

**Q2：「加载即展开」比「用的时候再展开」好在哪？**
A：展开只有一处实现，不会出现某个调用方忘了递归、列表里的占位符没替换；`Config` 交给下游的都是终值，执行器不需要认识 `${}` 语法（`config.py:6-10`、`config.py:95-103`）。

**Q3：脱敏为什么按键名而不是按值？**
A：按值匹配要把所有密钥值收集起来做字符串替换，新增字段没人登记就漏；还会把恰好等于密钥的普通字段误伤。按键名是一张清单，评审时能逐条看（`config.py:109-128`）。

**Q4：配置快照为什么存脱敏后的内容？**
A：复现问题需要的是「当时的结构与取值形状」，不是密钥原文；存原文等于把密钥复制进数据库和备份。`save_snapshot` 用 `config.masked()` 而不是 `snapshot()`（`config.py:296-309`）。

**Q5：`fingerprint()` 用来做什么？**
A：两件事：判断两份配置是否可比（报告里配置不同就不该直接比通过率），以及变更检测。它是对 `snapshot()` 的排序 JSON 做 sha256 取前 12 位，所以键顺序不同不影响结果（`config.py:205-208`）。

**Q6：变量存在、但值是空串，会走默认值吗？**
A：不会。`expand` 只判 `is None`，实测 `${EMPTY:-fallback}` 得到 `''`；而且空串 `base_url` 照样能过必填校验——`require_keys` 只查键在不在，不查值是否为空。所以「空串等同于没设」这条规则要自己判，别指望默认值兜底（`config.py:87-93`、`config.py:181`）。

**Q7：`${A:-${B}}` 这种嵌套默认值能写吗？**
A：别写。实测 A 有值时得到 `a-value}`，多一个右括号；A 缺失时才碰巧得到 `b-value`。默认值里再出现 `}` 会被占位符正则提前截断。跨变量默认值拆成两个字段，或者让调用方先算好值再传（`config.py:27`）。

**Q8：键名里带 `token` 就一定会被打码？**
A：不一定。`is_secret_key` 是 `SECRET_HINTS` 的子串匹配，命中的是那张表里的词。实测 `tokenizer`、`token_count`、`secretary` 会被误伤，而 `pwd`、`pass`、`auth` 不在表里，反而不打码。所以这份清单是**白名单**，不是「看起来像密钥」（`config.py:109-111`）。

**Q9：敏感键的值是对象时，还会脱敏吗？**
A：不会。`mask_tree` 命中键名后如果值是 dict，只加一条提示串，内容原样保留；实测 `token: {value: "abcdef123456"}` 输出后 `value` 仍是明文。要真脱敏，要么把键名改成 `token.value` 这种叶子路径，要么在写快照前自己拍平（`config.py:123-125`）。

**Q10：只改了 prod 的配置，为什么指纹没变？**
A：`fingerprint()` 对 `masked()` 的结果算哈希，而 `masked()` 只取 `default_env`（默认 `local`）。实测「只改 prod -> 指纹是否变化：False」，把默认环境换成 prod 才得到另一个指纹。所以变更检测要以环境为单位：按环境各存一份指纹，别拿全局指纹当「配置变了」的证据（`config.py:205-208`）。

## 9. 延伸知识

- `config.py:262-268` 的 `defaults` 兼容分支只做一次改名，不做合并；老配置想同时用两套写法，必须自己先合并再传 `build_config`。
- `test_e2e.py:87-89` 的 `test_config_headers_inherit_common` 证明的是「环境段没有 `headers` 时继承 `common`」；如果环境段也写了 `headers`，`deep_merge` 按键合并，同名键以环境段为准（`config.py:63-71`）。
- `config.py:284` 用 `st_mtime_ns` 而不是秒级 mtime，避免同一秒内改两次检测不到；但 `touch` 不改内容也会让 `changed()` 为真，所以它只能当「该重载了」的信号。
- `store.py:106-113` 的 `config_snapshots` 允许 `project_id` 为空，因为全局配置（比如报告模板）不属于任何项目；查询时要按 `env` + `fingerprint` 组合过滤，不要假设 `project_id` 一定有值。
- `config.py:232` 只对 `settings` 做 `expand`，既不 `require_keys` 也不合并默认值；执行器要超时/重试参数时得自己 `settings.get("timeout_ms", 5000)`，不能把「配置没写」当成「功能没开」。

## 10. 学生常问

**Q：为什么不用 pydantic-settings 或 dynaconf？**
A：本章目标是「零依赖可跑」，`config.py` 只用了标准库的 `os`/`json`/`hashlib`。换成 pydantic-settings 不会让语义更清楚，反而多一层隐式合并规则。

**Q：`common` + `envs` 覆盖，和「每环境一份完整 yaml」哪个好？**
A：多环境共用 80% 的字段时用覆盖；如果三个环境的配置差异超过一半，分文件更好读——两种都能用，关键是别混着用（半覆盖半复制最难排查）。

**Q：脱敏后的快照还能用来复现问题吗？**
A：能复现结构，不能复现密钥。所以 `save_snapshot` 存的是 `config.masked()`（`config.py:296-309`），密钥留空、其余原样；复现时用同一份快照 + 当前环境的密钥即可。

## 11. 面试题

**Q1：配置加载失败，你希望它在什么时候报错？**
A：启动时。缺 `base_url`、类型不对、`${VAR}` 展开为空，都应该在第一次请求前抛 `ConfigError`，并且消息里带「哪个环境、哪个键、哪个变量」。

**Q2：`${VAR:-default}` 这种默认值语法，坑在哪？**
A：坑在「变量存在但为空字符串」——`os.environ.get()` 拿到 `""` 与拿不到是两回事，前者不该用默认值。`expand()` 里要判断 `is None` 而不是 falsy（`config.py:77-103`）。

**Q3：配置要不要热更新？**
A：可以做「探测 + 手动重载」，不做自动应用。自动热更会让「这次跑用的哪份配置」无法回答，报告就失去意义。

**Q4：`fingerprint()` 解决什么问题？**
A：判断两次运行是不是同一份配置。报告里配置指纹不同就不该直接比通过率——这是 ch45 门槛计算的前置条件。

**Q5：密钥放在哪一层？**
A：只放环境变量，yaml 里写占位符。理由是 yaml 会进 git，环境变量不会；`mask()` 只是兜底，不是主防线。
