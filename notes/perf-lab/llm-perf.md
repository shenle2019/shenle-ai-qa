# 大模型性能：TTFT、TPOT、TPS 与并发

用户问一个大模型接口“快不快”，只回答一个 QPS 或一个平均响应时间，基本等于没回答。大模型是一次请求、多个 Token 陆续返回：用户先等第一个字出现，再等后面的字按节奏刷出来；同一个 QPS 下，输出 20 个 Token 和输出 500 个 Token 是两笔完全不同的算力开销。性能结论必须把等待拆开，至少同时看首 Token 延迟、逐 Token 延迟和 Token 吞吐。

这一章围绕仓库里的 `labs/perf-06-llm-stream` 展开。它不连真实模型，而是用标准库起一个 mock 服务：`LLMStream` 按 SSE 协议一段一段写回数据，可以调节首包等待、段间隔、输出 Token 数和失败次数；测试文件 `labs/perf-06-llm-stream/test_llm_stream.py` 则用真实 HTTP 客户端去读这条流，验证延迟换算、SSE 格式、首块时序和 503 注入。

先把测量边界说清楚：本章的数字来自本机 mock 和仓库自带的示例模型，不是任何厂商的实测值。本地语料与第 48 章实验给出了指标的经验口径和简化排队模型，用来理解趋势；真正给线上做容量判断时，必须换成真实模型、真实输入输出分布和真实硬件。下文会分别标明“代码已实现”“本地实验示例”和“经验判断”。

## 1. 三个指标：用户在等什么，系统在产出什么

### 1.1 定义与时间轴

一次流式请求的时间轴可以分成三段：客户端发出请求，到第一个内容块到达，是首 Token 时间；第一个块之后，每个块之间的间隔构成生成节奏；从请求开始到流结束，是端到端总耗时。对应三个指标：

| 指标 | 英文 | 测的是哪一段 | 起点 | 终点 | 本仓库对应字段 |
| --- | --- | --- | --- | --- | --- |
| TTFT | Time To First Token | 用户按下发送后要等多久才看到字 | 发出请求 | 收到第一个 Token | `ttft_ms` |
| TPOT | Time Per Output Token | 第一个字之后，平均每个字要等多久 | 第一个 Token | 最后一个 Token | `tpot_ms` |
| TPS | Tokens Per Second | 端到端每秒产出多少个 Token | 发出请求 | 流结束 | `tps` |

三者的关系由仓库代码固定下来。`LLMStream.latency_ms()` 在 `labs/_shared/llm_stream.py:36-38` 返回：

```text
total_ms = ttft_ms + tpot_ms * (tokens - 1)
```

反过来解：

```text
tpot_ms = (total_ms - ttft_ms) / (tokens - 1)     # tokens > 1
total_ms = ttft_ms                                 # tokens == 1
```

为什么乘的是 `tokens - 1`：第一个 Token 的等待已经全部算在 TTFT 里了。12 个 Token、TTFT 120ms、TPOT 18ms 时，总耗时是 `120 + 18 × 11 = 318ms`，`labs/ch48-token-perf/ch48_cases.py:39-46` 的单请求实验和 `labs/ch48-token-perf/ch48_cases.py:62` 的排队模型都按这个式子算。写成 `tpot × tokens` 会把总耗时多算一个 TPOT，输出越长，误差越明显。

`LLMStream.__init__` 在 `labs/_shared/llm_stream.py:21-34` 做了两件事：把 `tokens` 用 `max(1, int(tokens))` 夹到至少 1，避免 0 个 Token 的非法流；同时建一个线程锁，供失败注入使用。它没有“上下文长度”参数，也没有输入 Token 数，这一点在第 7 节会展开。

### 1.2 同一个 TPS 可能有两种口径

代码里的 `tps()` 在 `labs/_shared/llm_stream.py:40-42` 定义成：

```text
tps = tokens / (total_ms / 1000)
```

也就是把 TTFT 和全部生成时间都算进分母的**端到端 TPS**。取 TTFT 100ms、TPOT 50ms、Token 数 3：

```text
total = 100 + 50 × 2 = 200ms
端到端 TPS = 3 / 0.2 = 15 tokens/s
解码 TPS = 1 / 0.05 = 20 tokens/s
```

两者差了一次首包等待。端到端 TPS 对短输出特别敏感：同样 50ms 的 TPOT，只输出 1 个 Token 时 TPS 是 10，输出 20 个时接近 20。因此报告里必须写清楚“TPS 是总时间口径还是解码阶段口径”，否则两次数字没法比。本仓库的 `tps()` 与 `stats_for()` 都采用“包含 TTFT 的总时间”口径，见 `labs/_shared/llm_stream.py:40-42` 和 `labs/_shared/llm_stream.py:118`。

另一个更容易踩的点是：**TPS 不等于 `1 / TPOT`**。`1 / TPOT` 描述的是首字出现之后、持续生成时的速度；仓库里的 TPS 把首包等待也摊进了分母。测试 `labs/perf-06-llm-stream/test_llm_stream.py:25-29` 断言 3 个 Token、200ms 总耗时对应 TPS 15，正好印证它是总时间口径。

### 1.3 `tokens == 1` 的边界

只有 1 个输出 Token 时，没有“第一个之后的间隔”，`labs/_shared/llm_stream.py:116` 用条件表达式把 TPOT 记为 0：

```python
tpot = (total - ttft) / (tokens - 1) if tokens > 1 else 0.0
```

测试 `labs/perf-06-llm-stream/test_llm_stream.py:82-84` 专门守住这个边界。这个 0 是“没有后续 Token”的约定，不是模型生成得无限快；把它和正常请求的 TPOT 混在一起求平均，会把均值拉低。正确的做法是：单 Token 请求单独统计，或在聚合时排除。

## 2. 为什么普通 QPS 不足以描述大模型性能

### 2.1 请求数与 Token 数是两种工作量

QPS 数的是“单位时间完成了多少个请求”，大模型每个请求的工作量却由输入和输出长度决定。同样是 100 QPS：

- 每次输出 20 个 Token：`100 × 20 = 2000 tokens/s`。
- 每次输出 500 个 Token：`100 × 500 = 50000 tokens/s`。

请求数相同，算力消耗差了 25 倍。反过来，10 QPS、每次输出 500 Token 是 5000 tokens/s，比 100 QPS、每次 20 Token 的 2000 tokens/s 还高。所以大模型压测至少同时报 TTFT、TPOT、成功率、Token 吞吐，并且说明输入/输出长度分布。

本地语料 `corpus/yuque/md/021-dv184ghze5c973ie.md:256-263` 也把这个问题总结为两类差异：传统 QPS 测试的工作量确定、关注响应时间和事务吞吐；大模型生成具有概率性，关注 Token 生成速度和首个 Token 等待，瓶颈更多落在 GPU 算力、显存带宽和模型复杂度上。`corpus/yuque/md/021-dv184ghze5c973ie.md:267-272` 把指标体系拆成用户体验层（TTFT、TPOT、总响应时间）、系统性能层（并发会话数、Token 吞吐、成功率）和资源消耗层（GPU、显存、内存、带宽）。这三层不能互相替代：用户体验指标合格，不代表资源还有余量；资源占用低，也不代表 P95 首字延迟达标。

### 2.2 平均值掩盖尾部和流式节奏

普通 HTTP 压测习惯看平均响应时间和 P95。大模型里至少有三个“尾部”需要分开看：

1. TTFT 的 P95：决定绝大多数用户是不是“等太久才开始看到字”。
2. 块间间隔的最大值或 P95：决定已经开始的输出会不会突然卡住。
3. 请求错误率和流中断率：决定用户是不是拿到半截答案。

