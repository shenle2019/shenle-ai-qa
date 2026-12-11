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
| `common` + `envs` | 公共段被每个环境继承，环境段覆盖同名键 | `config.py:63-71`、`config.py:193-208` |
| `${VAR}` 展开 | 读进内存时就替换成最终值，支持 `${VAR:-默认值}` | `config.py:27`、`config.py:77-99` |
| `ConfigError` | 配置/环境层错误，消息必须指到「哪个环境、哪个键、哪个变量」 | `config.py:43-44` |
| `EnvConfig` | 单个环境的 `base_url` / `variables` / `headers` | `config.py:130-143` |
| `Config` | 一份已展开、已校验的配置，可 `for_env` / `snapshot` / `masked` | `config.py:146-174` |
| 配置指纹 | 内容 hash 前 12 位，用于「同一份配置才可比」 | `config.py:168-171` |
| `mask()` | 保留前 2 后 2，中间星号；长度 < 6 直接全遮 | `config.py:110-115` |
| `SECRET_HINTS` | 敏感键名清单，子串匹配 | `config.py:28-39`、`config.py:105-107` |
| `save_snapshot()` | 把脱敏快照写进 `config_snapshots`，返回 `cfg-<指纹>` | `config.py:246-259` |
| `ConfigManager` | 按 `st_mtime_ns` 探测变更，`reload()` 换新对象 | `config.py:224-243` |

合并只发生一次：`common` 是底座，`envs.<name>` 是覆盖层，`deep_merge` 对字典递归、对列表和标量整体替换。所以环境段写 `headers: {Authorization: ...}` 不会把 `common.headers` 整个删掉，而是按键合并；写 `variables: {...}` 同理（`config.py:63-71`）。

## 3. 设计取舍

1. **选加载即展开，否决「用的时候再展开」。** 惰性展开会让每个取配置的地方各写一遍正则，漏一处就出现「有的字段展开了、有的还是占位符」；`build_config` 出口只给终值（`config.py:6-10`、`config.py:183-209`）。
2. **选缺失即抛错，否决空串兜底。** 空 token 发出去的请求得到 401，排查时会被当成权限问题；错误必须在加载配置时炸，而不是在业务请求里炸（`config.py:5-6`、`config.py:83-89`）。
3. **选按键名脱敏，否决按值匹配。** 按值匹配会误伤恰好等于密钥的普通字段，而且新增一个敏感字段时没人登记就漏；按键名是一张可审计的清单（`config.py:105-124`）。
4. **选 mtime 探测 + 手动 reload，否决自动热更新。** 自动生效会让读者以为「改配置随时可用」，掩盖了进程内已缓存的旧值；本章只提供 `changed()` 与 `reload()` 两个落点（`config.py:224-229`）。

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

`build_config` 对每个环境做三件事：`deep_merge(common, body)` → `expand(...)` → `require_keys(("base_url",))`，顺序不能换；先校验后展开的话，`${API_BASE}` 会被当成缺失的必填项（`config.py:196-208`）。`base_url` 末尾的 `/` 会被 `rstrip("/")` 去掉，避免执行器拼出 `//orders`（`config.py:205`）。

## 5. 常见坑

- **NEVER** 在 yaml 里写真实密钥再提交 —— 因为快照脱敏只保护 `config_snapshots`，源文件仍会进 git 历史，删不掉（`config.py:246-259`）。
- **NEVER** 让 `${VAR}` 缺失时回退空串 —— 因为 401 会被误判成权限问题，真正的错因离现场太远（`config.py:83-89`）。
- **NEVER** 把超过 5 层的嵌套结构直接交给 `expand` —— 因为 `_depth` 同时数结构层，实测 6 层且没有任何变量也会抛「变量展开超过 5 层」（`config.py:77-99`）。
- **NEVER** 用含 `token` 的普通字段名 —— 因为 `is_secret_key` 是子串匹配，`token_count`、`tokenizer` 也会被打成 `***`（`config.py:105-107`）。
- **NEVER** 同时写 `common:` 和 `defaults:` 并指望都生效 —— 因为 `load_config` 只在没有 `common` 时把 `defaults` 改名，两者并存时 `defaults` 被静默忽略（`config.py:212-218`）。
- **NEVER** 把 `Config` 当不可变对象跨线程共享 —— 因为 dataclass 没加 `frozen=True`，任何持有者都能改字段，docstring 里的「不可变」只是约定（`config.py:146-153`）。

## 6. Skill 封装

- 技能名：`shenle-platform-kit`。
- 触发词：「配置读不到」「多环境怎么切换」「密钥怎么不进日志」「配置快照/线上复现」「改完配置要重启吗」。
- 技能片段：技能正文见 `.claude/skills/shenle-platform-kit/SKILL.md`。该文件当前不存在，正文应覆盖：先 `load_config` 再取 `for_env`，不许绕过 `build_config` 自己读 yaml；`${VAR}` 缺失时补环境变量而不是改代码；输出前统一走 `mask_tree`；排障先比对 `fingerprint()`。
- 关系：技能规定顺序（读 → 校验 → 展开 → 取环境 → 脱敏输出 → 落快照），代码是每一步的执行面（`load_config`、`Config.for_env`、`mask_tree`、`save_snapshot`）。技能里「排障先看指纹」对应 `config.py:168-171`，不是一句口号。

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

