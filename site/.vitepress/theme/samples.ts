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
