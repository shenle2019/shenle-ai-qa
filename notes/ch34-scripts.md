# 第 34 章 · 压测脚本与参数化

上一章的阶梯加压只压一个接口。真实业务是「登录 → 浏览 → 下单」混着来，而且每个虚拟用户用的账号、商品都不一样。这一章把「压什么」和「用什么数据压」拆开：脚本描述步骤与权重，数据集描述行，运行器负责让同一个用户始终拿到同一行。

## 1. 脚本 = 步骤 + 权重 + 思考时间

`labs/ch34-scripts/script.yaml` 就是脚本本体：

```yaml
name: 登录下单混合场景
users: 2
loops: 3
steps:
  - { name: 登录,   weight: 1, think_s: 0 }
  - { name: 查列表, weight: 3, think_s: 0.01 }
  - { name: 下单,   weight: 1, think_s: 0 }
```

- `weight` 决定比例。查列表权重 3，意味着每 5 次请求里大约 3 次是查列表——这比「所有接口等比例压」更接近真实流量。
- `think_s` 是用户停顿。没有停顿的压测等于把接口当 CPU 跑分，测出来的 TPS 是理论上限，不是业务吞吐。
- `users × loops` 是总请求基数，不是并发。并发由上一章的 `LoadGen` 控制，这一章先保证「请求组成」是对的。

### 1.1 为什么权重不能平均分配

把 `Script` 的采样部分单独摘出来（`labs/ch34-scripts/script_runner.py:89-102`）：

```python
@dataclass
class Script:
    name: str
    steps: list[Step]
    users: int = 1
    loops: int = 1
    seed: int = 20251120

    def pick_step(self, rng: random.Random) -> Step:
        weights = [s.weight for s in self.steps]
        return rng.choices(self.steps, weights=weights, k=1)[0]

    def summary(self) -> dict:
        return {"script": self.name, "users": self.users, "loops": self.loops, "steps": [s.name for s in self.steps]}
```

平均分配的问题是：登录、查列表、下单对服务端的成本完全不同。登录要查库、写 token，下单要扣库存、加锁，查列表只读缓存。等比例压，写接口会先到瓶颈，而报告里三个步骤的样本一样多，看不出「真实流量里下单只占两成」。

`rng.choices(..., weights=..., k=1)` 是**有放回**的独立抽样：每次都在 1:3:1 里抽，抽完不影响下一次。好处是实现短、分布无偏；代价是短期窗口不会精确等于比例，样本越小偏差越大。

`labs/ch34-scripts/ch34_extras.py` 的实验 1 用同一个 seed 抽 60 次和 10000 次：

```text
样本 60 次
  登录         11    18.33%    20.00%   -1.67pp
  查列表        41    68.33%    60.00%   +8.33pp
  下单          8    13.33%    20.00%   -6.67pp

样本 10000 次
  登录       2053    20.53%    20.00%   +0.53pp
  查列表      5982    59.82%    60.00%   -0.18pp
  下单       1965    19.65%    20.00%   -0.35pp
```

判断标准：看 1 万级样本的偏差（这次最大 0.53pp），别看一轮 2 用户 × 3 轮。60 次里查列表占 68.33%，不是权重写错，是抽样波动；要证明权重生效，把样本拉到几千次以上，再检查每个步骤的偏差是否收敛到 1pp 以内。

样本要多大，可以算：每次抽样是二项分布，标准误 `sqrt(p(1-p)/n)`。查列表 p=0.6，n=60 时标准误 6.3pp，所以 68.33% 只偏离 1.3 个标准误，完全正常；n=10000 时标准误 0.49pp。若要求偏差稳定在 1pp 内，`n ≈ 0.6 × 0.4 / 0.01² = 2400`。这就是「几千次」这个说法的来源，不是拍脑袋。

### 1.2 为什么思考时间要放在两次请求之间

`Step.run()` 只有十行，但 sleep 的位置决定 TPS 怎么算（`labs/ch34-scripts/script_runner.py:31-40`）：

