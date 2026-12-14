"""MySQL 专栏收尾二：统一正文 H1 与页面 title，并给 /mysql/ 加独立侧栏。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes" / "mysql"
SITE = ROOT / "site" / "mysql"
CONFIG = ROOT / "site" / ".vitepress" / "config.mts"

TITLES = {
    "my01": "一条 SQL 的旅程与日志",
    "my02": "事务与隔离",
    "my03": "索引与 B+ 树",
    "my04": "锁与并发",
    "my05": "SQL 优化与执行计划",
    "my06": "复制、高可用与运维",
    "my07": "引擎、临时表与边界",
}


def normalise_headings() -> None:
    for slug, title in TITLES.items():
        note = NOTES / f"{slug}.md"
        text = note.read_text(encoding="utf-8")
        lines = text.splitlines()
        if lines and lines[0].startswith("# "):
            lines[0] = f"# {slug[2:]} · {title}"
            note.write_text("\n".join(lines) + "\n", encoding="utf-8")

        page = SITE / f"{slug}.md"
        page_text = page.read_text(encoding="utf-8")
        page_text = re.sub(
            r"^title: .*$",
            f"title: {slug[2:]} · {title}",
            page_text,
            count=1,
            flags=re.M,
        )
        page.write_text(page_text, encoding="utf-8")
    print("headings normalised")


def add_mysql_sidebar() -> None:
    text = CONFIG.read_text(encoding="utf-8")
    if "'/mysql/': [" in text:
        print("mysql sidebar already exists")
        return

    group = ""

    block = (
        "\n      '/mysql/': [\n"
        "        {\n"
        "          text: 'MySQL 实战 45 讲',\n"
        "          items: [\n"
        "            { text: '索引与导览', link: '/mysql/' },\n"
        "            { text: '01 一条 SQL 的旅程与日志', link: '/mysql/my01' },\n"
        "            { text: '02 事务与隔离', link: '/mysql/my02' },\n"
        "            { text: '03 索引与 B+ 树', link: '/mysql/my03' },\n"
        "            { text: '04 锁与并发', link: '/mysql/my04' },\n"
        "            { text: '05 SQL 优化与执行计划', link: '/mysql/my05' },\n"
        "            { text: '06 复制、高可用与运维', link: '/mysql/my06' },\n"
        "            { text: '07 引擎、临时表与边界', link: '/mysql/my07' },\n"
        "          ]\n"
        "        },\n"
        "        {\n"
        "          text: '延伸阅读',\n"
        "          items: [\n"
        "            { text: '测试全栈知识库', link: '/chapters/' },\n"
        "            { text: '实操记录', link: '/labs/' },\n"
        "            { text: 'Skills 库（可预览下载）', link: '/skills/' },\n"
        "          ]\n"
        "        }\n"
        "      ],"
    )
    anchor = "\n      '/kb/': ["
    text = text.replace(anchor, block + anchor, 1)
    CONFIG.write_text(text, encoding="utf-8")
    print("mysql sidebar added; group bytes:", len(group))


def main() -> None:
    normalise_headings()
    add_mysql_sidebar()


if __name__ == "__main__":
    main()
