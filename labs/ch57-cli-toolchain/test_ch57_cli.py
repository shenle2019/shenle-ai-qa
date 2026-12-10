"""ch57 讲次示例的断言测试。"""

from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("ch57_lessons_cases.py")


def load_module():
    spec = importlib.util.spec_from_file_location("ch57_lessons", MODULE_PATH)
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


def test_terminal_layers():
    out = capture("l028_terminal_basics")
    assert "shell" in out and "路径" in out and "管道" in out
    assert "绝对路径" in out


def test_diagnose_order_is_fixed():
    out = capture("l035_cli_diagnose")
    assert "版本 → 认证 → 网络 → 权限" in out


def test_config_priority_project_beats_global():
    out = capture("l033_cli_model_config")
    assert "项目配置定行为" in out


def test_reasoning_levels_by_task():
    out = capture("l036_cli_model_reasoning")
    assert "格式转换 / 改名" in out and "方案设计 / 审查" in out


def test_meeting_requires_acceptance():
    out = capture("l037_cli_meeting")
    assert "缺验收标准的行动项要退回补充" in out


def test_wechat_gates_three():
    out = capture("l040_wechat_cc_2")
    assert "只读默认" in out and "白名单" in out and "二次确认" in out


def test_project_memory_has_four_sections():
    out = capture("l041_project_memory")
    assert "四段" in out
    assert "不该放" in out