```python
    def run(self, row: dict) -> tuple[int, float, bool]:
        """返回 (状态码, 耗时, 是否通过)。expect 给了就按它判，否则按 2xx/3xx 判。"""
        if self.call is None:
            raise ValueError(f"步骤 {self.name} 没有实现 call")
        payload = self.pick(row) if self.pick else row
        status, elapsed = self.call(payload)
        ok = self.expect(status) if self.expect else 200 <= status < 400
        if self.think_s > 0:
            time.sleep(self.think_s)
        return status, elapsed, ok
```

注意 `elapsed` 只包住 `self.call(payload)`，sleep 在计时之外。所以统计里的平均耗时是「服务端耗时」，不是「用户间隔」；TPS 却要把停顿算进去。

真实用户是闭环：发请求 → 看结果 → 想一下 → 再发。单用户的吞吐上限就是 `1 / (服务时间 + 思考时间)`。把 `think_s` 写成 0，测到的是 `1 / 服务时间`，那是接口上限，不是业务吞吐。

`ch34_extras.py` 的实验 3（5 用户 × 20 轮 = 100 次请求，服务 2ms，顺序跑，等价于一个用户连发）：

```text
无思考        ：100 请求 / 0.269s = 371.3 TPS
尾部 sleep    ：100 请求 / 1.296s = 77.1 TPS
两次请求之间  ：100 请求 / 1.241s = 80.6 TPS
单用户天花板  ：1000 / (2 + 10) = 83.3 TPS
尾部空转：每个用户的最后一次也睡，占该用户全部停顿的 1/20 = 5.0%；实测尾部版多花 0.055s（理论 0.050s）。
```

无思考实测 371.3 而不是理论 500，是因为 Python 循环和 sleep 本身有开销；有思考实测 77.1 略低于理论 83.3，同理。时间类数字每次跑会浮动几个百分点，比值和天花板稳定，比较的是数量级，不是小数点。

注意这里的「5 用户」只是请求量口径：循环是顺序跑的，所以 77.1 对应的是**一个用户**的闭环上限。真实压测里 N 个独立用户并行，总吞吐近似 `N × 1000 / (服务ms + 思考ms)`，直到共享资源打满——那是上一章拐点要回答的问题，不是这一章。

判断标准：有思考的 TPS 应该接近 `1000 / (服务ms + 思考ms)`。如果它仍然贴着无思考的值，先查 yaml 的 `think_s` 是否被读到（`load_script` 在 `labs/ch34-scripts/script_runner.py:111` 读这个字段），再查 sleep 是否真的执行。

还有一个位置问题：这段实现把 sleep 放在 `run()` 末尾，每个用户的最后一次请求也会睡。`loops=20` 时尾部空转占 `1/20 = 5%`；`loops=3` 时占 `1/3 = 33.3%`。循环次数越少，这个尾巴越不能忽略。真实 pacing 应该把停顿放在「两次请求之间」，最后一次不睡。

### 1.3 为什么「跑一轮看比例」不算验证

`demo_script.py` 用的是 2 用户 × 3 轮，一共 6 次抽样。`Script.pick_step` 每次独立抽（`labs/ch34-scripts/script_runner.py:97-99`），6 次里登录出现 0 次或 2 次都完全正常。用同一套真实 `Script` 跑 200 轮、每轮换一个 seed（`labs/ch34-scripts/ch34_extras.py:86-124`）：

```text
  步骤      期望次数   0 次     1 次     2 次    3 次+   占比中位
  登录          1.2   23.0%   37.0%   31.5%    8.5%    16.67%
  查列表         3.6    1.0%    3.5%   14.5%   81.0%    50.00%
  下单          1.2   26.5%   36.0%   30.5%    7.0%    16.67%
登录应有 1.2 次/轮：出现 0 次的轮数占 23.0%，出现 2 次及以上的占 40.0%。
```

这张表回答的是「一轮 6 抽能看出什么」：登录理论占比 20%，但 23% 的轮次里它一次都没出现，40% 的轮次里出现两次以上。所以 demo 跑出「登录 1 次、查列表 3 次、下单 2 次」既不能证明 1:3:1 生效，也不能证明它没生效——样本只有 6 个。

