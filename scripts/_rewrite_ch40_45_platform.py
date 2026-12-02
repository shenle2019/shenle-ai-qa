"""把 ch40–ch45 改成「一台测试平台」的叙事：ch40 做总览，ch41–ch45 各自标注在平台里的位置。

数据来自 site/data/portfolio.json（由 ai-qa-lab 的 Portfolio.vue 解析而来），
所以表格里的模块名、参考项目、star 不会手抄漂移。
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes"
DATA = json.loads((ROOT / "site" / "data" / "portfolio.json").read_text(encoding="utf-8"))
MODULES = DATA["modules"]

FUNCTION_PAGES = [
    ("项目概览", "全平台聚合：项目 / 用例 / 计划 / 执行 / 缺陷", "ch40"),
    ("需求管理", "上传需求 → AI 拆功能清单、界面描述、待澄清", "ch47"),
    ("功能测试", "用例生成、审核状态机、批量流转", "ch47"),
    ("知识库", "文档分块、检索、给生成提供上下文", "ch50"),
    ("环境管理", "dev/test/staging 的 base URL、变量、密钥", "ch41"),
    ("接口自动化", "OpenAPI 导入、单接口/场景执行、失败归因", "ch42"),
    ("UI 自动化", "用例录制、Playwright 执行、失败截图", "ch16"),
    ("模块管理", "用例/接口/UI 用例的分组单位", "ch40"),
    ("成员管理", "角色决定谁能审批、谁能执行", "ch62"),
    ("用户管理", "账号目录与状态", "ch62"),
    ("系统 AI 配置", "多套大模型/向量模型/Midscene，启用其一", "ch54"),
    ("AI 调用日志", "每次模型调用的输入输出、耗时、成本", "ch48"),
    ("Skills 手册", "平台内读技能全文、下 zip", "ch57"),
    ("工具与旧版入口", "旧版页面归档", "ch43"),
]

POSITION = {
    "ch41-config": {
        "page": "环境管理",
        "does": "决定这台平台「在哪个环境跑」：同一份用例在 local / staging / prod 上跑出可解释的差异。",
        "not": "不做密钥托管、不做配置中心下发、不做多实例广播——那是运维平台的事。",
        "where": "平台里点「环境管理」，看到的是一张环境表 + 一组变量；表里每一行就是本章的 `EnvConfig`。",
    },
    "ch42-assets": {
        "page": "接口自动化 · 接口资产",
        "does": "把一份 OpenAPI 文档变成「能入库、能校验、能 diff」的接口清单。",
        "not": "不负责发请求（ch43），也不负责把错误翻译成人话（ch47 的归因）。",
        "where": "平台里「接口自动化 → 接口资产」的导入按钮，跑的就是本章的 `parse_openapi + validate + gate + save_endpoints`。",
    },
    "ch43-executor": {
        "page": "接口自动化 · 单接口 / 场景执行",
        "does": "一条用例从「读配置」到「出断言结果」的全部动作：渲染变量、发请求、断言、抽值回写。",
        "not": "不排队、不管重试策略、不生成报告——这三件事分别归 ch44 与 ch45。",
        "where": "平台里点某条接口的「调试」，背后就是本章的 `Executor.run_case`；返回的那份 `CaseResult` 会原样进执行记录。",
    },
    "ch44-plans": {
        "page": "接口自动化 · 计划与执行记录",
        "does": "一批用例怎么排队、失败要不要重来、同一份计划点两次算几次。",
        "not": "不执行用例本身（交给 ch43 的 `Executor`），也不渲染报告（ch45）。",
        "where": "平台里「接口场景 → 执行」按下之后，`executions` 表多一行、worker 开始取任务，就是本章的 `submit + Dispatcher`。",
    },
    "ch45-report": {
        "page": "项目报告 / 概览的通过率",
        "does": "把一堆结果行变成三种出口（Markdown / JUnit / HTML），再用门槛决定「这批能不能过」。",
        "not": "不做失败归因、不发通知、不做趋势图——那是 ch35 与 ch38 的内容。",
        "where": "平台首页那个「通过率 78%」和「最近 10 次执行」，就是本章 `summarize` 与 `gate` 的输出。",
    },
}


def module_rows() -> str:
    lines = ["| # | 模块 | 参考项目 | 覆盖范围 | 本站验收 |", "| --- | --- | --- | --- | --- |"]
    for m in MODULES:
        lines.append(
            f"| {m['id']} | {m['name']} | [{m['reference']}]({m['href']}) ★{m['stars']} | {m['scope']} | "
            f"[{m['site']['chapter_label']}]({m['site']['chapter']}) |"
        )
    return "\n".join(lines)


def function_rows() -> str:
    lines = ["| 平台功能页 | 它解决什么 | 本站对应 |", "| --- | --- | --- |"]
    for name, what, ch in FUNCTION_PAGES:
        lines.append(f"| {name} | {what} | [第 {ch[2:]} 章](/chapters/{ch}) |")
    return "\n".join(lines)


def rewrite_ch40() -> None:
    path = NOTES / "ch40-platform.md"
    text = path.read_text(encoding="utf-8")
    old_intro = (
        "平台的第一行代码不是「跑用例」，而是「状态存哪」。`platform_kit` 六个模块共用一套 sqlite 表结构，"
        "本章只做地基：项目、表、事务、审计、迁移版本。地基歪了，后面每一章都要打补丁。"
    )
    new_intro = (
        "这一章换个起点：先看**整台平台长什么样**，再动手写它的第一行代码。\n\n"
        "平台有 8 个模块（见下），左侧栏 14 个功能页。本章负责两件事：把这张全局图讲清楚，"
        "然后把地基打好——「状态存哪」。`platform_kit` 六个模块共用一套 sqlite 表结构，"
        "地基歪了，后面每一章都要打补丁。"
    )
    block = (
        "## 0. 平台全景：8 个模块，一套验收标准\n\n"
        "和平台里的 [模块验收](https://ai-qa-lab-production.up.railway.app/ui/#/portfolio) 同源："
        "每个模块以同主题 star 最高的开源项目为参考，复刻核心闭环。\n\n"
        + module_rows()
        + "\n\n左侧栏的 14 个功能页，在本站是这样落地的：\n\n"
        + function_rows()
        + "\n\n本章的代码只覆盖模块 07 的第一层（`store.py`）；ch41–ch45 是模块 07 的其余五层，"
        "每章开头都会再标一次「在这台平台上的位置」。看板本身在 [平台验收](/platform/)。\n\n"
    )
    if "## 0. 平台全景" in text:
        print("ch40: already has §0")
        return
    if old_intro not in text:
        print("ch40: intro anchor missing")
        return
    text = text.replace(old_intro, new_intro, 1)
    idx = text.index("## 1. 知识地图")
    text = text[:idx] + block + text[idx:]
    path.write_text(text, encoding="utf-8")
    print("ch40: rewritten with §0 platform overview")


def insert_position(name: str, spec: dict) -> None:
    path = NOTES / f"{name}.md"
    text = path.read_text(encoding="utf-8")
    head = "## 0. 在这台平台上的位置"
    if head in text:
        print(f"{name}: already has §0")
        return
    block = (
        f"{head}\n\n"
        f"平台左侧栏的「{spec['page']}」就是这一章的能力。\n\n"
        f"- **它负责**：{spec['does']}\n"
        f"- **它不负责**：{spec['not']}\n"
        f"- **在平台上看到的**：{spec['where']}\n\n"
    )
    idx = text.index("## 1. ")
    text = text[:idx] + block + text[idx:]
    path.write_text(text, encoding="utf-8")
    print(f"{name}: §0 inserted")


def main() -> None:
    rewrite_ch40()
    for name, spec in POSITION.items():
        insert_position(name, spec)


if __name__ == "__main__":
    main()
