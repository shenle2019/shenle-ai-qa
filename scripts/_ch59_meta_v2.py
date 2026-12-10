"""重写 ch59 的 META 块（faq/interview 用 (Q, A) 元组）。"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "labs" / "ch59-prompt-engineering" / "ch59_lessons_cases.py"

FAQ = [
    ("模型生成的用例数量够多，是不是就够了？",
     "不够。判据是「每条能不能判定通过与否」，而不是条数。一堆没有预期结果的用例，评审时无法确认，"
     "执行时也无法判断失败原因。"),
    ("大需求拆到什么粒度算合适？",
     "一段能独立生成一组用例、且规则不需要跨段补充为准。如果生成时总要回去看别的段，说明拆得还不够细"
     "或者口径错了。"),
    ("录制工具生成的脚本能不能直接用？",
     "不能直接用。录制的是动作序列，缺前置数据、断言依据、失败时看什么；而且常带固定等待与冗余动作，"
     "入库前要清洗。"),
    ("接口录制要注意什么？",
     "三件事：代理证书装进信任链、限定录制域名、排除静态资源。不做第三步，录下来九成是图片与脚本，"
     "清洗成本比手写还高。"),
    ("生成结果能不能直接进用例库？",
     "建议先做覆盖检查：规则逐条对用例，缺的行补上；再做一次去重与优先级排序。跳过这两步，用例库会"
     "迅速变成一堆重复且无法排序的条目。"),
]

INTERVIEW = [
    ("你怎么保证 AI 生成的用例是可以被评审的？",
     "三条：字段固定（编号/前置/步骤/预期/优先级）、每条有可判定的预期结果、以及每条能追到需求原文的"
     "段落号。三条齐了，评审才有依据。"),
    ("大需求一次性喂给模型为什么必漏？",
     "输入过长时中间段落会被丢弃，模型只按开头结尾生成。这是输入组织问题，不是模型能力问题，"
     "所以要先拆再生成。"),
    ("拆分时发现需求自相矛盾怎么办？",
     "记进「待澄清」并停下来问，不要自己挑一个版本继续写。挑版本等于把需求缺陷藏进用例，"
     "上线后会在用户那里暴露。"),
    ("Web 用例为什么强调「按元素可见等」而不是固定秒数？",
     "固定秒数在开发机够用、在 CI 里十次有两次失败，而且失败时指向不了真实原因；按元素可见等，"
     "慢一点但结论可信。"),
    ("如果团队要统一这套方法，你会先落哪个产物？",
     "先落一份规范文件（变量占位、断言语法、编号规则、必填段落），再落拆分卡片模板。规范是多人协作的"
     "接口，没有它，三个人的产出无法合并。"),
]

SELFTEST = [
    "小需求生成用例时，三段输入里最容易被省掉、但省掉就签不了字的是哪一段？",
    "大需求第一次生成常见的三种毛病是什么？它们的共同根因为什么不是提示词？",
    "拆分口径为什么是「功能」而不是「页面」？",
    "拆分卡片的四栏里，哪一栏最值钱？为什么？",
    "接口用例只写「期望 200」为什么等于没断言？应该补什么？",
]

ANSWERS = [
    "第二段「系统的角色与术语」。省掉它，模型会用通用词替代你的专有名词（工单写成订单、待审核写成处理中），"
    "产出看起来对但没法签字；补的办法是先列五到八个专有词再开始生成。",
    "点太粗、重复、漏分支。根因是输入过长、中间段落被丢掉——所以解法是拆输入，而不是调提示词；"
    "调提示词只能改变措辞，补不回被丢掉的段落。",
    "因为一个功能常跨多个页面，按页面拆会把一条规则切成两半，两边生成时都只看到半条；按功能拆能保证"
    "每条规则在一段里完整出现，还能顺手得到一张依赖图。",
    "「待澄清」这一栏。它是拆分的副产品：拆的时候一旦发现某条规则说不通，就说明需求本身有洞，"
    "记下来比编一个假设强，后面复核时也有据可查。",
    "因为 200 也可能是空列表，技术上成功、业务上失败。应该至少再断言一个业务字段，并且这个字段要能"
    "区分成功与失败两种返回，例如 `$.items[*].status == paid`。",
]

EXTEND = [
    "把「术语表」做成仓库里的一个文件，生成前自动拼进提示词，比每次手打更稳。",
    "拆分卡片编号与需求段落号对齐，讨论时可以直接说「第 3 段那张卡」。",
    "覆盖检查用两列表（规则 / 用例编号）比通读产出快，缺的行一眼可见。",
    "录制产物纳入版本库：页面改版导致定位失效时，留旧版本才能判断是页面变了还是用例写错了。",
]


def q(s: str) -> str:
    return '"' + s.replace('"', '\\"') + '"'


def block() -> str:
    lines = ["META.update({"]
    lines.append('    "note": "notes/ch59-ai-cases.md",')
    lines.append('    "h1": "第 59 章 · AI 生成测试用例：从一段需求到可签字的用例",')
    lines.append(
        '    "lead": "这一章讲的是「怎么让模型写出你能签字确认的用例」：小需求直接生成，大需求先拆再生成，'
        'Web 补定位，接口补数据。十七讲，每讲一个能跑的示例。",'
    )
    lines.append('    "drill_lead": "本章实验都在 `labs/ch59-prompt-engineering/`：",')
    lines.append('    "drill": [')
    lines.append('        "python labs/ch59-prompt-engineering/ch59_lessons_cases.py",')
    lines.append('        "python -m pytest labs/ch59-prompt-engineering -q",')
    lines.append("    ],")
    for key, items in (("selftest", SELFTEST), ("answers", ANSWERS), ("extend", EXTEND)):
        lines.append(f'    "{key}": [')
        lines.extend(f"        {q(x)}," for x in items)
        lines.append("    ],")
    for key, pairs in (("faq", FAQ), ("interview", INTERVIEW)):
        lines.append(f'    "{key}": [')
        lines.extend(f"        ({q(a)}, {q(b)})," for a, b in pairs)
        lines.append("    ],")
    lines.append('    "source": [')
    lines.append('        "课程模块 2：AI 生成功能测试用例（17 讲，0065–0081）",')
    lines.append('        "课件《AI 协作模式与质量工程方法论》模块 2 演示示例（小需求、大需求拆分、Web 录制、接口录制）",')
    lines.append("    ],")
    lines.append("})")
    return "\n".join(lines) + "\n"


text = PATH.read_text(encoding="utf-8")
cut = text.index('META: dict[str, object] = {}')
text = text[:cut] + "META: dict[str, object] = {}\n" + block()
PATH.write_text(text, encoding="utf-8")
print("rewrote META, chars", len(text))
