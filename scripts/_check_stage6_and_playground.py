"""检查并修：第六章小节合计、ch42 规则数、playground 说明段的样例数。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABS = ROOT / "site" / "labs" / "index.md"
PLAY = ROOT / "site" / "labs" / "playground.md"


def show_stage6() -> str:
    text = LABS.read_text(encoding="utf-8")
    start = text.find("## 第六阶段")
    end = text.find("## 第七阶段", start)
    block = text[start:end]
    print(block)
    return text


def main() -> None:
    text = show_stage6()

    # 1) 第六阶段小节如果有「合计 N 条」，同步到 104
    m = re.search(r"合计\s*\**(\d+)\s*条", text[text.find("## 第六阶段"):text.find("## 第七阶段")])
    if m:
        print("stage6 合计 =", m.group(1))

    # 2) ch42 规则数：四条 -> 六条
    if "OpenAPI 导入、四条一致性规则" in text:
        text = text.replace("OpenAPI 导入、四条一致性规则", "OpenAPI 导入、六条一致性规则", 1)
        LABS.write_text(text, encoding="utf-8")
        print("ch42 规则数已改 六条")

    # 3) playground 说明段
    pt = PLAY.read_text(encoding="utf-8")
    for kw in ["样例", "例子", "段"]:
        for mm in re.finditer(kw, pt):
            s = max(0, mm.start() - 60)
            print("PLAY", kw, "|", pt[s:mm.end() + 60].replace("\n", " "))
            break


if __name__ == "__main__":
    main()
