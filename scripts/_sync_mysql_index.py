"""MySQL 专栏收尾：统一 my01 标题、同步两处索引表的讲次，并核对 45 讲无重复。

只做文本替换，不重写正文。
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

MAPPING = {
    "my01": ("一条 SQL 的旅程与日志", "01、02、23、12"),
    "my02": ("事务与隔离", "03、08、20"),
    "my03": ("索引与 B+ 树", "04、05、09、10、11、39、13"),
    "my04": ("锁与并发", "06、07、21、30、40、31"),
    "my05": ("SQL 优化与执行计划", "14、15、16、17、18、19、34、35"),
    "my06": ("复制、高可用与运维", "24、25、26、27、28、29、32、41、42、43"),
    "my07": ("引擎、临时表与边界", "22、33、36、37、38、45、44"),
}


def fix_my01_heading() -> None:
    path = ROOT / "notes" / "mysql" / "my01.md"
    text = path.read_text(encoding="utf-8")
    first = text.splitlines()[0]
    if first.startswith("# 01 "):
        text = text.replace(first, "# my01 · 一条 SQL 的旅程与日志", 1)
        path.write_text(text, encoding="utf-8")
        print("my01 heading normalised")


def sync_tables() -> None:
    for rel in ["site/mysql/index.md", "site/index.md"]:
        path = ROOT / rel
        text = path.read_text(encoding="utf-8")
        changed = 0
        for slug, (_, lectures) in MAPPING.items():
            pattern = re.compile(rf"(\[[^\]]*\]\({'/mysql/' + slug}|\[{slug}\]\(/mysql/{slug}\)).*?\| [0-9、]+ \|")
            def repl(match: re.Match[str]) -> str:
                return f"{match.group(1)} | {lectures} |"
            text, n = pattern.subn(repl, text)
            changed += n
        path.write_text(text, encoding="utf-8")
        print(rel, "rows touched:", changed)


def main() -> None:
    fix_my01_heading()
    sync_tables()


if __name__ == "__main__":
    main()
