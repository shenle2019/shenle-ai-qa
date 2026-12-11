# AGENTS.md — 工程纪律（本仓库强制执行）

这份文件管**怎么干活**：流程、验证、提交。内容怎么写（章节结构、问答口径、术语）归
[CONTENT-RULES.md](CONTENT-RULES.md) 管。两份冲突时，内容问题看 CONTENT-RULES，工程问题看这里。

技能来自 Superpowers（`~/.agents/skills`，16 个）。动手前先读 `using-superpowers`，并在回复里写明
**Using [skill] to [purpose]**；不许用「这个太简单」当跳流程的理由。用户明确说「跳过流程」时才可以跳，
且要说明跳了哪一步、为什么。

---

## 一、强制流程（按阶段取用）

| 阶段 | 技能 | 本仓库的落点 |
| --- | --- | --- |
| 需求不清 / 新功能 | `brainstorming`（配 `grilling`） | 先问透，产出结论写进 `docs/`，不靠猜 |
| 需求清楚、多步骤 | `writing-plans` | 计划写 `docs/plans/<日期>-<主题>.md`，每步可验证、带验收标准 |
| 执行计划 | `executing-plans` 或 `subagent-driven-development` | 一次只推进一步，每步跑一次验证 |
| 多个互不依赖的任务 | `dispatching-parallel-agents` | 子代理各管一章/一个目录，禁止并行改同一文件 |
| 写实现代码 | `test-driven-development` | 新实验先写 `labs/chNN-*/test_*.py`（红），再写实现（绿） |
| 遇 bug / 回归 | `systematic-debugging` | 先复现、再定位根因、再改；禁止猜着改 |
| 声称完成前 | `verification-before-completion` | 真跑命令、贴真实输出（见第三节） |
| 完成 / 大改动 | `requesting-code-review` | 上线前自查一遍，按 `receiving-code-review` 处理意见 |
| 大重构要隔离 | `using-git-worktrees` | 只在 main 上做小修补；大改开 worktree |
| 分支收尾 | `finishing-a-development-branch` | 合并前跑完整验收 |

## 二、本仓库的分工红线

1. **内容 ≠ 代码。** `notes/` 是知识库正文，`labs/` 是能跑的代码，`site/` 是产物。三者由脚本从源头生成，
   **禁止只改 `site/.vitepress/dist` 或只改 `site/chapters/*.md` 而不动 `notes/`**——下次重建就丢。
2. **数字一律脚本实取。** 讲次数、测试数、行数、字数不许手写。用
   `.venv\Scripts\python.exe -m pytest labs -q`、`--collect-only`、`scripts/_check_lessons.py` 现取现填。
3. **断言必须有三选一的出处**：语料原文行号 / `labs/` 里某行代码 / 一次真实运行输出。都没有就写
   「经验判断，未验证」并写清前提。禁止「一定 / 必须 / 绝对不能」这类无出处的绝对句。
4. **不出现机构品牌。** 笔记、站点、实操三处的品牌词命中数必须为 0（词表见
   `scripts/_check_brand.py`，本文件不重复写具体词，避免自检时把自己算成泄漏）。
5. **中文源码只用 `write`/`edit` 工具改。** 不要用 PowerShell `Get-Content | -replace | Set-Content`
   读写含中文的文件——会变乱码（本仓库踩过 4 次）。

## 三、验收清单（说「做完了」之前逐条跑）

```powershell
# 1) 全部实操测试
.\.venv\Scripts\python.exe -m pytest labs -q

# 2) 单章测试数（填进 index 表格用）
.\.venv\Scripts\python.exe -m pytest labs\ch57-cli-toolchain -q --collect-only | Select-Object -Last 3

# 3) 站点构建（不通过就是没做完；首次或 node_modules 被清后先装依赖）
cd site; npm ci; npm run build; cd ..

# 4) 死链与页面完整性
.\.venv\Scripts\python.exe scripts\_check_pages.py
.\.venv\Scripts\python.exe scripts\_check_notes_links.py

# 5) 品牌词与乱码
.\.venv\Scripts\python.exe scripts\_check_brand.py

# 6) 线上核对（推完后）
gh run list --limit 1 --json conclusion
```

任一条红着就不许提交、不许汇报「已完成」。

## 四、提交与发布

- 一次提交一个主题；消息写「改了什么 + 为什么」，不用「update」。示例：
  `feat(ch57): 按课程原话重写 16 讲，补 labs 逐讲示例`
- 不提交：`site/.vitepress/dist/`、`.env`、`corpus/`（目录联接）、`_ref_corpus/`、临时截图。
- 推 `main` 即触发 GitHub Pages；推完等 Actions `success` 再核对线上，别用本地预览当线上证据。
- 文档站与平台（ai-qa-lab / Railway）是两个发布面：站点改动只推这里；技能文档改动才同步平台。

## 五、反模式清单（出现即打回）

- 只改产物（dist / 生成的 md），不改源头（notes / script）。
- 汇报里出现没有对应命令输出的数字。
- 「跑了一下没问题」但没有命令、没有输出、没有退出码。
- 为了让测试绿而改断言或跳测试（除非原断言本身写错，且说明了理由）。
- 把一次性脚本留在 `scripts/` 根目录不标注用途（见第六节）。
- 未经核实就声称「已上线」——只有 Actions success + 线上 200 才算。

## 六、脚本约定

`scripts/` 下的脚本分三类，文件名前缀区分：

- `_*.py` —— 一次性修复/生成脚本（239 个），可复用性低，**用完即可归档**；新增时在文件头写一句用途。
- `_check_*.py` —— 只读检查脚本（页面完整性、链接、品牌词），长期保留，验收清单会调用。
- 其余无前缀 —— 长期工具（如 `build_index.py`）。

新增脚本必须能重复运行（幂等）：用 `if old in text: replace` 之类断言，改不到就报错，不许静默成功。
