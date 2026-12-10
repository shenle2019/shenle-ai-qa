"""ch57 收尾：最后 5 讲补到 250 字以上。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _lessons_rewrite_append import apply_body_extras  # noqa: E402

EXTRAS = {
    "037": "没有负责人和截止时间的行动项，本质上是一条愿望。",
    "038": "把审查结论写进文件，还能顺带积累「这个仓库常犯哪些错」的画像。",
    "039": "先做连通性自检，再做能力扩展，顺序反了会浪费大量时间在不确定的链路上。",
    "040": "三道闸的默认值应当是最小权限，需要时再逐项打开，而不是反过来。",
    "041": "超出四段的内容放文档，需要时让 AI 按需读，比每次都塞进上下文更划算。",
}

apply_body_extras("ch57", EXTRAS)