判断标准：要证明权重生效，看的是**大样本的偏差收敛**（实验 1 的 1 万次，最大偏差 0.53pp），以及**重复多轮的占比中位数**是否贴着理论值；单轮的比例只能用来检查「脚本有没有跑起来」，不能用来检查「权重对不对」。

这也解释了为什么 `Script` 要带 `seed`（`labs/ch34-scripts/script_runner.py:95`）：固定 seed 让「同一份脚本」可复现，但复现的是**抽样序列**，不是「比例精确」。要覆盖不同的抽样序列，就像实验 2 那样把 seed 往后挪，跑多轮统计分布。

### 1.4 为什么 yaml 只写结构，行为留在 Python

`load_script` 只认四个字段：`name`、`users`、`loops`、`steps`，每个 step 只读 `name`、`weight`、`think_s`（`labs/ch34-scripts/script_runner.py:105-116`）：

```python
def load_script(path: str | Path) -> Script:
    """从 yaml 读脚本定义；call/pick/expect 由调用方注入（yaml 里只写名字与参数）。"""
    import yaml

    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    steps = [
        Step(name=item["name"], weight=int(item.get("weight", 1)), think_s=float(item.get("think_s", 0)))
        for item in raw.get("steps", [])
    ]
    if not steps:
        raise ValueError("脚本里至少要有一个步骤")
    return Script(name=raw.get("name", "script"), steps=steps, users=int(raw.get("users", 1)), loops=int(raw.get("loops", 1)))
```

`call`、`pick`、`expect` 都是可调用对象，yaml 表达不了。硬要表达，就得在配置里写 Python 代码字符串再 `eval`——配置文件立刻变成可执行文件，谁改 yaml 谁就能在压测机上执行任意代码。这不是「不方便」，是安全边界。

真正的注入发生在 `labs/ch34-scripts/demo_script.py:48-51`：登录步骤的 `call` 是 POST `/api/login`，`expect` 是 `status in (200, 401)`；查列表压 `/api/health`；下单把 `row["sku"]` 塞进 body。同一份 `script.yaml` 换个环境，只改这四行 URL 和账号来源，权重与步骤不用动。

副作用是：忘了注入 `call`，要到第一次执行才报错——`Step.run` 在开头检查（`labs/ch34-scripts/script_runner.py:33-34`），抛「步骤 X 没有实现 call」。这是有意的 fail-fast：结构可以提前加载，行为必须由调用方给全。

判断标准：**会随环境变的（URL、账号、断言集合）放 Python；描述业务形状的（有哪几步、各占多少、停多久）放 yaml。** 两者的分界不是「哪个文件方便」，而是「谁改它」：业务同学改比例，开发改环境。

## 2. 数据集：同一个用户永远同一行

`DataSet.for_user(user)` 用 `user % len(rows)` 取行，而不是共享游标。原因很实际：

- 用例要稳定。如果第 3 轮才第一次下某个商品，失败日志里就说不清是「这个商品有问题」还是「第一次下单」。
- 参数化要可复现。同一个 `seed` + 同一份数据集，跑两次结果应当一模一样。

`DataSet.next()` 是另一种用法：单线程顺序跑时轮转取行，适合造数脚本。

### 2.1 为什么是取模，而不是共享游标

两个方法只差三行，语义完全不同（`labs/ch34-scripts/script_runner.py:52-59`）：

```python
    def next(self) -> dict:
        row = self.rows[self.cursor % len(self.rows)]
        self.cursor += 1
        return row

    def for_user(self, user: int) -> dict:
        """同一个 user 永远取同一行：用 user 取模，不共享游标。"""
        return self.rows[user % len(self.rows)]
```

`next()` 依赖可变游标：并发时两个线程可能同时读到 `cursor=3`，各拿一次第 4 行，然后各自加一——既重复又漏行；即使单线程，第二次跑也会从上次的位置继续，「同一个用户拿到哪一行」取决于之前跑过多少次。`for_user(user)` 是纯函数，输入只有 `user` 和行数，并发安全，也不受运行历史影响。

