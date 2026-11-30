# -*- coding: utf-8 -*-
"""修「样例没被 import 进来 → 静默退回默认样例」这个坑。

1) playground.md 的 script setup 补上 grrLoop / taskSpec；
2) Playground.vue 在没拿到 code 时 console.warn 一句，避免以后又静默跑错样例。
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site" / "labs" / "playground.md"
COMP = ROOT / "site" / ".vitepress" / "theme" / "components" / "Playground.vue"

# 1) import 补齐
page = PAGE.read_text(encoding="utf-8")
old = "import { basics, collections, decorator, exception, contextWindow, tokenLatency } from '../.vitepress/theme/samples'"
new = (
    "import {\n"
    "  basics,\n"
    "  collections,\n"
    "  decorator,\n"
    "  exception,\n"
    "  contextWindow,\n"
    "  tokenLatency,\n"
    "  grrLoop,\n"
    "  taskSpec,\n"
    "} from '../.vitepress/theme/samples'"
)
assert old in page, "import 行没找到"
page = page.replace(old, new)
PAGE.write_text(page, encoding="utf-8")
print("playground.md: import 已补 grrLoop / taskSpec")

# 2) 组件加 warn
comp = COMP.read_text(encoding="utf-8")
old_line = "const source = ref(props.code || DEFAULT_CODE)"
new_line = """if (!props.code) {
  // 页面忘了 import 样例时会走到这里：跑出来的不是它以为的那段代码，必须留痕
  console.warn('[Playground] 没有收到 code，正在用默认样例运行')
}
const source = ref(props.code || DEFAULT_CODE)"""
assert old_line in comp, "source 行没找到"
comp = comp.replace(old_line, new_line, 1)
COMP.write_text(comp, encoding="utf-8")
print("Playground.vue: 已加缺失警告")
