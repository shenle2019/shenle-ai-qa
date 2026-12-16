# 第 39 章 · 性能平台收口

前七章是零件：指标、场景、脚本、分析、中间件、全链路、AI 辅助。这一章把它们拼成一台机器：一条命令、一份配置、一份报告、一个能进 CI 的退出码。

## 1. 交付标准

| 标准 | 怎么满足 |
| --- | --- |
| 不依赖特定环境 | `config.yaml` 的 `envs` 里写地址，命令行 `--env` 切换 |
| 不改代码就能调场景 | 场景、档位、门槛全在 `scenarios` 里 |
| 跑完有可读结论 | Markdown 报告（人看）+ 退出码（CI 看） |
| 退出码正确 | 0 全通过 / 1 有未达标 / 2 配置错误 |

四条标准里，前三条是「能跑」，第四条才是「能进流水线」。很多团队做到第三条就停了：报告很漂亮，命令也跑得通，但退出码永远是 0，CI 里等于没有门槛。

### 1.1 为什么阈值必须跟着场景走

先看最容易写错的一处：阈值放在哪。`ScenarioSpec` 把每个场景的 SLA 和场景绑在一起（`labs/ch39-perf-platform/perf_platform.py:21-27`）：

```python
@dataclass
class ScenarioSpec:
    name: str
    levels: list[int]
    duration_s: float = 1.0
    p95_limit_ms: float = 300.0
    error_limit: float = 0.01
```

默认值是 300ms / 1%，但 `config.yaml` 给两个场景写了不同的门槛（`labs/ch39-perf-platform/config.yaml:10-20`）：健康检查 200ms / 1%，列表查询 300ms / 0%。列表查询的 `error_limit: 0.0` 是零容忍，配置解析用的是 `item.get("error_limit", 0.01)`（`labs/ch39-perf-platform/perf_platform.py:155`），`0.0` 会被原样保留；如果写成 `item.get("error_limit") or 0.01`，零容忍就会在无声中变成 1%。

判定只有一行（`labs/ch39-perf-platform/perf_platform.py:42-43`）：

```python
    def passed(self, spec: ScenarioSpec) -> bool:
        return self.p95_ms <= spec.p95_limit_ms and self.error_rate <= spec.error_limit
```

注意两个比较都是 `<=`：正好等于上限算通过。这意味着 200.0ms 对 200ms 上限是通过，200.1ms 才失败。边界写错一个等号，CI 就会在「刚好压线」时给出完全相反的结论。

`ch39_extras.py` 的实验 1 把同一份 250ms 结果放进两个场景（脚本在 `labs/ch39-perf-platform/ch39_extras.py`）：

```text
健康检查   并发=2 P95=250.0ms 上限=200ms -> FAIL
列表查询   并发=4 P95=250.0ms 上限=300ms -> PASS
gate().failures = ['健康检查@2: p95=250.0ms 错误率=0.0']

边界值（passed 用的是 <=，不是 <）：
  p95= 200.0 err=0.0     limit=(200, 0.01) -> True
  p95= 200.1 err=0.0     limit=(200, 0.01) -> False
  p95= 100.0 err=0.01    limit=(200, 0.01) -> True
  p95= 100.0 err=0.0101  limit=(200, 0.01) -> False
```

判断标准：同一份 `Result` 在不同的 `spec` 下必须能给出不同结论。如果两行输出一样，说明阈值根本没被读进去，或者被一个全局常量覆盖了。这里 250ms 在 200 上限下失败、在 300 上限下通过，才证明「阈值跟着场景走」这件事真的成立。

反过来，为什么不能用一个全局常量？健康检查是入口，用户等 250ms 就会刷新；列表查询要扫表、拼装，300ms 是业务能接受的上限。把两者压成同一个数，要么误杀列表查询，要么放过健康检查。SLA 是业务属性，不是代码属性。

## 2. 分层

```
config.yaml → perf_platform.main → runner（真实压测或假 runner）
                        ↓
                   Report → gate → Markdown
```

