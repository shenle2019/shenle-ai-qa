"""再修一次：章列只放编号，主题列放带链接的名字。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ROWS = [
    ("01", "my01", "一条 SQL 的旅程与日志", "01、02、23、12", "我发出去的一条 SQL，到底经过了谁、在哪儿变慢、为什么没丢"),
    ("02", "my02", "事务与隔离", "03、08、20", "「你改了我为什么看不见」「看见了又为什么改不动」"),
    ("03", "my03", "索引与 B+ 树", "04、05、09、10、11、39、13", "加哪个索引、为什么没走上、为什么删了数据文件还那么大"),
    ("04", "my04", "锁与并发", "06、07、21、30、40、31", "改一行锁了多少、为什么死锁、误删之后还能怎么办"),
    ("05", "my05", "SQL 优化与执行计划", "14、15、16、17、18、19、34、35", "这条 SQL 为什么慢，EXPLAIN 每一列该看什么"),
    ("06", "my06", "复制、高可用与运维", "24、25、26、27、28、29、32、41、42、43", "备库为什么延迟、主库挂了怎么办、线程为什么杀不掉"),
    ("07", "my07", "引擎、临时表与边界", "22、33、36、37、38、45、44", "那些「看起来能用、实际有边界」的机制"),
]

BIG = "\n".join(
    ["| 章 | 主题 | 讲次 | 这一章回答什么 |", "| --- | --- | --- | --- |"]
    + [f"| {num} | [{name}](/mysql/{slug}) | {lectures} | {what} |" for num, slug, name, lectures, what in ROWS]
)

SMALL = "\n".join(
    ["| 章 | 主题 | 讲次 |", "| --- | --- | --- |"]
    + [f"| {num} | [{name}](/mysql/{slug}) | {lectures} |" for num, slug, name, lectures, _ in ROWS]
)


def replace(path: Path, table: str) -> None:
    text = path.read_text(encoding="utf-8")
    start = text.index("| 章 | 主题 | 讲次 |")
    end = text.index("\n\n", start)
    path.write_text(text[:start] + table + text[end:], encoding="utf-8")
    print(path.name, "ok")


def main() -> None:
    replace(ROOT / "site" / "mysql" / "index.md", BIG)
    replace(ROOT / "site" / "index.md", SMALL)


if __name__ == "__main__":
    main()
