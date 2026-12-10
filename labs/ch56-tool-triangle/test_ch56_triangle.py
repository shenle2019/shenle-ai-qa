"""ch56 讲次示例的断言测试。"""

from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("ch56_lessons_cases.py")


def load_module():
    spec = importlib.util.spec_from_file_location("ch56_lessons", MODULE_PATH)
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
    assert len(MODULE.LESSONS) == 18
    for code, _title, body, fn_name in MODULE.LESSONS:
        assert capture(fn_name).strip(), f"{code} 没有输出"
        assert 250 <= len(body) <= 400, f"{code} 正文 {len(body)} 字越界"


def test_three_tool_types_have_distinct_context():
    out = capture("l004_ide_landscape")
    assert "整个工程文件树" in out and "工作目录 + 命令输出" in out and "你粘贴的那一段" in out


def test_solo_gate_sits_between_breakdown_and_code():
    out = capture("l007_solo_mode")
    assert "拆解 → 编码 之间" in out
    assert "全是描述" in out and "每条可判定" in out


def test_cue_marks_invented_constants():
    out = capture("l008_cue_predict")
    assert "编造常量" in out
    assert "必须人工核对" in out


def test_skill_priority_is_more_specific_wins():
    out = capture("l010_skill_manage_2")
    assert "更具体的优先" in out
    assert "api-case-for-order" in out


def test_skill_create_needs_three_phrases():
    out = capture("l011_skill_create_1")
    assert "说法数量 = 3" in out


def test_mcp_side_effects_three_levels():
    out = capture("l014_mcp_1")
    assert "只读" in out and "可回滚" in out and "无副作用" in out


def test_mcp_whitelist_denies_by_default():
    out = capture("l015_mcp_2")
    assert "允许 2 个" in out and "拒绝 3 个" in out
    assert "默认全关" in out


def test_mcp_log_masks_token():
    out = capture("l016_mcp_3")
    assert '"token": "***"' in out
    assert "ghp_xxx" in out


def test_custom_agent_profile_and_step_limit():
    out = capture("l017_custom_agent")
    assert "缺字段即停" in out
    assert "≤5 合格" in out


def test_doc_skill_triage_actions():
    out = capture("l054_doc_skill_4")
    assert "改" in out and "待定" in out
    assert "4 条意见收敛成 3 类处置" in out


def test_doc_skill_audit_returns_reject_when_missing():
    out = capture("l055_doc_skill_5")
    assert "未通过" in out and "退回整改" in out


def test_progressive_disclosure_saves_tokens():
    out = capture("l0312_skill_mechanism")
    assert "省 1440 token" in out
