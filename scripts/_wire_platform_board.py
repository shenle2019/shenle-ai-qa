"""给站点加「平台验收看板」入口：nav 一项、/platform/ 侧栏一组。"""

from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "site" / ".vitepress" / "config.mts"

NAV_ANCHOR = "{ text: 'Skills 库', link: '/skills/' },"
NAV_ITEM = "{ text: '平台验收', link: '/platform/' },"

SIDEBAR_ANCHOR = "  '/skills/': ["
SIDEBAR_BLOCK = """  '/platform/': [
    {
      text: '平台验收',
      items: [
        { text: '看板：8 个模块', link: '/platform/' },
        { text: '平台功能地图', link: '/platform/#平台功能地图' },
        { text: '规则与交付物', link: '/platform/#规则与交付物' },
      ],
    },
    {
      text: '延伸阅读',
      items: [
        { text: '第六阶段 · 平台与工具', link: '/chapters/ch40' },
        { text: '实操总览', link: '/labs/' },
        { text: '在线运行 playground', link: '/labs/playground' },
      ],
    },
  ],
"""


def main() -> None:
    text = CONFIG.read_text(encoding="utf-8")
    changed = []

    if NAV_ITEM not in text:
        if NAV_ANCHOR in text:
            text = text.replace(NAV_ANCHOR, NAV_ANCHOR + "\n      " + NAV_ITEM, 1)
            changed.append("nav")
        else:
            print("nav anchor missing")

    if "'/platform/': [" not in text:
        if SIDEBAR_ANCHOR in text:
            text = text.replace(SIDEBAR_ANCHOR, SIDEBAR_BLOCK + SIDEBAR_ANCHOR, 1)
            changed.append("sidebar")
        else:
            print("sidebar anchor missing")

    CONFIG.write_text(text, encoding="utf-8")
    print("changed:", changed or "nothing")


if __name__ == "__main__":
    main()
