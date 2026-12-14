"""修复 MySQL 索引页表格：上一次正则把链接的右括号吃掉了，这里整表重写。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ROWS = [
    ("my01", "01 一条 SQL 的旅程与日志", "01、02、23、12", "我发出去的一条 SQL，到底经过了谁、在哪儿变慢、为什么没丢"),
    ("my02", "02 事务与隔离", "03、08、20", "「你改了我为什么看不见」「看见了又为什么改不动」"),
    ("my03", "03 索引与 B+ 树", "04、05、09、10、11、39、13", "加哪个索引、为什么没走上、为什么删了数据文件还那么大"),
    ("my04", "04 锁与并发", "06、07、21、30、40、31", "改一行锁了多少、为什么死锁、误删之后还能怎么办"),
    ("my05", "05 SQL 优化与执行计划", "14、15、16、17、18、19、34、35", "这条 SQL 为什么慢，EXPLAIN 每一列该看什么"),
    ("my06", "06 复制、高可用与运维", "24、25、26、27、28、29、32、41、42、43", "备库为什么延迟、主库挂了怎么办、线程为什么杀不掉"),
    ("my07", "07 引擎、临时表与边界", "22、33、36、37、38、45、44", "那些「看起来能用、实际有边界」的机制"),
]

BIG_TABLE = "\n".join(
    ["| 章 | 主题 | 讲次 | 这一章回答什么 |", "| --- | --- | --- | --- |"]
    + [f"| [{label}](/mysql/{slug}) | {label.split(' ', 1)[1]} | {lectures} | {what} |" for slug, label, lectures, what in ROWS]
)

SMALL_TABLE = "\n".join(
    ["| 章 | 主题 | 讲次 |", "| --- | --- | --- |"]
    + [f"| [{slug}](/mysql/{slug}) | {label.split(' ', 1)[1]} | {lectures} |" for slug, label, lectures, _ in ROWS]
)


def replace_table(path: Path, new_table: str, header_prefix: str) -> None:
    text = path.read_text(encoding="utf-8")
    start = text.index(header_prefix)
    end = text.index("\n\n", start)
    text = text[:start] + new_table + text[end:]
    path.write_text(text, encoding="utf-8")
    print(path.name, "table rewritten")


def main() -> None:
    replace_table(ROOT / "site" / "mysql" / "index.md", BIG_TABLE, "| 章 | 主题 | 讲次 |")
    replace_table(ROOT / "site" / "index.md", SMALL_TABLE, "| 章 | 主题 | 讲次 |")


if __name__ == "__main__":
    main()