漏行可以算出来：两个线程同时读到 `cursor=5`，都取 `rows[5]`，然后各自写 `cursor=6`。第 5 行被用了两次，第 6 行一次都没被取到。线程越多、行越少，这种洞越密；而且在 GIL 下这不是「理论可能」——`self.rows[...]` 和 `self.cursor += 1` 是两条独立字节码，线程可以在中间被切走。

代价是重复变成**确定性**的：3 行数据、8 个用户时，用户 0/3/6 一定都拿 alice。这不是缺陷，反而是好事——冲突会稳定复现，而不是偶发。实验 4 的 90.62% 是算出来的，不是抖出来的。

判断标准：跨轮次、跨并发要稳定绑定的数据用 `for_user`；一次性造数、顺序消费用 `next`。两者混用最危险：先用 `next` 把游标推了几格，再用 `for_user` 就以为「用户 0 拿第一行」，其实没有——`for_user` 根本不看游标。

### 2.2 为什么唯一键要带用户维度

`for_user` 只保证「用户到行」的映射稳定，不保证「行里的业务键唯一」。`users.csv` 只有 3 行，用户数一涨，同一个 SKU 就会被多个用户下单。实验 4 用一个「SKU 已被占用就返回 409」的模型把冲突率算出来（`labs/ch34-scripts/ch34_extras.py:177-213`）：

```text
用户数  不同SKU  成功 200  冲突 409  冲突率  单SKU最多下单
     3        3         3         0   0.00%             1
     8        3         3         5  62.50%             3
    16        3         3        13  81.25%             6
    32        3         3        29  90.62%            11

唯一化后（32 行，SKU 里带用户号）：
    32       32        32         0   0.00%             1
```

8 个用户时冲突率已经 62.5%：每 5 个请求就有 3 个是 409。这种错误率不是系统不稳，是数据集不够。把行数补到 32、并且让 SKU 带用户号（`SKU-000-u0` …），冲突率归零，单 SKU 最多被下单 1 次。

判断标准：两条同时满足才算唯一化——**行数 ≥ 并发用户数**，且**唯一键包含用户维度**。只把 3 行复制成 32 行、SKU 不变，`for_user` 照样把同一个 SKU 发给 32 个用户，冲突率不会降。检查方法很直接：`len({dataset.for_user(u)["sku"] for u in range(users)}) == users`，不成立就是没唯一化。

## 3. 判定通过：expect 优先，其次看 2xx/3xx

`Step.run()` 返回 `(状态码, 耗时, 是否通过)`：

```python
ok = self.expect(status) if self.expect else 200 <= status < 400
```

`expect` 一定要显式写。登录用例里 401 是**预期结果**（密码错），不写 `expect` 就会被算成失败，错误率虚高。这一章的演示脚本给登录写了 `expect=lambda s: s in (200, 401)`。

### 3.1 为什么默认判定是 2xx/3xx，而不是 `status == 200`

默认分支只有一行（`labs/ch34-scripts/script_runner.py:37`）：

```python
        ok = self.expect(status) if self.expect else 200 <= status < 400
```

按「2xx/3xx 即成功」有两层考虑：

- 创建接口返回 201、异步任务返回 202、删除返回 204，都是成功。写成 `== 200` 会把它们全判失败，错误率凭空涨上去。
- 3xx 在 `requests` 默认跟随重定向后通常已经变成 200，但 304（缓存未修改）不会被跟随；把 304 判失败，测的是「缓存命中」，不是「接口坏了」。

反过来，默认判定也会放过「业务上其实失败」的响应：下单接口返回 200 但 body 里 `code=50001`（库存不足），只看状态码就是通过。这类接口必须用 `expect` 收紧，或者让 `call` 把业务码翻译成 HTTP 状态。

判断标准：状态码语义由接口契约决定，不由「大多数接口是 200」决定。写脚本时给每个步骤过一遍：这个接口的成功集合是什么？失败里哪些是预期内的（401、409、429）？两者都写进 `expect`，默认分支只当兜底。

预期失败不止登录这一处：库存不足的 409、参数校验的 422、专门验证限流时的 429，都可能是这一步「应该发生」的结果。写进集合，而不是给每个开特例：

