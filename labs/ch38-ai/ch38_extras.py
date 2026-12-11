"""第 38 章补充实验：滚动统计、日志模板聚类、四数字摘要（纯标准库）。

和 ai_analyze.py 的分工：
- ai_analyze.detect_anomalies 只返回命中的异常点；
- 这里把每个可评估点的 mean / sigma / z 都摊开，方便在笔记里手算复核。
不调用任何模型 API，输出可以直接粘进压测报告。
"""

from __future__ import annotations

import re
from statistics import mean, pstdev

UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
HEX = re.compile(r"\b[0-9a-f]{8,}\b", re.I)
DIGITS = re.compile(r"\d+")
NUMBER = re.compile(r"\d+(?:\.\d+)?")

CAN_SAY = (
    "把四行数字翻译成一句结论，并原样引用",
    "比较四项里最差的一项（本例是最差 P95）",
    "给一条能用现有数据复测的下一步动作",
)

CANT_SAY = (
    "断定瓶颈在数据库或连接池（没有 pool_wait、in_flight 证据）",
    "说「8 个并发就是最优并发」（报告只给平台期，没给最优值）",
    "说出任何没出现在四行里的新数字（例如 500ms）",
)


def rolling_zscore(series: list[float], window: int = 5, threshold: float = 3.0) -> list[dict]:
    """逐点算滚动 z-score；前 window 个点没有足够历史，跳过。

    sigma 用 statistics.pstdev（总体标准差，除以 n），与 ai_analyze.py 一致。
    sigma 为 0 时 z 记为 None：不是「正常」，是「无法判定」。
    """
    rows: list[dict] = []
    for index in range(window, len(series)):
        recent = series[index - window : index]
        mu = mean(recent)
        sigma = pstdev(recent) if len(recent) > 1 else 0.0
        z = (series[index] - mu) / sigma if sigma else None
        rows.append(
            {
                "index": index,
                "value": float(series[index]),
                "mean": mu,
                "sigma": sigma,
                "z": z,
                "flag": z is not None and abs(z) >= threshold,
            }
        )
    return rows


def normalise(line: str, *, digits_first: bool = False) -> str:
    """把日志压成模板。digits_first=True 只用来演示「顺序错了会怎样」。"""
    if digits_first:
        text = DIGITS.sub("<n>", line)
        text = UUID.sub("<uuid>", text)
        text = HEX.sub("<hex>", text)
        return text.strip()
    text = UUID.sub("<uuid>", line)
    text = HEX.sub("<hex>", text)
    text = DIGITS.sub("<n>", text)
    return text.strip()


def cluster_templates(lines: list[str], top: int = 5) -> list[dict]:
    """按模板计数，返回 Top N；count 相同按首次出现位置排，保证可复现。"""
    counts: dict[str, int] = {}
    samples: dict[str, str] = {}
    first_seen: dict[str, int] = {}
    for index, line in enumerate(lines):
        key = normalise(line)
        counts[key] = counts.get(key, 0) + 1
        samples.setdefault(key, line)
        first_seen.setdefault(key, index)
    ordered = sorted(counts.items(), key=lambda item: (-item[1], first_seen[item[0]]))[:top]
    total = len(lines)
    return [
        {
            "template": key,
            "count": count,
            "share": count / total if total else 0.0,
            "first_seen": first_seen[key],
            "sample": samples[key],
        }
        for key, count in ordered
    ]


def demo_log_lines() -> list[str]:
    """造 200 行、4 个模板的确定性日志，用来演示压缩比。"""
    lines: list[str] = []
    for i in range(120):
        lines.append(f"GET /api/orders 200 {10 + i % 9}ms")
    for i in range(50):
        lines.append(f"GET /api/users 500 {3 + i % 5}ms")
    for i in range(20):
        trace = f"{i:08x}-1111-2222-3333-444455556666"
        lines.append(f"POST /api/orders 201 {80 + i % 20}ms user={1000 + i} trace={trace}")
    for i in range(10):
        lines.append(f"WARN pool_wait {i}ms in_flight={8 + i % 3}")
    return lines


def four_numbers(report: dict) -> list[str]:
    """只保留四个可核对数字，顺序固定，方便人眼和模型对齐。"""
    rate = report.get("max_error_rate")
    rate_text = f"{rate:.1%}" if isinstance(rate, (int, float)) else "n/a"
    return [
        f"平台期并发：{report.get('plateau_at')}",
        f"峰值 TPS：{report.get('peak_tps')}",
        f"最差 P95：{report.get('worst_p95')}ms",
        f"最高错误率：{rate_text}",
    ]


