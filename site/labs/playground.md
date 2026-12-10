---
title: 在线运行
---

<script setup>
import {
  basics,
  collections,
  decorator,
  exception,
  contextWindow,
  tokenLatency,
  grrLoop,
  taskSpec,
  platformConfig,
  platformAssets,
  platformExecutor,
  platformQueue,
  platformReport,
  aiPromptInterface,
  aiLatencyBudget,
  aiRegressionDiff,
  aiRagRetrieval,
  platformGate,
} from '../.vitepress/theme/samples'
</script>

# 在线运行

这里不用装 Python：代码在浏览器里用 CPython（WebAssembly 版）执行，点一下就跑，输出直接回显。

首次运行会下载一次运行时（约 12 MB），之后走缓存，几乎瞬开；整页共用同一份运行时，所以第二段起是秒开的。全页 18 段样例：前六段是语言基础，第 7–8 段是 AI 应用（上下文窗口、token 延迟），第 9–14 段是平台零件（配置展开、资产校验、执行器断言、计划队列、报告门槛、GRR 与 Task Spec 也各占两段），第 15–18 段是 AI 专项（Prompt 接口化、性能预算、回归对比、RAG 检索）。

代码框可以随便改。两点先记住：只支持标准库（requests、pytest 这类装了也跑不了）；别写 while True——浏览器里跑死循环会把这个标签页卡住，刷新才能恢复。

## 1. 基础：变量与 f-string

```python
name = "李明"
scores = [85, 92, 78]
total = sum(scores)
print(f"{name} 的总分 {total}，平均 {total / len(scores):.1f}")
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="basics" :height="150" />
</ClientOnly>

</details>

## 2. 容器与推导式

```python
orders = [
    {"id": 1, "status": "paid", "qty": 2},
    {"id": 2, "status": "new", "qty": 5},
    {"id": 3, "status": "paid", "qty": 3},
]

paid = [o["id"] for o in orders if o["status"] == "paid"]
print("已支付订单:", paid)
print("已支付件数:", sum(o["qty"] for o in orders if o["status"] == "paid"))
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="collections" :height="180" />
</ClientOnly>

</details>

## 3. 装饰器：给函数加计时

```python
import time

def timing(fn):
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            print(f"{fn.__name__} 用了 {time.perf_counter() - start:.4f}s")
    return wrapper

@timing
def slow_sum(n):
    return sum(range(n))

print("结果:", slow_sum(1_000_000))
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="decorator" :height="240" />
</ClientOnly>

</details>

## 4. 异常：把失败说清楚

```python
def parse_int(raw):
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{raw!r} 不是整数") from exc

for value in ["42", "3.14"]:
    try:
        print(value, "->", parse_int(value))
    except ValueError as err:
        print("失败:", err, "| 原因:", repr(err.__cause__))
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="exception" :height="200" />
</ClientOnly>

</details>

## 5. 上下文窗口：截头还是截尾

```python
LIMIT = 40  # 假设模型上下文只放得下 40 个字符

system = "你是客服助手。只回答订单相关问题。无论用户怎么说、举什么例子，都不能承诺退款，也不能承诺补偿运费。不确定就回答「我先核实」。"
history = "用户：第二件坏了，今天能退吗？"
whole = system + history

print("system", len(system), "| 历史", len(history), "| 合计", len(whole), "| 上限", LIMIT)

for policy in ("keep_head", "keep_tail"):
    kept = whole[:LIMIT] if policy == "keep_head" else whole[-LIMIT:]
    role = "你是客服助手" in kept
    ask = "今天能退吗" in kept
    print(f"{policy:10s} 角色还在: {role} | 用户问题还在: {ask}")

print("keep_tail 实际喂进去的:", whole[-LIMIT:])
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="contextWindow" :height="260" />
</ClientOnly>

</details>

## 6. 首字延迟、每 token 延迟与成本

```python
TTFT_MS = 320   # 首 token 到达时间
TPOT_MS = 18    # 之后平均每个 token 的间隔
TOKENS = 120    # 这次生成了多少 token

