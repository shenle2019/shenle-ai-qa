---
title: 平台验收看板
description: 与测试平台 /ui/#/portfolio 同源的 8 模块验收看板：每个模块对应的章节、实操、在线样例与平台页面。
---

<style>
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
</style>

# 平台验收看板

<div class="pf-hero">
  <div>
    <p class="pf-eyebrow">ACCEPTANCE BOARD</p>
    <h2>8 个模块，一套验收标准</h2>
    <p class="pf-lede">每个模块以同主题 star 最高的开源项目为参考，复刻核心闭环，并交付原理、步骤、效果和可访问页面。这张看板与测试平台里的 <a href="https://ai-qa-lab-production.up.railway.app/ui/#/portfolio" target="_blank" rel="noreferrer">模块验收</a> 同源：左边是平台里的模块，右边是本站在哪一章验收它。</p>
  </div>
  <div class="pf-metrics">
    <div><strong>8</strong><span>模块</span></div>
    <div><strong>8</strong><span>已完成</span></div>
    <div><strong>0</strong><span>进行中</span></div>
  </div>
</div>

<div class="pf-grid">
<article class="pf-card">
  <div class="pf-head"><span class="pf-id">01</span><span class="pf-badge is-done">已完成</span></div>
  <h3>AI 协作与质量工程方法论</h3>
  <p class="pf-scope">8 模块知识图谱、分层选型决策树、AI 协作流程、落地检查表</p>
  <p class="pf-ref"><a href="https://github.com/atinfo/awesome-test-automation" target="_blank" rel="noreferrer">atinfo/awesome-test-automation</a><span>★ 7,208</span></p>
  <div class="pf-links"><a href="../chapters/ch55">第八阶段 · AI 协作模式与质量工程</a><a href="https://ai-qa-lab-production.up.railway.app/ui/#/methodology" target="_blank" rel="noreferrer">平台里的页面</a><a href="../kb/rules">内容更新规则</a></div>
</article>
<article class="pf-card">
  <div class="pf-head"><span class="pf-id">02</span><span class="pf-badge is-done">已完成</span></div>
  <h3>Python 测试开发</h3>
  <p class="pf-scope">迷你 pytest v0.1：收集、fixture、参数化、marker、断言、重试、JSON/HTML 报告；33 元测试 + 20 演示</p>
  <p class="pf-ref"><a href="https://github.com/pytest-dev/pytest" target="_blank" rel="noreferrer">pytest-dev/pytest</a><span>★ 14,661</span></p>
  <div class="pf-links"><a href="../chapters/ch01">第一阶段 · Python 与工程基础（ch01–ch07）</a><a href="https://ai-qa-lab-production.up.railway.app/ui/#/testcases" target="_blank" rel="noreferrer">平台里的页面</a><a href="../chapters/ch55">第八阶段补完（ch55–62）</a></div>
</article>
<article class="pf-card">
  <div class="pf-head"><span class="pf-id">03</span><span class="pf-badge is-done">已完成</span></div>
  <h3>AI 接口自动化测试</h3>
  <p class="pf-scope">基础接口套件 56 tests 通过；Hoppscotch 风格 API 工作台 v0.1 已上线</p>
  <p class="pf-ref"><a href="https://github.com/hoppscotch/hoppscotch" target="_blank" rel="noreferrer">hoppscotch/hoppscotch</a><span>★ 80,721</span></p>
  <div class="pf-links"><a href="../chapters/ch08">第二阶段 · 接口自动化（ch08–ch15）</a><a href="https://ai-qa-lab-production.up.railway.app/ui/#/workbench" target="_blank" rel="noreferrer">平台里的页面</a><a href="../labs/playground#_10-接口资产-从-openapi-到可校验清单">本站在线样例 10/11</a></div>
</article>
<article class="pf-card">
  <div class="pf-head"><span class="pf-id">04</span><span class="pf-badge is-done">已完成</span></div>
  <h3>AI Web 自动化测试</h3>
  <p class="pf-scope">miniplaywright v0.1：CDP 驱动、选择器、自动等待、断言、截图；6 元测试 + 33 个 SUT UI 用例</p>
  <p class="pf-ref"><a href="https://github.com/microsoft/playwright" target="_blank" rel="noreferrer">microsoft/playwright</a><span>★ 99,087</span></p>
  <div class="pf-links"><a href="../chapters/ch16">第三阶段 · Web 自动化（ch16–ch23）</a><a href="https://ai-qa-lab-production.up.railway.app/ui/#/uitest" target="_blank" rel="noreferrer">平台里的页面</a><a href="../labs/playground">本站在线样例 1–4</a></div>
</article>
<article class="pf-card">
  <div class="pf-head"><span class="pf-id">05</span><span class="pf-badge is-done">已完成</span></div>
  <h3>AI App 终端 UI 自动化</h3>
  <p class="pf-scope">miniappium v0.1：ADB/UIAutomator、元素定位、点击、等待、截图；29 元测试 + 3 个 Settings 用例</p>
  <p class="pf-ref"><a href="https://github.com/appium/appium" target="_blank" rel="noreferrer">appium/appium</a><span>★ 22,174</span></p>
  <div class="pf-links"><a href="../chapters/ch24">第四阶段 · APP 终端 UI 自动化（ch24–ch31）</a><a href="https://ai-qa-lab-production.up.railway.app/ui/#/uitest" target="_blank" rel="noreferrer">平台里的页面</a></div>
