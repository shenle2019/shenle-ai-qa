"""把 _extend_ch56.py 里的 EXTRAS 应用到「装饰器形态」的 ch56 讲次文件。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _extend_ch56 import EXTRAS  # noqa: E402
from _lessons_rewrite_append import apply_body_extras  # noqa: E402

apply_body_extras("ch56", EXTRAS)
