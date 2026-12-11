"""第 7 章扩展现场：seed 到底能复现什么、顺序/locale 的影响、不校验的代价。

只依赖标准库，直接运行：

    python labs/ch07-testkit/ch07_extras.py

每个现场用临时目录，跑完删干净；不修改 testkit 里的任何文件。
所有数字都是当场算出来的。
"""

from __future__ import annotations

import hashlib
import json
import locale
import math
import random
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from testkit import DataGen, dump_json, is_email, is_money, is_phone, load_json  # noqa: E402
from testkit.datagen import GIVEN, SURNAMES  # noqa: E402

STABLE_KEYS = ("customer", "phone", "sku", "qty", "amount")


def digest(obj: object) -> str:
    """把对象序列化成确定的字节再取哈希；sort_keys 抹掉键顺序。"""
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def stable_view(rows: list[dict]) -> list[dict]:
    return [{key: row[key] for key in STABLE_KEYS} for row in rows]


# ---------------------------------------------------------------- 现场 1
def scene_same_seed(work: Path) -> None:
    """同一个 seed 跑三次：哪些字节一样，哪些每次都变。"""
    runs = [DataGen(seed=20261116).orders(5) for _ in range(3)]

    full = [digest(rows) for rows in runs]
    stable = [digest(stable_view(rows)) for rows in runs]
    print("全量哈希   :", " / ".join(full))
    print("稳定字段哈希:", " / ".join(stable))
    print("全量逐字节一致:", len(set(full)) == 1)
    print("稳定字段一致  :", len(set(stable)) == 1)

    left, right = runs[0][0], runs[1][0]
    changed = [key for key in left if left[key] != right[key]]
    print("首条订单里会变的字段:", changed)
    print("  order_no:", left["order_no"], "vs", right["order_no"])
    print("  email   :", left["email"], "vs", right["email"])
    print("  customer:", left["customer"], "vs", right["customer"], "(相同)")

    dump_json(work / "run1.json", runs[0])
    dump_json(work / "run2.json", runs[1])
    bytes1 = (work / "run1.json").read_bytes()
    bytes2 = (work / "run2.json").read_bytes()
    print("落盘文件字节数:", len(bytes1), "vs", len(bytes2))
    print("文件内容相同  :", bytes1 == bytes2)


# ---------------------------------------------------------------- 现场 2
def scene_other_seed(work: Path) -> None:
    """换 seed：随机流变了，但 uuid / 时间戳本来就不受 seed 管。"""
    a = DataGen(seed=1).orders(3)
    b = DataGen(seed=2).orders(3)

    labels = {
        "customer": "姓名",
        "phone": "手机号",
        "qty": "数量",
        "amount": "金额",
        "order_no": "订单号",
        "email": "邮箱",
    }
    print(f"{'字段':<8}{'seed=1 第 1 条':<24}{'seed=2 第 1 条':<24}3 条里相同")
    for key, label in labels.items():
        same_rows = sum(x[key] == y[key] for x, y in zip(a, b))
        print(
            f"{label:<8}{str(a[0][key]):<24}{str(b[0][key]):<24}{same_rows}/3"
        )

    same_cells = sum(
        x[key] == y[key] for x, y in zip(a, b) for key in labels
    )
    print(f"3 条 x 6 字段 = 18 格，相同 {same_cells} 格")
    print("结论：seed 只决定 random.Random 这条流；order_no/email 走 uuid 与 now()。")


# ---------------------------------------------------------------- 现场 3
def scene_order_and_locale(work: Path) -> None:
    """顺序与 locale：哪些东西会改结果，哪些只是看起来该改。"""
    def five_names(seed: int, surnames: str, given: str) -> list[str]:
        rng = random.Random(seed)
        names = []
        for _ in range(5):
            names.append(
                rng.choice(surnames)
                + "".join(rng.choice(given) for _ in range(rng.choice((1, 2))))
            )
        return names

    normal = five_names(7, SURNAMES, GIVEN)
    flipped = five_names(7, SURNAMES[::-1], GIVEN[::-1])
    print("字母表原序:", normal)
    print("字母表反序:", flipped)
    print("同一 seed 下姓名相同:", normal == flipped)

    before = digest(stable_view(DataGen(seed=1).orders(3)))
    old = locale.setlocale(locale.LC_ALL)
    names_zh = sorted(["张三", "李四", "王五"])
    try:
        locale.setlocale(locale.LC_ALL, "C")
        after = digest(stable_view(DataGen(seed=1).orders(3)))
        print("locale 切到 C 之后，稳定字段哈希:", before, "vs", after, "相同:", before == after)
        print("C locale 的 decimal_point:", repr(locale.localeconv()["decimal_point"]))
        print("sorted 中文:", sorted(["张三", "李四", "王五"]), "两次一致:", names_zh == sorted(["张三", "李四", "王五"]))
        print("金额格式化:", f"{1234.5:,.2f}", "(不随 locale 变成 1.234,50)")
    finally:
        locale.setlocale(locale.LC_ALL, old)

    left = {"order_no": "SO1", "customer": "张三"}
    right = {"customer": "张三", "order_no": "SO1"}
    print("两个 dict 相等:", left == right)
    print(
        "json 字节相同:",
        json.dumps(left, ensure_ascii=False) == json.dumps(right, ensure_ascii=False),
    )
    print(
        "sort_keys 之后相同:",
        json.dumps(left, ensure_ascii=False, sort_keys=True)
        == json.dumps(right, ensure_ascii=False, sort_keys=True),
    )


