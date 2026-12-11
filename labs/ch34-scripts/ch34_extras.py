#!/usr/bin/env python
"""第 34 章扩展实验：加权调度、小样本抖动、思考时间、数据唯一化、加权 TPS。

纯标准库，直接跑：

    python labs/ch34-scripts/ch34_extras.py

五个实验都走本章的真实代码，不是另写一套模型：
1. Script.pick_step 用 random.choices 按 weight 采样（script_runner.py:97-99）；
2. 同一套 Script 跑 200 次「2 用户 × 3 轮」，看 6 次抽样的占比能抖多大；
3. Step.run 在请求之后 sleep think_s（script_runner.py:38-39），再和「sleep 放在两次请求之间」对照；
4. DataSet.for_user 用 user % len(rows) 取行（script_runner.py:57-59），行数不足时同一 SKU 被反复下单；
5. 把权重、服务耗时、思考时间合成一条「加权 TPS」的账。

不依赖 requests、不起服务，结果只受 seed 与机器睡眠精度影响。
"""

from __future__ import annotations

import random
import time
from collections import Counter

from script_runner import DataSet, Script, Step

SEED = 20251120
STEPS = (("登录", 1), ("查列表", 3), ("下单", 1))  # 与 script.yaml 的 weight 一致
SMALL_SAMPLE = 60
BIG_SAMPLE = 10_000

SERVICE_MS = 2.0      # 模拟一次请求的处理耗时
USERS = 5             # 用户数（顺序跑，只用来算请求量）
LOOPS = 20            # 每个用户的循环次数
THINK_MS = 10.0       # 查列表的思考时间

# 实验 5：每个步骤的服务耗时与思考时间（思考时间与 script.yaml 的 think_s 一致）
STEP_COST = {"登录": (4.0, 0.0), "查列表": (1.5, 10.0), "下单": (3.0, 0.0)}


def theoretical_share(weights: list[int]) -> list[float]:
    total = sum(weights)
    return [weight / total for weight in weights]


def sample_counts(trials: int, seed: int = SEED) -> dict[str, int]:
    """按 weight 采样 trials 次，统计每个步骤被选中多少次。"""
    rng = random.Random(seed)
    names = [name for name, _ in STEPS]
    weights = [weight for _, weight in STEPS]
    counts = {name: 0 for name in names}
    for _ in range(trials):
        counts[rng.choices(names, weights=weights, k=1)[0]] += 1
    return counts


def print_share(trials: int, counts: dict[str, int], theory: list[float]) -> None:
    names = [name for name, _ in STEPS]
    print(f"样本 {trials} 次")
    print("  步骤      次数    实际占比   理论占比   偏差")
    for name, expected in zip(names, theory):
        actual = counts[name] / trials
        print(
            f"  {name:<6} {counts[name]:>6}  {actual:>8.2%}  {expected:>8.2%}"
            f"  {(actual - expected) * 100:>+6.2f}pp"
        )


def demo_weight_sampling() -> None:
    """样本小的时候，实际占比离理论值有多远。"""
    names = [name for name, _ in STEPS]
    weights = [weight for _, weight in STEPS]
    theory = theoretical_share(weights)
    print("== 实验 1：按权重采样，实际占比 vs 理论占比 ==")
    print("理论占比：" + "  ".join(f"{name} {share:.2%}" for name, share in zip(names, theory)))
    print(f"seed={SEED}")
    print()
    print_share(SMALL_SAMPLE, sample_counts(SMALL_SAMPLE), theory)
    print()
    print_share(BIG_SAMPLE, sample_counts(BIG_SAMPLE), theory)
    counts = sample_counts(BIG_SAMPLE)
    worst = max(abs(counts[name] / BIG_SAMPLE - share) for name, share in zip(names, theory))
    print(f"最大偏差 {worst * 100:.2f}pp：权重生效，但小样本会放大偏差，判权重看大样本。")
    print()