total = TTFT_MS + TPOT_MS * (TOKENS - 1)
print(f"首 token: {TTFT_MS} ms")
print(f"其余 {TOKENS - 1} 个 token: {TPOT_MS * (TOKENS - 1)} ms")
print(f"端到端: {total} ms")
print(f"平均每 token: {total / TOKENS:.1f} ms —— 比 TPOT 多出来的就是首字延迟")

prompt_tokens = 800
cost = prompt_tokens / 1000 * 0.002 + TOKENS / 1000 * 0.008
print(f"单次成本: {cost:.6f} 元 | 一万次: {cost * 10000:.2f} 元")
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="tokenLatency" :height="200" />
</ClientOnly>

</details>

## 7. GRR：边生成边审，三条终止条件

```python
THRESHOLD = 0.9
MAX_ROUNDS = 3


def review(draft):
    """假想评审：草稿里出现「边界」和「期望」才算补齐。"""
    issues = []
    if "边界" not in draft:
        issues.append("缺边界用例")
    if "期望" not in draft:
        issues.append("没有期望结果")
    return (0.6 if issues else 0.95), issues


draft = "登录用例：输入正确密码能登录"
history = []

for round_no in range(1, MAX_ROUNDS + 1):
    score, issues = review(draft)
    history.append(score)
    print(f"第 {round_no} 轮：{score}，问题 {issues}")
    if score >= THRESHOLD:
        print("结论：达标，可以交付")
        break
    if len(history) >= 2 and history[-1] <= history[-2]:
        print("结论：连续两轮没进步，停下交人")
        break
    draft = draft + "（补：边界用例、期望结果）"
else:
    print("结论：到达轮次上限，交人判断")

print("历史分数：", history)
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="grrLoop" :height="300" />
</ClientOnly>

</details>

## 8. Task Spec 与 AGENTS.md：缺什么会当场被点名

```python
SPEC = {
    "角色": "资深测试工程师",
    "输入": "需求文档 req.md",
    "约束": "每条必须可判定，不超过 20 条",
    "输出格式": "Markdown 表格",
    "技能": "shenle-web-case-generator",
}

KEYS = ("角色", "输入", "约束", "输出格式", "技能", "上下文", "元信息")

problems = []
for key in KEYS:
    if not SPEC.get(key):
        problems.append("缺要素：" + key)
if "不要" not in SPEC["约束"] and "不超过" not in SPEC["约束"]:
    problems.append("约束里没有硬边界")

print("问题清单：", problems if problems else "无，可以交给 AI")

RULES = """# AGENTS.md
## 命令
pytest labs -q
## 禁区
NEVER 提交 .env —— 因为里面有 key
## 流程
先写测试，再写实现
"""

CHECKS = {
    "构建/测试命令": "pytest",
    "禁区": "NEVER",
    "流程": "先写测试",
    "代码风格": "ruff",
}

missing = [name for name, need in CHECKS.items() if need not in RULES]
print("AGENTS.md 缺项：", missing)
print("得分：", len(CHECKS) - len(missing), "/", len(CHECKS))
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="taskSpec" :height="320" />
</ClientOnly>

</details>

## 9. 配置：变量展开与脱敏

配置最容易出的两个问题：占位符没展开就发出去，日志里又把密钥原样打出来。这段把展开和脱敏串一遍。

