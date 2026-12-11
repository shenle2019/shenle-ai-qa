"""确认 Superpowers 是否已装、装在哪、是哪个版本，并核对 DSH 侧是否有插件登记。"""

import json
from pathlib import Path

BASE = Path.home() / ".agents" / "skills"
NAMES = [
    "using-superpowers",
    "brainstorming",
    "using-git-worktrees",
    "writing-plans",
    "subagent-driven-development",
    "executing-plans",
    "test-driven-development",
    "systematic-debugging",
    "requesting-code-review",
    "receiving-code-review",
    "verification-before-completion",
    "finishing-a-development-branch",
    "dispatching-parallel-agents",
    "writing-skills",
    "diagnosing-superpowers",
    "delivery-no-pseudoblock",
]

present = [n for n in NAMES if (BASE / n / "SKILL.md").exists()]
print("skills dir:", BASE)
print("present:", len(present), "/", len(NAMES))
print("missing:", [n for n in NAMES if n not in present])

head = (BASE / "using-superpowers" / "SKILL.md").read_text(encoding="utf-8", errors="ignore")
print("\n--- using-superpowers/SKILL.md 前 14 行 ---")
for line in head.splitlines()[:14]:
    print(line)
print("\n提到 obra/GitHub 的行:")
for line in head.splitlines():
    if "obra" in line or "github" in line.lower():
        print("  ", line.strip()[:120])

for name in ("using-superpowers", "brainstorming", "test-driven-development"):
    meta = BASE / name / ".skill-meta.json"
    if meta.exists():
        print(f"\n{name} meta:", json.dumps(json.loads(meta.read_text(encoding='utf-8')), ensure_ascii=False)[:200])

# DSH 侧插件登记
for profile in ("desktop", "web"):
    pkg = Path.home() / ".dsh" / "profiles" / profile / "package.json"
    if pkg.exists():
        data = json.loads(pkg.read_text(encoding="utf-8"))
        deps = list(data.get("dependencies", {}))
        print(f"\nprofile {profile} deps:", [d for d in deps if "superpower" in d.lower()] or "无 superpowers 插件")
