---
title: Skills 库
---

# Skills 库

平台在用的 26 个技能，全部可直接读全文、也可下载原始文件（zip 内含 `SKILL.md` 与 references）。

| 技能 | 一句话说明 | 正文 | references | 打开 |
| --- | --- | --- | --- | --- |
| `playwright-cli` | 需要直接驱动浏览器做一次性的页面操作或取页面文本时时使用。支持 playwright, browser, page, … | 302 行 | 11 | [预览](/skills/playwright-cli) · [下载 zip](/skills/playwright-cli.zip) |
| `shenle-android-case-generator` | 使用场景：把安卓测试点分析文档（.md）转成 App 功能测试用例，每批一个独立新文件。当用户说「生成 App 用例」… | 298 行 | 2 | [预览](/skills/shenle-android-case-generator) · [下载 zip](/skills/shenle-android-case-generator.zip) |
| `shenle-android-cli` | 需要在安卓真机或模拟器上完成点击、输入、截图与界面断言时时使用。支持 android, adb, uiautomato… | 301 行 | 2 | [预览](/skills/shenle-android-cli) · [下载 zip](/skills/shenle-android-cli.zip) |
| `shenle-android-testpoint` | 使用场景：读安卓界面层级与需求，产出移动端测试点分析文档（.md，含手势 / 中断 / 权限分支）。当用户说「分析 A… | 259 行 | 2 | [预览](/skills/shenle-android-testpoint) · [下载 zip](/skills/shenle-android-testpoint.zip) |
| `shenle-api-case-generator` | 使用场景：把接口文档（.md）变成可执行的 API 测试用例（正常 / 边界 / 异常），每个接口一个独立文件，文件名… | 220 行 | 2 | [预览](/skills/shenle-api-case-generator) · [下载 zip](/skills/shenle-api-case-generator.zip) |
| `shenle-api-cli` | 用 shenle-api-cli 替代 curl 跑接口任务（AIQE 测试计划）。触发词：「调这个接口」「跑 API… | 224 行 | 1 | [预览](/skills/shenle-api-cli) · [下载 zip](/skills/shenle-api-cli.zip) |
| `shenle-api-doc-generator` | 使用场景：把抓包产物（raw JSON / HAR / 清单 .json）整理成标准化接口文档 .md，并给出用例骨架… | 253 行 | 2 | [预览](/skills/shenle-api-doc-generator) · [下载 zip](/skills/shenle-api-doc-generator.zip) |
| `shenle-api-record` | 需要抓取接口请求并沉淀成可执行的接口资产或用例时时使用。支持 api-record, 抓包, 代理, 证书, 请求模板… | 118 行 | 1 | [预览](/skills/shenle-api-record) · [下载 zip](/skills/shenle-api-record.zip) |
| `shenle-device-record` | Use when the user wants to record UI from a real Android de… | 125 行 | 2 | [预览](/skills/shenle-device-record) · [下载 zip](/skills/shenle-device-record.zip) |
| `shenle-dynamic-function-generator` | 需要为测试平台动态生成可复用函数（数据处理、断言、适配器）时时使用。支持 generator, 动态函数, 代码生成,… | 293 行 | 2 | [预览](/skills/shenle-dynamic-function-generator) · [下载 zip](/skills/shenle-dynamic-function-generator.zip) |
| `shenle-locust-perf` | 性能压测编排：先校验 scenario.yaml，再生成 locustfile.py，10 秒 smoke 后按形状放… | 94 行 | 1 | [预览](/skills/shenle-locust-perf) · [下载 zip](/skills/shenle-locust-perf.zip) |
| `shenle-locust-report` | 解析 Locust stats CSV 生成 summary.json（totals/per_endpoint/gat… | 82 行 | 1 | [预览](/skills/shenle-locust-report) · [下载 zip](/skills/shenle-locust-report.zip) |
| `shenle-locust-scenario` | 校验并解释性能压测场景（scenario.yaml），把 users/spawn_rate/duration_s/sh… | 84 行 | 1 | [预览](/skills/shenle-locust-scenario) · [下载 zip](/skills/shenle-locust-scenario.zip) |
| `shenle-locust-script` | 把 scenario.yaml 生成可执行的 locustfile.py 并做静态校验（compile+6 条约定 m… | 82 行 | 1 | [预览](/skills/shenle-locust-script) · [下载 zip](/skills/shenle-locust-script.zip) |
| `shenle-mitmproxy-record` | 使用场景：用 mitmproxy 代理录制 HTTP/HTTPS 流量，产出可归档的请求清单（.json）与接口资产，… | 253 行 | 0 | [预览](/skills/shenle-mitmproxy-record) · [下载 zip](/skills/shenle-mitmproxy-record.zip) |
| `shenle-platform-kit` | 用一套纯标准库的参考实现造 AI 测试平台：配置分层与脱敏、OpenAPI 资产校验、用例执行器、异步计划队列、报告与… | 101 行 | 1 | [预览](/skills/shenle-platform-kit) · [下载 zip](/skills/shenle-platform-kit.zip) |
| `shenle-report-generate-html` | 使用场景：跑完 shenle-ai-test-runner 之后，要把 allure-results 的 JSON 渲… | 188 行 | 1 | [预览](/skills/shenle-report-generate-html) · [下载 zip](/skills/shenle-report-generate-html.zip) |
| `shenle-test-flow-builder` | 把若干接口或页面步骤编排成一条可重复执行的测试流程时时使用。支持 flow, step, yaml, 编排, 断言, … | 265 行 | 4 | [预览](/skills/shenle-test-flow-builder) · [下载 zip](/skills/shenle-test-flow-builder.zip) |
| `shenle-test-plan-generator` | 需要从需求或接口清单生成测试计划、拆出用例范围与排期时时使用。支持 plan, 用例范围, 优先级, 排期, 风险 相… | 171 行 | 4 | [预览](/skills/shenle-test-plan-generator) · [下载 zip](/skills/shenle-test-plan-generator.zip) |
| `shenle-test-runner` | 按计划批量执行用例、汇总结果并产出报告时时使用。支持 runner, 执行, 结果汇总, 报告, 退出码 相关操作；U… | 212 行 | 1 | [预览](/skills/shenle-test-runner) · [下载 zip](/skills/shenle-test-runner.zip) |
| `shenle-web-case-generator` | 使用场景：把 Web 测试点分析文档（.md）转成可执行的功能测试用例，每批一个独立新文件。当用户说「生成 Web 用… | 260 行 | 2 | [预览](/skills/shenle-web-case-generator) · [下载 zip](/skills/shenle-web-case-generator.zip) |
| `shenle-web-cli` | 需要用自然语言描述在网页上点击、输入、截图并读回页面状态时时使用。支持 web-cli, 浏览器, navigate,… | 262 行 | 1 | [预览](/skills/shenle-web-cli) · [下载 zip](/skills/shenle-web-cli.zip) |
| `shenle-web-record` | 需要在真实浏览器里录制操作步骤并导出可回放的脚本时时使用。支持 record, 录制, SNAP, 回放, 步骤 相关… | 186 行 | 0 | [预览](/skills/shenle-web-record) · [下载 zip](/skills/shenle-web-record.zip) |
| `shenle-web-testpoint` | 使用场景：读 Web 需求文档或页面快照，产出测试点分析文档（.md，含功能点 / 状态迁移 / 边界 / 异常）。当… | 243 行 | 2 | [预览](/skills/shenle-web-testpoint) · [下载 zip](/skills/shenle-web-testpoint.zip) |
| `skill-creator` | 新建一个 skill 或给已有 skill 补结构、改 description 时时使用。支持 skill, SKIL… | 259 行 | 4 | [预览](/skills/skill-creator) · [下载 zip](/skills/skill-creator.zip) |
| `zentao-cli` | 使用场景：用 zentao CLI 查询与操作禅道（项目集 / 产品 / 项目 / 执行 / 需求 / Bug / 任… | 267 行 | 1 | [预览](/skills/zentao-cli) · [下载 zip](/skills/zentao-cli.zip) |

## 怎么用

解开 zip，把整个目录放进项目的 `.claude/skills/` 下，重启会话即可被识别。

每个技能的评分与设计取舍见 [Skills 手册](/kb/skills/)，单次调用记录见 [Skills 单跑记录](/labs/skills/)。
