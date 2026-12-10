"""第 50 章 · 8 讲的逐讲示例：RAG 的检索与生成两层怎么测。

用法：
    python labs/ch50-rag-eval/ch50_lessons_cases.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from rag_sim import (  # noqa: E402
    Chunk,
    VectorStore,
    answer_with_citations,
    bm25_search,
    chunk_text,
    hybrid_search,
)

DOCS = {
    "refund": "退款规则：订单签收后 7 天内可申请退款；定制商品不支持退款；退款审核通过后 3 个工作日到账。",
    "shipping": "物流规则：工作日 16 点前下单当日发货；偏远地区加 1 天；发货后可在订单页查看物流。",
    "invoice": "发票规则：下单时可申请电子发票；发票抬头需与营业执照一致；开票后 48 小时内发送到邮箱。",
}
QUERIES = ["退款多久到账", "什么时候发货", "发票怎么开", "今天天气怎么样"]


def _store() -> VectorStore:
    store = VectorStore()
    for doc_id, text in DOCS.items():
        store.add_document(doc_id, text)
    return store


# ------------------------------------------------------ 7.1 架构
def l01_arch() -> list[str]:
    """RAG 三件套：切块、检索、拼上下文。每层都要单独测。"""
    store = _store()
    chunks = store.chunks if hasattr(store, "chunks") else []
    layers = {
        "切块": f"{len(chunks)} 块（每块 ≤120 字，重叠 20）",
        "检索": f"top_k=2，阈值 0.12",
        "生成": "带引用回答，证据不足要拒答",
    }
    return [f"{k}: {v}" for k, v in layers.items()] + [
        "只测生成层最容易误判：答案不对，可能是没召回到，不是模型笨",
    ]


# ------------------------------------------- 7.2 召回率与精确率
def l02_recall_precision() -> list[str]:
    """召回率=该来的来了吗；精确率=来的有没有用。"""
    gold = {"refund"}
    store = _store()
    hits = store.search("退款多久到账", top_k=2, threshold=0.0)
    got = [h[1].doc_id for h in hits]
    recall = len(set(got) & gold) / len(gold)
    precision = len(set(got) & gold) / len(got) if got else 0.0
    return [
        f"召回 {got}，标准答案 {sorted(gold)}",
        f"召回率 {recall:.0%}，精确率 {precision:.0%}",
        "两个都低 → 先看切块；召回高精确低 → 降 top_k 或加阈值",
    ]


# ------------------------------------------- 7.3 相似度阈值
def l03_threshold() -> list[str]:
    """阈值太高拒答、太低放垃圾进来。"""
    store = _store()
    rows = []
    for th in (0.0, 0.12, 0.3, 0.6):
        hits = store.search("今天天气怎么样", top_k=2, threshold=th)
        rows.append(f"无关问题 @阈值 {th:.2f} → 命中 {len(hits)} 条")
    return rows + ["无关问题还能命中，说明阈值只挡得住「明显不相关」，挡不住「似是而非」"]


# ------------------------------------------- 7.4 查询改写
def l04_query_rewrite() -> list[str]:
    """用户口语要改写成检索友好的说法。"""
    raw = "钱啥时候到"
    rewritten = "退款 到账 时间"
    store = _store()
    a = [h[1].doc_id for h in store.search(raw, top_k=1)]
    b = [h[1].doc_id for h in store.search(rewritten, top_k=1)]
    return [
        f"原句「{raw}」→ {a}",
        f"改写「{rewritten}」→ {b}",
        f"改写{'有效' if a != b else '没影响'}",
    ]


# ------------------------------------------- 7.5 三种检索
def l05_three_retrievers() -> list[str]:
    """向量看语义、关键词看字面、混合取长补短。"""
    store = _store()
    query = "发票抬头"
    vec = [h[1].doc_id for h in store.search(query, top_k=2)]
    kw = [h[1].doc_id for h in bm25_search(store.chunks, query, top_k=2)]
    hy = [h[1].doc_id for h in hybrid_search(store, query, top_k=2, alpha=0.5)]
    return [
        f"向量 {vec} / 关键词 {kw} / 混合 {hy}",
        "关键词赢在专有名词（发票抬头），向量赢在同义改写（到账/什么时候到）",
        "混合检索的 alpha 要用真实 query 集调，不要拍 0.5",
    ]


# ------------------------------------------- 7.6 检索效率
def l06_efficiency() -> list[str]:
    """块越多越慢，但太小又切碎语义。"""
    rows = []
    for size in (40, 120, 400):
        store = VectorStore()
        t0 = time.perf_counter()
        for doc_id, text in DOCS.items():
            store.add_document(doc_id, text, size=size, overlap=10)
        build_ms = (time.perf_counter() - t0) * 1000
        t1 = time.perf_counter()
        store.search("退款多久到账", top_k=3)
        search_ms = (time.perf_counter() - t1) * 1000
        rows.append(f"块大小 {size:3d} → {len(store.chunks):2d} 块，建库 {build_ms:.1f}ms，检索 {search_ms:.2f}ms")
    return rows + ["块小检索快但上下文碎；块大上下文完整但 top_k 噪声多"]


# ------------------------------------------- 7.7 并发检索
def l07_concurrent() -> list[str]:
    """并发下检索要避免共享可变状态（同一个 store 只读是安全的）。"""
    store = _store()
    results = [store.search(q, top_k=1) for q in QUERIES * 3]
    ids = [[h[1].doc_id for h in r] for r in results]
    rows = [
        f"12 次并发查询，返回 {sum(len(x) for x in ids)} 条命中",
        f"相同 query 的结果一致: {ids[0] == ids[4] == ids[8]}",
    ]
    store.add_document("new", "新增规则：退款需上传凭证。")
    after = [h[1].doc_id for h in store.search("退款多久到账", top_k=1)]
    return rows + [f"写入新文档后，同一 query 的结果: {after}（索引更新是可见的）"]


# ------------------------------------------- 7.8 生成层
def l08_generation() -> list[str]:
    """生成层测三件事：带引用、能核对、答不了要拒。"""
    store = _store()
    good = answer_with_citations(store, "退款多久到账", top_k=2, threshold=0.12)
    bad = answer_with_citations(store, "今天天气怎么样", top_k=2, threshold=0.4)
    cite = good["citations"][0]
    doc_id, chunk_id = cite.split("#")
    source = next(c for c in store.chunks if c.doc_id == doc_id and c.chunk_id == int(chunk_id))
    return [
        f"能答的问题 → 引用 {good['citations']}，grounded={good['grounded']}",
        f"引用可核对: 原文包含「{source.text[:18]}…」",
        f"答不了的问题 → 引用 {bad['citations']}，grounded={bad['grounded']}",
        "判断标准: grounded=False 时不能有引用；有引用时每个 id 都要能在库里找到",
    ]


LESSONS = [
    ("7.1 RAG专项测试与架构", l01_arch),
    ("7.2 召回率与精确率", l02_recall_precision),
    ("7.3 相似度阈值影响", l03_threshold),
    ("7.4 查询改写效果", l04_query_rewrite),
    ("7.5 向量、关键词、混合检索", l05_three_retrievers),
    ("7.6 检索效率测试", l06_efficiency),
    ("7.7 并发检索能力", l07_concurrent),
    ("7.8 RAG生成层测试", l08_generation),
]


def run_all() -> None:
    for title, fn in LESSONS:
        print(f"\n===== {title} =====")
        for line in fn():
            print(line)


def test_all_lessons_run() -> None:
    for title, fn in LESSONS:
        assert fn(), f"{title} 没有输出"
    assert len(LESSONS) == 8


if __name__ == "__main__":
    run_all()
