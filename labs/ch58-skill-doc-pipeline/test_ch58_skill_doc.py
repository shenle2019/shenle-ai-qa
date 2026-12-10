"""ch58 讲次示例的断言测试。"""

from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("ch58_lessons_cases.py")


def load_module():
    spec = importlib.util.spec_from_file_location("ch58_lessons", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()


def capture(fn_name: str) -> str:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        getattr(MODULE, fn_name)()
    return buffer.getvalue()


def test_every_lesson_runs_and_body_in_range():
    assert len(MODULE.LESSONS) == 15
    for code, _title, body, fn_name in MODULE.LESSONS:
        assert capture(fn_name).strip(), f"{code} 没有输出"
        assert 250 <= len(body) <= 400, f"{code} 正文 {len(body)} 字越界"


def test_skill_four_dims_need_three():
    out = capture("l0314_skill_vs_prompt")
    assert "三条以上成立才值得封装" in out


def test_skill_anatomy_five_parts():
    out = capture("l0315_skill_anatomy")
    assert "产物约定" in out and "没法验收" in out


def test_skill_flow_four_steps():
    out = capture("l0316_skill_flow")
    assert "1. 加载" in out and "4. 收尾" in out


def test_doc_workflow_three_stages():
    out = capture("l0055_doc_workflow")
    assert "列提纲" in out and "填事实" in out and "压字数" in out


def test_doc_problems_flagged_high():
    out = capture("l0056_doc_problems_1")
    assert "编事实" in out and "口径漂移" in out


def test_doc_review_verdict_and_diff():
    out = capture("l0064_doc_review_skill")
    assert "退回整改" in out and "差异" in out


def test_twelve_principles_four_groups():
    out = capture("l0341_twelve_principles")
    assert "四组共 12 项" in out
    assert "维护组" in out


def test_national_doc_missing_chapters():
    out = capture("l0062_national_standard_doc")
    assert "缺章" in out
    assert "规范性引用文件" in out
