"""给 playground 追加 ch47–ch50 的 4 段样例（写 samples.ts + playground.md 两处）。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "site" / ".vitepress" / "theme" / "samples.ts"
PAGE = ROOT / "site" / "labs" / "playground.md"
BT = chr(96)  # 反引号，避免和 TS 模板串冲突

PROMPT_INTERFACE = '''# 把 Prompt 当接口：同一意图，三种写法，只有一种可断言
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
'''

LATENCY_BUDGET = '''# TTFT / TPOT：端到端到底花在哪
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
'''

REGRESSION_DIFF = '''# 回归：两版 prompt 的逐条对比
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
'''

RAG_RETRIEVAL = '''# RAG：先看召回，再怪模型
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
'''

EXPORTS = [
    ("aiPromptInterface", PROMPT_INTERFACE),
    ("aiLatencyBudget", LATENCY_BUDGET),
    ("aiRegressionDiff", REGRESSION_DIFF),
    ("aiRagRetrieval", RAG_RETRIEVAL),
]

SECTIONS = [
    ("15. Prompt 是接口：写不出 assert 就是没需求", "aiPromptInterface", 360),
    ("16. 性能预算：首字、续写、端到端", "aiLatencyBudget", 320),
    ("17. 回归对比：一致、语义偏移、能力退化", "aiRegressionDiff", 340),
    ("18. RAG 检索：先看分数再怪模型", "aiRagRetrieval", 360),
]


def main() -> None:
    text = SAMPLES.read_text(encoding="utf-8").rstrip()
    for name, body in EXPORTS:
        if f"export const {name}" in text:
            print("skip existing", name)
            continue
        text += f"\n\nexport const {name} = {BT}{body}{BT}\n"
    SAMPLES.write_text(text + "\n", encoding="utf-8")
    print("samples.ts updated, chars", len(text))

    page = PAGE.read_text(encoding="utf-8")
    marker = "## 说明"
    if "## 15." in page:
        print("playground sections already present")
        return
    block = []
    for title, name, height in SECTIONS:
        block.append(f"## {title}\n\n<Playground :code=\"{name}\" :height=\"{height}\" />\n")
    page = page.replace(marker, "\n".join(block) + "\n" + marker, 1)
    PAGE.write_text(page, encoding="utf-8")
    print("playground.md updated")


if __name__ == "__main__":
    main()