```python
step.expect = lambda status: status in (200, 201, 409, 422)
```

这个集合本身也是文档：看 `expect` 就知道这一步允许失败成什么样。集合越大，越要在报告里说明「哪些 4xx 是业务预期」，否则读报告的人会把它们当成故障。

### 3.2 为什么异常也要进分母

`run_script` 的循环把异常也记成一次失败样本（`labs/ch34-scripts/script_runner.py:127-139`）：

```python
    rng = random.Random(script.seed)
    stats: dict[str, StepStats] = {s.name: StepStats(s.name) for s in script.steps}
    for user in range(script.users):
        row = dataset.for_user(user)
        for _ in range(script.loops):
            step = script.pick_step(rng)
            bucket = stats[step.name]
            try:
                _status, elapsed, ok = step.run(row)
                bucket.add(elapsed, ok)
            except Exception:
                bucket.add(0.0, False)
            if observer:
                observer(bucket)
    return stats
```

连接被拒、超时、DNS 失败时，`step.call` 会抛异常。如果让异常直接冒出去，这次请求就从统计里消失了：100 次里 20 次超时，剩下 80 次全成功，错误率算出来是 0——最严重的故障反而最「干净」。记成 `(0.0, False)` 保证分母不变，同时 `errors` 加一。

代价是 `avg_ms` 会被 0ms 样本拉低。所以看统计要两个数一起看：`errors` 和 `avg_ms`。某个步骤失败数上升、平均耗时反而下降，几乎可以确定是异常或快速失败（4xx/5xx 比正常响应快），不是性能变好。

判断标准：错误率 = `errors / count`，分母是**发起过的请求数**，不是「拿到响应的请求数」。这条口径要和报告、监控对齐，否则压测错误率和线上错误率永远对不上。

场景级汇总也要按请求数加权，不能把各步骤的 `avg_ms` 直接平均：

```text
场景错误率 = Σ errors / Σ count
场景平均耗时 = Σ (count × avg_ms) / Σ count
```

`StepStats` 只提供单步骤的 `count` / `avg_ms` / `max_ms` / `errors`（`labs/ch34-scripts/script_runner.py:73-86`），上面两个式子要自己算。查列表占比 60%、耗时 1.5ms，登录占比 20%、耗时 4ms，直接平均得到 2.83ms，按请求加权是 2.30ms——差异不大，但步骤耗时差得越多错得越离谱。

## 4. 本章实操

`labs/ch34-scripts/`：`script_runner.py`（`Step` / `Script` / `DataSet` / `StepStats` / `load_script` / `run_script` / `load_rows`）、`script.yaml`、`users.csv`、`demo_script.py`、`test_script_runner.py`（10 条）。

```bash
python labs/ch34-scripts/demo_script.py
python labs/ch34-scripts/ch34_extras.py
python -m pytest labs/ch34-scripts -q
```

实测输出（2 用户 × 3 轮，登录 + 查列表 + 下单）：

```
脚本：登录下单混合场景（2 用户 × 3 轮）
  登录     次数   1  平均   2.17ms  最大   2.17ms  失败 0
  查列表    次数   3  平均   1.57ms  最大   1.82ms  失败 0
  下单     次数   2  平均   1.75ms  最大   1.92ms  失败 0
```

耗时每次都在这附近浮动（`call` 里有真实 sleep 和计时开销），次数才是这条命令要看的东西。

次数分布是 1 次登录、3 次查列表、2 次下单，看上去符合 1:3:1；但按 §1.3，6 次抽样本来就有 40% 的概率让某个步骤多出现一次。要看权重是否生效，跑 `ch34_extras.py` 的实验 1 和实验 2，不要看这一轮。

测试是纯逻辑的，不碰网络，10 条全过：

```text
10 passed in 0.16s
```

`ch34_extras.py` 的五个实验各看一件事：权重采样偏差（实验 1）、一轮 6 抽的抖动（实验 2）、思考时间与尾部空转（实验 3）、数据不唯一导致的 409（实验 4）、加权后的 TPS 账（实验 5）。最后一个实验的输出值得记：

