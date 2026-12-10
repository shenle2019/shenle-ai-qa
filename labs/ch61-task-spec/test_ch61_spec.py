"""ch61 讲次示例的断言测试。"""

from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("ch61_lessons_cases.py")


def load_module():
    spec = importlib.util.spec_from_file_location("ch61_lessons", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()

GOOD_SPEC = {
    "角色": "按教育 SaaS 的验收口径判断，安全优先于体验",
    "输入": "需求文档 v3 第 2 章",
    "约束": "必须列缺口；禁止补全",
    "输出格式": "JSON 字段 title / steps / risk",
    "技能": "case_gen 生成用例",
    "上下文": "v3 新增导出章节",
    "元信息": "v1，验收：字段齐且 risk 取值合法",
}


def capture(fn_name: str) -> str:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        getattr(MODULE, fn_name)()
    return buffer.getvalue()


def test_every_lesson_runs_and_body_in_range():
    assert len(MODULE.LESSONS) == 9
    assert [code for code, _t, _b, _f in MODULE.LESSONS] == [
        "0096", "0097", "0098", "0099", "0100", "0101", "0102", "0103", "0104"
    ]
    for code, title, body, fn_name in MODULE.LESSONS:
        assert title.strip(), f"{code} 没有标题"
        assert 250 <= len(body) <= 400, f"{code} 正文 {len(body)} 字越界"
        out = capture(fn_name)
        lines = [line for line in out.splitlines() if line.strip()]
        assert lines, f"{code} 没有输出"
        assert 1 <= len(lines) <= 15, f"{code} 输出 {len(lines)} 行越界"


def test_seven_slots():
    assert len(MODULE.SLOTS) == 7
    assert MODULE.SLOTS == ("角色", "输入", "约束", "输出格式", "技能", "上下文", "元信息")


def test_check_spec_flags_bare_prompt():
    problems = MODULE.check_spec({"输入": "看看这个需求"})
    assert len(problems) == 6
    assert "缺要素：角色" in problems
    assert "缺要素：元信息" in problems
    assert all(problem.startswith("缺要素：") for problem in problems)


def test_check_spec_accepts_complete_spec():
    assert MODULE.check_spec(GOOD_SPEC) == []


def test_check_spec_rejects_vague_format_and_meta():
    vague = dict(GOOD_SPEC, 输出格式="写一份报告", 元信息="v1")
    problems = MODULE.check_spec(vague)
    assert "输出格式没写形状（表格 / JSON / 清单）" in problems
    assert "元信息没有验收口径" in problems
    assert len(problems) == 2


def test_fill_rate_and_pick_skill():
    assert MODULE.fill_rate(GOOD_SPEC) == "7/7"
    assert MODULE.fill_rate({"角色": "x"}) == "1/7"
    assert MODULE.pick_skill(GOOD_SPEC) == "case_gen"
    assert MODULE.pick_skill({"技能": "  "}) == ""


def test_chain_and_templates():
    assert MODULE.chain_stages() == ["需求", "Spec", "Skill", "产物", "验收"]
    assert [row[0] for row in MODULE.TEMPLATES] == ["用例", "缺陷", "评审", "接口", "性能", "回归"]
    out = capture("l0104_six_templates")
    assert "共 6 类" in out
    assert "回归" in out


def test_output_format_validation_passes():
    out = capture("l0100_output_format")
    assert "形状校验：通过" in out
    assert "语义校验：通过" in out
    assert "risk" in out