</article>
<article class="pf-card">
  <div class="pf-head"><span class="pf-id">06</span><span class="pf-badge is-done">已完成</span></div>
  <h3>性能测试专家 · AI 增强版</h3>
  <p class="pf-scope">miniload v0.1：VU 并发、ramp-up、P95/P99、阈值判定、离线报告；5 元测试 + 1 次 SUT 压测</p>
  <p class="pf-ref"><a href="https://github.com/grafana/k6" target="_blank" rel="noreferrer">grafana/k6</a><span>★ 32,102</span></p>
  <div class="pf-links"><a href="../chapters/ch32">第五阶段 · 性能测试（ch32–ch39）</a><a href="https://ai-qa-lab-production.up.railway.app/ui/#/api" target="_blank" rel="noreferrer">平台里的页面</a><a href="../labs/playground">本站在线样例 6（TTFT/TPOT/成本）</a></div>
</article>
<article class="pf-card">
  <div class="pf-head"><span class="pf-id">07</span><span class="pf-badge is-done">已完成</span></div>
  <h3>AI 测试平台与工具开发</h3>
  <p class="pf-scope">测试平台 v0.1：项目/用例/计划/执行/缺陷/报表闭环；SQLite 持久化</p>
  <p class="pf-ref"><a href="https://github.com/metersphere/metersphere" target="_blank" rel="noreferrer">metersphere/metersphere</a><span>★ 13,600</span></p>
  <div class="pf-links"><a href="../chapters/ch40">第六阶段 · AI 测试平台与工具（ch40–ch46）</a><a href="https://ai-qa-lab-production.up.railway.app/ui/#/portfolio" target="_blank" rel="noreferrer">平台里的页面</a><a href="../platform/">本章验收看板</a><a href="../labs/playground">在线样例 9–14（配置/资产/执行/队列/报告/门槛）</a></div>
</article>
<article class="pf-card">
  <div class="pf-head"><span class="pf-id">08</span><span class="pf-badge is-done">已完成</span></div>
  <h3>Agent 专项测试与大模型评估</h3>
  <p class="pf-scope">minieval v0.1：数据集、Mock/DeepSeek 裁判、相关性/忠实度/上下文指标、阈值、对比报告；5 元测试 + 5 条数据</p>
  <p class="pf-ref"><a href="https://github.com/confident-ai/deepeval" target="_blank" rel="noreferrer">confident-ai/deepeval</a><span>★ 19,242</span></p>
  <div class="pf-links"><a href="../chapters/ch47">第七阶段 · AI 应用与 Agent 专项测试（ch47–ch54）</a><a href="https://ai-qa-lab-production.up.railway.app/ui/#/skill-docs" target="_blank" rel="noreferrer">平台里的页面</a><a href="../labs/playground">在线样例 5/7（上下文窗口、GRR）</a></div>
</article>
</div>

## 平台功能地图

平台左侧栏有 14 个功能页。下表说明每一页在本站对应哪一章、用哪个实操验证过：

| 平台功能页 | 它解决什么 | 本站对应 |
| --- | --- | --- |
| 项目概览 | 全平台聚合：项目 / 用例 / 计划 / 执行 / 缺陷 | [第 40 章](../chapters/ch40) |
| 需求管理 | 上传需求 → AI 拆功能清单、界面描述、待澄清 | [第 47 章](../chapters/ch47) |
| 功能测试 | 用例生成、审核状态机、批量流转 | [第 47 章](../chapters/ch47) |
| 知识库 | 文档分块、检索、给生成提供上下文 | [第 50 章](../chapters/ch50) |
| 环境管理 | dev/test/staging 的 base URL、变量、密钥 | [第 41 章](../chapters/ch41) |
| 接口自动化 | OpenAPI 导入、单接口/场景执行、失败归因 | [第 42 章](../chapters/ch42) |
| UI 自动化 | 用例录制、Playwright 执行、失败截图 | [第 16 章](../chapters/ch16) |
| 模块管理 | 用例/接口/UI 用例的分组单位 | [第 40 章](../chapters/ch40) |
| 成员管理 | 角色决定谁能审批、谁能执行 | [第 62 章](../chapters/ch62) |
| 用户管理 | 账号目录与状态 | [第 62 章](../chapters/ch62) |
| 系统 AI 配置 | 多套大模型/向量模型/Midscene，启用其一 | [第 54 章](../chapters/ch54) |
| AI 调用日志 | 每次模型调用的输入输出、耗时、成本 | [第 48 章](../chapters/ch48) |
| Skills 手册 | 平台内读技能全文、下 zip | [第 57 章](../chapters/ch57) |
| 工具与旧版入口 | 旧版页面归档 | [第 43 章](../chapters/ch43) |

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
.\.venv\Scripts\python.exe scripts/_build_portfolio_data.py
.\.venv\Scripts\python.exe scripts/_build_portfolio_page.py
cd site; npm run build
```
