# 2026-12-02 探索清单的修复记录

| # | 问题 | 修法 | 证据 | 状态 |
| --- | --- | --- | --- | --- |
| 1 | 看板卡片章节链接跳到首页 | `_build_portfolio_page.py` 输出相对链接 `../chapters/ch55` | 线上点 8 张卡，落地页分别为 `/chapters/ch55/56/57/…/ch40` | ✅ |
| 2 | 卡片「平台里的页面」404 | 补 `PLATFORM_ORIGIN = https://ai-qa-lab-production.up.railway.app` | `all_have_host: true`，点开落到平台 `/ui/#/…` | ✅ |
| 3 | 搜索「验收看板」0 条 | 本地搜索改成**中文按单字切词**（`config.mts` 里 `miniSearch.options.tokenize = cjkTokenize`） | 线上「验收看板」命中 4 条，第一条就是「平台验收看板」 | ✅ |
| 4 | `/chapters/ch40/` 带斜杠返回 404 | 试过给每章生成 `ch40/index.html` 跳转页——**失败并回滚**：目录会遮蔽同名 `ch40.html`，导致正常地址 `/chapters/ch41` 也 404。最终保留 404 页里的自动纠正 | 现在 `/chapters/ch40/` 状态码 404，但 JS 立即跳到 `/chapters/ch40`（`landed` 正确）；`/chapters/ch41` 正常 200 | ⚠️ 静态托管的固有限制，已做到最优 |
| 5 | 搜「ch40」找不到章节 | 每章页尾加一行「本章编号 `ch40` · 直达 `/chapters/ch40`」 | 线上搜 `ch40` 命中「第 40 章 · 平台总览」；该行同时给出可分享路径 | ✅ |
| 6 | 章节 `<title>` 格式不统一 | 62 个章节页 frontmatter 统一去掉 `NN · ` 里的间隔号 | `/chapters/ch41` 标题现为「41 项目配置与环境上下文 \| shenle · AI 测试全栈」 | ✅ |
| 7 | 390px 下 ch40 表格溢出 165px | `custom.css` 加窄屏规则：表格字号 12.5px + 内联横向滚动 | 溢出从 165px 降到 101px（表内可滑），页面本身 `overflow_px: 0` | ✅ 改善 |

## 关于第 4 条的判定依据

GitHub Pages 是纯静态托管：路径 `/chapters/ch40/` 只有在存在 `chapters/ch40/index.html` 时才返回 200。但 VitePress 的 `cleanUrls` 让正文页落在 `chapters/ch40.html`，一旦创建同名目录：

- 请求 `/chapters/ch40` → 命中目录 `chapters/ch40/` → 其 `index.html` 又 `refresh` 回 `/chapters/ch40` → 循环；
- 实测副作用更严重：`/chapters/ch41` 直接 404（目录把 `.html` 挡住了）。

所以正确做法是**不建目录**，把纠正放在 404 页（`NotFound404.vue` 的 `onMounted` 已实现），并保证站内所有链接都不带尾斜杠。代价是状态码仍为 404——这是静态托管的边界，不是站点 bug。

## 本轮顺带确认没坏的东西

- 在线运行 14 段仍全部 `state=done`，console 0 报错；
- `/skills/` 22 条与 22 个 zip 都在（本轮误删过 `public/skills`，已 `git checkout` 恢复并复核 zips=22、别名目录=8）。
- 页面总数与数字：首页、`/labs/` 仍是 783 条 / 768 绿。