- **配置**：环境、场景、阈值。校验放在最前面：缺 `default_env`、没有场景、场景名重复、场景缺 `levels`，都在起压之前报错退出。
- **门槛**：`gate()` 逐条比对 `p95_limit_ms` 与 `error_limit`，不达标的写进 `failures`。
- **报告**：只负责渲染，不做判断。

### 2.1 配置层：校验是流水线的第一道闸

配置层要先回答「这份配置能不能用」，再让任何 I/O 发生。`load_config()` 先读文件，再逐项校验（`labs/ch39-perf-platform/perf_platform.py:75-88`）：

```python
    if "default_env" not in raw:
        raise ConfigError("缺少 default_env")
    envs = raw.get("envs") or {}
    if not envs:
        raise ConfigError("至少要有一个环境")
    scenarios = raw.get("scenarios") or []
    if not scenarios:
        raise ConfigError("至少要有一个场景")
    names = [item.get("name") for item in scenarios]
    if len(names) != len(set(names)):
        raise ConfigError("场景名不能重复")
    for item in scenarios:
        if not item.get("levels"):
            raise ConfigError(f"场景 {item.get('name')} 缺少 levels")
```

读文件失败会被包成同一种异常（`labs/ch39-perf-platform/perf_platform.py:70-73`）：

```python
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"读不到配置文件：{path}") from exc
```

这样 `main()` 只需要捕获 `ConfigError` 一种异常，统一返回 2，不用区分「路径写错」「YAML 语法错」「字段缺失」。异常类型收敛，调用方才能写短。

校验必须发生在建连接、起压、造数之前，原因不是「快一点」，而是「错得准」。环境名写错时，如果先起压，你要等连接超时、线程池报错，日志里一堆 `Connection refused`，很容易被当成「服务挂了」而不是「参数写错了」。更糟的是写链路：如果 runner 已经开始造数据，配置错误会留下半批脏数据，清理成本远高于提前退出。

`main()` 的顺序把这件事钉死了（`labs/ch39-perf-platform/perf_platform.py:136-145`）：

```python
    try:
        raw = load_config(config_path)
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    env = env or raw["default_env"]
    if env not in raw["envs"]:
        print(f"配置错误：环境 {env} 不存在", file=sys.stderr)
        return 2
```

这里有一个容易忽略的分工：`load_config()` 只检查 `default_env` 这个键存在，不检查它的值是否真的在 `envs` 里；后者在 `labs/ch39-perf-platform/perf_platform.py:142-145` 做。所以「配置合法」和「环境可用」是两层校验，缺一层都会把错误拖到起压之后。

`labs/ch39-perf-platform/ch39_extras.py` 的实验 3 用计数 runner 验证了这一点：

```text
[2] 配置错误 -> code=2，stderr=配置错误：缺少 default_env
     runner 调用 0 次（压根没起压）
[2] 环境不存在 -> code=2，stderr=配置错误：环境 prod 不存在，runner 调用 0 次
```

判断标准：配置错误的路径上，runner 调用次数必须是 0。如果大于 0，说明校验被放到了循环里，或者异常被吞掉继续跑了。

### 2.2 门禁层：gate 只回答「过不过」

门禁层只做比对，不做展示；职责越窄，越容易被单测钉住。它只碰两个字段：`results` 进、`failures` 出（`labs/ch39-perf-platform/perf_platform.py:46-50`）：

```python
@dataclass
class Report:
    env: str
    results: list[Result] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
```

`gate()` 的全部逻辑只有六行（`labs/ch39-perf-platform/perf_platform.py:92-97`）：

```python
def gate(report: Report, specs: dict[str, ScenarioSpec]) -> Report:
    for result in report.results:
        spec = specs[result.name]
        if not result.passed(spec):
            report.failures.append(f"{result.name}@{result.concurrency}: p95={result.p95_ms}ms 错误率={result.error_rate}")
    return report
```

它不打印、不退出、不写文件，只往 `report.failures` 里追加字符串。这个设计让门槛可以被单测直接调用：构造一个 `Result("健康检查", 2, 10, 500, 0.0)`，传一个 200ms 的 spec，断言 `failures` 长度为 1 即可（`labs/ch39-perf-platform/test_perf_platform.py:46-51`）。如果 `gate()` 里塞了 `print` 或 `sys.exit`，测试就只能去抓标准输出，既慢又脆。

