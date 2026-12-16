"""把 4 个 locust skill 加进 Skills 手册生成器的 DATA 与分组。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "scripts" / "_gen_skill_pages.py"

NEW_GROUP = "性能压测"
ENTRIES = '''    (
        "locust-scenario", "性能压测", "shenle-locust-scenario",
        "校验并解释 performance 场景 scenario.yaml：九项必填字段、三种形状、人数与 spawn_rate、阈值。",
        ["九项契约校验", "constant / step / spike 三种形状解释", "返回 stages 与 errors，供下游生成器直接用"],
        ["python .claude/skills/shenle-locust-scenario/scripts/check_scenario.py labs/perf-02-scenario/scenarios/step.yaml"],
        "`{\\"ok\\": true, \\"errors\\": [], \\"stages\\": [...]}`",
        "字段缺失不自动补默认值；duration_s < 10 或 spawn_rate > users 直接报错",
    ),
    (
        "locust-script", "性能压测", "shenle-locust-script",
        "把 scenario.yaml 生成可执行的 locustfile.py 并做静态校验，可选 --llm 走大模型、失败回退确定性模板。",
        ["确定性模板生成", "compile + 6 条约定 marker 静态校验", "--llm 用大模型生成，校验不过回退模板并标 fallback"],
        ["python .claude/skills/shenle-locust-script/scripts/gen_locustfile.py --help"],
        "`locustfile.py` + 校验结果（ok/fallback/errors）",
        "LLM 不可用时回退模板；生成结果仍需过静态校验",
    ),
    (
        "locust-report", "性能压测", "shenle-locust-report",
        "解析 Locust stats CSV 生成 summary.json（totals/per_endpoint/gate）与内联 HTML 报告，按 thresholds 判定通过。",
        ["解析 stats CSV（跳过 Aggregated 行）", "totals / per_endpoint / thresholds / gate", "render_html + to_summary_json"],
        ["python .claude/skills/shenle-locust-report/scripts/summarize.py <locust_stats.csv> --out summary.json"],
        "`summary.json` 与 `report.html`",
        "stats csv 不存在或没有请求样本直接失败；不从失败样本里推断通过",
    ),
    (
        "locust-perf", "性能压测", "shenle-locust-perf",
        "性能压测编排：校验 scenario.yaml → 生成 locustfile.py → 10 秒 smoke → 按形状放大执行 → summary.json 与 gate。",
        ["一条命令串起四个步骤", "先 1 用户/10 秒 smoke，失败即停", "smoke 通过后按场景 shape/users/duration 正式压测"],
        ["python .claude/skills/shenle-locust-perf/scripts/run_all.py --scenario labs/perf-02-scenario/scenarios/step.yaml"],
        "`perf-lab/out/summary.json`、`report.html`、退出码 0/1/2",
        "smoke 失败不进入正式压测；场景非法直接报错退出",
    ),
]
'''

text = GEN.read_text(encoding="utf-8")
assert '"性能压测"' not in text, "already patched"
text = text.replace(
    'GROUPS = ["录制采集", "执行与定位", "编排与计划", "报告与扩展", "通用能力"]',
    'GROUPS = ["录制采集", "执行与定位", "编排与计划", "报告与扩展", "性能压测", "通用能力"]',
)
anchor = "\n]\n\nGROUPS ="
idx = text.find(anchor)
assert idx != -1, "DATA anchor not found"
text = text[:idx] + "\n" + ENTRIES + text[idx + 2:]
GEN.write_text(text, encoding="utf-8")
print("patched _gen_skill_pages.py")