```text
  步骤      占比   服务ms  思考ms  加权服务  加权思考
  登录     20.00%     4.0     0.0      0.80      0.00
  查列表    60.00%     1.5    10.0      0.90      6.00
  下单     20.00%     3.0     0.0      0.60      0.00
单用户平均每请求：服务 2.30ms + 思考 6.00ms = 8.30ms
只算服务：434.8 TPS；算上思考：120.5 TPS；差 3.61 倍。
```

混合场景的 TPS 不是各步骤 TPS 的平均：查列表占比 60%、思考 10ms，它一个人就贡献了 6.00ms 的加权思考时间，占总时间 72%。把三个步骤的 TPS「平均」一下，等于假装思考时间不存在。

### 4.1 五个实验各回答什么

`ch34_extras.py` 不是五个 demo，是五条判据。跑一次，对着这张表读：

| 实验 | 函数 | 回答的问题 | 本次关键数 |
| --- | --- | --- | --- |
| 1 | `demo_weight_sampling` | 权重到底生效没有 | 1 万次最大偏差 0.53pp |
| 2 | `step_count_histogram` | 一轮 6 次抽样能说明什么 | 登录 0 次占 23.0%，2 次以上占 40.0% |
| 3 | `demo_think_time` | 思考时间把 TPS 压到多少 | 371.3 → 77.1 TPS，天花板 83.3 |
| 4 | `demo_uniqueness` | 数据不唯一怎么暴露 | 32 用户时冲突率 90.62% |
| 5 | `demo_weighted_budget` | 混合场景 TPS 怎么算 | 434.8 → 120.5 TPS |

`test_script_runner.py` 的 10 条测试对应脚本层的十个契约：yaml 读出的步骤与权重（17-22 行）、csv 读行（25-28 行）、`for_user` 稳定与取模（31-35 行）、`next` 轮转（38-40 行）、空数据集报错（43-45 行）、权重生效（48-54 行）、按步骤计数（57-71 行）、断言失败计入 errors（74-80 行）、缺 `call` 报错（83-85 行）、`summary` 的形状（88-92 行）。全部用假 `call`，不依赖网络，所以能放进 CI。

注意测试对权重的断言很宽松：`picks.count("b") > picks.count("a") * 3`（54 行），只验证「b 明显多于 a」，不验证 9:1 的精确比例。这是对的——单测不该对随机采样做精确断言，否则会随机红；精确比例靠实验 1 那种大样本统计来守。

## 5. 常见坑

1. **数据集按行轮转但当并发用户数大于行数**：多个用户会撞同一行，唯一性断言必挂。行数要 ≥ 并发数。
2. **`expect` 写成 `status == 200`**：创建接口返回 201 就全被判失败。
3. **思考时间放在请求之后**：每次都会睡（含最后一次），总时长多出一段尾部空转、TPS 被压低；要贴近真实节奏，停顿应放在两次请求之间。
4. **把登录写在每个步骤里**：token 一秒就过期了，还多压了登录接口。登录应该做一次，token 注入后续步骤。
5. **yaml 里写死账号密码**：脚本要进仓库，密钥走环境变量。

### 5.1 补遗：三条在脚本评审时被问到的坑

**坑 6：毫秒和秒混着用**

- 症状：统计里的 `avg_ms` 看着正常，跑一轮却慢了几十倍；或者 `think_s` 写 `10` 以为是 10ms，结果每次停 10 秒。
- 原因：`Step.think_s` 是**秒**（`labs/ch34-scripts/script_runner.py:26`），`time.sleep(self.think_s)` 直接吃这个值（`labs/ch34-scripts/script_runner.py:38-39`）；而 `call` 返回的 `elapsed` 按约定是**毫秒**（`Step.run` 的返回值，`labs/ch34-scripts/script_runner.py:31-32`）。两个单位在同一段代码里并存。
- 怎么查：把 `think_s` 和实际墙钟时间对一遍，`think_s=0.01` 时 100 次请求应多花约 1 秒；`avg_ms` 除以 1000 再和墙钟比。对不上先查单位，别急着怀疑服务端。