但「只收集」也带来一个真实缺陷：失败消息只有观测值，没有阈值。实验 2 把两种失败放在一起：

```text
两条都越：
  gate 写入: 下单@8: p95=520.0ms 错误率=0.012
  真实原因:
   - P95 520.0ms > 上限 200ms（超 320ms，2.60 倍）
   - 错误率 1.20% > 上限 1.00%（超 0.20 个百分点）

只有错误率越：
  gate 写入: 下单@8: p95=150.0ms 错误率=0.02
  真实原因:
   - 错误率 2.00% > 上限 1.00%（超 1.00 个百分点）
```

第二种情况最误导：P95 是 150ms，明明低于 200ms 上限，消息里仍然写着 `p95=150.0ms`。不熟悉实现的人会以为 P95 也超了。判断标准：**不要把 `failures` 的字符串当结构化数据解析**，要判断哪条不过，直接用 `result.passed(spec)` 或自己比较字段；字符串只给人看。真正要改，是在 `labs/ch39-perf-platform/perf_platform.py:96` 把上限一起写进去，而不是在报告层做正则。

另一个细节是 `Report.passed` 的钳位（`labs/ch39-perf-platform/perf_platform.py:56-60`）：

```python
    @property
    def passed(self) -> int:
        # failures 里既有「未达标的结果」也有「配置/执行器错误」，
        # 直接相减会出负数，钳到 0 更符合直觉
        return max(self.total - len(self.failures), 0)
```

`failures` 承担了两种语义：SLA 未达标、执行器/配置错误。前者对应一条 `Result`，后者可能一条 `Result` 都没有。所以「通过数 = 总数 - 失败数」只在没有执行器错误时成立；钳到 0 是防御，不是修复。真正干净的做法是把 `errors` 和 `failures` 分成两个列表，这一章先保留现状，让问题可见。

### 2.3 报告层：渲染与判断分离

`to_markdown()` 只做字符串拼接（`labs/ch39-perf-platform/perf_platform.py:100-108`）：

```python
def to_markdown(report: Report, env: str) -> str:
    lines = [f"# 性能测试报告（{env}）", "", f"- 场景数：{report.total}", f"- 通过：{report.passed}", f"- 失败：{len(report.failures)}", ""]
    lines.append("| 场景 | 并发 | TPS | P95(ms) | 错误率 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for item in report.results:
        lines.append(f"| {item.name} | {item.concurrency} | {item.tps} | {item.p95_ms} | {item.error_rate} |")
    if report.failures:
        lines += ["", "## 未达标", ""] + [f"- {item}" for item in report.failures]
    return "\n".join(lines) + "\n"
```

它不做判断，所以同一份 `Report` 可以渲染成 Markdown、JSON、JUnit XML，而门槛逻辑只有一份。实验 0 走完整条链路：配置 → 两条结果 → `gate()` → Markdown：

```text
# 性能测试报告（local）

- 场景数：2
- 通过：1
- 失败：1

| 场景 | 并发 | TPS | P95(ms) | 错误率 |
| --- | --- | --- | --- | --- |
| 健康检查 | 2 | 52.3 | 180.0 | 0.0 |
| 列表查询 | 4 | 88.1 | 420.0 | 0.02 |

## 未达标

- 列表查询@4: p95=420.0ms 错误率=0.02
```

两个细节值得盯住。第一，错误率在内部是小数，`0.02` 表示 2%，报告原样打印；人看的时候容易读成 0.02%。第二，表格里的 P95 是 420ms，但报告不会告诉你上限是 300ms——阈值在配置里，报告只呈现观测值。这两点决定了报告必须和配置一起归档，否则半年后没人能判断「420ms 那次到底算不算差」。

## 3. 命令行

```bash
python labs/ch39-perf-platform/perf_platform.py
python labs/ch39-perf-platform/perf_platform.py --env staging --only 健康检查 --report out/report.md
```

实测（无真实 runner 时会把场景记为失败，这是预期行为，用来验证门槛链路）：

