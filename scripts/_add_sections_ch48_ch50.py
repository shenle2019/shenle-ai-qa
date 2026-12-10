"""给 ch48 / ch50 各补一节「真跑」内容，插在「## 自测」之前。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CH48 = """## 补一节：把耗时采集接到真实模型上

前面的数都是模拟器算的，这一节做真接：同一套指标，喂给真模型。代码在 `labs/ch48-token-perf/section_real_probe.py`，离线跑通、真实接口留了口子。

### 1. 采集器只做一件事：别在业务代码里散着计时

三条纪律：计时只发生在采集器里；调用器可注入（离线用慢函数、线上换 httpx）；采样结果进 `Sample` 而不是散落的 dict。

```python
@dataclass
class Sample:
    ttft_ms: int
    total_ms: int
    completion_tokens: int
    prompt_tokens: int

def reap(caller, prompts):
    samples = []
    for prompt in prompts:
        first, text, usage = caller(prompt)      # caller 返回「首字耗时 / 之后耗时 / usage」
        samples.append(Sample(first, first + text,
                              usage.get("completion_tokens", 0),
                              usage.get("prompt_tokens", 0)))
    return samples
```

`caller` 的返回约定决定了这套代码能不能换供应商：只要它交出「首字毫秒 + 其余毫秒 + usage」，OpenAI、通义、本地 vLLM 都是同一个入口。

### 2. 真实接口：非流式根本拿不到 TTFT

```python
req = urllib.request.Request(
    f"{base}/chat/completions",
    data=json.dumps({"model": model, "messages": [...], "max_tokens": 64}).encode(),
    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
)
start = time.perf_counter()
with urllib.request.urlopen(req, timeout=30) as resp:
    payload = json.loads(resp.read())
total_ms = round((time.perf_counter() - start) * 1000)
```

这一跑只得到 `total_ms` 和 `usage`。TTFT 必须 `stream=true`，否则你拿到的「响应时间」其实是「首字 + 全部 token + 网络往返」的一次总和。这是最常见的口径错误：**用非流式接口测出来的平均值，去和别人的 TTFT 比**。

本地跑（没有配 key 时会优雅跳过，不会报错）：

```text
摘要: {"n": 3, "ttft_p50": 120, "ttft_p95": 120, "total_p50": 216, "total_p95": 216, "tokens": 39, "tpot_ms": 8.0}
单条: [(120, 216), (120, 216), (120, 216)]
真实接口: {"skipped": "没有 LLM_API_KEY，跳过真实接口采集"}
```

### 3. 这三条必须写进报告

- **p50 和 p95 一起给**：只给均值等于把最差用户体验抹掉。
- **TTFT 与 TPOT 分开**：用户先感知首字，再感知吐字速度，两者优化手段不同。
- **写清采样条件**：并发数、输入长度、输出上限、是否流式，缺一项这组数就不可复比。

配了 key 之后，把 `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` 三个环境变量设上，同一份代码就能采真实耗时；采集结果建议连同 `model` 与时间戳一起入库，否则三个月后没人知道这份报告是哪个版本跑出来的。

"""

CH50 = """## 补一节：用 12 条评测集跑一遍召回和拒答

7.2–7.4 是单点实验，这一节把它们合成一份能重复跑的评测集：三个字段（问题 / 应命中文档 / 是否该拒答）、两个指标（recall@k、无关问题拒答率）。代码在 `labs/ch50-rag-eval/section_eval_set.py`。

```python
CASES = [
    ("退款多久到账", "refund", False),      # 应命中 refund
    ("钱什么时候退回来", "refund", False),  # 换个说法，考召回
    ("今天股票涨了吗", None, True),         # 无关问题，应当拒答
    ...
]
```

### 1. 先量基线：字面向量只有一半召回

```text
块数: 4 | 用例: 12
recall@1 = 0.5 （10 条应命中）
recall@2 = 0.5 （10 条应命中）
```

`recall@2` 和 `recall@1` 一样，说明不是「排在第 2 名」的问题，而是压根没进候选——这类差距靠调 `top_k` 救不回来。

### 2. 阈值不能解决召回，只会牺牲拒答

```text
阈值  recall@1  无关问题拒答率
0.0    0.5       0.0 （2 条无关问题）
0.12   0.5       0.0
0.3    0.5       0.5
0.45   0.5       1.0
0.6    0.1       1.0
```

阈值从 0.45 提到 0.6，拒答率没变（已经 100%），但 recall@1 从 0.5 塌到 0.1——**调阈值是拿召回换拒答**，它治不了「词不对」的病。所以顺序永远是：先提召回，再定阈值。

### 3. 加一层词表改写，召回从 50% 到 70%

```python
REWRITE = {"钱": "退款", "到账": "退回", "什么时候发货": "48 小时内发货", ...}

def rewrite(question):
    extra = [v for k, v in REWRITE.items() if k in question]
    return question + (" " + " ".join(extra) if extra else "")
```

```text
改写后 recall@1 = 0.7
  退款多久到账       -> refund    OK
  钱什么时候退回来     -> cancel    MISS
  什么时候发货       -> cancel    MISS
  刚下单能取消吗      -> shipping  MISS
  物流单号在哪看      -> shipping  OK
  发票怎么开        -> invoice   OK
```

三条 MISS 全是同一类原因：问题里没有能对上文档的书面词（「退回来」「发货」「刚下单」），词表没覆盖到。这就是「词表改写」的天花板——**覆盖得到的提召回，覆盖不到的必须换语义向量或加查询分解**，改词表永远追不上用户的口语。

### 4. 这份评测集怎么维护

- 新问题先进评测集再进知识库：先写「期望命中哪篇」，否则后面全是事后诸葛。
- 每次换 embedding / 改分块 / 调阈值都重跑这份集，把三个数（recall@1、拒答率、p50 检索耗时）记进版本表。
- 12 条太少，只够做冒烟；对外发布的结论至少 100 条，且要覆盖「同义改写 / 多跳 / 无关」三类。

"""

for name, block in [("notes/ch48-token-perf.md", CH48), ("notes/ch50-rag-eval.md", CH50)]:
    path = ROOT / name
    text = path.read_text(encoding="utf-8")
    marker = "## 自测"
    assert marker in text, name
    text = text.replace(marker, block + marker, 1)
    path.write_text(text, encoding="utf-8")
    print(name, "lines:", len(text.splitlines()))