`stats_for()` 只算平均值，见 `labs/_shared/llm_stream.py:104-125`，没有分位数。它适合做小实验的快速核对，不适合单独作为容量结论。要给 SLO 做门禁，需要把每次请求的原始 `ttft_ms`、`total_ms`、`tokens` 留下来，再单独算 P95/P99；本仓库另一条压测链路用 Locust CSV 的 `50%/95%/99%` 列，见 `labs/_shared/perf_report.py:152-157`，但那是对普通请求总耗时的分位，不包含首包时间，不能直接当 TTFT 的 P95。

### 2.3 语料里的体验参考值只能当经验

本地语料 `corpus/yuque/md/021-dv184ghze5c973ie.md:278-282` 写“业内普遍认为 TTFT 应控制在 1 秒以内”，`corpus/yuque/md/021-dv184ghze5c973ie.md:288-292` 写“TPOT 通常在 50-150ms 之间较为合理”。这些是经验参考，不是物理定律，也不是任何产品的承诺。写进测试方案时应当写成：

```text
示例目标（不是生产默认值）：P95 TTFT <= 1000ms，P95 TPOT <= 80ms，错误率 <= 1%
```

具体阈值必须由业务可接受口径决定。把 1 秒或 50ms 直接写死成“行业标准”，会让压测结论变成口号。第 5 章的 `gate()` 支持 `p95_ms`、`error_rate`、`min_rps`，见 `labs/_shared/perf_report.py:32-54`；这说明阈值是外部输入，不是工具写死的。

## 3. 本地实现：`LLMStream` 如何 mock 一个 SSE 后端

### 3.1 对象状态与可调参数

`labs/_shared/llm_stream.py:18-34` 的 `LLMStream` 有四个核心参数和几个内部状态：

| 属性 | 含义 | 默认值 | 作用 |
| --- | --- | --- | --- |
| `ttft_ms` | 首包前等待 | 50ms | 第一段数据前的 `sleep` |
| `tpot_ms` | 段间隔 | 20ms | 从第二段开始的 `sleep` |
| `tokens` | 输出块数 | 20 | 至少为 1，决定循环次数 |
| `fail_times` | 前多少次返回 503 | 0 | 用于故障注入 |
| `ttft_ms_first` | 首包延迟的副本 | 等于 `ttft_ms` | 目前只在初始化时赋值 |
| `_lock` | 线程锁 | 新建 | 保护失败计数 |
| `_failed` | 已消耗的失败次数 | 0 | 每返回一次 503 加一 |

`latency_ms()` 和 `tps()` 是纯计算函数，不在启动服务时使用，而是在测试里直接验证数学口径。真正写出 SSE 的代码在 `serve()` 里，见 `labs/_shared/llm_stream.py:51-101`。

### 3.2 一次请求的处理顺序

`serve()` 里定义的 `Handler.do_POST` 在 `labs/_shared/llm_stream.py:59-70` 先读 `Content-Length` 并丢弃请求体，然后判断是否要注入失败；只有失败预算用完后才进入 200 的流式分支。简化成流程：

```text
收到 POST
  → 读掉请求体
  → consume_failure()?
       是 → 503 + {"error": "overloaded"}
       否 → 200 + Content-Type: text/event-stream
              sleep(ttft_ms)
              for i in 0..tokens-1:
                  if i > 0: sleep(tpot_ms)
                  写 data: {"choices":[{"delta":{"content":"x"}}], "usage":{"completion_tokens": i+1}}
              写 data: [DONE]
```

对应的代码在以下位置：

- 读取并丢弃请求体：`labs/_shared/llm_stream.py:60-62`。
- 503 响应：`labs/_shared/llm_stream.py:63-70`，响应体是 JSON，状态行在 `labs/_shared/llm_stream.py:65`。
- 200 响应头和 SSE 类型：`labs/_shared/llm_stream.py:72-75`，`Content-Type` 是 `text/event-stream; charset=utf-8`，并带 `Cache-Control: no-cache`。
- 首包等待：`labs/_shared/llm_stream.py:77`。
- 后续块间隔：`labs/_shared/llm_stream.py:79-80`，所以第一个块不额外等 `tpot_ms`。
- 片段内容与累计 Token 数：`labs/_shared/llm_stream.py:81-85`，内容是固定的 `"x"`，每个片段都带 `usage.completion_tokens`，值为 `i + 1`。
- 结束标记：`labs/_shared/llm_stream.py:88-89`；断连时捕获 `BrokenPipeError`/`ConnectionResetError`，见 `labs/_shared/llm_stream.py:90-91`。

服务用的是 `ThreadingHTTPServer`，见 `labs/_shared/llm_stream.py:93-95`；监听端口写 0，由系统分配空闲端口，避免和本机其他服务撞端口。`serve()` 通过 `@contextmanager` 在退出时 `shutdown()`、`server_close()` 并等线程结束，见 `labs/_shared/llm_stream.py:96-101`。测试里用 `with stream.serve() as base:` 就能拿到 URL，结束后自动清理。

### 3.3 SSE 协议在 mock 里的最小形态

`/v1/chat/completions` 只是客户端使用的路径，`Handler.do_POST` 并不检查路径，任何 POST 都会被处理，见 `labs/_shared/llm_stream.py:59-63`。一个成功请求的响应长这样：

```text
HTTP/1.1 200 OK
Content-Type: text/event-stream; charset=utf-8
Cache-Control: no-cache

data: {"choices": [{"delta": {"content": "x"}, "index": 0}], "usage": {"completion_tokens": 1}}
data: {"choices": [{"delta": {"content": "x"}, "index": 0}], "usage": {"completion_tokens": 2}}
data: {"choices": [{"delta": {"content": "x"}, "index": 0}], "usage": {"completion_tokens": 3}}
data: [DONE]
```

每个 `data:` 后面都有两个换行，行尾没有统一成 `\r\n`；测试用 `readline()` 逐行读取，按空行拆事件即可，见 `labs/perf-06-llm-stream/test_llm_stream.py:32-43`。mock 没有发送 `id:`、`event:` 或 `retry:` 字段，流式解析的最小实现只需要识别 `data:` 前缀和结束标记。

`usage.completion_tokens` 在每个片段里递增，表示“到目前为止已生成的数量”，不是只出现在最后一块。客户端如果只取最后一块的 usage，需要先读到 `[DONE]`；如果按块计数，不要把每个 usage 再相加，否则会得到 `1+2+3+...` 的膨胀值。这一点在真实 OpenAI 风格的流里也常见：有的服务只在最后一块给 usage，有的每块都给累计值，解析代码要按协议版本做约定。

### 3.4 失败注入：`fail_times` 与 503

失败注入在 `labs/_shared/llm_stream.py:44-49`：

```python
def consume_failure(self) -> bool:
    with self._lock:
        if self._failed < self.fail_times:
            self._failed += 1
            return True
        return False
```

它是**服务级共享计数**：服务启动后前 `fail_times` 次 POST 得到 503，之后的请求全部 200。计数用锁保护，是因为 `ThreadingHTTPServer` 会并行处理请求；两个请求同时进来时，如果没有锁，可能都读到同一个旧值，导致返回的 503 次数超过配置。这个注入适合压“错误后能否恢复”，不适合模拟“某类用户固定失败”。

测试 `labs/perf-06-llm-stream/test_llm_stream.py:60-67` 的写法很典型：`fail_times=1`，先发一个请求并断言 HTTP 503，再发一个请求并断言 200。注意 `urllib.request.urlopen()` 遇到非 2xx 会抛 `urllib.error.HTTPError`，所以要断言状态码就必须捕获异常，不能只取 `resp.status`。503 的 JSON 体固定为 `{"error": "overloaded"}`，见 `labs/_shared/llm_stream.py:64-69`。

失败预算用完后，后面不会再出现 503。需要“每 N 次失败一次”或“按概率失败”的测试，得扩展计数器语义；当前的 `fail_times` 是**只在前 N 次生效**，这个行为本身就是测试和压测设计的一部分，不能在报告里写成“随机错误注入”。

