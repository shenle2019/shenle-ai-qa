"""ch58 收尾：最后 3 讲补到 250 字以上。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _lessons_rewrite_append import apply_body_extras  # noqa: E402

EXTRAS = {
    "0057": "标题读不通，通常是两节内容重复或顺序颠倒。",
    "0063": "每节独立这一点，也决定了例子要就近放，不能集中堆在附录。",
    "0064": "差异清单里每条都要写「怎么改」，只写问题的意见无法直接执行。",
}

apply_body_extras("ch58", EXTRAS)