# ---------------------------------------------------------------- 现场 4
def naive_phone(rng: random.Random) -> str:
    """看起来像手机号，其实第二位可能是 0/1/2。"""
    return "1" + "".join(rng.choice("0123456789") for _ in range(10))


def naive_email(index: int) -> str:
    """大部分合法，每 7 条漏一个顶级域。"""
    return f"qa{index}@example" if index % 7 == 0 else f"qa{index}@example.com"


def scene_no_validation(work: Path) -> None:
    """生成但不校验：脏数据能一路写进夹具，直到断言或服务端才炸。"""
    rng = random.Random(2026)
    rows = []
    for index in range(200):
        rows.append(
            {
                "order_no": f"SO{index:04d}",
                "phone": naive_phone(rng),
                # 负数 + 三位小数，两个毛病都踩了
                "amount": round(rng.uniform(-50, 999), 3),
                "email": naive_email(index),
            }
        )

    path = dump_json(work / "dirty.json", rows)
    print("未校验直接落盘:", path.name, f"({path.stat().st_size} B, {len(rows)} 条)")

    # 模拟一个只断言「字段齐全」的松用例
    loaded = load_json(path)
    keys_ok = all(set(row) == {"order_no", "phone", "amount", "email"} for row in loaded)
    print("松用例（只看字段齐不齐）:", "PASS" if keys_ok else "FAIL")

    bad_phone = [row for row in rows if not is_phone(row["phone"])]
    bad_money = [row for row in rows if not is_money(f"{row['amount']:.2f}")]
    bad_email = [row for row in rows if not is_email(row["email"])]
    print(
        f"事后校验: 手机号非法 {len(bad_phone)}/200，"
        f"金额非法 {len(bad_money)}/200，邮箱非法 {len(bad_email)}/200"
    )
    for row in bad_phone[:3]:
        print("  脏手机号:", row["phone"])
    print("  脏金额  :", [row["amount"] for row in bad_money[:3]])

    # 只有把校验器接进生成链路，脏数据才进不了文件
    checked = [
        row
        for row in rows
        if is_phone(row["phone"]) and is_money(f"{row['amount']:.2f}") and is_email(row["email"])
    ]
    print(f"先校验再落盘: 200 条里只剩 {len(checked)} 条能用")
    print("结论：生成函数不报错，不等于数据合法；校验必须发生在落盘之前。")


# ---------------------------------------------------------------- 现场 5
def scene_birthday(work: Path) -> None:
    """唯一性不是「加个 set」就完事：先算清空间和样本量的关系。"""
    space = 7 * 10**9  # 1 + [3-9] + 9 位数字
    n = 1_000_000
    rng = random.Random(42)

    for size in (10_000, 100_000, n):
        expected = size * (size - 1) / (2 * space)
        print(f"{size:>9,} 条 -> 期望撞 {expected:.2f} 次")

    seen: set[int] = set()
    collisions = 0
    for _ in range(n):
        value = rng.randrange(space)
        if value in seen:
            collisions += 1
        else:
            seen.add(value)

    print(f"实测 {n:,} 条撞上的条数: {collisions}")
    print(f"撞一次概率到 50% 大约需要 {math.sqrt(2 * space * math.log(2)):,.0f} 条")

    gen = DataGen(seed=7)
    phones = [gen.phone() for _ in range(5_000)]
    print("DataGen 靠「已用集合 + 重试」生成 5000 条，去重后:", len(set(phones)))


# ---------------------------------------------------------------- 入口
def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="ch07-extras-"))
    try:
        scenes = (
            ("现场 1 · 同一 seed 跑三次", scene_same_seed),
            ("现场 2 · 换一个 seed", scene_other_seed),
            ("现场 3 · 顺序、locale 与键顺序", scene_order_and_locale),
            ("现场 4 · 生成但不校验", scene_no_validation),
            ("现场 5 · 唯一性与生日问题", scene_birthday),
        )
        for title, fn in scenes:
            print(f"\n=== {title} ===")
            fn(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("\n临时文件已清理。")


if __name__ == "__main__":
    main()