```text
# 性能测试报告（local）

- 场景数：0
- 通过：0
- 失败：2

| 场景 | 并发 | TPS | P95(ms) | 错误率 |
| --- | --- | --- | --- | --- |

## 未达标

- 健康检查: 没有可用的执行器
- 列表查询: 没有可用的执行器
```

接上真实 runner 后，`--only` 可以只跑一个场景；`--report` 落盘 Markdown 并打印到终端。

在 Windows 上把输出重定向到管道或文件时，中文可能显示成乱码（中文 Windows 的默认编码是 GBK，脚本输出 UTF-8）。验收命令里加 `$env:PYTHONIOENCODING="utf-8"` 即可；这不是平台的问题，是终端编码的问题。写文件不受影响，`Path.write_text(..., encoding="utf-8")` 已经固定了编码（`labs/ch39-perf-platform/perf_platform.py:170`）。

### 3.1 `--only` 的静默通过

`--only` 是子串匹配（`labs/ch39-perf-platform/perf_platform.py:158-159`）：

```python
        if only and only not in spec.name:
            continue
```

它发生在 runner 调用之前，所以没命中的场景会被直接跳过。问题在于：如果所有场景都没命中，`report.results` 为空，`report.failures` 也为空，`report.ok` 为真，退出码就是 0。实验 5 用一个拼错的 `--only` 验证：

```text
runner 调用： 0 退出码： 0
报告计数： ['- 场景数：0', '- 失败：0']
结论：没有命中任何场景时，gate 空转，CI 会误判为通过。
```

这是本章最危险的一个坑：它不会报错，也不会留下红色日志，只会让 CI 显示绿色。判断标准：`--only` 至少要断言「命中数 > 0」；没命中应返回 2（参数错误），而不是 0。当前实现没有这个断言，用的时候要么别在 CI 里传 `--only`，要么在流水线里额外检查报告的场景数。

### 3.2 `--report` 的落盘行为

`--report` 会先建父目录再写文件（`labs/ch39-perf-platform/perf_platform.py:168-170`）：

```python
    if report_path:
        Path(report_path).parent.mkdir(parents=True, exist_ok=True)
        Path(report_path).write_text(markdown, encoding="utf-8")
```

实验 6 传了一个三层不存在的目录：

```text
退出码： 0
文件存在： True 行数： 9
首行： # 性能测试报告（local）
```

所以 CI 里不用先 `mkdir -p`。另外，仓库的 `.gitignore:35` 已经把 `labs/**/out/` 忽略掉，报告是构建产物，不该进版本库；要留档就上传到 CI 的 artifact，而不是提交。

### 3.3 退出码的真实来源

三个退出码不是三处独立逻辑，而是集中在 `main()` 的返回语句（`labs/ch39-perf-platform/perf_platform.py:172`）：

```python
    return 0 if report.ok else 1
```

加上两处提前返回（环境/配置 2）和未知参数（2），完整语义是：

| 退出码 | 触发点 | 含义 | CI 该怎么处理 |
| --- | --- | --- | --- |
| 0 | `report.ok` 为真 | 跑了，且全部达标 | 放行 |
| 1 | `report.ok` 为假 | 跑了，但有结果未达标（或没有执行器） | 失败，附报告 |
| 2 | 配置错误、环境不存在、未知参数 | 根本没跑起来 | 失败，修参数/配置 |

实验 3 把三条路径都跑了一遍：

```text
[0] 全部通过 -> code=0，报告首行=# 性能测试报告（local）
     runner 调用 1 次
[1] 有结果未达标 -> code=1，未达标行=['- 慢@1: p95=900.0ms 错误率=0.0']
     runner 调用 1 次（失败也跑完了）
[2] 配置错误 -> code=2，stderr=配置错误：缺少 default_env
     runner 调用 0 次（压根没起压）
[2] 环境不存在 -> code=2，stderr=配置错误：环境 prod 不存在，runner 调用 0 次
```

判断标准：1 和 2 必须能区分「测试没过」和「测试没跑」。两者都让 CI 红，但处理人不同：1 找开发看性能，2 找执行者看配置。如果把配置错误也返回 1，值班的人会先去翻报告，翻到最后发现根本没有结果，白花时间。