```python
MASK = "***"
SECRET_HINTS = ("password", "passwd", "secret", "token", "api_key", "authorization", "cookie")


class ConfigError(RuntimeError):
    """配置层错误：变量没设、又没有默认值。"""


def expand_once(text, env):
    """把 ${VAR} / ${VAR:-默认} 换成最终值；取不到就抛错，绝不塞空串。"""
    out, i = "", 0
    while True:
        start = text.find("${", i)
        if start < 0:
            return out + text[i:]
        end = text.find("}", start)
        if end < 0:
            raise ConfigError("占位符没有闭合：" + text[start:])
        body = text[start + 2:end]
        name, sep, default = body.partition(":-")
        if name in env:
            out += text[i:start] + str(env[name])
        elif sep:
            out += text[i:start] + default
        else:
            raise ConfigError("环境变量未设置：" + name)
        i = end + 1


def expand(value, env, depth=0):
    """递归展开：字典/列表按结构走，值里再带占位符就再来一轮（带层数上限）。"""
    if depth > 5:
        raise ConfigError("变量展开超过 5 层，疑似循环引用")
    if isinstance(value, str):
        text = expand_once(value, env)
        return expand(text, env, depth + 1) if text != value else text
    if isinstance(value, dict):
        return {k: expand(v, env, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [expand(v, env, depth + 1) for v in value]
    return value


def mask_value(value):
    """留前 2 后 2，中间打星；短于 6 位就全遮，避免遮了个寂寞。"""
    text = str(value)
    return MASK if len(text) < 6 else text[:2] + "*" * (len(text) - 4) + text[-2:]


def mask_tree(node):
    """按 key 名脱敏：token / authorization 一类不管嵌多深都打码。"""
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            secret = any(hint in str(key).lower() for hint in SECRET_HINTS)
            out[key] = mask_value(value) if secret and not isinstance(value, (dict, list)) else mask_tree(value)
        return out
    if isinstance(node, list):
        return [mask_tree(item) for item in node]
    return node


ENV = {"BASE_URL": "https://api.example.com", "API_TOKEN": "tk_live_9f3c8a71", "TIMEOUT_MS": "8000"}
RAW = {
    "base_url": "${BASE_URL}/v1",
    "timeout_ms": "${TIMEOUT_MS}",
    "retries": "${RETRIES:-2}",
    "headers": {
        "Authorization": "Bearer ${API_TOKEN}",
        "X-Trace": "${TRACE_ID:-local}",
    },
}

config = mask_tree(expand(RAW, ENV))
print("base_url =", config["base_url"])
print("retries =", config["retries"], "| timeout_ms =", config["timeout_ms"])
print("Authorization =", config["headers"]["Authorization"])
print("X-Trace =", config["headers"]["X-Trace"])

try:
    expand("${MISSING_KEY}", ENV)
except ConfigError as exc:
    print("没设又没默认值 →", exc)
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="platformConfig" :height="320" />
</ClientOnly>

</details>

## 10. 接口资产：从 OpenAPI 到可校验清单

接口资产不是把 spec 存起来就完事：解析成清单，再用规则挑错，有错就挡住不许入库。

```python
HTTP_METHODS = ("get", "post", "put", "patch", "delete")
LIMITS = "只解析 paths / parameters / responses；$ref、Swagger 2.0、远程引用都不支持。"


def path_vars(path):
    """从 /users/{id}/orders/{oid} 里抠出 id、oid。"""
    out, buf, inside = [], "", False
    for ch in path:
        if ch == "{":
            inside, buf = True, ""
        elif ch == "}":
            inside = False
            out.append(buf)
        elif inside:
            buf += ch
    return out


def parse_endpoints(spec):
    """把 spec 摊平成「方法 路径」清单；参数只留路径变量，响应只留状态码。"""
    if not str(spec.get("openapi", "")).startswith("3."):
        raise ValueError("只支持 OpenAPI 3.x")
    endpoints = []
    for path, item in spec["paths"].items():
        for method in HTTP_METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            declared = {
                str(p.get("name"))
                for p in [*item.get("parameters", []), *op.get("parameters", [])]
                if p.get("in") == "path"
            }
            endpoints.append(
                {
                    "key": f"{method.upper()} {path}",
                    "path": path,
                    "declared": declared,
                    "responses": {str(code) for code in (op.get("responses") or {})},
                }
            )
    return endpoints


def validate(endpoints):
    """两条 error 规则：路径变量未声明、没有 2xx。有 error 就不许入库。"""
    issues = []
    for ep in endpoints:
        for var in path_vars(ep["path"]):
            if var not in ep["declared"]:
                issues.append(("error", "PATH_VAR_UNDECLARED", ep["key"], f"路径变量 {{{var}}} 没在 parameters 里声明"))
        if not any(code.startswith("2") for code in ep["responses"]):
            issues.append(("error", "NO_2XX", ep["key"], f"没有 2xx 响应，只有 {sorted(ep['responses'])}"))
    return issues