**坑 7：seed 写死，把「可复现」当成「稳定」**

- 症状：同一份脚本连跑十次，步骤顺序一模一样，于是得出「压测很稳定」。
- 原因：`Script.seed` 默认 `20251120`（`labs/ch34-scripts/script_runner.py:95`），`run_script` 每次都 `random.Random(script.seed)`（`labs/ch34-scripts/script_runner.py:125`）。随机序列被固定了，稳定的是**抽样序列**，不是系统表现；换台机器、换个 seed，顺序就全变。
- 怎么查：改一个 seed 再跑，比较两次的步骤占比。占比差很多是正常抽样波动；如果连耗时都差很多，那是系统或机器的问题，和 seed 无关。

**坑 8：拿单个步骤的 `count` 当总请求数算 TPS**

- 症状：报告里的 TPS 只有实际值的三分之一或五分之一。
- 原因：`StepStats` 只有 `count` / `avg_ms` / `max_ms` / `errors`（`labs/ch34-scripts/script_runner.py:73-86`），没有场景级耗时；用「查列表的 count ÷ 总时长」算出来的是查列表自己的 TPS，不是场景 TPS。
- 怎么查：各步骤 `count` 之和应等于 `users × loops`（`run_script` 的循环次数，`labs/ch34-scripts/script_runner.py:127-131`）。总 TPS 用「总请求数 ÷ 墙钟时间」，或按 §4 实验 5 的加权时间算，不要拿单步骤数字顶替。

## 6. 自测

1. 为什么同一个用户要固定拿同一行数据？
2. `weight` 和并发数是什么关系？
3. 登录返回 401 时，怎么让统计不把它算成错误？
4. 数据集行数少于并发用户数会出什么问题？
5. 思考时间是 0 的压测，测出来的 TPS 能当容量结论吗？

### 6.1 自测（第二组：口径与数据）

6. 一轮 6 次抽样里登录出现 2 次，是权重写错了吗？
7. 在同一个 `DataSet` 上先调 `next()`、再调 `for_user(7)`，两者会拿到同一行吗？
8. 为什么 `elapsed` 不含思考时间，而 TPS 必须含？
9. 混合场景把三个步骤的 TPS 相加（或取平均），错在哪里？
10. 固定 seed 后两次压测结果完全一样，能当作「系统稳定」的证据吗？

## 附：自测答案

1. 让用例可复现：同一用户固定商品/账号，失败时能确定是数据问题还是代码问题；也避免同一行被并发写坏导致随机失败。
2. 无关。`weight` 决定请求**比例**，并发决定**同时有多少人在发**；两者正交，混在一起调会让结论无法归因。
3. 给这个步骤写 `expect`（例如 `status in (200, 401)`），通过与否按 expect 判；否则用默认的 2xx/3xx 判定。
4. `user % len(rows)` 会重复，导致多个用户拿到同一行、撞唯一约束，出现大量 409/422，错误率虚高且不可复现。
5. 不能。思考时间为 0 测的是接口的理论上限，真实用户有阅读、点击间隔，实际吞吐会低很多；容量结论要按带思考时间的负载测试给。

### 附：第二组自测答案（第 6–10 题）

**第 6 题**：不是。登录每轮期望 1.2 次，实验 2 的 200 轮里出现 2 次及以上的占 40%、出现 0 次的占 23%。6 次抽样根本区分不了「权重 1」和「权重 1.5」。要判权重，看 1 万次采样的偏差（0.53pp）和多轮占比中位数（16.67%），不看单轮。

**第 7 题**：不一定。`next()` 看 `cursor` 并自增（`labs/ch34-scripts/script_runner.py:52-55`），`for_user` 只看 `user % len(rows)`（`labs/ch34-scripts/script_runner.py:57-59`），完全不读游标。游标停在 3 时，`next()` 给第 4 行；`for_user(7)` 给第 2 行（7 % 3 = 1，索引从 0 起是第 2 行）。想稳定复现，就统一用 `for_user`。