## 4. 本章实操

`labs/ch39-perf-platform/`：`perf_platform.py`（`ConfigError` / `ScenarioSpec` / `Result` / `Report` / `load_config` / `gate` / `to_markdown` / `main`）、`config.yaml`、`test_perf_platform.py`（11 条）、`ch39_extras.py`（8 个实验）。

```bash
python labs/ch39-perf-platform/perf_platform.py --report labs/ch39-perf-platform/out/report.md
python labs/ch39-perf-platform/ch39_extras.py
python -m pytest labs/ch39-perf-platform -q
```

11 条测试用假 runner 覆盖：配置校验 4 条（正常、重名、缺场景、文件不存在）、阈值判定 1 条、门槛收集 1 条、报告渲染 1 条、三种退出码 3 条、`passed` 钳位 1 条。本机一次运行：

```text
...........                                                              [100%]
11 passed in 0.22s
```

`labs/ch39-perf-platform/test_perf_platform.py` 不依赖网络、不依赖真实 runner；除 `test_load_config_ok` 读仓库自带的 `config.yaml`，其余配置都写在 `tmp_path`，所以能进任意 CI。

### 4.1 八个实验各自验证什么

`labs/ch39-perf-platform/ch39_extras.py` 自身只用标准库；配置解析复用本章的 `load_config`（其内部依赖 PyYAML），配置全写在临时目录，不会碰 `config.yaml`。

| 实验 | 验证点 | 关键结论 |
| --- | --- | --- |
| 0 | 配置 + 结果 → gate → Markdown | 报告能同时给出通过/失败与未达标原因 |
| 1 | 同一结果、两个场景 | 阈值必须跟场景走，边界用 `<=` |
| 2 | gate 的失败消息 | 消息只有观测值，没有上限，不能当结构化数据 |
| 3 | 0/1/2 退出码 | 2 表示没跑起来，runner 调用次数为 0 |
| 4 | `levels: [2, 4]` | runner 被调两次，但档位没传进去 |
| 5 | `--only` 拼错 | 0 个结果也可能退出 0，CI 假通过 |
| 6 | `--report` 深目录 | 父目录自动创建，报告不进版本库 |
| 7 | 无 runner | 失败数可以大于场景数 |

### 4.2 实验 4：`levels` 的断点

`config.yaml` 给健康检查写了 `levels: [2, 4]`，直觉上应该跑 2 并发和 4 并发两档。实际循环是（`labs/ch39-perf-platform/perf_platform.py:163-164`）：

```python
        for level in spec.levels:
            report.results.append(runner(spec))
```

`level` 被迭代出来，但没有传给 `runner`。实验 4 用一个只会返回 `spec.levels[0]` 的 runner 放大这个现象：

```text
runner 收到几次 spec： 2 [(2, 4), (2, 4)]
报告数据行：
   | 档位 | 2 | 80.0 | 60.0 | 0.0 |
   | 档位 | 2 | 80.0 | 60.0 | 0.0 |
结论：调了 2 次，但两次拿到的是同一个 spec；Result 里的并发全是 2，档位 4 没出现。
退出码： 0
```

这不是「少跑一档」这么简单：报告里会出现两行一模一样的数据，读者以为压了 2 和 4，实际上只是把同一档跑了两遍。判断标准：看报告「并发」列是否出现了配置里的每个档位；如果没有，先查 runner 的签名，而不是压测引擎。

要修，得把接口改成 `runner(spec, level)`，并让 `Result.concurrency` 直接取 `level`。这是签名变更，测试里的假 runner 也要跟着改，所以这一章没有动它——先把断点写进文档，比悄悄改坏调用方好。

### 4.3 实验 7：失败数为什么能大于场景数

没有 runner 时，`main()` 对每个场景记一条执行器错误（`labs/ch39-perf-platform/perf_platform.py:160-162`）：

```python
        if runner is None:
            report.failures.append(f"{spec.name}: 没有可用的执行器")
            continue
```

于是出现 `场景数: 0`、`失败: 2` 的组合。实验 7 用仓库里的 `config.yaml` 复现：