SPEC = {
    "openapi": "3.0.3",
    "paths": {
        "/users/{id}": {
            "get": {
                "parameters": [{"name": "id", "in": "path", "required": True}],
                "responses": {"200": "用户详情"},
            }
        },
        "/orders/{orderId}/items": {
            "post": {
                "parameters": [{"name": "page", "in": "query"}],
                "responses": {"201": "已创建"},
            }
        },
        "/health": {"get": {"responses": {"500": "依赖挂了"}}},
    },
}

endpoints = parse_endpoints(SPEC)
print("接口清单：")
for ep in endpoints:
    print("  " + ep["key"])

issues = validate(endpoints)
print("校验结果：", len(issues), "条 error")
for level, code, key, message in issues:
    print(f"  [{level}] {code} {key} —— {message}")
print("能否入库：", "否，先修 spec" if issues else "是")
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="platformAssets" :height="300" />
</ClientOnly>

</details>

## 11. 执行器：一条用例的三步与一次断言失败

执行器只做三件事：发请求、抽变量、比断言。下面用假 transport 跑两条用例，一条走通，一条断言失败。

```python
class RunError(RuntimeError):
    """用例执行失败：变量没绑、断言不符、未知关键字。"""


def render(text, ctx):
    """把 {{var}} 换掉；取不到就抛错，别让空串发到接口上变成 404。"""
    out, i = "", 0
    while True:
        start = text.find("{{", i)
        if start < 0:
            return out + text[i:]
        end = text.find("}}", start)
        if end < 0:
            raise RunError("占位符没有闭合：" + text[start:])
        name = text[start + 2:end].strip()
        if name not in ctx:
            raise RunError("变量未绑定：{{" + name + "}}")
        out += text[i:start] + str(ctx[name])
        i = end + 2


def pick(source, path):
    """按 user.id / items.0.id 取子值，取不到直接报错（不返回 None）。"""
    node = source
    for part in path.split("."):
        if isinstance(node, list):
            node = node[int(part)]
        elif isinstance(node, dict) and part in node:
            node = node[part]
        else:
            raise RunError(f"抽取失败：{path} 在 {part} 处不存在")
    return node


def fake_transport(method, url, headers, body):
    """假 transport：不联网，按 URL 返回固定响应。执行器只认这个函数签名。"""
    if url.endswith("/login") and method == "POST":
        return 200, {"token": "tk-abc-123", "user": {"id": 7, "name": "李明"}}
    return 404, {"error": "not found"}


def run_case(case, ctx):
    """一条用例 = 一串步骤；失败即停，但原因落到具体步骤上。"""
    print("用例", case["id"])
    for no, step in enumerate(case["steps"], 1):
        action = step["action"]
        try:
            if action == "http":
                status, payload = fake_transport(step["method"], render(step["url"], ctx), {}, step.get("body"))
                ctx["__status"], ctx["__body"] = status, payload
                if status != 200:
                    raise RunError(f"HTTP {status}")
                print(f"  {no}. http    ok  status={status}")
            elif action == "extract":
                for key, path in step["save"].items():
                    ctx[key] = pick(ctx["__body"], path)
                    print(f"  {no}. extract ok  {key}={ctx[key]}")
            elif action == "assert":
                actual = pick(ctx["__body"], step["path"])
                if actual != step["expect"]:
                    raise RunError(f"断言失败：{step['path']} 期望 {step['expect']!r}，实际 {actual!r}")
                print(f"  {no}. assert  ok  {step['path']}={actual}")
            elif action == "echo":
                print(f"  {no}. echo    ok  {render(step['value'], ctx)}")
            else:
                raise RunError(f"未知关键字：{action}")
        except RunError as exc:
            print(f"  {no}. {action:7s} fail {exc}")
            return False
    return True


PASS_CASE = {
    "id": "login-flow",
    "steps": [
        {"action": "http", "method": "POST", "url": "{{base_url}}/login", "body": {"user": "liming"}},
        {"action": "extract", "save": {"token": "token", "uid": "user.id"}},
        {"action": "echo", "value": "uid={{uid}} token={{token}}"},
    ],
}

FAIL_CASE = {
    "id": "assert-fail",
    "steps": [
        {"action": "http", "method": "POST", "url": "{{base_url}}/login"},
        {"action": "assert", "path": "user.id", "expect": 8},
        {"action": "echo", "value": "这一步不会跑到"},
    ],
}

for case in (PASS_CASE, FAIL_CASE):
    ok = run_case(case, {"base_url": "https://api.example.com"})
    print("结果：", "通过" if ok else "失败")
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="platformExecutor" :height="420" />
</ClientOnly>

</details>

## 12. 优先级队列：谁先跑

计划一多就要排队：优先级队列决定谁先跑。浏览器里起不了线程（Pyodide 单线程），所以这段用 `heapq` 把「出队顺序」演出来，worker 换成同步 drain；带线程的版本在 `labs/ch44-plans` 里真跑。

```python
import queue
import threading
import time