### 3.5 这个 mock 有意不做的事

`LLMStream` 不解析提示词，不统计输入 Token，不模拟上下文增长，也不模拟并发排队。它只固定首包等待、固定段间隔、固定输出块数。优点是行为可重复，能把 SSE 解析、首包计时和 503 分支测到；缺点是它不能回答“模型在 100 并发下会怎样”。要讲上下文和并发，需要第 48 章的模型或真实服务，见第 7 节。

## 4. 客户端怎么测：首包、分片与结束

### 4.1 读法决定你测到的是什么

如果客户端写成 `resp.read().decode()` 再处理，测到的是整个响应完成的时间，而不是 TTFT；如果写成 `for line in resp` 但在循环结束后才记时间，也会把总耗时误认成首包。测试 `labs/perf-06-llm-stream/test_llm_stream.py:46-57` 的做法是：

```python
start = time.perf_counter()
resp = _post(base, {"stream": True})
first = resp.readline().decode("utf-8").strip()
t_first = (time.perf_counter() - start) * 1000
```

这里有几个关键点：

- 计时起点放在发请求前，包含 TCP 建连、请求写入和服务器首包等待。
- 第一个 `readline()` 返回的是第一条 `data:` 行，在 mock 里它在 `ttft_ms` 之后才写出，所以 `t_first` 近似等于 TTFT 加上 HTTP 读取开销。
- 剩下的行继续 `readlines()` 读完，确保连接释放；不读完就关连接，服务器可能写失败并走 `BrokenPipeError` 分支。
- 测试断言 `t_first >= 50`（`ttft_ms=60`，留 10ms 调度余量），同时断言它小于总生成时间 `60 + 20 × 5`，证明首包没有被拖到最后，见 `labs/perf-06-llm-stream/test_llm_stream.py:54-56`。

客户端 `_post` 的实现见 `labs/perf-06-llm-stream/test_llm_stream.py:15-22`，它发送 `POST /v1/chat/completions`、`Content-Type: application/json`，默认超时 5 秒。mock 不校验 header 和 body，所以这个测试测的是传输时序，不是鉴权或请求格式。

### 4.2 六条测试守住了什么

`labs/perf-06-llm-stream/test_llm_stream.py` 一共有六条测试，各自守一条边界：

| 测试 | 断言要点 | 它防止什么错误 |
| --- | --- | --- |
| `test_latency_and_tps_math`（:25-29） | 100ms/50ms/3 Token → 200ms、TPS 15 | 总耗时公式写成 `tpot × tokens`，或 TPS 用错口径 |
| `test_stream_returns_sse_chunks_and_done`（:32-43） | 至少两条 `data:` 行，最后是 `data: [DONE]`，总耗时 ≥25ms | SSE 格式错、结束标记漏发 |
| `test_first_chunk_waits_ttft_and_tpot_spacing`（:46-57） | 首行是 `data:`，首包 ≥50ms 且未等到结束 | 把首包延迟写成总延迟，或把流缓冲到结束才发出 |
| `test_fail_times_returns_503_then_success`（:60-67） | 第一个请求 503，第二个 200 | 失败注入不可恢复，或 HTTPError 没被正确处理 |
| `test_stats_for_averages`（:70-79） | 两条样本的平均 TTFT 150ms、TPOT 62.5ms、TPS 均值按每条分别算 | 把 TTFT 或 TPS 按总耗时加权，或 TPOT 用错分母 |
| `test_stats_for_single_token_has_zero_tpot`（:82-84） | 单 Token 的 TPOT 为 0 | 单 Token 除零，或把 TPOT 算成总耗时 |

这些断言都很小，但每一条都对应一个在真实压测报告里能造成错误结论的口径问题。它们不证明真实模型性能，只证明 mock 和统计函数按约定工作。

### 4.3 真实运行：6 条测试全绿，耗时主要花在哪

在仓库根目录运行：

```powershell
.venv\Scripts\python.exe -m pytest labs\perf-06-llm-stream -v --durations=10
```

一次实际输出（平台 win32、Python 3.11.9、pytest 8.3.4、locust 插件 2.48.0）如下，输出里的中文路径是仓库相对路径：

```text
collected 6 items

labs/perf-06-llm-stream/test_llm_stream.py::test_latency_and_tps_math PASSED [ 16%]
labs/perf-06-llm-stream/test_llm_stream.py::test_stream_returns_sse_chunks_and_done PASSED [ 33%]
labs/perf-06-llm-stream/test_llm_stream.py::test_first_chunk_waits_ttft_and_tpot_spacing PASSED [ 50%]
labs/perf-06-llm-stream/test_llm_stream.py::test_fail_times_returns_503_then_success PASSED [ 66%]
labs/perf-06-llm-stream/test_llm_stream.py::test_stats_for_averages PASSED [ 83%]
labs/perf-06-llm-stream/test_llm_stream.py::test_stats_for_single_token_has_zero_tpot PASSED [100%]

============================== slowest 10 durations ==============================
0.52s call     labs/perf-06-llm-stream/test_llm_stream.py::test_stream_returns_sse_chunks_and_done
0.51s call     labs/perf-06-llm-stream/test_llm_stream.py::test_first_chunk_waits_ttft_and_tpot_spacing
0.51s call     labs/perf-06-llm-stream/test_llm_stream.py::test_fail_times_returns_503_then_success

(7 durations < 0.005s hidden.  Use -vv to show these durations.)
============================== 6 passed in 1.66s ==============================
```

三个带 `with stream.serve()` 的测试各花约 0.51–0.52 秒，而其中模拟的生成时间只有几十毫秒。差值来自 `serve()` 退出：`ThreadingHTTPServer.serve_forever()` 的默认轮询间隔是 0.5 秒，`shutdown()` 要等轮询醒来才结束，见 `labs/_shared/llm_stream.py:93-101` 和 `labs/_shared/llm_stream.py:98-100`。所以这 1.66 秒主要在等服务器收尾，不是在验证 1.6 秒的模型生成。把测试耗时当成模型延迟是这里最容易犯的误读。

另外三条没有起服务的测试都在 5ms 以内：`test_latency_and_tps_math` 只做算术，两条 `stats_for` 测试只处理列表。这也说明测试设计把“数学口径”和“网络时序”分开了：前者没有调度噪声，后者才有 `sleep` 和 HTTP 开销。

### 4.4 自己抓一次实际延迟

下面这段脚本会在一个临时端口起 `LLMStream(ttft_ms=80, tpot_ms=25, tokens=8, fail_times=1)`：第一次请求得到 503，后两次读完整条 SSE 流，记录首行时刻和总耗时，再交给 `stats_for`。在 PowerShell 中可直接执行：

```powershell
@'
import json, sys, time, urllib.error, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path("labs/_shared").resolve()))
from llm_stream import LLMStream, stats_for

stream = LLMStream(ttft_ms=80, tpot_ms=25, tokens=8, fail_times=1)

def call(base):
    start = time.perf_counter()
    req = urllib.request.Request(base + "/v1/chat/completions",
        data=json.dumps({"stream": True}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=5)
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "body": exc.read().decode()}
    first = None
    n = 0
    for line in resp:
        if not line.startswith(b"data:"):
            continue
        payload = line[5:].strip()
        if payload == b"[DONE]":
            break
        n += 1
        if first is None:
            first = (time.perf_counter() - start) * 1000
    total = (time.perf_counter() - start) * 1000
    return {"status": resp.status, "ttft_ms": round(first, 1),
            "total_ms": round(total, 1), "tokens": n}

with stream.serve() as base:
    print("bad once :", call(base))
    rows = [call(base), call(base)]
print("ok twice :", rows)
print("stats_for:", stats_for(rows))
'@ | .venv\Scripts\python.exe -
```