```text
退出码： 1
报告计数： ['- 场景数：0', '- 通过：0', '- 失败：2']
配置里的场景数： 2 -> 每个场景各记一条执行器错误
```

`Report.total` 数的是 `results`，`Report.passed` 用 `max(total - len(failures), 0)` 钳位，所以通过数不会变成负数（`labs/ch39-perf-platform/test_perf_platform.py:83-88` 专门测了这一点）。判断标准：看到「失败数 > 场景数」，不要先怀疑报告算错，先看 `failures` 里是不是执行器错误。这也说明 `failures` 这个字段混了两种东西，后续要么拆字段，要么在报告里分两节。

## 5. 常见坑

1. **门槛写死在一个全局常量里**：不同场景的 SLA 不同，阈值必须跟着场景走（`labs/ch39-perf-platform/perf_platform.py:21-27` 的 `ScenarioSpec` 就是为此存在的）。
2. **配置校验放在起压之后**：环境名写错要等十秒建连接才报错，浪费时间且容易误判为性能问题；更糟的是可能已经造了半批数据（`labs/ch39-perf-platform/perf_platform.py:136-145`）。
3. **退出码永远 0**：CI 里等于没有门槛，报告再漂亮也没人看（返回值只有 `labs/ch39-perf-platform/perf_platform.py:172` 一处）。
4. **报告只给平均值**：评审要看 P95 与错误率，平均值会掩盖长尾（表格列在 `labs/ch39-perf-platform/perf_platform.py:102-105`，没有 avg 列是正确的）。
5. **runner 与平台耦合**：`main()` 通过参数接收 runner，才能在测试里用假实现，也才能换压测引擎（`labs/ch39-perf-platform/perf_platform.py:111`，测试用法见 `labs/ch39-perf-platform/test_perf_platform.py:66`）。
6. **拿 `Result.ok` 当门槛**：它只要求「零错误且 P95 非负」（`labs/ch39-perf-platform/perf_platform.py:38-40`），不读场景阈值；`Result("x", 1, 10, 50, 0.005).ok` 是 `False`，哪怕场景允许 1% 错误。门槛只用 `passed(spec)`。
7. **runner 返回了 specs 里没有的场景名**：`gate()` 直接 `specs[result.name]`（`labs/ch39-perf-platform/perf_platform.py:94`），会抛 `KeyError: '未知场景'`，而不是记一条失败。适配第三方 runner 时，名字必须和配置逐字一致。
8. **`levels` 没有传进 runner**：`for level in spec.levels` 只决定调用次数，`level` 本身被丢弃（`labs/ch39-perf-platform/perf_platform.py:163-164`），报告里的并发档位可能全是同一个值。

## 6. 自测

1. 为什么配置校验要在起压之前？
2. 退出码 0/1/2 分别代表什么？
3. 为什么 `main()` 要允许注入 runner？
4. 报告里必须有哪三样信息？
5. 场景阈值应该写在配置里还是代码里？
6. `Result.ok` 和 `Result.passed(spec)` 有什么区别？门槛该用哪个？
7. `gate()` 遇到一个不在 `specs` 里的结果名会发生什么？为什么不该让它发生？
8. 配置写 `levels: [2, 4]`，`main()` 真的会产生 2 和 4 两个并发档位吗？
9. 什么情况下「失败数」会大于「场景数」？`--only` 拼错时退出码为什么可能是 0？

## 附：自测答案

