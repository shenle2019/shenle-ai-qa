export const basics = `name = "李明"
scores = [85, 92, 78]
total = sum(scores)
print(f"{name} 的总分 {total}，平均 {total / len(scores):.1f}")
`

export const collections = `orders = [
    {"id": 1, "status": "paid", "qty": 2},
    {"id": 2, "status": "new", "qty": 5},
    {"id": 3, "status": "paid", "qty": 3},
]

paid = [o["id"] for o in orders if o["status"] == "paid"]
print("已支付订单:", paid)
print("已支付件数:", sum(o["qty"] for o in orders if o["status"] == "paid"))
`

export const decorator = `import time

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
`

export const exception = `def parse_int(raw):
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{raw!r} 不是整数") from exc

for value in ["42", "3.14"]:
    try:
        print(value, "->", parse_int(value))
    except ValueError as err:
        print("失败:", err, "| 原因:", repr(err.__cause__))
`

export const contextWindow = `LIMIT = 40  # 假设模型上下文只放得下 40 个字符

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
`

export const tokenLatency = `TTFT_MS = 320   # 首 token 到达时间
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
`

export const grrLoop = `THRESHOLD = 0.9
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
`

export const taskSpec = `SPEC = {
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
`

export const platformConfig = `MASK = "***"
SECRET_HINTS = ("password", "passwd", "secret", "token", "api_key", "authorization", "cookie")


class ConfigError(RuntimeError):
    """配置层错误：变量没设、又没有默认值。"""


def expand_once(text, env):
    """把 \${VAR} / \${VAR:-默认} 换成最终值；取不到就抛错，绝不塞空串。"""
    out, i = "", 0
    while True:
        start = text.find("\${", i)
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
    "base_url": "\${BASE_URL}/v1",
    "timeout_ms": "\${TIMEOUT_MS}",
    "retries": "\${RETRIES:-2}",
    "headers": {
        "Authorization": "Bearer \${API_TOKEN}",
        "X-Trace": "\${TRACE_ID:-local}",
    },
}

config = mask_tree(expand(RAW, ENV))
print("base_url =", config["base_url"])
print("retries =", config["retries"], "| timeout_ms =", config["timeout_ms"])
print("Authorization =", config["headers"]["Authorization"])
print("X-Trace =", config["headers"]["X-Trace"])

try:
    expand("\${MISSING_KEY}", ENV)
except ConfigError as exc:
    print("没设又没默认值 →", exc)
`

export const platformAssets = `HTTP_METHODS = ("get", "post", "put", "patch", "delete")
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
`

export const platformExecutor = `class RunError(RuntimeError):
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
`

export const platformQueue = `
import heapq


class Dispatcher:
    """进程内调度：优先级队列 + 状态机。

    优先级数字小的先跑；同优先级按投递顺序（自增序号兜底，不靠时间字符串）。
    浏览器里起不了线程，所以这里把"出队顺序"演出来，worker 换成同步 drain。
    """

    def __init__(self):
        self.heap = []
        self.status = {}
        self.order = []
        self._seq = 0

    def submit(self, name, priority):
        self._seq += 1
        self.status[name] = "queued"
        heapq.heappush(self.heap, (priority, self._seq, name))
        return name

    def run_pending(self):
        """同步排空：真实现里是 worker 线程循环取，这里为了可读性直接跑完。"""
        while self.heap:
            priority, _, name = heapq.heappop(self.heap)
            self.status[name] = "running"
            self.order.append(name)
            self.status[name] = "passed"
        return self


d = Dispatcher()
for name, priority in [("下单回归", 5), ("健康检查", 1), ("支付回归", 2)]:
    d.submit(name, priority)

print("投递：", " → ".join(f"{n}({p})" for n, p in [("下单回归", 5), ("健康检查", 1), ("支付回归", 2)]))
print("此时状态：", d.status)
d.run_pending()
print("实际执行顺序：", " → ".join(d.order))
print("结束状态：", d.status)
`