一次实际输出：

```text
bad once : {'status': 503, 'body': '{"error": "overloaded"}'}
ok twice : [{'status': 200, 'ttft_ms': 81.6, 'total_ms': 261.6, 'tokens': 8}, {'status': 200, 'ttft_ms': 82.6, 'total_ms': 261.7, 'tokens': 8}]
stats_for: {'ttft_avg_ms': 82.1, 'tpot_avg_ms': 25.650000000000002, 'tps_avg': 30.575196988871866, 'count': 2}
```

对这几行做算术核对：

- 理论总耗时是 `80 + 25 × 7 = 255ms`，实测 261.6/261.7ms，多出的约 6–7ms 是进程内建连、请求解析、逐行读写和调度开销。
- 实测 TTFT 81.6/82.6ms，比 80ms 高约 1.6–2.6ms，同样包含 HTTP 读取的固定开销。
- 用实测值算 TPOT：`(261.6 - 81.6) / 7 = 25.714ms`，样本平均后是 25.65ms；比参数里的 25ms 略高，因为总耗时包含首尾开销。
- 端到端 TPS：`8 / 0.2616 = 30.58 tokens/s`，与 `stats_for` 的 `tps_avg` 一致。
- 503 请求不计入 `stats_for`，因为脚本只把成功结果放进 `rows`。如果直接把 503 请求的字典也传进去，而字典没有 `ttft_ms`/`total_ms`/`tokens`，`stats_for` 会用默认 0 补齐并把它算进 `count`，见 `labs/_shared/llm_stream.py:112-118`。

这组数字说明了一件事：mock 的“理论延迟”和“端到端实测”之间有固定的协议与调度开销，不能拿理论值冒充测量值，也不能反过来把几毫秒的开销直接归因于模型慢。

## 5. `stats_for` 的统计口径

### 5.1 输入、输出和计算公式

`stats_for()` 的签名在 `labs/_shared/llm_stream.py:104`，输入是一个列表，每行至少有 `ttft_ms`、`total_ms`、`tokens`；输出是四个字段：

| 输出字段 | 计算方式 | 特殊情况 | 含义 |
| --- | --- | --- | --- |
| `ttft_avg_ms` | 所有行 `ttft` 的算术平均 | 空列表返回 0.0 | 每请求首包等待的平均 |
| `tpot_avg_ms` | 每行先算 `(total-ttft)/(tokens-1)`，再对结果求算术平均 | `tokens<=1` 时该行为 0.0 | 每请求生成节奏的平均 |
| `tps_avg` | 每行先算 `tokens/(total/1000)`，再对结果求算术平均 | total<=0 时该行 0.0 | 每请求端到端 Token 速率的平均 |
| `count` | 输入行数 | 空列表为 0 | 参与统计的样本数，不是 Token 总数 |

代码在 `labs/_shared/llm_stream.py:108-124`。三个平均值都是**先按请求算指标，再对请求做等权平均**，属于“每请求指标的均值”，而不是“把所有 Token 合并后算一个比值”。

### 5.2 为什么等权平均会与合并计算不同

测试 `labs/perf-06-llm-stream/test_llm_stream.py:70-79` 给两条样本：

```text
样本 A：ttft=100，total=300，tokens=5   → tpot=(300-100)/(5-1)=50，tps=5/0.3=16.667
样本 B：ttft=200，total=500，tokens=5   → tpot=(500-200)/(5-1)=75，tps=5/0.5=10.0
均值：ttft=(100+200)/2=150，tpot=(50+75)/2=62.5，tps=(16.667+10)/2=13.333
```

如果把两条样本合并成一个总比值：

```text
总 Token = 10，总耗时 = 0.8s
合并 TPS = 10 / 0.8 = 12.5 tokens/s
```

合并 TPS 12.5 小于等权平均 13.333，因为慢的那条请求在分母占了更多时间，而等权平均给了两条同样的权重。两种口径都可以用，但不能混着比较：报告的字段名和含义必须固定。`stats_for` 选的是等权平均，测试也按这个口径断言。

### 5.3 TTFT/TPOT 的均值同样有口径问题

TPOT 先按请求计算再平均，和“把所有 `(total - ttft)` 加起来除以所有 `(tokens - 1)`”也不一定相等，尤其当输出长度差异很大时。比如一条 2 Token 的请求 `tpot=25ms`，一条 20 Token 的请求 `tpot=50ms`：前者权重小，后者的生成时间占主导。合并算法会让长请求在分母里占更多权重；等权算法则给长、短请求相同权重。两种指标回答的问题不同：

- 等权：一次典型请求的 TPOT 期望是多少（每条请求算一个样本）。
- Token 加权：每产出一个 Token 平均花多少时间（长请求贡献更多 Token）。

本仓库 `stats_for` 用等权，`LLMStream.tps()` 和 `tps_avg` 是两个不同层级的量：前者是单实例的理论值，后者是对多个实测请求先算速率再平均。对比实验时，先确认双方用的是哪一个。

### 5.4 空列表、失败样本和缺失分位

`labs/_shared/llm_stream.py:106-107` 对空输入直接返回四个零。这个返回值在代码调用层是合理的缺省，但写报告时不能把 `ttft_avg_ms: 0.0` 当作“首包为 0ms”。另一种情况是失败样本：`stats_for` 只看字典里的字段，不看 HTTP 状态码，也不看是否有错误标记；传入失败样本就会被当作“0 延迟请求”参与平均，`count` 还会增加。调用方应当在传入前过滤，例如只保留 `status == 200` 且流完整读到的请求。

`stats_for` 没有 P50/P95/P99，也没有最大间隔、最小间隔、失败率。它不能充当完整报告。压测系统可以复用它做快速 sanity check，但对外结论需要补上分位数；Locust 链路里对应的是 `labs/_shared/perf_report.py:152-157` 读取的 CSV 分位列，二者统计对象不同，不能直接拼接。

## 6. 流式压测与普通 HTTP 压测的差异

### 6.1 一次请求的“完成”时刻变了

普通接口压测通常把一个 HTTP 响应看作一个原子事件：发出请求，读完整包，记耗时和状态码。流式接口把响应拆成很多事件：HTTP 头先回来，然后是若干 `data:` 行，最后才是 `[DONE]`。于是“完成”至少有两种定义：

| 维度 | 普通 HTTP 压测 | 流式 LLM 压测 |
| --- | --- | --- |
| 关键时间点 | 请求开始、响应结束 | 请求开始、第一个 Token、结束 |
| 一次请求的测量值 | 一个总耗时 + 状态码 | TTFT、TPOT、总耗时、Token 数、是否完整结束 |
| 成功判定 | 多数看 HTTP 2xx 且读到响应体 | 2xx 还不够，要读到 `[DONE]` 或完成事件 |
| 响应工作量 | 响应体大小近似固定 | 输出长度随请求变化 |
| 指标 | QPS、P50/P95/P99、错误率 | 上述 + TTFT/TPOT 分位 + Token 吞吐 + 流中断率 |
| 客户端读取 | 一次性读完即可 | 必须逐块/逐行读并记录时间 |
| 连接占用 | 通常短 | 可能持续数秒到数分钟 |
| 失败形态 | 非 2xx、连接失败、超时 | 非 2xx、连接失败、200 后中途断开、只返回半截内容 |

本仓库的普通压测链路可以在 `labs/perf-04-run/run_demo.py:55-71` 看到：Locust 用 `--headless` 跑请求，随后读取 `locust_stats.csv`，再用 `parse_locust_stats_csv` 从 `50%`、`95%`、`99%` 列取分位（`labs/_shared/perf_report.py:152-157`）。这套流程天然只记录“每个请求的总耗时”。如果要测流式首字，要在客户端里记录首个 `data:` 行的时刻，或者用能解析 SSE 的自定义客户端；仅靠普通请求的 P95 会把 TTFT 和 TPOT 混成总耗时。这里的“Locust 默认时间口径”属于工具层常识；本仓库的普通链路确实只有请求级总耗时，没有首包字段，见 `labs/_shared/perf_report.py:149-159`。

