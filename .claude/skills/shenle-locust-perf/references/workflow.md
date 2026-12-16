# 编排四步：命令、退出码、产出

## 四步

| 步 | 脚本 | 成功退出码 | 产物 |
| --- | --- | --- | --- |
| 1 校验 | `shenle-locust-scenario/scripts/check_scenario.py` | 0 | 打印 `stages` JSON |
| 2 生成 | `shenle-locust-script/scripts/gen_locustfile.py` | 0 | `locustfile.py` |
| 3 执行 | `labs/perf-04-run/run_demo.py` | gate ok 时 0，否则 1 | `locust_stats.csv`、`summary.json`、`report.html` |
| 4 汇总 | `shenle-locust-report/scripts/summarize.py` | gate ok 或未设阈值时 0 | `summary.json`、`report.html` |

## 退出码约定

- `0`：执行成功且门禁通过（或无阈值）。
- `1`：执行成功但门禁未通过（有真实失败项）。
- `2`：输入/环境错误（场景不合法、文件不存在、stats 缺失）。

## 先小后大

- smoke 固定 10 秒（`SMOKE_SECONDS = 10`）；smoke 中 `failures > 0` 不进入正式压测。
- 正式压测人数与时长来自 `scenario.yaml`；放大前先和用户确认。
