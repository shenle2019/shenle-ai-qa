# -*- coding: utf-8 -*-
"""第二轮：清掉 skill 里最后几处虚构示例与旧域名。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / ".claude/skills/shenle-test-runner/SKILL.md"
DETAIL = ROOT / ".claude/skills/shenle-test-runner/references/detail.md"

pairs_skill = [
    (
        "## 端到端例子（示例项目-读书屋）",
        "## 端到端例子（`labs/ch46-toolchain/examples/project_data`）",
    ),
]

pairs_detail = [
    (
        "           url  = {{api_project_url}}/user/login = 'http://novel.hctestedu.com/user/login'",
        "           url  = {{api_project_url}}/user/login = 'http://127.0.0.1:8765/user/login'",
    ),
]


def patch(path: Path, pairs):
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert old in text, f"{path.name} 找不到：{old[:60]!r}"
        text = text.replace(old, new, 1)
    path.write_text(text, encoding="utf-8")
    print("patched", path.relative_to(ROOT))


patch(SKILL, pairs_skill)
patch(DETAIL, pairs_detail)

for rel in [
    ".claude/skills/shenle-test-runner/SKILL.md",
    ".claude/skills/shenle-test-runner/references/detail.md",
]:
    text = (ROOT / rel).read_text(encoding="utf-8")
    bad = [w for w in ("读书屋", "hctestedu", "华测", "shenle-test-runner run") if w in text]
    print(rel, "residual:", bad)