### 6.2 200 不代表成功

`LLMStream` 的 503 分支在写流之前就把状态码设为 503，见 `labs/_shared/llm_stream.py:63-70`，测试也只覆盖了这种“开头就失败”的情况。真实流式服务还有另一类失败：HTTP 200 已发出，写到一半连接断开、超时或出现错误事件。这时客户端的 HTTP 层可能认为请求成功了，但用户只拿到半句话。

因此流式压测至少设计三类成功判定：

1. 传输成功：HTTP 2xx，且连接正常结束。
2. 流完整：收到协议约定的结束标记（mock 是 `data: [DONE]`，见 `labs/_shared/llm_stream.py:88-89`）。
3. 业务有效：内容不为空、Token 数与预期范围一致、没有错误事件。

只统计第一类会把半截流算进成功率。本仓库的 mock 没有“中途失败”参数；如果要测这一类，需要扩展服务端或使用代理注入断连。这是 mock 的能力边界，不是现有测试已经覆盖的场景。

### 6.3 并发与 Token 吞吐的关系

普通压测的并发是“同时有多少个请求在跑”，流式压测的并发是“同时有多少条流在占用连接”。两者在资源上不等价：

- 普通请求可能在几十毫秒内释放连接；流式请求在生成期间一直占着连接和模型侧的解码资源。
- 10 条并发流，每条输出 30 tokens/s，总 Token 吞吐是 `10 × 30 = 300 tokens/s`。如果普通 QPS 是 10、每次 30 Token，则也是 300 tokens/s；但普通 QPS 只有 10 次请求时，不能直接推出流式服务能同时维持 10 条流。
- 并发上去后，服务器的批处理可能改变每条流的 TPOT，也可能让新请求在队列里等 TTFT。单调增加并发不一定增加总吞吐，可能只是把延迟推高。

mock 的 `ThreadingHTTPServer` 会为每个请求起线程并独立 `sleep`，没有队列和共享容量限制，见 `labs/_shared/llm_stream.py:93-95`。所以拿它做并发测试时，10 条流基本就是 10 份延迟并行，吞吐近似线性增长；这个结果不能外推到真实 GPU 服务。要观察排队，需要第 7 节的容量模型或真实服务。

### 6.4 比较两次压测的前提

比较两组流式压测结果前，先对齐这些条件：

- 输出 Token 的定义：按 chunk 数、按 `usage.completion_tokens` 还是按 tokenizer 编码数。mock 的 chunk 数等于 `tokens` 参数，但真实接口可能一个 chunk 包含多个 Token。
- 输入长度分布：提示词长度不同会导致 TTFT 不同，即使 TPOT 接近。
- 是否流式：非流式接口的总耗时接近流式接口的 total，但没有可感知的首字收益。
- 客户端读取方式：用 `readline()`、`iter_content()` 还是一次性 `read()`，会影响记录到的时间。
- 失败与重试：失败请求是否从统计里排除、是否重试、重试次数如何记。
- 并发/连接池：连接复用、HTTP 版本、读取缓冲区都会影响几毫秒到几十毫秒的差异。

这些条件不写清楚，两个 TPS 数字相减没有意义。

## 7. 上下文长度与并发对指标的影响

### 7.1 先分清 prefill 与 decode

大模型一次生成通常分两段：

- prefill：处理输入上下文，计算 KV 缓存。输入越长，这一步越重，主要影响 TTFT。
- decode：一个 Token 一个 Token 地生成。每一步的计算量与当前已生成长度、批处理和显存带宽有关，主要影响 TPOT。

本地语料 `corpus/yuque/md/021-dv184ghze5c973ie.md:294-302` 把长上下文的影响归为注意力复杂度上升、KV 缓存占用增加、显存不足风险和性能拐点；`corpus/yuque/md/021-dv184ghze5c973ie.md:304-312` 把退化分为平稳期、缓慢下降期、急剧下降期，超过拐点后响应时间会明显恶化。这些是模型层面的趋势，不是本机 mock 的行为。

`LLMStream` 没有输入参数，`labs/_shared/llm_stream.py:21-34` 里只有固定的 `ttft_ms`、`tpot_ms`、`tokens`。所以它测不出“上下文从 4K 涨到 32K 后 TTFT 变高”。要演示这个趋势，得看 `labs/ch48-token-perf/ch48_cases.py:75-77` 的示例曲线：

```python
def degrade_curve(context_sizes, base_ttft=100.0, per_1k=25.0):
    return [(size, round(base_ttft + per_1k * size / 1000, 2))
            for size in context_sizes]
```

代码注释明确写着这是示例系数，不是厂商实测值（`labs/ch48-token-perf/ch48_cases.py:76`）。在本机运行 `labs/ch48-token-perf/ch48_cases.py` 的 `demo` 会打印：

```text
    500 tokens -> TTFT 112.5 ms
   4000 tokens -> TTFT 200.0 ms
  32000 tokens -> TTFT 900.0 ms
 128000 tokens -> TTFT 3300.0 ms
```

按这个示例模型，128K 上下文的 TTFT 是 3.3 秒，而 500 Token 只有 112.5ms。它只表达“长上下文让首包变慢”的方向，不表示所有模型都按每 1K 增加 25ms 线性增长。真实服务的 prefill 可能分块、并行、受批处理影响，也可能是非线性曲线，必须实测。

### 7.2 并发不是“线程多就快”

`labs/ch48-token-perf/ch48_cases.py:49-72` 的 `simulate_load()` 演示了一个最小排队模型：

```text
service = ttft + tpot × (tokens - 1)          # 单个请求服务时间
batch = i // capacity                         # 第几批
wait = batch × service                        # 前面批次占用的时间
total = wait + service
成功 = total <= timeout_ms
```

参数默认 `ttft=120`、`tpot=18`、`tokens=12`、`timeout=800`，服务时间是 318ms。运行该文件的 demo：

```text
== 并发 8，容量 4 ==
latencies: [318.0, 318.0, 318.0, 318.0, 636.0, 636.0, 636.0, 636.0]
avg: 477.0 p95: 636.0 成功率: 1.0

== 并发 16，容量 4（QPS 高但大量超时）==
p95: 1272.0 成功率: 0.5
```

8 个请求分两批，每批 4 个，最后一批总耗时 636ms，没有超过 800ms；16 个请求分四批，第四批要等 3×318 = 954ms 才开始，总耗时 1272ms，超过超时线。结果是成功率高但 P95 从 636ms 涨到 1272ms，最后一半请求超时。

这个模型是单批串行框架，不含批处理优化、连接池、GC 或真实 GPU 调度，但已经说明一个关键区别：**并发超过容量后，新增并发先增加排队，不一定增加服务能力**。在流式场景，这种排队同时抬高 TTFT（新请求等开始）和 TPOT（已有流可能被资源竞争拖慢）。只看总 QPS 会把“排队后的大量失败”误当成“系统很忙”。

### 7.3 冷启动与上下文压力要单独测

`labs/ch48-token-perf/ch48_cases.py:80-81` 用 `cold_start(first, warm)` 计算首次与热启动的差值，demo 给出 `first=950`、`warm=130`、`penalty=820`（单位毫秒，示例值）。`LLMStream` 的 `ttft_ms` 是固定值，第一次请求和后面的请求没有区别，所以它覆盖不了冷启动。真实模型服务可能有加载权重、编译图、初始化推理引擎、预热缓存等过程，压测方案要明确“测冷启动还是稳定态”，不能把冷启动平均进稳定态。