**第 8 题**：`elapsed` 只包住 `self.call(payload)`（`labs/ch34-scripts/script_runner.py:36`），度量的是服务端处理耗时，sleep 在它之后（`labs/ch34-scripts/script_runner.py:38-39`），不进这个数。TPS 是「单位墙钟时间完成多少请求」，用户等的那段也是墙钟的一部分，所以必须含。一个回答「服务多快」，一个回答「吞吐多少」，两个口径不能互换。

**第 9 题**：各步骤的 TPS 分母是各自的耗时，相加等于假设这些请求共用同一段时间，量纲不成立。实验 5 里只算服务的 434.8 TPS 和算上思考的 120.5 TPS 差 3.61 倍——时间口径一变结论就变。正确做法是按请求占比加权每步的服务与思考时间（实验 5，`labs/ch34-scripts/ch34_extras.py:215-237`），再取倒数。

**第 10 题**：不能。seed 固定的是**抽样序列**（`Script.seed` 在 `labs/ch34-scripts/script_runner.py:95`，`run_script` 在 `labs/ch34-scripts/script_runner.py:125` 用它建 `Random`），两次一样只证明随机数一样，不能证明系统没有抖动。稳定性证据要看多 seed、多轮次的耗时分布、错误率和资源曲线；序列可复现的价值是让失败能重放。

## 学生常问

Q：脚本用 yaml 还是直接写 Python？

A：步骤与比例放 yaml（改起来不用动代码），`call/pick/expect` 这类逻辑放 Python（yaml 表达不了）。这一章的 `load_script` 只读结构与参数，行为由调用方注入。

Q：为什么不在 yaml 里写 URL 和断言？

A：URL 依赖环境（本地/预发/线上），断言依赖业务（这个接口 401 算不算通过）。两者都会随环境变，写进 yaml 就会分叉出多份脚本，维护成本高于收益。

Q：混合场景要不要按真实流量比例？

A：要，至少按「核心链路」的比例。全接口等比例压出来的瓶颈，往往不是真实流量下的瓶颈。

## 面试题

Q：你怎么设计一个混合场景压测？

A：三步。一、拉真实访问日志，算出各接口的请求占比与 P95，作为权重与目标。二、把占比高的接口做成脚本步骤，每步配独立数据（唯一账号/唯一商品）。三、按占比分配并发，跑阶梯加压，观察是哪个步骤先劣化。

Q：参数化数据怎么准备？

A：优先调接口造（可重复、跟业务一致），其次从库里抽样（要注意脱敏与唯一性），最后才是固定文件（只读场景）。造出来的数据要带唯一前缀，跑完能批量清理。

Q：脚本里怎么处理登录态？

A：一次登录、复用 token（或 cookie），token 过期前刷新；不要把登录塞进每个步骤。并发压测时按用户维度各登录一次，不要所有用户共用一个 token。

## 延伸知识

- 权重之外还有「链路顺序」：下单前必须查过商品，这种前置关系用 `Step.pick`（`labs/ch34-scripts/script_runner.py:35`）把已登录的 token、已选中的 sku 带进 payload，而不是靠随机顺序碰巧满足。
- 思考时间可以按分布取（正态/指数），比固定值更接近真人；`think_s` 目前是常量（`labs/ch34-scripts/script_runner.py:26`），sleep 固定在请求之后（`labs/ch34-scripts/script_runner.py:38-39`），要做指数分布得自己在 `call` 外面包一层，顺手把 sleep 挪到两次请求之间。
- 数据隔离：压测账号统一 `qa_` 前缀、商品统一 `SKU-QA-` 前缀，跑完按前缀清理；`for_user` 的取模（`labs/ch34-scripts/script_runner.py:57-59`）只解决「稳定拿同一行」，唯一性还得靠键本身带用户维度。
- 请求占比会随大促变化，脚本的权重应当从配置中心读，而不是硬编码；`load_script` 现在只从 yaml 读 `weight` 与 `think_s`（`labs/ch34-scripts/script_runner.py:110-113`），换成远程配置时保持字段名不变，运行器一行都不用改。

---

> 性能压测实验室（Locust 实战）：[/perf-lab/](/perf-lab/)
