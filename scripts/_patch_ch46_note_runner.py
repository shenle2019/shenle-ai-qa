# -*- coding: utf-8 -*-
"""把 ch46 关于 runner 的表述改准：它先是规约，本章补了可跑的最小实现。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def patch(rel: str, pairs: list[tuple[str, str]]) -> None:
    path = ROOT / rel
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert old in text, f"{rel} 里找不到要替换的片段：{old[:40]!r}"
        text = text.replace(old, new, 1)
    path.write_text(text, encoding="utf-8")
    print("patched", rel)


NOTE = "notes/ch46-toolchain.md"

patch(
    NOTE,
    [
        (
            "| `shenle-test-runner` | 按计划跑，产出执行结果 |",
            "| `shenle-test-runner` | 执行计划的**规约**（无独立命令）；本仓库自带最小实现 `ch46_runner.py` |",
        ),
        (
            "| `test_toolchain.py` | 7 条自检：技能齐全、每个 `SKILL.md` 有 frontmatter、命令已注册、`--version` 可用、源码在位、命名已净化 |",
            "| `test_toolchain.py` | 7 条自检：技能齐全、每个 `SKILL.md` 有 frontmatter、命令已注册、`--version` 可用、源码在位、命名已净化 |\n"
            "| `ch46_runner.py` | 执行计划的最小实现：读 `meta.yaml` → 串行跑 flows → 按 type 分发 → 变量池传值 → 落报告 |\n"
            "| `examples/project_data/` | 一套能跑的 AIQE 目录结构（计划 / 编排 / 用例 / 动态函数 / 环境变量） |\n"
            "| `test_ch46_runner.py` | 16 条：变量优先级、`$.` 抽取、失败即中止、退出码、dry-run 不联网 |",
        ),
        (
            "```bash\npython -m pytest labs/ch46-toolchain -q\n# 7 passed\n```",
            "```bash\npython -m pytest labs/ch46-toolchain -q\n# 23 passed（7 条工具链自检 + 16 条 runner）\n```",
        ),
        (
            "A：另外三个不是独立命令：`shenle-ai-test-runner` / `shenle-test-runner` 是跟着技能走的编排脚本，"
            "`shenle-report-generate-html` 是技能里的渲染脚本。它们靠 `SKILL.md` 调用，不需要注册成全局命令。",
            "A：另外三个不是独立命令。`shenle-report-generate-html` 是技能里的渲染脚本；"
            "`shenle-ai-test-runner` / `shenle-test-runner` 更特殊——它们原本只有 `SKILL.md` 这份**执行规约**，"
            "没有任何可执行代码，所谓「跑一遍」其实是让 agent 照着规约一步步手工调命令。"
            "本章补上了最小实现 `ch46_runner.py`：规约里能自动化的那部分（读计划、按 type 分发、变量池传值、断言、落报告）变成代码，"
            "剩下判断仍留给 agent。",
        ),
        (
            "**Q：工具都装了，但没真机、没有视觉模型，还能验什么？**",
            "**Q：`shenle-test-runner` 是一整套 agent 实现的吗？**\n\n"
            "A：不是。它先是**规约**（`SKILL.md` + `references/detail.md`），规定「计划长什么样、变量怎么解析、失败怎么算」；"
            "执行者可以是 agent，也可以是任何按规约写的程序。本仓库在 ch46 里提供了一个最小实现，"
            "边界写死在 `--help` 里：**只做 `api` 与 `dynamic-function`**，`web` / `app` 两类任务直接报错并指向 "
            "`shenle-web-cli` / `shenle-android-cli`。判断它是「规约」还是「agent」很简单——"
            "看有没有能把一条计划从头跑到尾、并且自己产出退出码的程序；只有提示词的不算。\n\n"
            "**Q：工具都装了，但没真机、没有视觉模型，还能验什么？**",
        ),
    ],
)

# 新章节：插在「## 5. 常见坑」之前
demo = """## 4.1 让 runner 真跑一遍

规约落到代码只需要三个文件：计划、编排、用例各一份，外加一个动态函数和一份环境变量。
`labs/ch46-toolchain/examples/project_data/` 就是这套最小样本：

```
AI-自动化测试计划/plan-api-demo/meta.yaml      # environmentKey、flows[]
AI-自动化测试编排/flow-login.yaml              # case_flows[].tasks[]：动态函数 → 登录 → 改昵称
AI-自动化测试用例/api/user/正常登录.yaml        # case_id、request、input_datas、output_datas、expected
AI-动态函数管理/通用工具/generate_nickname.py   # 首行 META + execute(**kwargs)
AI-环境变量/示例-测试/env_var.yaml              # 扁平 key，供 {{var}} 解析
```

起一个本地被测服务，然后跑：

```bash
python scripts/ch46_demo_server.py          # 另一个窗口，监听 127.0.0.1:8765
python labs/ch46-toolchain/ch46_runner.py \\
  --project labs/ch46-toolchain/examples/project_data --plan plan-api-demo
```

```text
[flow] 登录并改昵称 -> pass
  [PASS] 生成昵称 (0ms)
  [PASS] 正常登录 (31ms)
  [PASS] 更新昵称 (14ms)
结论：pass
报告：.../AI-自动化测试计划/plan-api-demo/result-20261130-170029.yaml
```

三条任务为什么能串起来：第一任务把 `new_nickname` 写进变量池的「新昵称」，
第二任务从响应里按 `$.data.token` 抽出「登录Token」，第三任务的 `Authorization: Bearer {{登录Token}}`
和 `nickname: {{新昵称}}` 才渲染得出来。变量优先级是**池 > task.input_datas > case.input_datas > env**，
所以用例里写的 `stale-token` 会被前一步的真实 token 覆盖——这条有测试盯着（`test_variable_priority_*`）。

失败行为也在测试里：把登录接口改成返回 401，第三条任务**根本不会执行**，报告里只留两条，
第二条的 `error` 是 `用例 a1b2...：expected status 200, got 401`。

"""
path = ROOT / NOTE
text = path.read_text(encoding="utf-8")
assert "## 5. 常见坑" in text
text = text.replace("## 5. 常见坑", demo + "## 5. 常见坑", 1)
path.write_text(text, encoding="utf-8")
print("inserted demo section")