同理，输入长度和输出长度要分开做矩阵。`LLMStream` 的 `tokens` 只控制输出，`latency_ms()` 只依赖 TTFT/TPOT/输出 Token 数（`labs/_shared/llm_stream.py:36-38`），不反映输入长度。要测上下文，必须在真实服务上选择至少三个输入长度点，例如 500、4K、32K，并记录模型名、量化方式、并发数和批处理配置；否则“上下文影响”只是猜测。

### 7.4 排障方向：TTFT 高还是 TPOT 高

把指标拆开后，排查方向会清楚很多：

| 现象 | 更可能的位置 | 先查什么 |
| --- | --- | --- |
| TTFT 高，TPOT 正常 | 排队、冷启动、输入 prefill、首包链路 | 并发阶段、输入长度分布、服务是否在预热、代理/网关首包缓冲 |
| TTFT 正常，TPOT 高 | decode 阶段、显存带宽、批大小、输出长度 | 并发数、批处理配置、GPU/显存、输出 Token 长度 |
| 两者都高 | 整体容量不足或服务退化 | 压测梯度、错误率、资源利用率、是否触发拐点 |
| 平均值正常，P95 差 | 长尾请求或偶发排队 | 原始请求分布、分位数、慢请求的输入/输出长度 |

这张表是排查顺序的建议，不是自动归因器。真实原因要通过指标、日志和资源曲线验证；`LLMStream` 只能验证采集和计算链路是否正确，不能提供线上归因证据。

## 8. 一次可信的流式 LLM 压测应该怎么组织

把前面的口径落地，压测方案可以按下面的顺序写：

1. **定义场景**：短问答、长文生成、多轮对话分别建模，分别规定输入/输出长度分布。不要用一个“平均请求”覆盖三种完全不同的负载。
2. **定义指标口径**：TTFT 从发请求到第几个事件；TPOT 是否排除首包；TPS 是端到端还是解码阶段；成功是否要求收到结束标记。把这些写成一句话，放进报告头。
3. **确定阈值**：阈值来自业务，不照搬样例。示例可以写成 TTFT P95、TPOT P95、错误率、总耗时 P95 四项，但必须标注是示例。
4. **先小流量 smoke**：确认鉴权、协议、流解析和统计逻辑都跑通，再放大并发。`LLMStream` 的六条测试就是本地 smoke；真实服务至少先用个位数并发跑一小批。
5. **做并发梯度**：例如 1 → 4 → 8 → 16 → 32 并发，每级观察 TTFT、TPOT、错误率、Token 吞吐和资源曲线。并发到某个点后总吞吐不涨、延迟上涨，就是容量拐点的候选。
6. **单独测上下文和冷启动**：按 500、4K、32K、128K（或业务实际档位）测 TTFT；冷启动和稳定态分开记。不要把冷启动和长上下文叠成一组，否则无法归因。
7. **保留原始数据**：每条请求的 `ttft_ms`、`total_ms`、`tokens`、状态、是否收到结束标记都要能回查。只留一个平均值，后面无法算 P95，也无法复核失败样本。
8. **报告四项以上**：成功率、TTFT 分位、TPOT 分位、Token 吞吐；如果业务关心总耗时，再加总耗时 P95。结论要能拆回请求数和 Token 数，不能只写“QPS 翻倍”。

一个本地可执行的验收基线可以先用 mock 跑通：

```text
数据来源：labs/_shared/llm_stream.py 的 LLMStream
固定参数：ttft_ms=80, tpot_ms=25, tokens=8, fail_times=1
验证点：
  1. 首个请求 503，后续请求 200
  2. 首个 data 行约 80ms 到达
  3. 第 8 个 data 行之后出现 [DONE]
  4. 成功请求 8 个 Token 的总耗时约 255ms 加上 HTTP 开销
  5. stats_for 只对成功样本聚合
```

这只验证“测量系统自身是通的”，不提供真实模型的容量数字。

## 本章实操

### 实操一：运行流式 mock 的测试

```powershell
cd E:\ailearning\shenle-ai-qa
.venv\Scripts\python.exe -m pytest labs\perf-06-llm-stream -v --durations=10
```

真实输出（完整测试列表和耗时）：

```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-8.3.4, pluggy-1.7.0 -- E:\ailearning\shenle-ai-qa\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: E:\ailearning\shenle-ai-qa
configfile: pytest.ini
plugins: locust-2.48.0
collected 6 items

labs/perf-06-llm-stream/test_llm_stream.py::test_latency_and_tps_math PASSED [ 16%]
labs/perf-06-llm-stream/test_llm_stream.py::test_stream_returns_sse_chunks_and_done PASSED [ 33%]
labs/perf-06-llm-stream/test_llm_stream.py::test_first_chunk_waits_ttft_and_tpot_spacing PASSED [ 50%]
labs/perf-06-llm-stream/test_llm_stream.py::test_fail_times_returns_503_then_success PASSED [ 66%]
labs/perf-06-llm-stream/test_llm_stream.py::test_stats_for_averages PASSED [ 83%]
labs/perf-06-llm-stream/test_llm_stream.py::test_stats_for_single_token_has_zero_tpot PASSED [100%]

============================== slowest 10 durations ==============================
0.52s call     labs/perf-06-llm-stream/test_llm_stream.py::test_stream_returns_sse_chunks_and_done
0.51s call     labs/perf-06-llm-stream/test_llm_stream.py::test_first_chunk_waits_ttft_and_tpot_spacing
0.51s call     labs/perf-06-llm-stream/test_llm_stream.py::test_fail_times_returns_503_then_success

(7 durations < 0.005s hidden.  Use -vv to show these durations.)
============================== 6 passed in 1.66s ==============================
```

验收点：6 passed；慢的三条各约 0.5 秒，原因见第 4.3 节，不要把测试总耗时当成生成耗时。

### 实操二：实际请求、读首包并统计

```powershell
@'
import json, sys, time, urllib.error, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path("labs/_shared").resolve()))
from llm_stream import LLMStream, stats_for

stream = LLMStream(ttft_ms=80, tpot_ms=25, tokens=8, fail_times=1)

def call(base):
    start = time.perf_counter()
    req = urllib.request.Request(base + "/v1/chat/completions",
        data=json.dumps({"stream": True}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=5)
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "body": exc.read().decode()}
    first = None
    n = 0
    for line in resp:
        if not line.startswith(b"data:"):
            continue
        payload = line[5:].strip()
        if payload == b"[DONE]":
            break
        n += 1
        if first is None:
            first = (time.perf_counter() - start) * 1000
    total = (time.perf_counter() - start) * 1000
    return {"status": resp.status, "ttft_ms": round(first, 1),
            "total_ms": round(total, 1), "tokens": n}

with stream.serve() as base:
    print("bad once :", call(base))
    rows = [call(base), call(base)]
print("ok twice :", rows)
print("stats_for:", stats_for(rows))
'@ | .venv\Scripts\python.exe -
```

真实输出：

```text
bad once : {'status': 503, 'body': '{"error": "overloaded"}'}
ok twice : [{'status': 200, 'ttft_ms': 81.6, 'total_ms': 261.6, 'tokens': 8}, {'status': 200, 'ttft_ms': 82.6, 'total_ms': 261.7, 'tokens': 8}]
stats_for: {'ttft_avg_ms': 82.1, 'tpot_avg_ms': 25.650000000000002, 'tps_avg': 30.575196988871866, 'count': 2}
```

验收点：第一个请求是 503；两个成功请求的首包都在 80ms 附近；`tokens=8`；TPOT 和 TPS 按实测值计算。不同机器、不同负载下小数位会变，结论口径不变。

### 实操三：看长上下文与并发的示例曲线

```powershell
$env:PYTHONIOENCODING='utf-8'
.venv\Scripts\python.exe labs\ch48-token-perf\ch48_cases.py
```