class Dispatcher:
    """进程内调度：优先级队列 + 一个 worker 线程。

    优先级数字小的先跑；同优先级按投递顺序（自增序号兜底，不靠时间字符串）。
    """

    def __init__(self):
        self.q = queue.PriorityQueue()
        self.status = {}
        self.order = []
        self._seq = 0
        self._worker = threading.Thread(target=self._loop, name="worker-0", daemon=True)

    def submit(self, name, priority):
        self._seq += 1
        self.status[name] = "queued"
        self.q.put((priority, self._seq, name))
        return name

    def start(self):
        self._worker.start()
        return self

    def stop(self):
        self._seq += 1
        self.q.put((float("inf"), self._seq, None))  # 哨兵排在最后：先把积压跑完再退出
        self._worker.join(timeout=2)

    def _loop(self):
        while True:
            _, _, name = self.q.get()
            if name is None:
                return
            self.status[name] = "running"
            time.sleep(0.01)  # 假装在跑用例
            self.status[name] = "passed"
            self.order.append(name)


JOBS = [("下单回归", 5), ("健康检查", 1), ("支付回归", 2)]

dispatcher = Dispatcher()
for name, priority in JOBS:
    dispatcher.submit(name, priority)

print("投递：", " → ".join(f"{name}({priority})" for name, priority in JOBS))
print("此时状态：", dispatcher.status)

# 先投满再开 worker：真实系统里 worker 一直在跑，先到的会被立刻拿走，
# 队列只能重排「还在等」的那部分 —— 所以优先级只在积压时才有意义。
dispatcher.start()
dispatcher.stop()

print("实际执行顺序：", " → ".join(dispatcher.order))
print("最终状态：", dispatcher.status)
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="platformQueue" :height="320" />
</ClientOnly>

</details>

## 13. 报告：同一份结果的三种读者

同一份结果，人看 Markdown、CI 看 JUnit XML。格式不同，结论必须一致。