1. 配置错是「还没开始跑就能知道」的错误，先校验能避免每次压测白等一轮连接与预热，也让错误信息更准确；写链路还能避免造出半批脏数据。
2. 0 全部通过；1 有用例未达标（或没有执行器，跑完了但没结果）；2 配置或环境错误（没跑起来）。
3. 可测试性 + 可替换性：测试用假 runner 才能离线验证门槛与报告；生产可以换成本机 LoadGen 或外部压测引擎。
4. 环境标识、逐条结果（并发、TPS、P95、错误率）、未达标原因（越了哪个阈值）。
5. 配置里。同一套代码要给不同服务用不同 SLA，写死就意味着每次改代码。
6. `ok` 只看「零错误 + P95 非负」，是结果自身的属性；`passed(spec)` 才对照场景阈值。门槛必须用后者，前者会让允许 1% 错误的场景把 0.5% 错误判失败。
7. 抛 `KeyError`，整个进程中断，退出码既不是 0 也不是 1。runner 适配层返回的名字必须和配置一致；否则应该在进入 `gate()` 前校验并记成配置错误（退出码 2）。
8. 不会。`main()` 按 `levels` 的长度调用 runner，但没有把当前 `level` 传进去（`labs/ch39-perf-platform/perf_platform.py:163-164`）；除非 runner 自己读 `spec.levels` 并维护状态，否则每档拿到的是同一个 spec。
9. 没有 runner（或 runner 初始化失败）时，每个场景各记一条执行器错误，而 `results` 为空，于是 `场景数 0、失败 2`。`--only` 拼错时所有场景被跳过，`results` 和 `failures` 都为空，`report.ok` 为真，退出码是 0——这是假通过，不是真通过。

## 学生常问

Q：为什么还要自己写平台，直接用 JMeter/Locust 不行吗？

A：工具解决「压」，平台解决「统一口径 + 门槛 + 报告 + 归档」。这一章的代码量很小，价值在于把口径固定下来，CI 能稳定判断通过与否。

Q：报告为什么要 Markdown？

A：GitHub、Jenkins、飞书都能渲染，且能直接进 PR 评论；JUnit XML 留给 CI 消费，两者不冲突。

Q：多环境怎么管？

A：`envs` 里一段一个环境，`--env` 切换；密钥走环境变量，不写进 yaml。

Q：没有 runner 时为什么退出码是 1，而不是 2？

A：配置是合法的，平台也确实跑完了，只是没有执行器可用，所以算「跑了但没达标」，返回 1。2 留给「参数/配置错，根本没跑起来」。这个区分让值班的人知道该去修配置还是看性能。

## 面试题

Q：给你一套压测平台，你怎么验收它？

A：四件事。一、命令能在三行内跑起来（装依赖、改配置、运行）。二、失败信息能说人话（哪个场景、哪一档、越了哪个阈值）。三、报告能直接贴给别人（环境、逐条结果、结论）。四、退出码能被 CI 用。

Q：平台化的收益是什么？

A：口径统一（所有服务用同一套指标与门槛）、可回归（每次发版跑同一套场景）、可追责（报告留档，性能退化能被发现）。

Q：压测平台和监控平台怎么分工？

A：压测平台回答「能不能扛住预期压力」，监控回答「线上现在怎么样」。前者在发布前，后者在运行时；两者共享指标口径才有意义。

## 延伸知识

- `--only` 支持子串匹配就够日常用，复杂筛选可以加 `--tag`。
- 报告里给「与上次对比」比给绝对值更有价值，需要落一份历史结果。
- 门槛可以分级：warning 只提醒、error 卡 CI。
- 平台自身的日志要记录「本次用的配置快照」，否则复现不了。
- 真正交给别人前，把 `--help` 补上，比写十页文档有用。

### 还能往哪长（每条都能落到一行代码）

- **把上限写进失败消息**：`labs/ch39-perf-platform/perf_platform.py:96` 目前只写 `p95=520.0ms`，应改成 `p95=520.0/200ms`；否则实验 2 里「只有错误率越」的那条会让人误以为 P95 也超了。
- **把档位传进 runner**：`labs/ch39-perf-platform/perf_platform.py:163-164` 的 `runner(spec)` 改成 `runner(spec, level)`，并让 `Result.concurrency` 取 `level`；否则 `levels` 只是重复调用。
- **给 `--only` 加命中检查**：`labs/ch39-perf-platform/perf_platform.py:158-159` 之后统计 `matched`，为 0 时返回 2；否则拼错参数会静默通过（实验 5）。
- **落一份配置快照**：`labs/ch39-perf-platform/perf_platform.py:137` 拿到的 `raw` 与报告同目录写一份 JSON，半年后才说得清「那次 420ms 的上限是多少」。

---

> 性能压测实验室（Locust 实战）：[/perf-lab/](/perf-lab/)
