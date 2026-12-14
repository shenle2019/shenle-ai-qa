"""生成 MySQL 专栏：notes/mysql/*.md、site/mysql/*.md、labs、侧栏、索引页。

用法：python scripts/_gen_mysql.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from _mysql_content import CHAPTERS, LABS, LECTURES, QUIZ, INTERVIEW  # noqa: E402
from _mysql_extras import CHAPTER_LINKS, EXTRAS  # noqa: E402

# 章号 -> labs 目录英文短名（避免中文目录名）
SHORT = {
    "my01": "journey-logs",
    "my02": "transactions",
    "my03": "indexes",
    "my04": "locks",
    "my05": "sql-tuning",
    "my06": "replication",
    "my07": "engines-limits",
}

NOTES = ROOT / "notes" / "mysql"
SITE = ROOT / "site" / "mysql"
LABS_DIR = ROOT / "labs"
CONFIG = ROOT / "site" / ".vitepress" / "config.mts"

BY_NO = {lec["no"]: lec for lec in LECTURES}


def lecture_section(lec: dict) -> list[str]:
    extra = EXTRAS[lec["no"]]
    out = [f"## 第 {int(lec['no'])} 讲 · {lec['title']}", ""]
    out += [f"**一句话结论**：{lec['core']}", ""]
    out += ["### 机制", "", lec["mech"], "", lec["mech2"], ""]
    out += ["```sql", lec["code1"], "```", ""]
    if lec["code2"]:
        out += ["```sql", lec["code2"], "```", ""]
    out += ["### 取舍：为什么不是别的做法", "", extra[0], ""]
    out += ["### 现场现象：怎么验证它真的在发生", "", extra[1], ""]
    out += ["### 常见误用", "", extra[2], ""]
    out += [f"**本讲自测**：{lec['selfcheck']}", ""]
    return out


def chapter_note(ch: dict) -> str:
    nums = ch["lectures"]
    out = [f"# {ch['slug'][2:]} {ch['title']}", "", ch["intro"], "", "## 本章实操", ""]
    for cmd in LABS[ch["slug"]]:
        out += ["```bash", cmd, "```", ""]
    out += ["## 讲次索引", ""]
    out.append("| 讲 | 标题 | 一句话结论 |")
    out.append("| --- | --- | --- |")
    for no in nums:
        lec = BY_NO[no]
        out.append(f"| {int(no)} | {lec['title']} | {lec['core']} |")
    out.append("")
    out += ["## 为什么这样设计", "", ch["why"], ""]
    out += ["## 在整门课里的位置", "", CHAPTER_LINKS[ch["slug"]], ""]
    out += ["## 一手验证", "", ch["verify"], ""]
    out.append("")

    for no in nums:
        out += lecture_section(BY_NO[no])

    out += ["## 常见坑", ""]
    out.append("- 把「经验」当成机制：不 EXPLAIN 就断言某条 SQL 走了索引。")
    out.append("- 只看主库：延迟、锁等待、复制状态都在备库侧，不查等于没查。")
    out.append("- 用调参掩盖模型问题：全表扫描的 SQL，参数怎么调都不会快。")
    out.append("")

    out += ["## 自测", ""]
    for i, q in enumerate(QUIZ[ch["slug"]], 1):
        out.append(f"{i}. {q}")
    out += ["", "### 附：答案", ""]
    answers = {
        "my01": [
            "不能颠倒：必须 redo prepare → binlog → redo commit，否则崩溃恢复无法判断 binlog 是否完整。",
            "丢的是「最近 1 秒内已提交但未刷盘的 redo」——操作系统崩溃会丢，进程崩溃不丢（还在页缓存）。",
            "触发 checkpoint，主动刷脏页；若刷不过来，写入会被阻塞（表现为抖动）。",
        ],
        "my02": [
            "快照读在第一次 SELECT 时生成 Read View 并复用；当前读读最新已提交版本并加 next-key lock。",
            "间隙锁只互斥插入，不互斥彼此；两个事务各持相邻间隙锁再尝试插入对方间隙时互相等待。",
            "UPDATE 是当前读，必须基于最新已提交版本，否则会覆盖别人已提交的修改。",
        ],
        "my03": [
            "按每页 16KB、每行 1KB 估算，3 层大致 2 亿行量级（叶节点约 1600 万页 × 每页十几行）。",
            "因为查询所需列都在索引叶子里，不需要按主键回聚簇索引再取一次。",
            "前缀索引只存前 N 个字符，无法提供完整列值，所以不能覆盖。",
        ],
        "my04": [
            "锁加在扫描到的索引记录与间隙上；没索引就扫全表，于是锁全表。",
            "DDL 等 MDL 写锁时，后续新查询也要排在它后面，形成队列堆积。",
            "插入意向锁表示「我要在某间隙插入」，多个意向锁可共存，但与间隙锁互斥。",
        ],
        "my05": [
            "InnoDB 有 MVCC，每行可见性不同，必须逐行判断；MyISAM 直接存总行数。",
            "当排序字段与索引顺序一致、且能顺序扫描时不需要 filesort。",
            "小表驱动大表，且被驱动表的连接列有索引。",
        ],
        "my06": [
            "该指标基于「回放到的位点时间」估算，主库长时间无写入时会显示 0，但数据可能仍落后。",
            "写后短时间内强制读主、或按 GTID 判断备库是否已追上。",
            "完整 binlog + 覆盖故障窗口的备份。",
        ],
        "my07": [
            "提交阶段不检查 killed 标志，必须等提交完成才能退出。",
            "内存临时表超过 tmp_table_size 时转磁盘临时表。",
            "不能，达到类型上限后 INSERT 直接报错，必须换更大类型或换发号方式。",
        ],
    }[ch["slug"]]
    for i, a in enumerate(answers, 1):
        out.append(f"{i}. {a}")
    out.append("")

    out += ["## 学生常问", ""]
    out += ["**Q：这些结论在 MySQL 5.7 和 8.0 上一样吗？**", ""]
    out.append("A：机制一致的部分（B+ 树、MVCC、两阶段提交）不变；8.0 在直方图统计、并行复制、data_locks 视图上有增强，排障命令以 8.0 为准。")
    out.append("")
    out += ["**Q：只背结论不跑能过面试吗？**", ""]
    out.append("A：能过一部分，但面试官追问「你怎么验证的」就露馅；本专栏每章都给了一手验证命令。")
    out.append("")

    out += ["## 面试题", ""]
    for q in INTERVIEW[ch["slug"]]:
        out.append(f"- {q}")
    out.append("")

    out += ["## 延伸知识", ""]
    out.append("- 官方文档 *MySQL 8.0 Reference Manual* 的 InnoDB Locking / Optimizer 两章，是本章结论的原始出处。")
    out.append("- `sys` 库的 `innodb_lock_waits`、`statements_with_full_table_scans` 是排障首选视图。")
    out.append("- 索引与锁的边界在分库分表后会变化，后续如需可另开专题。")
    out.append("")
    return "\n".join(out)


def chapter_shell(ch: dict) -> str:
    return (
        "---\n"
        f"title: {ch['slug'][2:]} {ch['title']}\n"
        "---\n\n"
        f"<!-- @include: ../../notes/mysql/{ch['slug']}.md -->\n"
    )


def index_page() -> str:
    out = [
        "# MySQL 实战 45 讲 · 学习笔记",
        "",
        "按七个主题重排的 45 讲笔记：每讲给一句话结论、机制拆解与手边能执行的 SQL；每章末尾有自测（含答案）、学生常问与面试题。",
        "",
        "> 内容基于林晓斌《MySQL 实战 45 讲》的学习与重述，只记要点与验证方式，不转载讲义原文。",
        "",
        "## 主题索引",
        "",
        "| 章 | 主题 | 讲数 | 覆盖讲次 |",
        "| --- | --- | --- | --- |",
    ]
    for ch in CHAPTERS:
        nums = "、".join(str(int(n)) for n in ch["lectures"])
        out.append(f"| [{ch['slug'][2:]} {ch['title']}](./{ch['slug']}.md) | {ch['intro'][:24]}… | {len(ch['lectures'])} | {nums} |")
    out += ["", "## 45 讲一览", ""]
    for ch in CHAPTERS:
        out.append(f"### {ch['slug'][2:]} {ch['title']}")
        out.append("")
        out.append("| 讲 | 标题 | 一句话结论 |")
        out.append("| --- | --- | --- |")
        for no in ch["lectures"]:
            lec = BY_NO[no]
            out.append(f"| {int(no)} | [{lec['title']}](./{ch['slug']}.md#第-{int(no)}-讲--{lec['title']}) | {lec['core']} |")
        out.append("")
    out += [
        "## 怎么用这份笔记",
        "",
        "1. 先读每讲的「一句话结论」，判断这讲是否与当前问题相关。",
        "2. 再看「机制」两段，理解为什么，而不是记结论。",
        "3. 把 SQL 贴到自己的实例上跑一遍，对照输出。",
        "4. 用章末自测检验，答不上来就回到对应讲。",
        "",
    ]
    return "\n".join(out)


def labs_readme(ch: dict) -> str:
    lines = [f"# {ch['slug'][2:]} {ch['title']} · 实操", "", "本章实验全部是可直接粘贴执行的 SQL / 命令，按需改库名表名。", ""]
    lines.append("## 前置")
    lines.append("")
    lines.append("- 需要一个可写的 MySQL 实例（本仓库不内置数据）。")
    lines.append("- 未在你的实例上跑过的命令，笔记里会标「未验证」，不要当成已验证结论。")
    lines.append("")
    lines.append("## 命令")
    lines.append("")
    for cmd in LABS[ch["slug"]]:
        lines.append("```bash")
        lines.append(cmd)
        lines.append("```")
        lines.append("")
    lines.append("## 建议练习")
    lines.append("")
    for i, q in enumerate(QUIZ[ch["slug"]], 1):
        lines.append(f"{i}. {q}")
    lines.append("")
    return "\n".join(lines)


def patch_sidebar() -> str:
    cfg = CONFIG.read_text(encoding="utf-8")
    if "'/mysql/'" in cfg:
        return "sidebar already patched"
    items = []
    for ch in CHAPTERS:
        items.append(
            "            { text: '%s %s', link: '/mysql/%s' }," % (ch["slug"][2:], ch["title"], ch["slug"])
        )
    block = (
        "        {\n"
        "          text: 'MySQL 实战 45 讲',\n"
        "          collapsed: false,\n"
        "          items: [\n"
        "            { text: '索引与导览', link: '/mysql/' },\n"
        + "\n".join(items)
        + "\n"
        "          ],\n"
        "        },\n"
    )
    anchor = "        {\n          text: '延伸阅读',"
    if anchor not in cfg:
        return "anchor not found; sidebar NOT patched"
    cfg = cfg.replace(anchor, block + anchor, 1)
    CONFIG.write_text(cfg, encoding="utf-8")
    return "sidebar patched"


def main() -> None:
    NOTES.mkdir(parents=True, exist_ok=True)
    SITE.mkdir(parents=True, exist_ok=True)
    total_lectures = 0
    for ch in CHAPTERS:
        total_lectures += len(ch["lectures"])
        (NOTES / f"{ch['slug']}.md").write_text(chapter_note(ch), encoding="utf-8")
        (SITE / f"{ch['slug']}.md").write_text(chapter_shell(ch), encoding="utf-8")
        lab = LABS_DIR / f"mysql-{ch['slug'][2:]}-{SHORT[ch['slug']]}"
        lab.mkdir(parents=True, exist_ok=True)
        (lab / "README.md").write_text(labs_readme(ch), encoding="utf-8")
    (SITE / "index.md").write_text(index_page(), encoding="utf-8")
    print("chapters:", len(CHAPTERS), "lectures:", total_lectures)
    print(patch_sidebar())


if __name__ == "__main__":
    main()
