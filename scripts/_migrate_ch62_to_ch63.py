"""把原 ch62（三层审核门禁）整体迁到 ch63：目录、模块名、笔记、章节页、侧栏。"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABS = ROOT / "labs"
SRC = LABS / "ch62-review-gate"
DST = LABS / "ch63-review-gate"
NOTES = ROOT / "notes"

# 1. 目录迁移
if SRC.exists():
    if DST.exists():
        shutil.rmtree(DST)
    shutil.move(str(SRC), str(DST))
    print("moved labs dir")

# 2. 模块与测试重命名（含 pycache 清理）
for old, new in ((DST / "ch62_cases.py", DST / "ch63_cases.py"),):
    if old.exists():
        old.rename(new)
        print("renamed", old.name)

test = DST / "test_ch62_gate.py"
if test.exists():
    text = test.read_text(encoding="utf-8").replace("ch62_cases", "ch63_cases")
    test.write_text(text, encoding="utf-8")
    test.rename(DST / "test_ch63_gate.py")
    print("test renamed + import fixed")

cache = DST / "__pycache__"
if cache.exists():
    shutil.rmtree(cache)

# 3. 笔记迁移
note_src = NOTES / "ch62-review-gate.md"
note_dst = NOTES / "ch63-review-gate.md"
if note_src.exists():
    text = note_src.read_text(encoding="utf-8")
    text = re.sub(r"^# 第 62 章", "# 第 63 章", text, count=1, flags=re.M)
    note_dst.write_text(text, encoding="utf-8")
    note_src.unlink()
    print("note moved ->", note_dst.name)

# 4. 章节页：新建 ch63.md，内容取原 ch62.md 的骨架
old_page = ROOT / "site" / "chapters" / "ch62.md"
new_page = ROOT / "site" / "chapters" / "ch63.md"
if new_page.exists():
    print("ch63 page exists, skip")
else:
    text = old_page.read_text(encoding="utf-8")
    text = re.sub(r"^title: .*$", "title: 63 三层审核准出与质量门禁", text, count=1, flags=re.M)
    text = re.sub(r"<!--@include: \.\./\.\./notes/[^>]+-->", "<!--@include: ../../notes/ch63-review-gate.md-->", text)
    text = text.replace("chapter-code-62", "chapter-code-63").replace("<code>ch62</code>", "<code>ch63</code>")
    text = text.replace("/chapters/ch62", "/chapters/ch63")
    new_page.write_text(text, encoding="utf-8")
    print("created ch63 page")

# 5. 侧栏：在 ch62 条目后插入 ch63
cfg = ROOT / "site" / ".vitepress" / "config.mts"
conf = cfg.read_text(encoding="utf-8")
if "'/chapters/ch63'" not in conf:
    anchor = re.search(r"\{ text: '[^']*', link: '/chapters/ch62' \},", conf)
    if anchor:
        line = "\n            { text: '63 三层审核门禁：业务、规范、运行验证', link: '/chapters/ch63' },"
        conf = conf[: anchor.end()] + line + conf[anchor.end() :]
        cfg.write_text(conf, encoding="utf-8")
        print("sidebar entry added")
    else:
        print("!! ch62 sidebar anchor not found")
else:
    print("sidebar already has ch63")
