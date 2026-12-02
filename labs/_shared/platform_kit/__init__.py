"""平台工程的最小可用内核（ch40–ch45 共用）。

六个模块对应六章，但共享一套数据模型：

- ``store``     —— sqlite3 落库、表结构、迁移版本（平台的地基）
- ``config``    —— 分层配置、``${VAR}`` 展开、脱敏、配置快照
- ``assets``    —— OpenAPI 子集解析、一致性校验、版本 diff
- ``executor``  —— 关键字执行器、断言、超时重试、结果落库
- ``plans``     —— 计划、优先级队列、worker、幂等、取消、重试策略
- ``report``    —— 报告（Markdown/JUnit/HTML）、准入门槛、历史对比、flaky

设计约定（六章共享，写进每章「契约」段）：

1. 只用标准库 + PyYAML（仓库既有依赖），克隆下来零安装即可跑。
2. 所有时间戳是 UTC 的 ISO8601 字符串，落库不存本地时间。
3. 所有 ID 是字符串，计划/执行用 ``plan-<n>`` / ``run-<n>``，便于人读。
4. 错误分三类：``ConfigError``（配置/环境，退出码 2）、``AssetError``（资产/契约，2）、
   ``RunError``（执行失败，1）；断言失败不算异常，落成 ``ok=False`` 的结果行。
"""

from .store import Store, init_db, open_store

__all__ = ["Store", "init_db", "open_store"]
