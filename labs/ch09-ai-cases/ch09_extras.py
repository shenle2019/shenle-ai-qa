"""第 9 章补充实验：矩阵、提示词、五道审、覆盖验收各补一个可跑的观察点。

跑法：``.venv\\Scripts\\python.exe labs\\ch09-ai-cases\\ch09_extras.py``

本文件不调用任何模型、不读网络，只复用同目录的 ``spec.py`` / ``matrix.py`` /
``prompt.py``，把「人定矩阵、AI 填格子」这条流水线里容易被口头带过的四件事
变成能打印、能对照的数字。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from matrix import coverage, gaps, generate  # noqa: E402
from prompt import BAD_SAMPLE, FIELDS, VAGUE, build_prompt, review  # noqa: E402
from spec import DIMENSIONS, SPEC  # noqa: E402

# 幂等不在生成器里：它要求两次请求共享同一业务键，纯函数拿不到服务端状态。
MANUAL_DIMS = ("幂等",)

SECTION = re.compile(r"【([^】]+)】")


def _all_cases() -> list:
    cases = []
    for endpoint in SPEC["endpoints"]:
        cases.extend(generate(endpoint))
    return cases


def _applicable(endpoint: dict) -> list[str]:
    """按接口自身能力判断哪些维度适用，规则与 matrix.generate 的分支一一对应。"""
    body_params = [p for p in endpoint["params"] if p["in"] == "body"]
    dims = ["参数"]
    if body_params:
        dims.append("位置")
    if endpoint.get("auth"):
        dims.append("鉴权")
    if endpoint["method"] == "POST" and "users" in endpoint["path"]:
        dims.append("状态")
    if any(p["in"] == "query" and p["name"] == "size" for p in endpoint["params"]):
        dims.append("数据量")
    if body_params:
        dims.append("兼容")
    return dims


def demo_doc_to_matrix() -> None:
    """证明：用例条数是矩阵算出来的，不是模型想出来的。

    同一份契约，先数「接口 × 适用维度」有多少个格子，再对照生成器实际产出的
    条数。读者能看到两件事：不适用的格子被明确排除（例如登录接口没有分页，
    就没有「数据量」），适用的格子里每条用例都能落回唯一维度。
    """
    print("== 1. 文档 -> 矩阵：先算格子，再谈条数 ==")
    print(f"维度共 {len(DIMENSIONS)} 个：{' / '.join(DIMENSIONS)}")
    print(f"{'接口':<22}{'适用维度':<28}{'适用格子':<8}{'已生成':<6}均条/格")
    total_cells = 0
    total_cases = 0
    for endpoint in SPEC["endpoints"]:
        key = f"{endpoint['method']} {endpoint['path']}"
        dims = _applicable(endpoint)
        cases = generate(endpoint)
        total_cells += len(dims)
        total_cases += len(cases)
        print(f"{key:<22}{'、'.join(dims):<28}{len(dims):<10}{len(cases):<8}{len(cases) / len(dims):.1f}")
    combos = len(SPEC["endpoints"]) * len(DIMENSIONS)
    print(f"\n全部组合 {combos} 个 = {len(SPEC['endpoints'])} 接口 × {len(DIMENSIONS)} 维度")
    print(f"其中适用 {total_cells} 个，生成 {total_cases} 条，平均 {total_cases / total_cells:.1f} 条/格")
    print(f"幂等维度 {len(SPEC['endpoints'])} 格全部转人工：{MANUAL_DIMS[0]}依赖两次请求的业务键，生成器拿不到服务端状态")


def demo_prompt_sections() -> None:
    """证明：提示词的四段结构可以机器检查，漏段在调用模型前就能发现。

    模板加上 ``build_prompt`` 追加的风格示例，一共 7 个【】标记，它们映射成
    四段：角色 / 输入（契约 + 矩阵 + 示例）/ 任务 / 输出（schema + 硬约束）。
    按标记切片，打印每段的字符数与开头，再数一遍硬约束条数，说明「四段」
    不是四行字，而是四类信息的边界。
    """
    print("\n== 2. 提示词四段：把「写清楚」变成可数的段 ==")
    cases = _all_cases()
    prompt = build_prompt(SPEC, coverage(cases, DIMENSIONS), cases)
    marks = list(SECTION.finditer(prompt))
    print(f"提示词总长 {len(prompt)} 字符，切片标记 {len(marks)} 个：")
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(prompt)
        body = prompt[mark.end():end].strip()
        first = body.splitlines()[0] if body else ""
        print(f"  {mark.group(1):<6} {len(body):>6} 字符 | {first[:34]}")
    mapping = {
        "角色": "角色",
        "接口契约": "输入",
        "用例矩阵": "输入",
        "任务": "任务",
        "输出": "输出",
        "硬约束": "输出",
        "风格示例": "输入",
    }
    four = []
    for mark in marks:
        seg = mapping.get(mark.group(1), "附录")
        if seg not in four:
            four.append(seg)
    print(f"映射到四段：{' -> '.join(four)}（{len(four)} 段）")
    hard = prompt.split("【硬约束】", 1)[-1]
    numbered = [line for line in hard.splitlines() if re.match(r"^\d+\.", line.strip())]
    print(f"硬约束条数：{len(numbered)}；输出字段 {len(FIELDS)} 个：{'/'.join(FIELDS)}")
    bad_vague = sum(1 for case in BAD_SAMPLE if any(w in str(case.values()) for w in VAGUE))
    print(f"反面样例：{len(BAD_SAMPLE)} 条里有 {bad_vague} 条命中模糊词表（{len(VAGUE)} 个词）")


def _data_ready(case: dict) -> str | None:
    """第五道审的最小实现：只认 note 里写明的依赖，判不了「能不能造」。"""
    note = case.get("note") or ""
    if "依赖" in note:
        return note
    return None


def demo_five_gates() -> None:
    """证明：前四道审能写成纯函数，第五道「数据可造」只能出标记。

    ``prompt.review`` 实现的是可执行 / 可判定 / 前置清楚 / 不重复四道；
    数据可造需要连数据库或造数服务，这里只按 note 里的「依赖」二字打标记。
    打印分档结果后，把通过的那条再走一遍数据检查，看标记落在哪一条。
    """
    print("\n== 3. 五道审：四道能自动，第五道只能标记 ==")
    verdict = review(BAD_SAMPLE)
    print(f"输入 {len(BAD_SAMPLE)} 条样例")
    for bucket in ("pass", "revise", "drop"):
        print(f"  {bucket:<7}{len(verdict[bucket])} 条")
        for case in verdict[bucket]:
            problems = ", ".join(case.get("problems", [])) or "无"
            print(f"    - {case['id']:<8}{case['title']:<16} :: {problems}")
    print("第 5 道（数据可造）在 review 之外，按 note 关键字补查：")
    for case in verdict["pass"]:
        dep = _data_ready(case)
        print(f"  - {case['id']}：{'需造数 -> ' + dep if dep else '无需额外数据'}")
    covered = 4
    print(f"自动审覆盖 {covered}/5 道；第 5 道输出的是「待准备」标记，不是通过/不通过")


def demo_coverage_acceptance() -> None:
    """证明：覆盖矩阵能当验收门槛，也能暴露它自己的盲区。

    逐格统计后，按「适用维度不能为 0」做验收；再把 26 条用例摊回 10 个
    适用格子，得到 100% 的格子覆盖率。结尾会打印一行提醒：这个 100% 只
    说明格子填满了，不说明格子选对了——维度本身仍是人定的。
    """
    print("\n== 4. 覆盖矩阵验收：先看空格，再看这个 100% 值多少 ==")
    cases = _all_cases()
    table = coverage(cases, DIMENSIONS)
    print(f"{'接口':<22}" + "".join(f"{d:<6}" for d in DIMENSIONS))
    for endpoint, row in table.items():
        print(f"{endpoint:<22}" + "".join(f"{row[d]:<6}" for d in DIMENSIONS))
    holes = gaps(table, DIMENSIONS)
    print(f"\n空格子 {len(holes)} 个：")
    for endpoint, dim in holes:
        print(f"  - {endpoint} / {dim}")
    applicable_total = 0
    filled = 0
    print("\n按『适用维度』验收：")
    for endpoint in SPEC["endpoints"]:
        key = f"{endpoint['method']} {endpoint['path']}"
        dims = _applicable(endpoint)
        row = table[key]
        empty = [d for d in dims if row[d] == 0]
        applicable_total += len(dims)
        filled += len(dims) - len(empty)
        print(f"  {key:<22}{'PASS' if not empty else 'FAIL'}  适用 {len(dims)} 格，空 {len(empty)} 格")
    ratio = filled / applicable_total * 100
    print(f"\n适用格子覆盖率：{filled}/{applicable_total} = {ratio:.0f}%")
    print("注意：这 100% 只证明格子被填满，不证明维度选对了；矩阵的行与列都是人定的，缺的维度照样是 0。")


def main() -> None:
    print("第 9 章补充实验：契约 -> 矩阵 -> 提示词 -> 五道审 -> 覆盖验收")
    demo_doc_to_matrix()
    demo_prompt_sections()
    demo_five_gates()
    demo_coverage_acceptance()


if __name__ == "__main__":
    main()
