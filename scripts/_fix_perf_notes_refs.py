"""修正 perf-lab 笔记里的两处陈旧/不实引用：mini_shop 路径与不存在的日志函数。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes" / "perf-lab"

OLD_MINI = "labs/perf-01-mini-shop/mini_shop.py"
NEW_MINI = "labs/_shared/mini_shop.py"

OLD_SAN = (
    "- `sanitize_log_line` 与 `write_log` 在 `labs/perf-04-run/run_demo.py:16-31`，"
    "但它们不在 summary 生成链上；它们只是给 `perf_runner` 写日志用的工具"
    "（`labs/_shared/perf_runner.py:60-66`）。读代码时别把“能写日志”误认为“报告里带原始日志证据”。"
)
NEW_SAN = (
    "- 当前仓库里没有 `sanitize_log_line` / `write_log` 这类日志脱敏或落盘函数（全局搜索不到），"
    "`labs/_shared/perf_runner.py` 只有 `load_locustfile`，`run_demo.py` 只负责编排流程并读 `locust_stats.csv`。"
    "所以 summary.json / report.html 里没有原始请求日志证据；要追错请求，得自己保存 `failures.csv` 或自行加日志，"
    "别假设报告带日志。"
)


def main() -> None:
    for note in sorted(NOTES.glob("*.md")):
        text = note.read_text(encoding="utf-8")
        before = text
        text = text.replace(OLD_MINI, NEW_MINI)
        if OLD_SAN in text:
            text = text.replace(OLD_SAN, NEW_SAN, 1)
        if text != before:
            note.write_text(text, encoding="utf-8")
            print("patched", note.name)


if __name__ == "__main__":
    main()