def evidence_numbers(report: dict) -> set[float]:
    """把报告里允许被引用的数字收成一个白名单集合。"""
    allowed: set[float] = set()
    for key in ("plateau_at", "peak_tps", "worst_p95", "max_error_rate"):
        value = report.get(key)
        if isinstance(value, (int, float)):
            allowed.add(float(value))
    rate = report.get("max_error_rate")
    if isinstance(rate, (int, float)):
        allowed.add(round(float(rate) * 100, 2))
    for item in report.get("anomalies", []):
        for key in ("index", "value", "score"):
            value = item.get(key)
            if isinstance(value, (int, float)):
                allowed.add(float(value))
    return allowed


def unsupported_numbers(text: str, report: dict) -> list[str]:
    """找出回复里不在证据白名单中的数字。

    按字面比较：模型把 0.02 写成 2.0% 是允许的（白名单同时收了两种写法），
    但四舍五入到 2.1% 会被标出来，交给人判断，而不是自动判错。
    """
    allowed = evidence_numbers(report)
    return [token for token in NUMBER.findall(text) if float(token) not in allowed]


def _print_rolling(title: str, rows: list[dict]) -> None:
    print(title)
    for row in rows:
        z_text = "n/a" if row["z"] is None else f"{row['z']:+.2f}"
        verdict = "ANOMALY" if row["flag"] else "normal"
        print(
            f"  i={row['index']} value={row['value']:g} "
            f"mean={row['mean']:.2f} sigma={row['sigma']:.2f} z={z_text} {verdict}"
        )
    hits = [row for row in rows if row["flag"]]
    if hits:
        row = hits[-1]
        kind = "spike" if row["z"] > 0 else "drop"
        print(f"  异常点：index={row['index']} value={row['value']:g} z={row['z']:+.2f} kind={kind}")
    else:
        print("  异常点：无")


def main() -> None:
    print("== 1. 滚动 z-score（spike 序列）==")
    spike = [100, 102, 99, 101, 100, 103, 100, 400]
    spike_rows = rolling_zscore(spike)
    _print_rolling("window=5 threshold=3.0", spike_rows)

    print("\n== 2. 滚动 z-score（drop 序列）==")
    drop = [100, 101, 99, 100, 102, 100, 5]
    _print_rolling("window=5 threshold=3.0", rolling_zscore(drop))

    print("\n== 3. 日志模板聚类 ==")
    lines = demo_log_lines()
    clusters = cluster_templates(lines, top=4)
    print(f"total={len(lines)} distinct={len({normalise(line) for line in lines})}")
    for item in clusters:
        print(
            f"  count={item['count']:>3} share={item['share']:.1%} "
            f"first={item['first_seen']:>3}  {item['template']}"
        )
    print(f"  样本：{clusters[0]['sample']}")

    print("\n== 4. 归一化顺序的影响 ==")
    raw = "POST /api/orders 201 88ms user=12345 trace=9f8e7d6c-1111-2222-3333-444455556666"
    print(f"  原始：    {raw}")
    print(f"  正确：    {normalise(raw)}")
    print(f"  先替数字：{normalise(raw, digits_first=True)}")

    hit = spike_rows[-1]
    report = {
        "plateau_at": 8,
        "peak_tps": 19.5,
        "worst_p95": 120,
        "max_error_rate": 0.02,
        "anomalies": [
            {
                "index": hit["index"],
                "value": hit["value"],
                "score": round(hit["z"], 2),
                "kind": "spike" if hit["z"] > 0 else "drop",
            }
        ],
    }

    print("\n== 5. 交给模型的四数字摘要 ==")
    for line in four_numbers(report):
        print(f"  {line}")
    anomaly = report["anomalies"][0]
    print(
        f"  异常点：index={anomaly['index']} value={anomaly['value']:g} "
        f"z=+{anomaly['score']:.2f} kind={anomaly['kind']}"
    )
    print("  模型可以说：")
    for item in CAN_SAY:
        print(f"    - {item}")
    print("  模型不能说：")
    for item in CANT_SAY:
        print(f"    - {item}")

    print("\n== 6. 输出数字核对 ==")
    good = "结论：最差尾延迟 120ms。依据：峰值 19.5 TPS、错误率 2.0%。下一步：保持并发 8 复测。"
    bad = "结论：500ms 的尾延迟是瓶颈。依据：峰值 19.5 TPS、错误率 2.0%。下一步：扩连接池。"
    print(f"  通过样例：{good}")
    print(f"    未支持数字：{unsupported_numbers(good, report) or '无'}")
    print(f"  未通过样例：{bad}")
    print(f"    未支持数字：{unsupported_numbers(bad, report)}")
    print("  处理：整段退回，要求只用给定数字重写；不自动改写结论。")


if __name__ == "__main__":
    main()
