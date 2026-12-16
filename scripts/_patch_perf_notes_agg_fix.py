"""把 perf-lab 笔记里「Aggregated 仍会重复计入 / 无自动 smoke」的陈旧段落改成已修复口径。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXEC = ROOT / "notes" / "perf-lab" / "execute-report.md"
PLAT = ROOT / "notes" / "perf-lab" / "platformization.md"


def patch_exec() -> None:
    text = EXEC.read_text(encoding="utf-8")

    old_open = (
        "有一个结论先放在前面：`perf_report.py` 目前会把 Locust 的 `Aggregated` 行也当成一个接口计入，"
        "导致 `totals.requests` 和 `totals.rps` 是实际值的两倍。这是本仓库真实存在的行为，笔记会给出文件、"
        "行号和数字证据，但不会改动代码。读报告时先知道这个口径，才不会把 86 个请求误解成真的压了 86 次。"
    )
    new_open = (
        "有一个结论先放在前面：`perf_report.py` 曾经把 Locust 的 `Aggregated` 行也当成一个接口计入，"
        "导致 `totals.requests` 和 `totals.rps` 是实际值的两倍（43→86、40→80）。该问题已在 2026-12-16 修复，"
        "`parse_locust_stats_csv` 现在同时跳过 `Type == \"Aggregated\"`、`Name == \"Aggregated\"`、"
        "以及 `Name` 或 `Type` 为空的行（`labs/_shared/perf_report.py:147-150`），并在 "
        "`labs/perf-05-report/test_parse_csv.py` 用真实 Locust CSV 头锁住行为。下面保留当时的发现过程与"
        "数字证据，凡提到「仍会重复计入 / 80 / 86」的段落均为修复前的记录；按当前代码重新跑，"
        "`totals.requests` 等于逐接口请求数之和（本次实测 66）。"
    )
    assert old_open in text
    text = text.replace(old_open, new_open, 1)

    old_code = '    if raw.get("Type") == "Aggregated" or not raw.get("Name"):\n        continue  # 跳过 Aggregated 汇总行'
    new_code = (
        '    if raw.get("Type") == "Aggregated" or raw.get("Name") == "Aggregated":\n'
        "        continue  # 跳过 Aggregated 汇总行（真实 CSV 的 Type 为空、Name 为 Aggregated）\n"
        '    if not raw.get("Name") or not raw.get("Type"):\n'
        "        continue"
    )
    assert old_code in text
    text = text.replace(old_code, new_code, 1)

    old_22 = (
        "过滤写的是 `raw.get(\"Type\") == \"Aggregated\" or not raw.get(\"Name\")`（`labs/_shared/perf_report.py:147`）。"
        "第一个判断的本意是跳过 Locust 的汇总行，第二个判断跳过没有请求名的行。问题出在 Locust 汇总行的实际结构："
        "`Type` 列是空字符串，`Name` 列才是 `Aggregated`："
    )
    new_22 = (
        "**这一节保留的是修复前的发现过程**：旧过滤写的是 `raw.get(\"Type\") == \"Aggregated\" or not raw.get(\"Name\")`，"
        "只认 `Type == Aggregated`，而 Locust 汇总行的实际结构是 `Type` 为空、`Name` 为 `Aggregated`："
    )
    assert old_22 in text
    text = text.replace(old_22, new_22, 1)

    old_116 = (
        "`Type` 是 `\"\"`，`Name` 是 `\"Aggregated\"`，两个过滤条件都不成立，所以这一行被追加进 rows。"
        "按“逐接口行”的语义，它不该在这里；它的存在会直接污染 totals，这是下一篇“常见坑”里的第一条，"
        "也是读这份数据的第一个复核点。"
    )
    new_116 = (
        "`Type` 是 `\"\"`，`Name` 是 `\"Aggregated\"`，旧过滤的两个条件都不成立，所以这一行曾被追加进 rows，"
        "并直接污染 totals。现在解析器同时检查 `Name == \"Aggregated\"` 与空字段（`labs/_shared/perf_report.py:147-150`），"
        "`test_parse_csv.py::test_aggregated_row_is_skipped` 锁住这个行为；真实可核对的数据见该测试。"
    )
    assert old_116 in text
    text = text.replace(old_116, new_116, 1)

    old_322 = (
        "2. Type 是空字符串，Name 是 `Aggregated`（`perf-lab/out/locust_stats.csv:6`）。"
        "过滤是 `raw.get(\"Type\") == \"Aggregated\" or not raw.get(\"Name\")`（`labs/_shared/perf_report.py:147`），"
        "两个条件都不满足，所以保留。若按 Name 过滤或检查 `Type in (\"\", \"Aggregated\")` 才能跳过它。"
    )
    new_322 = (
        "2. Type 是空字符串，Name 是 `Aggregated`（`perf-lab/out/locust_stats.csv:6`）。"
        "旧过滤 `raw.get(\"Type\") == \"Aggregated\" or not raw.get(\"Name\")` 两个条件都不满足，所以曾保留；"
        "现在改为同时判断 `Name == \"Aggregated\"` 与空字段（`labs/_shared/perf_report.py:147-150`）即可跳过它。"
    )
    assert old_322 in text
    text = text.replace(old_322, new_322, 1)

    old_ans8 = (
        "8. 解析器把 4 个接口行（合计 43）和一个 Aggregated 行（43）都放进了 rows，`summarize` 对 rows 求和得到 86；"
        "`p95` 取最大值不受影响（本次仍为 14），但 requests 与 rps 翻倍。CSV 中 `perf-lab/out/locust_stats.csv:2-6` 可逐行核对。"
    )
    new_ans8 = (
        "8. 旧解析器把 4 个接口行（合计 43）和一个 Aggregated 行（43）都放进了 rows，`summarize` 对 rows 求和得到 86，"
        "requests 与 rps 翻倍；现在解析器会跳过 `Name == \"Aggregated\"`（`labs/_shared/perf_report.py:147-150`），"
        "`totals.requests` 等于逐接口之和不重复计入，回归见 `labs/perf-05-report/test_parse_csv.py`。"
    )
    assert old_ans8 in text
    text = text.replace(old_ans8, new_ans8, 1)

    EXEC.write_text(text, encoding="utf-8")
    print("execute-report patched")


def patch_platform() -> None:
    text = PLAT.read_text(encoding="utf-8")
    start = text.index("### 4.3 `Aggregated` 行的真实问题")
    end = text.index("### 4.4 `to_summary_json` 的结构", start)
    replacement = """### 4.3 `Aggregated` 行曾经重复计入（2026-12-16 已修复）

