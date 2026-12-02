"""把 ai-qa-lab 的 /portfolio 验收看板数据抽成站点可用的 JSON。

真相只有一个：`apps/sut/frontend/src/views/Portfolio.vue` 里的 modules 数组。
这里用宽松解析（对象字面量 → dict），再补上「本站对应章节 / 实操 / 在线样例」，
产物落 `site/data/portfolio.json`，由 `site/platform/index.md` 的组件读取。
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = Path("E:/ailearning/ai-qa-lab/apps/sut/frontend/src/views/Portfolio.vue")
OUT = ROOT / "site" / "data" / "portfolio.json"

# 模块 → 本站验收入口（章节 / 实操 / 在线样例 / 平台里的对应页面）
SITE_LINKS = {
    "01": {
        "chapter": "/chapters/ch55",
        "chapter_label": "第八阶段 · AI 协作模式与质量工程",
        "lab": "/labs/",
        "extra": [{"label": "内容更新规则", "href": "/kb/rules"}],
        "platform": "/ui/#/methodology",
    },
    "02": {
        "chapter": "/chapters/ch01",
        "chapter_label": "第一阶段 · Python 与工程基础（ch01–ch07）",
        "lab": "/labs/",
        "extra": [{"label": "第八阶段补完（ch55–62）", "href": "/chapters/ch55"}],
        "platform": "/ui/#/testcases",
    },
    "03": {
        "chapter": "/chapters/ch08",
        "chapter_label": "第二阶段 · 接口自动化（ch08–ch15）",
        "lab": "/labs/",
        "extra": [{"label": "本站在线样例 10/11", "href": "/labs/playground#_10-接口资产-从-openapi-到可校验清单"}],
        "platform": "/ui/#/workbench",
    },
    "04": {
        "chapter": "/chapters/ch16",
        "chapter_label": "第三阶段 · Web 自动化（ch16–ch23）",
        "lab": "/labs/",
        "extra": [{"label": "本站在线样例 1–4", "href": "/labs/playground"}],
        "platform": "/ui/#/uitest",
    },
    "05": {
        "chapter": "/chapters/ch24",
        "chapter_label": "第四阶段 · APP 终端 UI 自动化（ch24–ch31）",
        "lab": "/labs/",
        "extra": [],
        "platform": "/ui/#/uitest",
    },
    "06": {
        "chapter": "/chapters/ch32",
        "chapter_label": "第五阶段 · 性能测试（ch32–ch39）",
        "lab": "/labs/",
        "extra": [{"label": "本站在线样例 6（TTFT/TPOT/成本）", "href": "/labs/playground"}],
        "platform": "/ui/#/api",
    },
    "07": {
        "chapter": "/chapters/ch40",
        "chapter_label": "第六阶段 · AI 测试平台与工具（ch40–ch46）",
        "lab": "/labs/",
        "extra": [
            {"label": "本章验收看板", "href": "/platform/"},
            {"label": "在线样例 9–14（配置/资产/执行/队列/报告/门槛）", "href": "/labs/playground"},
        ],
        "platform": "/ui/#/portfolio",
    },
    "08": {
        "chapter": "/chapters/ch47",
        "chapter_label": "第七阶段 · AI 应用与 Agent 专项测试（ch47–ch54）",
        "lab": "/labs/",
        "extra": [{"label": "在线样例 5/7（上下文窗口、GRR）", "href": "/labs/playground"}],
        "platform": "/ui/#/skill-docs",
    },
}

ITEM_RE = re.compile(r"\{\s*id:\s*'(\d{2})',(.*?)\n\s*\},", re.S)
FIELD_RE = {
    "name": r"name:\s*'([^']*)'",
    "reference": r"reference:\s*'([^']*)'",
    "stars": r"stars:\s*'([^']*)'",
    "href": r"href:\s*'([^']*)'",
    "status": r"status:\s*'([^']*)'",
    "scope": r"scope:\s*'([^']*)'",
    "report": r"report:\s*'([^']*)'",
}


def parse_modules() -> list[dict]:
    text = SOURCE.read_text(encoding="utf-8", errors="ignore")
    start = text.index("const modules = [")
    end = text.index("]\n\nconst doneCount", start)
    block = text[start:end]
    items = []
    for m in ITEM_RE.finditer(block):
        mid, body = m.group(1), m.group(2)
        item = {"id": mid}
        for key, pattern in FIELD_RE.items():
            hit = re.search(pattern, body)
            if hit:
                item[key] = hit.group(1)
        items.append(item)
    return items


def main() -> None:
    modules = parse_modules()
    if len(modules) != 8:
        raise SystemExit(f"期望 8 个模块，实际 {len(modules)}")
    for item in modules:
        links = SITE_LINKS[item["id"]]
        item["site"] = links
        item.setdefault("status", "done")
        item.setdefault("stars", "-")
        item.setdefault("report", "")
    out = {
        "source": "ai-qa-lab /ui/#/portfolio（8 模块验收看板）",
        "generated_from": str(SOURCE.name),
        "modules": modules,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} modules={len(modules)}")
    for item in modules:
        print(f"  {item['id']} {item['name']} ★{item['stars']} → {item['site']['chapter']}")


if __name__ == "__main__":
    main()