真实输出：

```text
== 单请求 == {'ttft': 120, 'tpot': 18, 'total': 318, 'tokens': 12}
校验: total == ttft + tpot*(n-1) -> 318

== 并发 8，容量 4 ==
latencies: [318.0, 318.0, 318.0, 318.0, 636.0, 636.0, 636.0, 636.0]
avg: 477.0 p95: 636.0 成功率: 1.0

== 并发 16，容量 4（QPS 高但大量超时）==
p95: 1272.0 成功率: 0.5

== 上下文退化 ==
    500 tokens -> TTFT 112.5 ms
   4000 tokens -> TTFT 200.0 ms
  32000 tokens -> TTFT 900.0 ms
 128000 tokens -> TTFT 3300.0 ms

== 冷启动 == {'first': 950, 'warm': 130, 'penalty': 820}

== 成本（示例价）== 0.0128 元
```

验收点：这是示例模型，不是厂商实测。它能说明公式、排队和拐点的方向，不能用来回答真实模型的容量问题。

## 常见坑

1. **TPOT 公式乘了 `tokens` 而不是 `tokens - 1`。**
   原因：第一个 Token 的等待已经算在 TTFT 里，后续只有 `n-1` 个间隔。`labs/_shared/llm_stream.py:36-38` 和 `labs/_shared/llm_stream.py:116` 都用 `tokens - 1`；测试 `labs/perf-06-llm-stream/test_llm_stream.py:25-29` 用 3 Token、100ms/50ms 断言总耗时 200ms，能直接抓住这个错。

2. **把 TPS 定义成 `1 / TPOT`。**
   原因：代码的 `tps()` 是 `tokens / total`，包含 TTFT（`labs/_shared/llm_stream.py:40-42`）；`stats_for` 的 `tps_avg` 也用 `tokens / total`（`labs/_shared/llm_stream.py:118`）。首包等待占比大时，两个值差距明显，混用会让报告前后矛盾。

3. **用 `resp.read()` 或等 `readlines()` 结束再记首包时间。**
   原因：`read()` 等到流结束才返回，测到的是总耗时；TTFT 必须在读取第一个内容块时记录。测试 `labs/perf-06-llm-stream/test_llm_stream.py:46-57` 用 `resp.readline()` 抓首行，这是能测出真实首包的前提。

4. **把 `fail_times` 当成“随机失败率”或“固定某些用户失败”。**
   原因：`consume_failure` 是服务级共享计数，前 `fail_times` 次 POST 依次失败，之后全成功，见 `labs/_shared/llm_stream.py:44-49`。它用于测“失败后恢复”，不是按概率、按账号或按接口注入。

5. **把 503 样本传给 `stats_for`。**
   原因：`stats_for` 不检查状态码，只读字典字段；失败字典缺字段时用 0 补齐，结果 `count` 增加而均值被稀释。`labs/_shared/llm_stream.py:111-118` 没有过滤逻辑，调用方必须先筛选成功样本。

6. **用 `stats_for` 的均值代替 P95。**
   原因：`stats_for` 只返回平均 TTFT、平均 TPOT、平均 TPS 和 count，见 `labs/_shared/llm_stream.py:120-124`。平均 TTFT 正常不能证明 P95 正常，SLO 通常按分位数；要算分位得保留每条样本或使用分位统计。

7. **看到 HTTP 200 就记为成功。**
   原因：流式请求可能先返回 200，再在中途断开或超时。本仓库 mock 的失败发生在写 200 之前（`labs/_shared/llm_stream.py:63-75`），测试没有覆盖“200 后中断”；真实压测要把 `[DONE]`/结束事件、连接异常和内容完整性纳入成功判定。

8. **把线程数增加当成容量增加。**
   原因：`ThreadingHTTPServer` 为每个请求开线程（`labs/_shared/llm_stream.py:93-95`），没有模型容量限制；真实服务受 GPU、显存和批处理限制，超过容量后 TTFT/TPOT 会上升或超时。用 mock 的线性并发结果去承诺生产容量，会严重高估。

9. **把 `tokens == 1` 的 TPOT=0 混入正常均值。**
   原因：单 Token 没有“后续 Token 间隔”，代码约定 TPOT 为 0（`labs/_shared/llm_stream.py:116`）。这个 0 表示“无间隔可测”，不是生成速度无限快；聚合成均值前要单独处理或排除。

10. **拿不同输出长度的两次 TPS 直接比较。**
    原因：TPS 的分母包含总时间，输出越长，TTFT 占比越小，TPS 越接近解码速度；输出长度不同，端到端 TPS 的变化可能来自结构差异而非模型变快。比较时必须固定或分层输出长度分布。

11. **把 `ttft_ms_first` 当成动态测量值。**
    原因：`labs/_shared/llm_stream.py:32` 只是在初始化时把 `ttft_ms` 复制给 `ttft_ms_first`，代码里没有后续更新逻辑；它记录的是参数副本，不是每次请求的实测首包。真正测量首包要从客户端按首个 `data:` 行计时。

12. **把测试总耗时 1.66 秒解释成模型延迟。**
    原因：三条 serve 测试各约 0.5 秒，主要来自 `ThreadingHTTPServer` 关闭时对 `serve_forever` 轮询的等待（`labs/_shared/llm_stream.py:93-101`），不是 mock 的 `sleep` 总时长。生成延迟应按每次请求的首包和总耗时单独看。

## 自测

1. 请求参数为 TTFT=100ms、TPOT=50ms、3 个输出 Token，按本仓库公式，总耗时和端到端 TPS 各是多少？
2. 输出 5 个 Token，TTFT=120ms，总耗时=320ms，TPOT 和 TPS 分别是多少？
3. 两条样本分别为 `ttft=100,total=300,tokens=5` 和 `ttft=200,total=500,tokens=5`，`stats_for` 返回的 `tpot_avg_ms` 与 `tps_avg` 是多少？合并计算 TPS 是多少？
4. `LLMStream(fail_times=1)` 启动后连续发 3 个请求，各自的状态码是什么？为什么？
5. 为什么测试里三个带 `serve()` 的用例都耗时约 0.5 秒，而 `ttft_ms` 只有几毫秒到几十毫秒？
6. 为什么一个流式请求只看到 HTTP 200 不能直接算成功？
7. 上下文长度从 4K 涨到 32K，最直接影响 TTFT 还是 TPOT？请说出理由。
8. `tokens=1` 时 TPOT 为 0，这个 0 应该怎样写进报告，为什么不能直接与多 Token 请求求平均？

## 附：自测答案

1. 总耗时 `100 + 50 × (3-1) = 200ms`；端到端 TPS `3 / 0.2 = 15 tokens/s`。如果写 `1/TPOT` 会得到 20 tokens/s，那是解码阶段口径，不是本仓库 `tps()` 的口径。
2. TPOT `(320-120)/(5-1)=50ms`；TPS `5 / 0.32 = 15.625 tokens/s`。
3. 第一条 TPOT `(300-100)/4=50ms`、TPS `5/0.3=16.667`；第二条 TPOT `(500-200)/4=75ms`、TPS `5/0.5=10`。`stats_for` 等权平均得 `tpot_avg_ms=62.5`、`tps_avg≈13.333`。合并计算 `(5+5)/(0.3+0.5)=12.5 tokens/s`，与等权平均不同，报告里不能互换。
4. 依次是 503、200、200。`consume_failure()` 在锁内把 `_failed` 从 0 加到 1，只有第一次满足 `_failed < fail_times`；后面 `_failed` 已等于 1，不再失败，见 `labs/_shared/llm_stream.py:44-49`。这个计数是服务级、按请求顺序消耗的。
5. 因为每个 `with stream.serve()` 退出时会调用 `httpd.shutdown()`，而 `ThreadingHTTPServer` 的 `serve_forever()` 默认每 0.5 秒轮询一次，关闭要等轮询。测试里的生成 sleep 只有几十毫秒，不能把 0.5 秒算进 TTFT 或 TPOT。
6. 因为 HTTP 状态行只表示响应头已成功返回。流式接口在 200 之后仍可能中途断开、超时或发错误事件，内容可能只有半截。成功判定要读完整流、确认结束标记和必要内容，不能只看状态码。
7. 最直接影响 TTFT。输入变长会增加 prefill 的计算和 KV 缓存处理，首 Token 出现得更晚；TPOT 也会因资源竞争和批处理间接变化，但“上下文太长导致首包变慢”首先落在 TTFT。这个方向与本地语料 `corpus/yuque/md/021-dv184ghze5c973ie.md:294-302` 的描述一致，具体幅度要实测。
8. 应写成“单 Token 请求，无后续 Token 间隔可测”或单独建组，不参与多 Token 的 TPOT 平均。代码把 TPOT 记为 0（`labs/_shared/llm_stream.py:116`），如果混入平均，会把整体 TPOT 拉低，让报告看起来比实际快。