export const platformReport = `from xml.sax.saxutils import escape, quoteattr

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
    return "\\n".join(lines)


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
            chunk += f'\\n    <failure message={quoteattr(r["error"])}>{message}</failure>'
        chunk += "\\n  </testcase>"
        body.append(chunk)
    head = f'<testsuite name={quoteattr(plan_name)} tests="{stats["total"]}" failures="{stats["failed"]}">'
    return '<?xml version="1.0" encoding="UTF-8"?>\\n' + head + "\\n" + "\\n".join(body) + "\\n</testsuite>"


print(to_markdown("回归计划", RESULTS))

xml = to_junit("回归计划", RESULTS)
print("---- 同一份结果，给 CI 看的前 3 行 ----")
for line in xml.splitlines()[:3]:
    print(line)
`

export const platformGate = `RULES = (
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
`

export const aiPromptInterface = `# 把 Prompt 当接口：同一意图，三种写法，只有一种可断言
CASES = [
    ("模糊", "帮我看看这个订单"),
    ("半明确", "查询订单 A100 的状态"),
    ("可断言", '查询订单 A100，只输出 JSON：{"status": str, "eta": str}'),
]


def assertable(spec):
    return "JSON" in spec or "输出" in spec


for kind, spec in CASES:
    print(f"{kind}: 可断言={assertable(spec)} | {spec[:24]}")

print()
print("判定：写不出一行 assert 的需求，等于没有验收标准")
`


export const aiLatencyBudget = `# TTFT / TPOT：端到端到底花在哪
TTFT_MS, TPOT_MS, TOKENS = 640, 22, 120

first = TTFT_MS
rest = TPOT_MS * (TOKENS - 1)
total = first + rest

print(f"首字等待 {first}ms，占 {first / total * 100:.0f}%")
print(f"续写 {TOKENS - 1} 个 token，每个 {TPOT_MS}ms → {rest}ms")
print(f"端到端 {total}ms")
print()

cps = 1000 / TPOT_MS * 1.5
print(f"出字速度 {cps:.1f} 字/秒（阅读速度约 7 字/秒）")
print("判定：TPOT 越低越贵，贴着阅读速度最划算")
`


export const aiRegressionDiff = `# 回归：两版 prompt 的逐条对比
OLD = {"怎么退款": "在订单页点退款，7 天到账", "物流到哪": "预计明日送达"}
NEW = {"怎么退款": "提交工单后 3 个工作日处理", "物流到哪": "预计明日送达"}


def kind(old, new):
    if old == new:
        return "一致"
    if any(k in new for k in ("暂不支持", "无法", "不清楚")):
        return "能力退化"
    return "语义偏移"


for q in OLD:
    k = kind(OLD[q], NEW[q])
    print(f"[{k}] {q}: {OLD[q][:12]} → {NEW[q][:12]}")

changed = [q for q in OLD if OLD[q] != NEW[q]]
print()
print(f"退化/偏移 {len(changed)} 条：{changed}")
print("判定：语义偏移最危险——断言全绿，结论已经错了")
`


export const aiRagRetrieval = `# RAG：先看召回，再怪模型
DOCS = {
    "refund": "退款签收后 7 天内申请，审核通过 3 个工作日到账",
    "shipping": "工作日 16 点前下单当日发货",
}
QUERIES = ["退款多久到账", "钱啥时候到", "今天天气"]


def score(query, text):
    # 极简相似度：查询字符在文档里的覆盖率（教学用，不是真向量）
    return sum(1 for ch in set(query) if ch in text) / len(set(query))


for q in QUERIES:
    ranked = sorted(((score(q, d), k) for k, d in DOCS.items()), reverse=True)
    top_score, top_doc = ranked[0]
    if top_score >= 0.5:
        print(f"{q}: top1={top_doc} 分数={top_score:.2f} → 用检索结果回答")
    else:
        print(f"{q}: top1={top_doc} 分数={top_score:.2f} → 拒答（低于阈值）")

print()
print("判定：答案不对先看 top1 分数，不够就拒答，别让模型硬编")
`

