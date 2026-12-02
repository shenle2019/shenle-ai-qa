"""修：/platform/ 卡片与「平台功能地图」里的站内链接改成相对路径。

VitePress 只重写 markdown 里的链接，我生成的是裸 HTML，root 绝对路径 `/chapters/ch40`
在 GitHub Pages 的 `/shenle-ai-qa/` 子路径下会 404（实测点击第 1 张卡会掉回首页）。
相对 `/platform/` 写 `../chapters/ch40` 在任何 base 下都成立。
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "scripts" / "_build_portfolio_page.py"
PAGE = ROOT / "site" / "platform" / "index.md"


def main() -> None:
    src = GEN.read_text(encoding="utf-8")

    # 1) 卡片链接：由站点路径改成相对路径
    src = src.replace(
        'f\'<a href="{m["site"]["chapter"]}">{m["site"]["chapter_label"]}</a>\'',
        'f\'<a href="..{m["site"]["chapter"]}">{m["site"]["chapter_label"]}</a>\'',
    )
    src = src.replace(
        '''        f'<a href="{x["href"]}">{x["label"]}</a>' for x in m["site"].get("extra", [])''',
        '''        f'<a href="..{x["href"]}">{x["label"]}</a>' for x in m["site"].get("extra", [])''',
    )

    # 2) 功能地图表格：markdown 链接也改成相对（统一口径，少一处 base 依赖）
    src = src.replace(
        'f"| {name} | {what} | [第 {ch[2:]} 章](/chapters/{ch}) |"',
        'f"| {name} | {what} | [第 {ch[2:]} 章](../chapters/{ch}) |"',
    )

    GEN.write_text(src, encoding="utf-8")
    print("generator patched")

    text = PAGE.read_text(encoding="utf-8")
    # 已生成的页面就地改：/chapters/ → ../chapters/、/labs/ → ../labs/、/skills/ → ../skills/
    text = re.sub(r'href="/chapters/', 'href="../chapters/', text)
    text = re.sub(r'href="/labs/', 'href="../labs/', text)
    text = re.sub(r'href="/skills/', 'href="../skills/', text)
    text = re.sub(r'href="/kb/', 'href="../kb/', text)
    text = re.sub(r'\]\(/chapters/', '](../chapters/', text)
    PAGE.write_text(text, encoding="utf-8")

    left = re.findall(r'href="/(?:chapters|labs|skills|kb)/[^"]*"', text)
    print("remaining root-absolute site links:", len(left))
    print("relative samples:", re.findall(r'href="\.\./(?:chapters|labs|skills|kb)/[^"]*"', text)[:5])


if __name__ == "__main__":
    main()
