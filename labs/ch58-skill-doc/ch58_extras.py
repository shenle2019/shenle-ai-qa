"""第 58 章扩写实验：frontmatter 边界、description 触发、文档/代码双写漂移。

跑法：``.venv\\Scripts\\python.exe labs\\ch58-skill-doc\\ch58_extras.py``

只用标准库，不联网、不调模型。三节各回答一个问题：

1. frontmatter 校验的边界在哪：缺字段、多余字段、描述过长分别怎么处理；
2. 同一件事的两版 description，为什么一版叫得出来、一版叫不出来；
3. 同一个数字同时写进 md 与 py，改一处忘一处时怎么被检测出来。
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------- 1. frontmatter

NAME_LIMIT = 64
DESC_LIMIT = 1024
REQUIRED = ("name", "description")
ALLOWED = {"name", "description", "allowed-tools", "license", "version"}


def validate_frontmatter(meta: dict[str, str]) -> tuple[list[str], list[str]]:
    """返回（错误，警告）。错误=拒绝加载，警告=能加载但大概率不生效。"""
    errors: list[str] = []
    warnings: list[str] = []

    for key in REQUIRED:
        if not str(meta.get(key, "")).strip():
            errors.append(f"缺必填字段 {key}")
    for key in meta:
        if key not in ALLOWED:
            warnings.append(f"未知字段 {key}（拼错就不会生效）")

    name = str(meta.get("name", ""))
    if name:
        if len(name) > NAME_LIMIT:
            errors.append(f"name 超长 {len(name)}>{NAME_LIMIT}")
        elif not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
            errors.append(f"name 不合规 {name!r}（只允许小写、数字、单连字符）")

    desc = str(meta.get("description", ""))
    if len(desc) > DESC_LIMIT:
        errors.append(f"description 超长 {len(desc)}>{DESC_LIMIT}")

    return errors, warnings


def section_frontmatter() -> None:
    print("== 1. frontmatter 校验：三条边界 ==")
    good_desc = "当用户要按 GB/T 模板审核国标文档时使用；产物是一份差异清单。"
    cases: list[tuple[str, dict[str, str]]] = [
        ("合规样例", {"name": "doc-gbt-review", "description": good_desc}),
        ("缺 description", {"name": "doc-gbt-review"}),
        ("拼错字段", {"name": "doc-gbt-review", "descriptoin": good_desc}),
        ("多余字段", {"name": "doc-gbt-review", "description": good_desc, "trigger": "国标"}),
        ("name 超长", {"name": "a" * 65, "description": good_desc}),
        ("name 带大写", {"name": "Doc-GBT", "description": good_desc}),
        ("description 1024", {"name": "doc-gbt-review", "description": "国" * 1024}),
        ("description 1025", {"name": "doc-gbt-review", "description": "国" * 1025}),
    ]
    print(f"{'用例':<22}{'错误':<6}{'警告':<6}{'结论'}")
    for label, meta in cases:
        errors, warnings = validate_frontmatter(meta)
        verdict = "拒" if errors else ("通过（带警告）" if warnings else "通过")
        detail = errors[0] if errors else (warnings[0] if warnings else "-")
        print(f"{label:<22}{len(errors):<6}{len(warnings):<6}{verdict}  {detail}")
    print("边界结论：缺字段拒；多余字段只警告；1024 是闭区间，1025 才拒。")


# ------------------------------------------------------------------ 2. 触发匹配

DESCRIPTIONS = {
    "泛化版": "强大的文档助手，帮助你高效完成各项工作",
    "触发版": "当用户要按 GB/T 模板生成或审核国标文档、核对引用编号与章节时使用",
}

# 从描述里抽出的可匹配词：泛化版只剩「文档/助手」这类到处都有的词。
KEYWORDS = {
    "泛化版": ["文档", "助手", "高效", "工作"],
    "触发版": ["GB/T", "国标", "模板", "引用编号", "章节", "审核", "生成"],
}

REQUESTS: list[tuple[str, bool]] = [
    ("按 GB/T 1.1 模板生成一份国标文档", True),
    ("审一下这份国标文档，缺哪章", True),
    ("GB/T 里第 7 章的引用编号怎么编", True),
    ("帮我把会议文档整理成纪要", False),
    ("写个脚本把 md 转成 html", False),
]


def matches(request: str, keywords: list[str]) -> bool:
    return any(word in request for word in keywords)


def section_trigger() -> None:
    print("\n== 2. description：写给人看，还是写给匹配看 ==")
    print(f"{'请求':<30}{'泛化版':<8}{'触发版':<8}{'应触发'}")
    stats = {name: {"命中": 0, "漏": 0, "误触发": 0} for name in DESCRIPTIONS}
    for request, expected in REQUESTS:
        cells = []
        for name, words in KEYWORDS.items():
            hit = matches(request, words)
            if expected and hit:
                mark, key = "命中", "命中"
            elif expected and not hit:
                mark, key = "漏", "漏"
            elif hit:
                mark, key = "误触发", "误触发"
            else:
                mark, key = "跳过", None
            if key:
                stats[name][key] += 1
            cells.append(mark)
        print(f"{request:<30}{cells[0]:<8}{cells[1]:<8}{'是' if expected else '否'}")
    for name, s in stats.items():
        print(f"{name}：3 条应触发中 {s['命中']} 条，漏 {s['漏']} 条，误触发 {s['误触发']} 条")
    print("结论：描述里的泛词既漏（不含该词的正当请求）又误（会议纪要），触发词要写「任务 + 术语」。")


# ------------------------------------------------------------------ 3. 漂移检测

CN_DIGITS = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
             "六": 6, "七": 7, "八": 8, "九": 9}
NUM_PATTERN = re.compile(r"([零一二三四五六七八九十]+|\d+)\s*(项|组|条)")
UNIT_FACT = {"项": "原则数", "组": "分组数", "条": "坑数"}


def cn_to_int(text: str) -> int:
    """把「十二」「四」「8」「二十」这类写法统一成 int。"""
    if text.isdigit():
        return int(text)
    if "十" in text:
        left, _, right = text.partition("十")
        tens = CN_DIGITS[left] if left else 1
        ones = CN_DIGITS[right] if right else 0
        return tens * 10 + ones
    return CN_DIGITS[text]


def scan_facts(doc: str) -> list[tuple[str, str, int]]:
    """扫描「数字 + 量词」，返回 (原写法, 量词, 数值)。"""
    return [(raw, unit, cn_to_int(raw)) for raw, unit in NUM_PATTERN.findall(doc)]


def check_drift(doc: str, code_facts: dict[str, int]) -> list[tuple[str, int, int]]:
    drift = []
    for _raw, unit, value in scan_facts(doc):
        fact = UNIT_FACT[unit]
        if code_facts[fact] != value:
            drift.append((fact, value, code_facts[fact]))
    return drift


def section_drift() -> None:
    doc = "十二项原则分成四组，常见坑 8 条。"
    code_facts = {"原则数": 14, "分组数": 4, "坑数": 8}  # 代码已经加到 14 项，md 没跟

    print("\n== 3. 同一个数字写进 md 和 py：漂移怎么被发现 ==")
    print(f"文档原文：{doc}")
    naive = re.findall(r"\d+", doc)
    print(f"只扫阿拉伯数字：{len(naive)} 处 {naive}  ← 中文数字写的两项根本没进视野")
    normalized = scan_facts(doc)
    print(f"归一化后扫描：{len(normalized)} 处 {[(raw, unit) for raw, unit, _ in normalized]}")

    print(f"{'事实':<10}{'文档':<8}{'代码':<8}{'状态'}")
    for fact in code_facts:
        doc_value = next((v for _raw, unit, v in normalized if UNIT_FACT[unit] == fact), None)
        state = "缺失" if doc_value is None else ("一致" if doc_value == code_facts[fact] else "漂移")
        print(f"{fact:<10}{str(doc_value):<8}{code_facts[fact]:<8}{state}")

    drift = check_drift(doc, code_facts)
    print(f"漂移 {len(drift)} 处：文档还在教 12 项，代码已经按 14 项断言。")
    print("修法：数字只留一个源（md 用占位符渲染），或把这段检查放进 CI，漂移就让构建失败。")


def main() -> None:
    section_frontmatter()
    section_trigger()
    section_drift()


if __name__ == "__main__":
    main()