def step_count_histogram(trials: int = 200) -> None:
    """同一套 Script 跑 trials 次「2 用户 × 3 轮」，每轮只有 6 次抽样。"""
    script = Script(
        name="登录下单混合场景",
        steps=[Step(name, weight=weight) for name, weight in STEPS],
        users=2,
        loops=3,
        seed=SEED,
    )
    draws = script.users * script.loops
    names = [step.name for step in script.steps]
    theory = theoretical_share([step.weight for step in script.steps])
    picked_counts: dict[str, list[int]] = {name: [] for name in names}
    for trial in range(trials):
        rng = random.Random(SEED + trial)  # 每轮换一个 seed，模拟「又跑了一次脚本」
        picked = Counter(script.pick_step(rng).name for _ in range(draws))
        for name in names:
            picked_counts[name].append(picked[name])

    print("== 实验 2：一轮只有 6 次抽样，各步骤出现几次 ==")
    print(f"用真实 Script.pick_step 跑 {trials} 次「{script.users} 用户 × {script.loops} 轮」，每次换 seed：")
    print("  步骤      期望次数   0 次     1 次     2 次    3 次+   占比中位")
    for name, share in zip(names, theory):
        counts = picked_counts[name]
        hist = Counter(counts)
        median_share = sorted(counts)[len(counts) // 2] / draws
        print(
            f"  {name:<6} {share * draws:>8.1f}  {hist[0] / trials:>6.1%}  {hist[1] / trials:>6.1%}"
            f"  {hist[2] / trials:>6.1%}  {sum(hist[n] for n in hist if n >= 3) / trials:>6.1%}"
            f"  {median_share:>8.2%}"
        )
    login_counts = picked_counts["登录"]
    print(
        f"登录应有 1.2 次/轮：出现 0 次的轮数占 {Counter(login_counts)[0] / trials:.1%}，"
        f"出现 2 次及以上的占 {sum(c for n, c in Counter(login_counts).items() if n >= 2) / trials:.1%}。"
    )
    print("判断标准：拿一轮 6 次抽样看比例，等于抛 6 次硬币就下结论；判权重至少看几千次。")
    print()


def _noop_call(_row: dict) -> tuple[int, float]:
    """一次「请求」：真的花掉服务耗时，不碰网络。"""
    time.sleep(SERVICE_MS / 1000.0)
    return 200, SERVICE_MS


def measure_tail(think_s: float) -> tuple[int, float]:
    """照 Step.run 的写法：每次请求结束都 sleep，最后一次也睡。"""
    step = Step(name="请求", think_s=think_s, call=_noop_call)
    requests = USERS * LOOPS
    started = time.perf_counter()
    for _ in range(requests):
        step.run({})
    return requests, time.perf_counter() - started


def measure_between(think_s: float) -> tuple[int, float]:
    """sleep 放在两次请求之间：每个用户的最后一次不睡。"""
    step = Step(name="请求", call=_noop_call)
    requests = USERS * LOOPS
    started = time.perf_counter()
    for index in range(requests):
        step.run({})
        if think_s > 0 and (index + 1) % LOOPS != 0:
            time.sleep(think_s)
    return requests, time.perf_counter() - started


def demo_think_time() -> None:
    """有/无思考时间的 TPS 差距，以及「尾部停顿」值多少时间。"""
    print("== 实验 3：思考时间把 TPS 压到多少 ==")
    print(
        f"{USERS} 用户 × {LOOPS} 轮 = {USERS * LOOPS} 次请求，服务耗时 {SERVICE_MS:.0f}ms，"
        "顺序跑（等价于一个用户连发）"
    )
    requests, plain = measure_tail(0)
    print(f"无思考        ：{requests} 请求 / {plain:.3f}s = {requests / plain:.1f} TPS")
    requests, tail = measure_tail(THINK_MS / 1000.0)
    print(f"尾部 sleep    ：{requests} 请求 / {tail:.3f}s = {requests / tail:.1f} TPS")
    requests, between = measure_between(THINK_MS / 1000.0)
    print(f"两次请求之间  ：{requests} 请求 / {between:.3f}s = {requests / between:.1f} TPS")
    ceiling = 1000.0 / (SERVICE_MS + THINK_MS)
    print(f"单用户天花板  ：1000 / ({SERVICE_MS:.0f} + {THINK_MS:.0f}) = {ceiling:.1f} TPS")
    print(
        f"尾部空转：每个用户的最后一次也睡，占该用户全部停顿的 1/{LOOPS} = {1 / LOOPS:.1%}；"
        f"实测尾部版多花 {tail - between:.3f}s（理论 {USERS * THINK_MS / 1000.0:.3f}s）。"
    )
    print("判断标准：有思考的 TPS 应贴近单用户天花板；贴着无思考的值，说明 think_s 没生效。")
    print()


def conflict_table(rows: list[dict], users_list: tuple[int, ...]) -> None:
    """每个用户下单一单；SKU 已被别人占用就记一次 409。"""
    print("用户数  不同SKU  成功 200  冲突 409  冲突率  单SKU最多下单")
    for users in users_list:
        dataset = DataSet(rows)
        owner: dict[str, int] = {}
        ok200 = conflicts = 0
        for user in range(users):
            sku = dataset.for_user(user)["sku"]
            if sku in owner and owner[sku] != user:
                conflicts += 1
            else:
                owner[sku] = user
                ok200 += 1
        used = Counter(dataset.for_user(user)["sku"] for user in range(users))
        print(
            f"{users:>6}  {len(used):>7}  {ok200:>8}  {conflicts:>8}  "
            f"{conflicts / users:>6.2%}  {max(used.values()):>12}"
        )


def demo_uniqueness() -> None:
    """行数少于用户数时，DataSet.for_user 让多个用户共用同一行。"""
    base_rows = [
        {"user": name, "sku": f"SKU-{index:03d}"}
        for index, name in enumerate(("alice", "bob", "carol"), start=1)
    ]
    print("== 实验 4：数据不唯一，409 冲突率随用户数上升 ==")
    print("users.csv 有 3 行，DataSet.for_user(user) = user % 3；同一 SKU 被第二个用户下单就是 409：")
    conflict_table(base_rows, (3, 8, 16, 32))
    unique_rows = [{"user": f"qa_{index:02d}", "sku": f"SKU-{index:03d}-u{index}"} for index in range(32)]
    print()
    print("唯一化后（32 行，SKU 里带用户号）：")
    conflict_table(unique_rows, (32,))
    print("判断标准：行数 ≥ 用户数只是第一层；唯一键必须带用户维度，否则同一行还是会被多个用户抢。")
    print()


def demo_weighted_budget() -> None:
    """混合场景的有效 TPS：按占比加权服务时间与思考时间。"""
    names = [name for name, _ in STEPS]
    shares = theoretical_share([weight for _, weight in STEPS])
    print("== 实验 5：权重 × 耗时，合成单用户的 TPS 账 ==")
    print("  步骤      占比   服务ms  思考ms  加权服务  加权思考")
    weighted_service = weighted_think = 0.0
    for name, share in zip(names, shares):
        service_ms, think_ms = STEP_COST[name]
        weighted_service += share * service_ms
        weighted_think += share * think_ms
        print(
            f"  {name:<6} {share:>6.2%}  {service_ms:>6.1f}  {think_ms:>6.1f}"
            f"  {share * service_ms:>8.2f}  {share * think_ms:>8.2f}"
        )
    total_ms = weighted_service + weighted_think
    print(f"单用户平均每请求：服务 {weighted_service:.2f}ms + 思考 {weighted_think:.2f}ms = {total_ms:.2f}ms")
    print(
        f"只算服务：{1000 / weighted_service:.1f} TPS；算上思考：{1000 / total_ms:.1f} TPS；"
        f"差 {total_ms / weighted_service:.2f} 倍。"
    )
    print("判断标准：混合场景的 TPS 要按加权时间算，不能把各步骤的 TPS 直接平均。")


def main() -> None:
    demo_weight_sampling()
    step_count_histogram()
    demo_think_time()
    demo_uniqueness()
    demo_weighted_budget()


if __name__ == "__main__":
    main()