## 学生常问

**Q：为什么不直接连真实大模型测，反而要写一个 mock？**

A：两者测的东西不同。mock 没有模型推理的不确定性，能稳定验证 SSE 协议、首包计时、503 分支和统计公式，测试才能又快又确定；真实模型用于容量和阈值判断。先用 mock 把测量工具校准，再换真实服务，才能分清“模型慢”还是“测量代码慢”。本仓库用 `LLMStream` 和 `labs/perf-06-llm-stream/test_llm_stream.py` 完成了前者。

**Q：TTFT 和 TPOT 哪个更重要？**

A：看用户在意什么。首字等待决定“什么时候开始看到答案”，TPOT 决定“看到后是否流畅”。短回答可能 TTFT 占比更大，长文生成则 TPOT 影响更持久。SLO 通常两者都写，且都要看分位。本地语料的 1 秒和 50–150ms 只是经验参考（`corpus/yuque/md/021-dv184ghze5c973ie.md:278-282`、`corpus/yuque/md/021-dv184ghze5c973ie.md:288-292`），不是必须照抄的阈值。

**Q：为什么 TPS 不只是 `1 / TPOT`？**

A：因为代码的 TPS 包含首包等待。`labs/_shared/llm_stream.py:40-42` 用 `tokens / total_s`，分母既有 TTFT 又有生成时间；`1/TPOT` 只反映首包之后的生成阶段。输出越短，首包占比越大，差得越多。报告里应把口径写全，例如“端到端 TPS（含 TTFT）”。

**Q：怎么把流式测试接到 Locust 上？**

A：普通 Locust HTTP 请求的统计是请求级耗时，本仓库普通链路读取的是 CSV 的 `50%/95%/99%` 列（`labs/_shared/perf_report.py:152-157`），没有首包字段。接流式接口时，需要在客户端逐行读取响应并记录首个 `data:` 行，再把 TTFT、TPOT、Token 数作为自定义指标输出；或者先在应用层写一个小的并发脚本，验证测量口径后再接压测工具。仅把 SSE 当普通 JSON 请求读，会得到一个总分位，丢掉首包信息。

**Q：结果里出现 `count=0` 或全 0，算通过吗？**

A：不算。`stats_for([])` 返回全 0（`labs/_shared/llm_stream.py:106-107`），这只能说明没有样本，不能说明性能好。压测门禁要把“没有请求样本”判为不通过；本仓库普通压测的 `gate()` 在 `labs/_shared/perf_report.py:35-37` 已经这样做，返回“没有请求样本，无法判定”。

## 面试题

**Q1：如果让你为一个流式大模型接口设计压测方案，你会报哪些指标？怎么定义？**

A1：先明确场景和输入/输出 Token 分布，再同时报：成功率（需定义流完整）、TTFT（发请求到首个有效 Token）、TPOT（首个之后每 Token 平均间隔）、端到端总耗时、Token 吞吐（每秒实际产出 Token 数）、并发会话数。每个指标都给出分位（至少 P50/P95/P99），并注明 TTFT 的起点是否包含建连、TPS 是否包含首包。示例阈值由业务确认，不照搬经验值。最后按并发梯度找拐点，并做冷启动和长上下文分组。

**Q2：线上反馈“大模型变慢了”，但整体 QPS 没下降。你怎么拆？**

A2：先看 TTFT 和 TPOT 的分位，不要只看平均。TTFT 升高而 TPOT 正常，优先查排队、输入长度增长、冷启动、首包链路和网关缓冲；TTFT 正常而 TPOT 升高，查 decode 阶段、批处理、显存带宽和输出长度；两者都升高，看整体容量、错误率和资源利用率。还要按请求分组比较输入/输出 Token 数，避免把“请求变长”误判成“模型变慢”。最后用同模型、同输入长度分布复测。

**Q3：流式压测里，为什么 HTTP 200 不能作为成功标准？失败类型怎么分类？**

A3：状态码只覆盖响应头。流式响应在 200 之后仍可能超时、断连、发错误事件或中途只返回部分内容，所以成功标准至少要包括连接正常结束、收到结束标记和内容有效。失败类型可以分：连接失败、非 2xx、超时、流中断、空内容、Token 数不足/异常。每类都单独计数，避免把半截答案算进成功率。

**Q4：并发从 10 提到 50，Token 吞吐只涨了一点，延迟却明显上涨。这个现象怎么解释？**

A4：大概率已经进入容量受限区。并发继续增加时，请求先在队列里等，TTFT 被抬高；解码资源被更多流分时，TPOT 也会变长；超过超时线后失败率上升，吞吐不增反降。本地 `labs/ch48-token-perf/ch48_cases.py:49-72` 的容量模型演示了同一类现象：并发 8 时全部成功，并发 16 时成功率降到 0.5、P95 升到 1272ms。真实服务还要看 GPU、批处理和连接池，不能只凭线程曲线下结论。

**Q5：为什么要在同一份报告里同时写请求数和 Token 数？**

A5：因为两个数可以互相校验，也回答不同的容量问题。请求数回答“系统每秒处理多少用户请求”，Token 数回答“每秒产出多少内容”，后者才和算力消耗直接相关。100 QPS×20 Token 与 10 QPS×500 Token 都能得到 2000 或 5000 Token/s，但用户量、GPU 占用和 TPOT 完全不同。报告只写其中一个，容易被误读。

## 延伸知识

- **SSE（Server-Sent Events）的解析**：本仓库只用了 `data:` 和结束标记；真实协议还会有空行分隔事件、注释行、`event:`/`id:`/`retry:`、多行 data 拼接和重连语义。解析时按事件边界处理，不要按行数硬编码第几个块。
- **Token 计数与内容块不是一回事**：mock 的一个块正好是一个 Token（`labs/_shared/llm_stream.py:81-85`），真实模型一个 SSE chunk 可能包含多个 Token，也可能先发空 delta。统计 TPS 前要约定 Token 来源：服务端 usage、本地 tokenizer 还是 chunk 计数。
- **P95/P99 与样本量**：均值稳定不代表分位稳定；样本太少时 P99 可能只是单个慢请求。做分位数报告要写清样本量、采集窗口和是否包含失败请求。
- **排队论视角**：并发超过容量后，等待时间会快速增加。用固定容量、固定服务时间的模型可以算出拐点（`labs/ch48-token-perf/ch48_cases.py:49-72`），真实系统的服务时间受上下文长度和批处理影响，需要多次实验建模。
- **长上下文与 KV 缓存**：输入长度增加不仅影响 prefill 时间，也增加显存占用；显存紧张会影响并发能力，甚至在达到某一点后触发 OOM。压测应当同时记录上下文长度档位、并发数和 OOM/超时错误，才能定位拐点。
