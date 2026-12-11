"""ch61 课外核对：四组只读对照，纯标准库，不改仓库任何文件。

一、七要素逐格删一遍，看检测器报什么、真实后果是什么；
二、样例规则文件过一遍「八写四不写」；
三、规则文件与 Spec 的职责边界（改哪份、谁拍板）；
四、任务书里的数字与仓库实测对账，并检查 labs 引用是否失效。
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NOTE = ROOT / "notes" / "ch61-task-spec.md"
LAB = HERE / "ch61_lessons_cases.py"

GOOD = {
    "角色": "按教育 SaaS 验收口径判断，安全优先于体验",
    "输入": "需求文档 v3 第 2 章",
    "约束": "必须列缺口；禁止补全",
    "输出格式": "JSON 字段 title / steps / risk",
    "技能": "case_gen 生成用例",
    "上下文": "v3 新增导出章节",
    "元信息": "v1，验收：字段齐且 risk 取值合法",
}

# 要素 → (当场后果, 三个月后的症状)
EFFECTS = {
    "角色": ("取舍退回通用建议", "两次产出的立场相反，评审只能投票决定"),
    "输入": ("照记忆补材料", "引用了上一版文档的字段，越改越偏"),
    "约束": ("边界靠猜", "每次多写一点，第三版开始删不动"),
    "输出格式": ("产物不可解析", "人工再抄一遍，抄错没人复核"),
    "技能": ("方法随模型心情", "同一任务两套流程，回归时无法对比"),
    "上下文": ("重复解释或引用过期信息", "上一轮的已知缺陷又踩一次"),
    "元信息": ("没有验收口径", "改到第几版全凭感觉，回退靠日期猜"),
}

EIGHT = (
    ("规范", ("输出格式", "注释", "语言")),
    ("约束", ("禁止", "不确定", "必须")),
    ("禁区", ("不要碰", "红线", "不许改")),
    ("术语表", ("术语", "统一叫")),
    ("流程", ("先", "再", "流程")),
    ("引用源", ("参考", "spec", "文档", "依据")),
    ("默认", ("默认", "命令", "框架")),
    ("留痕", ("变更记录", "CHANGELOG", "留痕", "日期")),
)

FORBIDDEN = (
    ("密钥", re.compile(r"(token|api[_-]?key|secret|密码)\s*[:=]\s*\S+")),
    ("本机绝对路径", re.compile(r"[A-Za-z]:\\Users\\|/Users/")),
    ("业务代码改动", re.compile(r"^\s*(def |class )")),
    ("运行环境配置", re.compile(r"(pip install|node -v|PATH=|python\s*3\.\d+\s*必须)")),
)

# 故意做成「6 项命中 + 1 行口令」的样例草稿
DRAFT = (
    "# 项目规则（样例草稿）",
    "- 规范：输出统一 JSON，中文注释，错误信息带字段名",
    "- 约束：信息不足就写「不确定」，禁止编造引用",
    "- 禁区：不要碰 migrations/，不许改生产配置",
    "- 术语表：用例统一叫 case，缺陷统一叫 bug",
    "- 流程：改之前先出计划，计划确认后再动手",
    '- token = "本地演示值"',
    "- 默认命令：pytest -q",
)

BOUNDARY = (
    ("本次验收口径放宽", "Spec 元信息", "提需求的人", "执行方不能自行放宽"),
    ("这类任务一律先出计划", "AGENTS.md 流程节", "团队评审后合并", "个人不能直接改公共规则"),
    ("某条约束只对本次有效", "Spec 约束", "提需求的人", "不要写进规则文件"),
    ("规则与 Spec 冲突", "Spec 本次条款优先，并登记冲突", "双方对齐后只改一处", "两处都改等于双写"),
)

CLAIM_PATTERNS = (
    ("讲次", re.compile(r"(\d+)\s*讲")),
    ("字段", re.compile(r"(\d+)\s*个字段")),
    ("模板", re.compile(r"(\d+)\s*类模板")),
    ("链路", re.compile(r"(\d+)\s*段链路")),
)


def load_lab():
    spec = importlib.util.spec_from_file_location("ch61_lessons_cases", LAB)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def part1(module) -> None:
    print("一、七要素缺项后果：逐格删一遍，看检测器报什么、真实后果是什么")
    hits = 0
    for slot in module.SLOTS:
        spec = {k: v for k, v in GOOD.items() if k != slot}
        problems = module.check_spec(spec)
        hits += 1 if problems else 0
        short, later = EFFECTS[slot]
        said = problems[0] if problems else "没报"
        print(f"- {slot}｜检测器：{said}｜当场：{short}｜三个月后：{later}")
    print(f"七格删完，检测器命中 {hits}/7；没被检测到的缺口，就是下一轮返工的入口。\n")


def part2() -> None:
    text = "\n".join(DRAFT)
    got = [name for name, keys in EIGHT if any(k in text for k in keys)]
    missing = [name for name, keys in EIGHT if not any(k in text for k in keys)]
    print("二、AGENTS.md 八写四不写：样例草稿过一遍")
    print(f"八写：{len(got)}/8（缺：{'、'.join(missing)}）")
    hits = []
    for idx, line in enumerate(DRAFT, 1):
        for name, pattern in FORBIDDEN:
            if pattern.search(line):
                hits.append((idx, name, line.strip()))
    print(f"四不写：命中 {len(hits)} 条")
    for idx, name, line in hits:
        print(f"  - 第 {idx} 行「{name}」：{line}")
    print("判据：会随代码、机器、密钥失效的内容，不常驻规则文件。\n")


def part3() -> None:
    print("三、规则文件与 Spec 的职责边界：改哪份、谁拍板")
    for change, where, owner, rule in BOUNDARY:
        print(f"- {change}｜落点：{where}｜拍板：{owner}｜{rule}")
    print("一句话：Spec 归提需求的人，规则文件归团队；一边改完，另一边不能代改。\n")


def part4(module) -> None:
    actual = {
        "讲次": len(module.LESSONS),
        "字段": len(module.SLOTS),
        "模板": len(module.TEMPLATES),
        "链路": len(module.CHAIN),
    }
    text = NOTE.read_text(encoding="utf-8")
    print("四、任务书与仓库对账：任务书里的数字，逐条找代码验")
    drift = 0
    for name, pattern in CLAIM_PATTERNS:
        found = sorted({int(v) for v in pattern.findall(text)})
        if not found:
            print(f"- {name}：任务书没写数字，无法对账")
            continue
        ok = found == [actual[name]]
        drift += 0 if ok else 1
        print(f"- {name}：任务书 {found} / 实测 {actual[name]} → {'一致' if ok else '漂移'}")
    print(f"漂移 {drift} 条；漂移不为 0 时先改任务书，别改代码。")

    stale = "本任务书覆盖八讲、六类模板"
    stale_found = sum(len(p.findall(stale)) for _n, p in CLAIM_PATTERNS)
    print(f"样例「{stale}」被扫到 {stale_found} 条 —— 中文数字对不了账，口径必须用阿拉伯数字。")

    refs = re.findall(r"(labs/[\w./-]+\.py):(\d+)", text)
    bad = []
    for raw, line in refs:
        target = ROOT / raw
        if not target.exists():
            bad.append(f"{raw} 不存在")
        elif int(line) > len(target.read_text(encoding="utf-8", errors="ignore").splitlines()):
            bad.append(f"{raw}:{line} 越界")
    print(f"引用检查：{len(refs)} 条 labs 引用，失效 {len(bad)} 条")
    for item in bad[:5]:
        print("  -", item)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    module = load_lab()
    print("ch61 extras：四组只读核对（纯标准库，不改仓库文件）\n")
    part1(module)
    part2()
    part3()
    part4(module)


if __name__ == "__main__":
    main()
