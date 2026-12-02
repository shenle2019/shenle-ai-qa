"""修：看板「平台里的页面」链接缺域名（`/ui/#/portfolio` 会跳到 github.io 上 404）。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "scripts" / "_build_portfolio_page.py"
DATA = ROOT / "site" / "data" / "portfolio.json"
PAGE = ROOT / "site" / "platform" / "index.md"

PLATFORM_ORIGIN = "https://ai-qa-lab-production.up.railway.app"


def main() -> None:
    src = GEN.read_text(encoding="utf-8")
    if "PLATFORM_ORIGIN" not in src:
        src = src.replace(
            'STATUS = {"done": "已完成", "progress": "进行中", "planned": "待开始"}',
            'STATUS = {"done": "已完成", "progress": "进行中", "planned": "待开始"}\n'
            f'\nPLATFORM_ORIGIN = "{PLATFORM_ORIGIN}"',
            1,
        )
        src = src.replace(
            'f\'<a href="{m["site"]["platform"]}" target="_blank" rel="noreferrer">平台里的页面</a>\'',
            'f\'<a href="{PLATFORM_ORIGIN}{m["site"]["platform"]}" target="_blank" rel="noreferrer">平台里的页面</a>\'',
        )
        GEN.write_text(src, encoding="utf-8")
        print("generator patched with PLATFORM_ORIGIN")

    text = PAGE.read_text(encoding="utf-8")
    text = text.replace('href="/ui/#/', f'href="{PLATFORM_ORIGIN}/ui/#/')
    PAGE.write_text(text, encoding="utf-8")
    print("page patched; remaining bare /ui/ links:", text.count('href="/ui/#/'))


if __name__ == "__main__":
    main()
