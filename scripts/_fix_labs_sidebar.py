"""给 /labs/ 侧栏补上缺失的第七、八阶段分组（从 /chapters/ 键里原样搬运）。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "site" / ".vitepress" / "config.mts"


def extract_group(text: str, marker: str) -> str:
    start = text.index(marker)
    start = text.rfind("{", 0, start)
    depth = 0
    for idx in range(start, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]
    raise ValueError("unbalanced group")


def main() -> None:
    text = CONFIG.read_text(encoding="utf-8")
    if "'/labs/': [" not in text:
        raise SystemExit("no /labs/ key")

    chapters_start = text.index("'/chapters/': [")
    labs_start = text.index("'/labs/': [")
    kb_start = text.index("'/kb/': [")
    chapters_text = text[chapters_start:labs_start]
    labs_text = text[labs_start:kb_start]

    if "第七阶段" in labs_text:
        print("already has stage 7; nothing to do")
        return

    stage7 = extract_group(chapters_text, "第七阶段 · AI 应用与 Agent 专项测试")
    stage8 = extract_group(chapters_text, "第八阶段 · AI 协作模式与质量工程")

    def reindent(block: str) -> str:
        lines = block.splitlines()
        out = []
        for line in lines:
            stripped = line.lstrip()
            out.append("        " + stripped)
        return "\n".join(out)

    insert = ",\n" + reindent(stage7) + ",\n" + reindent(stage8)

    close = labs_text.rindex("\n      ],")
    new_labs = labs_text[:close] + insert + labs_text[close:]
    new_text = text[:labs_start] + new_labs + text[kb_start:]
    CONFIG.write_text(new_text, encoding="utf-8")
    print("inserted stage7/stage8, delta bytes:", len(new_text) - len(text))


if __name__ == "__main__":
    main()
