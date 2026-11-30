# -*- coding: utf-8 -*-
"""修正 skill 里的过时/虚假表述：不存在命令、虚构示例项目、失效链接、越界选项。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / ".claude/skills/shenle-test-runner/SKILL.md"
DETAIL = ROOT / ".claude/skills/shenle-test-runner/references/detail.md"


def patch(path: Path, pairs):
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert old in text, f"{path.name} 找不到：{old[:60]!r}"
        text = text.replace(old, new, 1)
    path.write_text(text, encoding="utf-8")
    print("patched", path.relative_to(ROOT))


patch(
    SKILL,
    [
        (
            '- "shenle-test-runner run <plan-id>"',
            '- "python labs/ch46-toolchain/ch46_runner.py --project <项目根> --plan <plan-id>"',
        ),
        (
            "## 前置\n"
            "- 当前 CWD 必须是 **目标项目根**（含 `AI-自动化测试计划/` `AI-自动化测试编排/` `AI-自动化测试用例/` "
            "`AI-动态函数管理/` `AI-环境变量/` 5 个同级目录）\n"
            "- 项目结构见 `示例项目-读书屋/`\n"
            "- 执行器可以是本 skill 驱动的 agent、未来的 `shenle-test-runner run` CLI，或任何按本规约实现 runner 的程序",
            "## 前置\n"
            "- 目标目录必须含 `AI-自动化测试计划/` `AI-自动化测试编排/` `AI-自动化测试用例/` "
            "`AI-动态函数管理/` `AI-环境变量/` 5 个同级目录\n"
            "- 本仓库自带一套可跑样本：`labs/ch46-toolchain/examples/project_data/`（计划 `plan-api-demo`）\n"
            "- 执行器二选一：\n"
            "  - **本仓库的最小实现**：`python labs/ch46-toolchain/ch46_runner.py --project <项目根> --plan <plan-id>`"
            "（只做 `api` 与 `dynamic-function`；`web` / `app` 直接报错并指向 `shenle-web-cli` / `shenle-android-cli`）\n"
            "  - **agent 照本规约手工执行**：没有代码时的原始形态，慢且不可复现，只建议在没有 runner 的项目里用",
        ),
        (
            "- 生成 plan 的 skill：[shenle-test-plan-generator](../../shenle-test-plan-generator/skill/shenle-test-runner/SKILL.md)（如已建）\n"
            "- 生成编排的 skill：[shenle-test-flow-builder](../../shenle-test-flow-builder/skill/shenle-test-runner/SKILL.md)（如已建）\n"
            "- 生成动态函数的 skill：[shenle-dynamic-function-generator](../../shenle-dynamic-function-generator/skill/shenle-dynamic-function-generator/SKILL.md)\n"
            "- 跑接口的底层工具：[shenle-api-record](../../shenle-api-record/skill/shenle-api-record/SKILL.md)（录制源数据）\n"
            "- 跑 web/app 用例的底层工具：[shenle-web-cli](../../shenle-web-cli/skill/shenle-web-cli/SKILL.md)、[shenle-android-cli](../../shenle-android-cli/skill/shenle-android-cli/SKILL.md)",
            "- 生成 plan 的 skill：`../shenle-test-plan-generator/SKILL.md`\n"
            "- 生成编排的 skill：`../shenle-test-flow-builder/SKILL.md`\n"
            "- 生成动态函数的 skill：`../shenle-dynamic-function-generator/SKILL.md`\n"
            "- 录制接口源数据：`../shenle-api-record/SKILL.md`\n"
            "- 跑 web / app 用例（runner 不负责这两类）：`../shenle-web-cli/SKILL.md`、`../shenle-android-cli/SKILL.md`\n"
            "- 本仓库的最小实现与样本：`labs/ch46-toolchain/ch46_runner.py`、`labs/ch46-toolchain/examples/project_data/`",
        ),
        (
            "| 想做什么 | 怎么做 |\n"
            "| --- | --- |\n"
            "| 跑全量 | 按 config 里的 cases 全部执行 |\n"
            "| 只跑冒烟 | `--only smoke` 先过一遍主路径 |\n"
            "| 看失败 | 先看分类（环境/数据/断言），再看单条 |\n"
            "| 出报告 | Markdown 给人看，JUnit 给 CI 看 |\n"
            "\n"
            "示例：先看真实帮助，再抄参数，别凭记忆写子命令。\n"
            "\n"
            "```bash\n"
            "shenle-test-runner --help\n"
            "```",
            "| 想做什么 | 怎么做 |\n"
            "| --- | --- |\n"
            "| 看有哪些参数 | `python labs/ch46-toolchain/ch46_runner.py --help` |\n"
            "| 只渲染不发请求 | 加 `--dry-run`（不写报告，适合先验变量绑定） |\n"
            "| 跑一份计划 | `--project <项目根> --plan <plan-id>` |\n"
            "| 看失败 | 先看报告里那条 task 的 `error`，再分环境/数据/断言 |\n"
            "| 出报告 | runner 写 `result-<时间>.yaml`；要 HTML 再走 `shenle-report-generate-html` |\n"
            "\n"
            "本实现没有 `--only`：计划里写了什么就跑什么。只想跑冒烟，就单独建一份小 plan。",
        ),
    ],
)

patch(
    DETAIL,
    [
        ("## 端到端例子（示例项目-读书屋）", "## 端到端例子（`labs/ch46-toolchain/examples/project_data`）"),
        (
            "- plan: `AI-自动化测试计划/plan-web-20260921-224910-登录并修改用户昵称（接口版）/meta.yaml`\n"
            "- plan.environmentKey = `读书屋-测试`\n"
            "- plan.flows[0] = `{sourceFlowId: f7d8a3b2-..., sourceFlowFile: f7d8a3b2-...yaml}`",
            "- plan: `AI-自动化测试计划/plan-api-demo/meta.yaml`\n"
            "- plan.environmentKey = `示例-测试`\n"
            "- plan.flows[0] = `{sourceFlowId: flow-login-001, sourceFlowFile: flow-login.yaml}`",
        ),
        (
            "[INIT] 加载 env_var.yaml → {api_project_url: http://novel.hctestedu.com, test_username: 15096268001, test_password: 123456}\n"
            "\n"
            "[flow 1/1] 打开 AI-自动化测试编排/f7d8a3b2-...yaml\n"
            '  case_flow: "登录并修改用户昵称"',
            "[INIT] 加载 env_var.yaml → {api_project_url: http://127.0.0.1:8765, test_username: 15000000000, test_password: 123456}\n"
            "\n"
            "[flow 1/1] 打开 AI-自动化测试编排/flow-login.yaml\n"
            '  case_flow: "登录并改昵称"',
        ),
        (
            "      → 发 POST，校验 expected\n"
            '      → 从响应抽 output_datas：$.data.token → 写入 {登录Token: "<jwt>"}\n'
            "\n"
            "    task 3/3: 正常更新用户昵称\n"
            "      type=api, source_id=c3d4e5f64789aabbccddeeff001ab12\n"
            "      → 读 AI-自动化测试用例/api/user/正常更新用户昵称.yaml",
            "      → 发 POST，校验 expected（status 200 + $.data.token 非空）\n"
            '      → 从响应抽 output_datas：$.data.token → 写入 {登录Token: "<token>"}\n'
            "\n"
            "    task 3/3: 更新昵称\n"
            "      type=api, source_id=c3d4e5f64789aabbccddeeff001ab12\n"
            "      → 读 AI-自动化测试用例/api/user/更新昵称.yaml",
        ),
    ],
)
