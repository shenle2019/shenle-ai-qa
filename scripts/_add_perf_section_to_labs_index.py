"""在实操总览里补一段「性能压测实验室（独立栏目）」的实操表。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site" / "labs" / "index.md"

SECTION = """## 性能压测实验室（独立栏目）

性能压测的 8 个实验目录不在 01–64 编号里，它们是 `/perf-lab/` 的配套实操（编号见 `labs/perf-*`），
跟着 `/perf-lab/` 的八篇笔记一起读。

| 实验目录 | 覆盖的知识点 | 测试 |
| --- | --- | --- |
| `labs/perf-01-mini-shop` | 内存态被测服务、JSON 响应、reset/serve | 13 |
| `labs/perf-02-scenario` | scenario.yaml 九项契约、三种形状、阈值 | 14 |
| `labs/perf-03-generate` | 生成 Locustfile（模板回退、静态校验） | 3 |
| `labs/perf-03-locustfile` | Locustfile 结构、集合点、梯度 | 8 |
| `labs/perf-04-run` | 执行编排、CSV 汇总、gate、报告 | 10 |
| `labs/perf-05-report` | stats CSV 解析、Aggregated 行、HTML | 6 |
| `labs/perf-06-llm-stream` | SSE 流式、TTFT、TPOT、吞吐 | 6 |
| `labs/perf-09-skills` | 四个 skill 配套脚本 | 4 |

```bash
.venv/Scripts/python.exe -m pytest labs/perf-01-mini-shop labs/perf-02-scenario labs/perf-03-generate labs/perf-03-locustfile labs/perf-04-run labs/perf-05-report labs/perf-06-llm-stream labs/perf-09-skills -q
.venv/Scripts/python.exe labs/perf-04-run/run_demo.py      # 起 mini-shop → 10s smoke → 正式压测 → summary.json / report.html
```

实操之外还有 Prompt 契约与场景示例：`perf-lab/prompts/`、`perf-lab/scenario.yaml`。

"""


def main() -> None:
    text = PAGE.read_text(encoding="utf-8")
    if "## 性能压测实验室" in text:
        print("section already present")
        return
    anchor = "## 怎么跑"
    assert anchor in text
    text = text.replace(anchor, SECTION + anchor, 1)
    PAGE.write_text(text, encoding="utf-8")
    print("labs index patched")


if __name__ == "__main__":
    main()
