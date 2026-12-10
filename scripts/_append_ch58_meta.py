"""把 ch58 的 META 直接写到讲次文件末尾（用 META.update 追加，避免替换失败）。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _add_ch58_meta import META  # noqa: E402


def main() -> None:
    path = Path(__file__).resolve().parent.parent / "labs" / "ch58-case-pipeline" / "ch58_lessons_cases.py"
    text = path.read_text(encoding="utf-8")
    if "note\" :" in text or '"note":' in text:
        print("already has note key; skip")
        return
    path.write_text(text.rstrip() + "\n\n\n" + META.strip() + "\n", encoding="utf-8")
    print("appended META at tail")


if __name__ == "__main__":
    main()