技能的反模式明确写着“NEVER 把 `Aggregated` 行当接口行重复计数”（`.claude/skills/shenle-locust-report/SKILL.md:49-55`）。修复前解析器只判断 `Type`：

```python
if not raw.get("Name") or raw.get("Type") == "Aggregated":
    continue
```

而真实 Locust CSV 的汇总行 `Type` 是空、`Name` 是 `Aggregated`，条件不成立，汇总行被当成接口行重复计入。

**修复后的代码**（`labs/_shared/perf_report.py:147-150`）同时检查 `Type` 和 `Name`：

```python
if raw.get("Type") == "Aggregated" or raw.get("Name") == "Aggregated":
    continue
if not raw.get("Name") or not raw.get("Type"):
    continue
```

并用 `labs/perf-05-report/test_parse_csv.py::test_aggregated_row_is_skipped`（真实 Locust CSV 头 + Aggregated 行）锁住行为。修复后重新跑 demo，`perf-lab/out/summary.json` 实测 `totals = {"requests": 66, "failures": 0, "error_rate": 0.0, "p95_ms": 13.0, "rps": 6.619}`，逐接口为 `create_order 15 / login 10 / order_detail 23 / products 18`；下面的 40/80 与 43/86 都是**修复前**的历史输出，保留作为发现过程的证据。

修复前那份临时结果的逐接口行与合计如下（可看到 `Aggregated` 行被多算一次）：

| 接口 | requests | p95_ms | rps |
| --- | ---: | ---: | ---: |
| `create_order` | 14 | 5.0 | 1.4268159361038064 |
| `login` | 2 | 17.0 | 0.20383084801482948 |
| `order_detail` | 14 | 4.0 | 1.4268159361038064 |
| `products` | 10 | 3.0 | 1.0191542400741473 |
| `Aggregated` | 40 | 6.0 | 4.076616960296589 |
| 总计（`summary.json` 的 `totals`，修复前） | **80** | 17.0 | 8.153 |

真实的聚合请求数是 40，但修复前 `Aggregated` 行又被加了一次，`totals.requests` 变成 80，`rps` 也从约 4.077 变成 8.153。`totals.p95_ms` 取的是逐行最大值 17，恰好来自 `login`，并不等于 `Aggregated` 行的 6。现在同样的 CSV 经修复后的解析器处理，`Aggregated` 行被跳过，`totals.requests` 等于逐接口之和。若要复核新行为，直接跑 `labs/perf-05-report/test_parse_csv.py` 或重跑 `labs/perf-04-run/run_demo.py`。

"""
    text = text[:start] + replacement + text[end:]

    old_smoke = (
        "- `SMOKE_SECONDS = 10` 目前是生成模板里的常量和静态校验的 marker，不是编排器自动执行的步骤。"
    )
    new_smoke = (
        "- `SMOKE_SECONDS = 10` 是生成模板里的常量和静态校验的 marker；`run_demo.py` 现在会先按场景参数跑一次"
        " 1 用户 / 10 秒 constant 的 smoke（失败即停），再按场景的 shape 正式压测，已不是「只写不跑」的标记。"
    )
    if old_smoke in text:
        text = text.replace(old_smoke, new_smoke, 1)
    else:
        print("smoke sentence not found (skipped)")

    PLAT.write_text(text, encoding="utf-8")
    print("platformization patched")


if __name__ == "__main__":
    patch_exec()
    patch_platform()
