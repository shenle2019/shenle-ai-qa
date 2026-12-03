"""侧栏章名去掉多余的分隔符「·」，与页面标题统一。"""

import re
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "site" / ".vitepress" / "config.mts"


def main() -> None:
    text = CONFIG.read_text(encoding="utf-8")
    before = len(re.findall(r"text: '\d{2} · ", text))
    new = re.sub(r"text: '(\d{2}) · ", r"text: '\1 ", text)
    CONFIG.write_text(new, encoding="utf-8")
    print(f"sidebar entries normalised: {before}")


if __name__ == "__main__":
    main()
