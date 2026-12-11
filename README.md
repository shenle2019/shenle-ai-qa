# shenle-ai-qa

AI 测试全栈的学习与实践仓库：**笔记**（notes）、**能跑的实操**（labs）、**对外站点**（site）。
一条主线从 Python 基础走到 AI 应用 / Agent / 大模型评估，共 65 章，837 条测试。

## 三个入口

| 想去哪 | 看这里 |
| --- | --- |
| 读知识库（章节正文、自测、面试题、延伸知识） | [站点 · 测试全栈知识库](https://shenle2019.github.io/shenle-ai-qa/) · 或以 `notes/` 为准 |
| 跑实操（每章一个独立可跑的目录） | [站点 · 实操记录](https://shenle2019.github.io/shenle-ai-qa/labs/) · 或 `labs/` |
| 看平台验收（8 个模块对照开源项目） | [站点 · 平台验收看板](https://shenle2019.github.io/shenle-ai-qa/platform/) |

在线运行（浏览器里跑 Python，不用装环境）：<https://shenle2019.github.io/shenle-ai-qa/labs/playground>。

## 结构

```
notes/     按章整理的知识库笔记（自己的话，不是原文摘录）
labs/      每章的实操代码，独立可跑，带 pytest
site/      VitePress 站点，把笔记与实操聚合成可访问的页面
docs/      内部工作文档（计划、审计、交接），不上站点
scripts/   生成与检查脚本（_check_*.py 为长期只读检查）
```

## 怎么跑

```powershell
# 全部实操测试（837 条，其中 15 条需连安卓真机，会自动 skip）
.\.venv\Scripts\python.exe -m pytest labs -q

# 单章
.\.venv\Scripts\python.exe -m pytest labs\ch57-cli-toolchain -q

# 站点（首次先装依赖）
cd site; npm ci; npm run build; npm run dev
```

## 两类规范

- 内容怎么写（章节结构、问答口径、术语、断言出处）：[CONTENT-RULES.md](CONTENT-RULES.md)
- 工程怎么干（流程、TDD、验收清单、提交与发布、反模式）：[AGENTS.md](AGENTS.md)

两条硬要求贯穿全仓：**所有问题必须带答案**；**所有数字、断言都要有可复现的出处**（脚本实取 / 代码行 / 真跑输出）。
