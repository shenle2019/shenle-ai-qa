"""给 ch61 九讲补正文，直到每讲都进 250–400 字。

本文件的 @lesson 每条正文末尾带逗号（`",\\n)`），与 ch57 的写法不同，
所以这里自己按 `",\\n)` 定位，不用共享的 apply_body_extras。
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "labs" / "ch61-task-spec" / "ch61_lessons_cases.py"

EXTRAS = {
    "0096": "缺一项不影响读懂，但影响判定：读的人得自己补语义，补出来的东西十有八九和你想要的不一样。",
    "0097": "把这张表贴在评审清单上，逐行问「这条我们写了吗」，比讨论提示词怎么写更有效。",
    "0098": "所以第一条纪律是落盘：能在代码评审里贴出来的才算约定，只存在对话里的只是意图。",
    "0099": "三要素写完先自检：把每句读给没参与需求的人听，他能否只凭这句话判断对错。",
    "0100": "枚举值要写全，不要写「等」；写「等」等于把判断权交回模型，校验层就没有可判的依据了。",
    "0101": "元信息的版本号要与 Spec 文件同名同号，回退时才能一把找到上一版，而不是靠日期猜。",
    "0103": "五段里最容易被跳过的是验收：没有验收口径，前四段做得再规范，也只是把返工推迟。",
    "0104": "六类模板覆盖测试岗八成任务；剩下两成先判断是否复合任务，复合任务拆成两份 Spec 再套。",
}


def main() -> None:
    text = PATH.read_text(encoding="utf-8")
    chunks = text.split("\n@lesson(\n")
    done = []
    for index in range(1, len(chunks)):
        chunk = chunks[index]
        match = re.match(r'\s*"([^"]+)"', chunk)
        if not match:
            continue
        code = match.group(1)
        extra = EXTRAS.get(code)
        if not extra or extra in chunk:
            continue
        cut = chunk.rfind('",\n)')
        if cut == -1:
            print("!! 找不到正文结尾:", code)
            continue
        chunks[index] = chunk[:cut] + extra + chunk[cut:]
        done.append(code)
    PATH.write_text("\n@lesson(\n".join(chunks), encoding="utf-8")
    print(f"ch61: 追加 {len(done)} 讲 {done}")


if __name__ == "__main__":
    main()