`_smoke_e2e.py:44-54` 里那份 `RAW_CONFIG` 只写了一个 `local` 环境，`prod` 是第二个环境时才需要 `prod` 段；`default_env` 写 `local`，所以不传 `env_name` 时快照的 `env` 列也是 `local`（`config.py:257`）。

## 8. 自测问答

**Q1：为什么取不到环境变量要抛错，而不是给一个默认空串？**
A：空串会让请求带一个无效凭证出门，错误在服务端以 401 的形式出现，排查时第一反应是权限而不是配置；在 `expand` 里抛 `ConfigError` 能把错因固定在「哪个变量没设」（`config.py:83-89`）。

**Q2：「加载即展开」比「用的时候再展开」好在哪？**
A：展开只有一处实现，不会出现某个调用方忘了递归、列表里的占位符没替换；`Config` 交给下游的都是终值，执行器不需要认识 `${}` 语法（`config.py:6-10`、`config.py:91-99`）。

**Q3：脱敏为什么按键名而不是按值？**
A：按值匹配要把所有密钥值收集起来做字符串替换，新增字段没人登记就漏；还会把恰好等于密钥的普通字段误伤。按键名是一张清单，评审时能逐条看（`config.py:105-124`）。

**Q4：配置快照为什么存脱敏后的内容？**
A：复现问题需要的是「当时的结构与取值形状」，不是密钥原文；存原文等于把密钥复制进数据库和备份。`save_snapshot` 用 `config.masked()` 而不是 `snapshot()`（`config.py:246-259`）。

**Q5：`fingerprint()` 用来做什么？**
A：两件事：判断两份配置是否可比（报告里配置不同就不该直接比通过率），以及变更检测。它是对 `snapshot()` 的排序 JSON 做 sha256 取前 12 位，所以键顺序不同不影响结果（`config.py:168-171`）。

## 9. 延伸知识

- `config.py:216-218` 的 `defaults` 兼容分支只做一次改名，不做合并；老配置想同时用两套写法，必须自己先合并再传 `build_config`。
- `test_e2e.py:87-89` 的 `test_config_headers_inherit_common` 证明的是「环境段没有 `headers` 时继承 `common`」；如果环境段也写了 `headers`，`deep_merge` 按键合并，同名键以环境段为准（`config.py:63-71`）。
- `config.py:234` 用 `st_mtime_ns` 而不是秒级 mtime，避免同一秒内改两次检测不到；但 `touch` 不改内容也会让 `changed()` 为真，所以它只能当「该重载了」的信号。
- `store.py:106-113` 的 `config_snapshots` 允许 `project_id` 为空，因为全局配置（比如报告模板）不属于任何项目；查询时要按 `env` + `fingerprint` 组合过滤，不要假设 `project_id` 一定有值。
- `config.py:194` 只对 `settings` 做 `expand`，既不 `require_keys` 也不合并默认值；执行器要超时/重试参数时得自己 `settings.get("timeout_ms", 5000)`，不能把「配置没写」当成「功能没开」。

## 10. 学生常问

**Q：为什么不用 pydantic-settings 或 dynaconf？**
A：本章目标是「零依赖可跑」，`config.py` 只用了标准库的 `os`/`json`/`hashlib`。换成 pydantic-settings 不会让语义更清楚，反而多一层隐式合并规则。

**Q：`common` + `envs` 覆盖，和「每环境一份完整 yaml」哪个好？**
A：多环境共用 80% 的字段时用覆盖；如果三个环境的配置差异超过一半，分文件更好读——两种都能用，关键是别混着用（半覆盖半复制最难排查）。

**Q：脱敏后的快照还能用来复现问题吗？**
A：能复现结构，不能复现密钥。所以 `save_snapshot` 存的是 `config.masked()`（`config.py:246-259`），密钥留空、其余原样；复现时用同一份快照 + 当前环境的密钥即可。

## 11. 面试题

**Q1：配置加载失败，你希望它在什么时候报错？**
A：启动时。缺 `base_url`、类型不对、`${VAR}` 展开为空，都应该在第一次请求前抛 `ConfigError`，并且消息里带「哪个环境、哪个键、哪个变量」。

**Q2：`${VAR:-default}` 这种默认值语法，坑在哪？**
A：坑在「变量存在但为空字符串」——`os.environ.get()` 拿到 `""` 与拿不到是两回事，前者不该用默认值。`expand()` 里要判断 `is None` 而不是 falsy（`config.py:77-99`）。

**Q3：配置要不要热更新？**
A：可以做「探测 + 手动重载」，不做自动应用。自动热更会让「这次跑用的哪份配置」无法回答，报告就失去意义。

**Q4：`fingerprint()` 解决什么问题？**
A：判断两次运行是不是同一份配置。报告里配置指纹不同就不该直接比通过率——这是 ch45 门槛计算的前置条件。

**Q5：密钥放在哪一层？**
A：只放环境变量，yaml 里写占位符。理由是 yaml 会进 git，环境变量不会；`mask()` 只是兜底，不是主防线。
