"""把 MySQL 分组从 /chapters/ 侧栏摘掉，改挂到顶部导航。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "site" / ".vitepress" / "config.mts"


def cut_group(text: str) -> tuple[str, int]:
    marker = "text: 'MySQL 实战 45 讲',"
    if marker not in text:
        return text, 0
    pos = text.index(marker)
    start = text.rfind("{", 0, pos)
    depth = 0
    for idx in range(start, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = idx + 1
                break
    # 连带前面的逗号和缩进一起删
    left = text.rfind(",", 0, start)
    seg_start = left if left != -1 and text[left + 1 : start].strip() == "" else start
    return text[:seg_start] + text[end:], 1


def add_nav(text: str) -> str:
    anchor = "{ text: 'Skills 库', link: '/skills/' },"
    if "link: '/mysql/'" in text.split("sidebar")[0]:
        return text
    return text.replace(anchor, anchor + "\n      { text: 'MySQL 45 讲', link: '/mysql/' },", 1)


def main() -> None:
    text = CONFIG.read_text(encoding="utf-8")
    head, _, tail = text.partition("    sidebar: {")
    head = add_nav(head)
    body, count = cut_group(tail)
    CONFIG.write_text(head + "    sidebar: {" + body, encoding="utf-8")
    print("removed from chapters sidebar:", count)


if __name__ == "__main__":
    main()
