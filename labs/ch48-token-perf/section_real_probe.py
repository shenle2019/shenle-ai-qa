"""ch48 补节：把「耗时采集」接到真实模型上。

分两段：
1) reap() 用可注入的调用器采一份耗时（离线用慢函数模拟，逻辑与真模型一致）；
2) probe_real_endpoint() 走 OpenAI 兼容接口，用 usage + 自己计时算 TTFT/端到端。
   没配 API 时直接跳过，不报错。
"""

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class Sample:
    ttft_ms: int
    total_ms: int
    completion_tokens: int
    prompt_tokens: int


def reap(caller, prompts):
    """caller(prompt) -> (first_chunk, full_text, usage)；只在这里计时，别散落在业务里。"""
    samples = []
    for prompt in prompts:
        first, text, usage = caller(prompt)
        samples.append(
            Sample(
                ttft_ms=first,
                total_ms=first + text,
                completion_tokens=usage.get("completion_tokens", 0),
                prompt_tokens=usage.get("prompt_tokens", 0),
            )
        )
    return samples


def summarize(samples):
    n = len(samples)
    ttft = sorted(s.ttft_ms for s in samples)
    total = sorted(s.total_ms for s in samples)
    tokens = sum(s.completion_tokens for s in samples)
    p95 = lambda xs: xs[max(0, min(n - 1, int(round(0.95 * n)) - 1))]
    return {
        "n": n,
        "ttft_p50": ttft[n // 2],
        "ttft_p95": p95(ttft),
        "total_p50": total[n // 2],
        "total_p95": p95(total),
        "tokens": tokens,
        "tpot_ms": round(sum(s.total_ms - s.ttft_ms for s in samples) / max(1, tokens - n), 1),
    }


def fake_caller(first_ms=120, chunk_ms=8, chunks=12):
    def call(prompt, _=None):
        time.sleep(first_ms / 1000)
        time.sleep(chunk_ms * chunks / 1000)
        return first_ms, chunk_ms * chunks, {"completion_tokens": chunks + 1, "prompt_tokens": len(prompt)}

    return call


def probe_real_endpoint(prompt="用一句话说明幂等键的作用", timeout=30):
    key = os.environ.get("LLM_API_KEY")
    base = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1")
    model = os.environ.get("LLM_MODEL", "deepseek-chat")
    if not key:
        return {"skipped": "没有 LLM_API_KEY，跳过真实接口采集"}

    body = json.dumps(
        {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 64}
    ).encode()
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        return {"error": f"HTTP {exc.code}", "body": exc.read()[:200].decode("utf-8", "replace")}
    end = time.perf_counter()

    payload = json.loads(raw)
    usage = payload.get("usage", {})
    # 非流式只有一个总耗时，TTFT 取不到 —— 这正是「离线想看 TTFT 必须用流式」的原因
    return {
        "model": payload.get("model"),
        "total_ms": round((end - start) * 1000),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "ttft_ms": "需要流式（stream=true）才有",
    }


def main():
    samples = reap(fake_caller(), ["退款多久到账", "帮我看看订单", "怎么开发票"])
    print("摘要:", json.dumps(summarize(samples), ensure_ascii=False))
    print("单条:", [(s.ttft_ms, s.total_ms) for s in samples])
    print("真实接口:", json.dumps(probe_real_endpoint(), ensure_ascii=False))


if __name__ == "__main__":
    main()