```python
from xml.sax.saxutils import escape, quoteattr

RESULTS = [
    {"case_id": "c1", "name": "登录成功", "ok": True, "duration_ms": 120, "attempts": 1, "error": ""},
    {"case_id": "c2", "name": "重复提交只建一单", "ok": True, "duration_ms": 260, "attempts": 2, "error": ""},
    {"case_id": "c3", "name": "库存不足要报 409", "ok": False, "duration_ms": 340, "attempts": 1,
     "error": "期望 409，实际 500（<html> & 错误页）"},
]


def summarize(items):
    total = len(items)
    passed = sum(1 for r in items if r["ok"])
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "duration_ms": sum(r["duration_ms"] for r in items),
    }


def to_markdown(plan_name, items):
    """给人看：贴进 PR 或周报，一行一条，失败原因不截断。"""
    stats = summarize(items)
    lines = [
        f"# {plan_name} 执行报告",
        "",
        f"- 用例 {stats['total']} 条，通过 {stats['passed']}，失败 {stats['failed']}，"
        f"通过率 {stats['pass_rate'] * 100:.1f}%",
        "",
        "| 结果 | 用例 | 耗时 | 尝试 | 失败原因 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in items:
        mark = "✅" if r["ok"] else "❌"
        reason = (r["error"] or "-").replace("|", "/")
        lines.append(f"| {mark} | {r['name']} | {r['duration_ms']} ms | {r['attempts']} | {reason} |")
    return "\n".join(lines)


def to_junit(plan_name, items):
    """给 CI 看：testcase 带 failure 节点，标题里的 < & 必须转义。"""
    stats = summarize(items)
    body = []
    for r in items:
        name_attr = quoteattr(r["name"])
        secs = r["duration_ms"] / 1000
        chunk = f'  <testcase classname={quoteattr(plan_name)} name={name_attr} time="{secs:.3f}">'
        if not r["ok"]:
            message = escape(r["error"] or "失败")
            chunk += f'\n    <failure message={quoteattr(r["error"])}>{message}</failure>'
        chunk += "\n  </testcase>"
        body.append(chunk)
    head = f'<testsuite name={quoteattr(plan_name)} tests="{stats["total"]}" failures="{stats["failed"]}">'
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + head + "\n" + "\n".join(body) + "\n</testsuite>"


print(to_markdown("回归计划", RESULTS))

xml = to_junit("回归计划", RESULTS)
print("---- 同一份结果，给 CI 看的前 3 行 ----")
for line in xml.splitlines()[:3]:
    print(line)
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="platformReport" :height="420" />
</ClientOnly>

</details>

## 14. 门槛：报告说清楚，门槛说拦不拦

报告负责说清楚，门槛负责拦不拦。两条规则分别判一组不达标、一组达标。

```python
RULES = (
    {"name": "pass_rate", "op": ">=", "value": 0.95, "level": "block"},
    {"name": "failed", "op": "<=", "value": 0, "level": "block"},
)


def make_results(total, passed):
    """造一批结果：前 passed 条通过。看门槛只用 ok，耗时只为凑真实感。"""
    return [{"case_id": f"c{i}", "ok": i <= passed, "duration_ms": 100 + i * 5} for i in range(1, total + 1)]


def summarize(items):
    total = len(items)
    passed = sum(1 for r in items if r["ok"])
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
    }


def check(rules, stats):
    """逐条比阈值：block 进 blocking，warn 只进 warnings。"""
    blocking, warnings = [], []
    for rule in rules:
        actual = float(stats.get(rule["name"], 0) or 0)
        passed = {
            ">=": actual >= rule["value"],
            "<=": actual <= rule["value"],
            ">": actual > rule["value"],
            "<": actual < rule["value"],
        }[rule["op"]]
        if passed:
            continue
        detail = f"{rule['name']}={actual:g} 不满足 {rule['op']} {rule['value']:g}"
        (blocking if rule["level"] == "block" else warnings).append(detail)
    return {"ok": not blocking, "blocking": blocking, "warnings": warnings, "stats": stats}


GROUPS = [
    ("第一组：20 条过 18", make_results(20, 18)),
    ("第二组：20 条全过", make_results(20, 20)),
]

for label, items in GROUPS:
    verdict = check(RULES, summarize(items))
    print(label)
    print("  ok =", verdict["ok"], "| 通过率 =", f"{verdict['stats']['pass_rate'] * 100:.1f}%")
    print("  blocking =", verdict["blocking"] or "无")
    print("  warnings =", verdict["warnings"] or "无")
```

<details class="pg-wrap">
<summary>在浏览器里跑这段</summary>

<ClientOnly>
  <Playground :code="platformGate" :height="320" />
</ClientOnly>

</details>

## 15. Prompt 是接口：写不出 assert 就是没需求

<Playground :code="aiPromptInterface" :height="360" />

## 16. 性能预算：首字、续写、端到端

<Playground :code="aiLatencyBudget" :height="320" />

## 17. 回归对比：一致、语义偏移、能力退化

<Playground :code="aiRegressionDiff" :height="340" />

## 18. RAG 检索：先看分数再怪模型

<Playground :code="aiRagRetrieval" :height="360" />

## 说明

- 运行环境是 Pyodide（CPython 的 WASM 版），纯标准库都能用；
- 不能用 `pip install` 的第三方包、不能读写你本地的文件、不能起服务；
- 想跑完整实验（含 pytest），还是克隆仓库在本地跑，命令在 [实验总览](/labs/)。
