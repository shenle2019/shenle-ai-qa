"""从 site/data/portfolio.json 生成 site/platform/index.md（静态 HTML 卡片，SSR 可读）。

前端组件只在客户端渲染，纯 HTML 版保证：搜索引擎、无 JS 环境、`curl` 都能看到 8 张卡。
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "site" / "data" / "portfolio.json").read_text(encoding="utf-8"))
OUT = ROOT / "site" / "platform" / "index.md"
MODULES = DATA["modules"]

STATUS = {"done": "已完成", "progress": "进行中", "planned": "待开始"}

PLATFORM_ORIGIN = "https://ai-qa-lab-production.up.railway.app"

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

STYLE = """<style>
.pf-hero{display:flex;justify-content:space-between;gap:24px;flex-wrap:wrap;padding:20px 22px;border:1px solid var(--vp-c-divider);border-radius:14px;background:var(--vp-c-bg-soft)}
.pf-eyebrow{margin:0 0 6px;font-size:11px;letter-spacing:.12em;color:var(--vp-c-text-3)}
.pf-hero h2{margin:0 0 8px;font-size:22px;border-top:none;padding-top:0}
.pf-lede{margin:0;font-size:14px;line-height:1.7;color:var(--vp-c-text-2);max-width:62ch}
.pf-metrics{display:flex;gap:20px;flex:0 0 auto;align-items:flex-start}
.pf-metrics div{text-align:right}
.pf-metrics strong{display:block;font-size:24px;color:var(--vp-c-brand-1)}
.pf-metrics span{font-size:12px;color:var(--vp-c-text-3)}
.pf-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px;margin:18px 0}
.pf-card{display:flex;flex-direction:column;gap:8px;padding:16px;border:1px solid var(--vp-c-divider);border-radius:12px;background:var(--vp-c-bg)}
.pf-head{display:flex;justify-content:space-between;align-items:center}
.pf-id{font-family:var(--vp-font-family-mono);font-size:12px;color:var(--vp-c-text-3)}
.pf-badge{font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid var(--vp-c-divider)}
.pf-badge.is-done{color:var(--vp-c-brand-1);border-color:var(--vp-c-brand-1)}
.pf-badge.is-progress{color:#b45309;border-color:#f59e0b}
.pf-card h3{margin:0;font-size:16px;border-top:none;padding-top:0}
.pf-scope{margin:0;font-size:13px;line-height:1.65;color:var(--vp-c-text-2)}
.pf-ref{margin:0;display:flex;justify-content:space-between;font-size:12px;color:var(--vp-c-text-3)}
.pf-links{display:flex;flex-wrap:wrap;gap:6px 12px;font-size:12px;margin-top:auto;padding-top:8px;border-top:1px dashed var(--vp-c-divider)}
.pf-links a{color:var(--vp-c-brand-1);text-decoration:none}
.pf-links a:hover{text-decoration:underline}
</style>"""


def card(m: dict) -> str:
    extra = "".join(
        f'<a href="..{x["href"]}">{x["label"]}</a>' for x in m["site"].get("extra", [])
    )
    return (
        '<article class="pf-card">\n'
        f'  <div class="pf-head"><span class="pf-id">{m["id"]}</span>'
        f'<span class="pf-badge is-{m["status"]}">{STATUS.get(m["status"], m["status"])}</span></div>\n'
        f'  <h3>{m["name"]}</h3>\n'
        f'  <p class="pf-scope">{m["scope"]}</p>\n'
        f'  <p class="pf-ref"><a href="{m["href"]}" target="_blank" rel="noreferrer">{m["reference"]}</a>'
        f'<span>★ {m["stars"]}</span></p>\n'
        '  <div class="pf-links">'
        f'<a href="..{m["site"]["chapter"]}">{m["site"]["chapter_label"]}</a>'
        f'<a href="{PLATFORM_ORIGIN}{m["site"]["platform"]}" target="_blank" rel="noreferrer">平台里的页面</a>'
        f"{extra}</div>\n"
        "</article>"
    )


def build() -> str:
    done = sum(1 for m in MODULES if m["status"] == "done")
    rows = "\n".join(
        f"| {name} | {what} | [第 {ch[2:]} 章](../chapters/{ch}) |" for name, what, ch in FUNCTION_PAGES
    )
    cards = "\n".join(card(m) for m in MODULES)
    return f"""---
title: 平台验收看板
description: 与测试平台 /ui/#/portfolio 同源的 8 模块验收看板：每个模块对应的章节、实操、在线样例与平台页面。
---

{STYLE}

# 平台验收看板

<div class="pf-hero">
  <div>
    <p class="pf-eyebrow">ACCEPTANCE BOARD</p>
    <h2>8 个模块，一套验收标准</h2>
    <p class="pf-lede">每个模块以同主题 star 最高的开源项目为参考，复刻核心闭环，并交付原理、步骤、效果和可访问页面。这张看板与测试平台里的 <a href="https://ai-qa-lab-production.up.railway.app/ui/#/portfolio" target="_blank" rel="noreferrer">模块验收</a> 同源：左边是平台里的模块，右边是本站在哪一章验收它。</p>
  </div>
  <div class="pf-metrics">
    <div><strong>{len(MODULES)}</strong><span>模块</span></div>
    <div><strong>{done}</strong><span>已完成</span></div>
    <div><strong>{len(MODULES) - done}</strong><span>进行中</span></div>
  </div>
</div>

<div class="pf-grid">
{cards}
</div>

## 平台功能地图

平台左侧栏有 14 个功能页。下表说明每一页在本站对应哪一章、用哪个实操验证过：

| 平台功能页 | 它解决什么 | 本站对应 |
| --- | --- | --- |
{rows}

## 规则与交付物

与平台那边同一套纪律（2026-11-02 确认）：

- 先找同主题 star 最高的开源项目，记录 star、license、链接和选型理由。
- 理解后重写核心能力，不 fork、不整仓复制。
- 复杂度下限是完整闭环：输入 → 执行 → 结果 → 可视化/报告。
- 每个模块必须交付：可运行代码、验收页面、原理说明、使用步骤、最终效果。

## 这张看板怎么保证不漂

数据不是手抄的：`scripts/_build_portfolio_data.py` 从
`ai-qa-lab/apps/sut/frontend/src/views/Portfolio.vue` 解析出 8 个模块（id / 名称 / 参考项目 / star / 状态 / 覆盖范围），
再补上「本站对应章节、实操、在线样例、平台页面」四列，落到 `site/data/portfolio.json`；
`scripts/_build_portfolio_page.py` 再把它渲染成这张页面（静态 HTML，不依赖 JS 也能读）。
平台那边改了模块，跑一次两个脚本、构建、推送，这张看板就跟着变。

```powershell
.\\.venv\\Scripts\\python.exe scripts/_build_portfolio_data.py
.\\.venv\\Scripts\\python.exe scripts/_build_portfolio_page.py
cd site; npm run build
```
"""


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} bytes={OUT.stat().st_size} cards={len(MODULES)}")


if __name__ == "__main__":
    main()
