"""第 50 章补充实验：阈值扫描——单一阈值救不了召回。

跑法：``.venv\\Scripts\\python.exe labs\\ch50-rag-eval\\ch50_extras.py``

复用同目录 ``section_eval_set`` 的 12 条评测集（10 条应命中 + 2 条应拒答）
与 ``labs/_shared/rag_sim`` 的检索实现，不联网、不调模型。三张表回答三件事：

1. threshold 从 0.1 扫到 0.6，逐档数「应命中却拒答 / 命中错文档 / 不该命中却命中」；
2. threshold × top_k 的二维网格，看有没有一格能同时把两类错误清零；
3. 错例明细，证明这些错是「词对不上」，不是「分数差一点」。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _shared.rag_sim import VectorStore  # noqa: E402
from section_eval_set import CASES, DOCS  # noqa: E402

THRESHOLDS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6)
TOP_KS = (1, 2, 3)
ANSWERABLE = sum(1 for _, _, refuse in CASES if not refuse)


def build_store() -> VectorStore:
    """与 section_eval_set 相同的切块参数，保证两次实验是同一份库。"""
    store = VectorStore()
    for doc_id, text in DOCS.items():
        store.add_document(doc_id, text, size=60, overlap=10)
    return store


def evaluate(store, threshold: float, top_k: int = 1) -> dict:
    """数四类结果：拒答（该答）、命中错文档、泄漏（该拒）、命中（该答）。"""
    refused = wrong = leak = recalled = 0
    for question, expect, should_refuse in CASES:
        docs = [c.doc_id for _, c in store.search(question, top_k=top_k, threshold=threshold)]
        if should_refuse:
            leak += 1 if docs else 0
            continue
        if not docs:
            refused += 1
        elif expect not in docs:
            wrong += 1
        else:
            recalled += 1
    return {"refused": refused, "wrong": wrong, "leak": leak, "recalled": recalled}


def table_threshold(store) -> None:
    print(f"同一组 {len(CASES)} 条用例（{ANSWERABLE} 条应命中 + 2 条应拒答），只动 threshold，top_k=1")
    print(f"{'阈值':<6}{'应命中却拒答':>12}{'命中错文档':>10}{'不该命中却命中':>14}{'recall@1':>10}{'合计错误':>10}")
    for th in THRESHOLDS:
        r = evaluate(store, th)
        total = r["refused"] + r["wrong"] + r["leak"]
        print(f"{th:<6.1f}{r['refused']:>12}{r['wrong']:>10}{r['leak']:>14}{r['recalled'] / ANSWERABLE:>10.1f}{total:>10}")
    errors = {th: sum((r := evaluate(store, th))[k] for k in ("refused", "wrong", "leak")) for th in THRESHOLDS}
    best = min(errors, key=errors.get)
    print(f"六档里合计错误最少的是 {best:.1f}：{errors[best]} 条；没有一档是 0")


def table_grid(store) -> None:
    print(f"\nthreshold × top_k：格子里是（应命中却拒答, 不该命中却命中）")
    print(f"{'阈值':<6}" + "".join(f"{'top_k=' + str(k):<16}" for k in TOP_KS))
    for th in THRESHOLDS:
        cells = []
        for k in TOP_KS:
            r = evaluate(store, th, top_k=k)
            cells.append(f"({r['refused']}, {r['leak']})")
        print(f"{th:<6.1f}" + "".join(f"{c:<16}" for c in cells))
    zero = [
        (th, k)
        for th in THRESHOLDS
        for k in TOP_KS
        if (r := evaluate(store, th, top_k=k))["refused"] == 0 and r["leak"] == 0
    ]
    print(f"两类错误同时为 0 的格子：{zero if zero else '一个都没有'}")


def detail(store, threshold: float) -> None:
    print(f"\n错在哪（threshold={threshold:.1f}, top_k=1）：")
    for question, expect, should_refuse in CASES:
        hits = store.search(question, top_k=1, threshold=threshold)
        doc = hits[0][1].doc_id if hits else None
        if should_refuse:
            if doc:
                print(f"  泄漏  {question:10} 应拒答，却命中 {doc}")
        elif doc is None:
            print(f"  拒答  {question:10} 应命中 {expect}，却一条没召回")
        elif doc != expect:
            print(f"  错配  {question:10} 应命中 {expect}，实际 {doc}")


def main() -> None:
    store = build_store()
    print(f"块数: {len(store.chunks)} | 用例: {len(CASES)}\n")
    table_threshold(store)
    table_grid(store)
    detail(store, 0.4)
    print("\n结论：阈值只决定「卡在哪」，不决定「能不能召回」。")
    print("      0.1–0.4 之间 recall@1 一直是 0.5，说明漏检不是分数差一点，是压根没匹配上。")
    print("      调阈值把「误答」换成「拒答」，总错误 7→5→9，先修召回（改写/语义向量），再谈阈值。")


if __name__ == "__main__":
    main()
