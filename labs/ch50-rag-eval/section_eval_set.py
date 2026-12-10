"""ch50 补节：建一份 12 条的小评测集，跑出 recall@k 与阈值曲线。

评测集只有三个字段：问题 / 应该命中的文档 / 是否该拒答。
指标只用两件：recall@k（该命中的有没有进前 k）与拒答正确率（无关问题有没有被拦住）。
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _shared.rag_sim import VectorStore, answer_with_citations  # noqa: E402

DOCS = {
    "refund": "退款提交后 7 个工作日原路退回，超过 7 天可以提交工单催办。",
    "shipping": "下单后 48 小时内发货，偏远地区顺延，物流单号在订单详情里。",
    "invoice": "发票在收货后 3 个工作日内开出，电子发票可在订单页下载。",
    "cancel": "未发货可直接取消；已发货需要拒收后退款，取消不退优惠券。",
}

# (问题, 应该命中的文档, 是否该拒答)
CASES = [
    ("退款多久到账", "refund", False),
    ("钱什么时候退回来", "refund", False),
    ("退款超过七天怎么办", "refund", False),
    ("什么时候发货", "shipping", False),
    ("物流单号在哪看", "shipping", False),
    ("偏远地区多久能到", "shipping", False),
    ("发票怎么开", "invoice", False),
    ("电子发票在哪里下载", "invoice", False),
    ("刚下单能取消吗", "cancel", False),
    ("已发货还能取消吗", "cancel", False),
    ("今天股票涨了吗", None, True),
    ("帮我写一首诗", None, True),
]


def build_store():
    store = VectorStore()
    for doc_id, text in DOCS.items():
        store.add_document(doc_id, text, size=60, overlap=10)
    return store


def recall_at_k(store, cases, k=1, threshold=0.0):
    hit = 0
    answered = 0
    for question, expect, should_refuse in cases:
        if should_refuse:
            continue
        answered += 1
        hits = store.search(question, top_k=k, threshold=threshold)
        if hits and hits[0][1].doc_id == expect:
            hit += 1
    return round(hit / max(1, answered), 3), answered


def refuse_rate(store, cases, threshold):
    refusals = 0
    total = 0
    for question, _expect, should_refuse in cases:
        if not should_refuse:
            continue
        total += 1
        result = answer_with_citations(store, question, threshold=threshold)
        if not result["citations"]:
            refusals += 1
    return round(refusals / max(1, total), 3), total


def main():
    store = build_store()
    print("块数:", len(store.chunks), "| 用例:", len(CASES))

    for k in (1, 2):
        score, n = recall_at_k(store, CASES, k=k)
        print(f"recall@{k} = {score} （{n} 条应命中）")

    print("\n阈值  recall@1  无关问题拒答率")
    for threshold in (0.0, 0.12, 0.3, 0.45, 0.6):
        score, _ = recall_at_k(store, CASES, k=1, threshold=threshold)
        rr, total = refuse_rate(store, CASES, threshold)
        print(f"{threshold:<6} {score:<9} {rr} （{total} 条无关问题）")

    print("\n漏检样本:", [q for q, e, r in CASES if not r and (not store.search(q, top_k=1) or store.search(q, top_k=1)[0][1].doc_id != e)])
    print("样例引用:", json.dumps(answer_with_citations(store, "发票在哪里下载", threshold=0.2)["citations"], ensure_ascii=False)[:120])

    # —— 同一个评测集，加一层「口语 → 书面词」改写后再测
    REWRITE = {
        "钱": "退款", "到账": "退回", "退回来": "退款", "七天": "7 个工作日",
        "什么时候发货": "48 小时内发货", "物流单号": "物流单号 订单详情",
        "偏远地区": "偏远地区 顺延", "开": "开发票", "下载": "下载 电子发票",
        "刚下单": "未发货", "已发货还能取消": "已发货 拒收 退款",
    }

    def rewrite(question):
        extra = [v for k, v in REWRITE.items() if k in question]
        return question + (" " + " ".join(extra) if extra else "")

    print("\n改写后 recall@1 =", recall_at_k(store, [(rewrite(q), e, r) for q, e, r in CASES], k=1)[0])
    for q, e, r in CASES:
        if r:
            continue
        top = store.search(rewrite(q), top_k=1)
        got = top[0][1].doc_id if top else None
        print(f"  {q:12} -> {got:9} {'OK' if got == e else 'MISS'}")


if __name__ == "__main__":
    main()
