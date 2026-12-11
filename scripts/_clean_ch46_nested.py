"""去掉 ch46 里 `<code v-pre>"<span v-pre>{{n}}</span>"</code>` 的冗余嵌套。"""

from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "notes" / "ch46-toolchain.md"
BEFORE = '<code v-pre>"<span v-pre>{{n}}</span>"</code>'
AFTER = '<code v-pre>"{{n}}"</code>'


def main() -> None:
    text = PATH.read_text(encoding="utf-8")
    if BEFORE not in text:
        print("pattern not found")
        return
    PATH.write_text(text.replace(BEFORE, AFTER), encoding="utf-8")
    print("cleaned:", PATH.name)


if __name__ == "__main__":
    main()
