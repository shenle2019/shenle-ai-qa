"""ch55 讲次示例的断言测试：把「打印出来的结论」固化成可回归的测试。"""

from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("ch55_lessons_cases.py")


def load_module():
    spec = importlib.util.spec_from_file_location("ch55_lessons", MODULE_PATH)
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
    assert len(MODULE.LESSONS) == 16
    for code, _title, body, fn_name in MODULE.LESSONS:
        out = capture(fn_name)
        assert out.strip(), f"{code} 没有任何输出"
        assert 250 <= len(body) <= 400, f"{code} 正文 {len(body)} 字越界"


def test_factory_beats_craft_by_three_and_a_half_times():
    out = capture("l111_handcraft_to_factory")
    assert "可用   9.0 条" in out and "可用  31.2 条" in out
    assert "提升 3.5 倍" in out
    assert "单条成本   30.8 元" in out


def test_five_pains_and_coverage_number():
    out = capture("l112_five_pains")
    assert out.count("★") >= 10
    assert "覆盖 62%" in out and "只覆盖正常/异常时约 62%" in out


def test_ai_value_shares_sum_to_hundred():
    out = capture("l113_ai_value")
    assert "合计 100%" in out
    assert "46%" in out and "14%" in out


def test_new_feature_requires_36_points():
    out = capture("l114_new_feature")
    assert "合计 36 条" in out
    assert "异常占 33%" in out
    assert "账号锁定" in out


def test_flow_regression_self_healing_saves_locator_edits():
    out = capture("l115_flow_regression")
    assert "77" in out and "132" in out
    assert "脆弱版要改 3 处定位" in out
    assert "自愈版只改 1 行" in out


def test_api_cases_total_is_twenty():
    out = capture("l116_api_cases")
    assert "三个接口共 20 条" in out


def test_ui_visual_uses_real_diff_numbers():
    out = capture("l117_ui_visual")
    assert "921,600 像素" in out
    assert "差异率 1.9827%" in out
    assert "人工肉眼发现 3 处" in out
    assert "114.4 ms" in out


def test_five_steps_pipeline_named():
    out = capture("l121_five_steps")
    for step in ("定场景", "备资产", "做能力", "串流程", "设门禁"):
        assert step in out


def test_three_ladders_are_sequential():
    out = capture("l122_three_ladders")
    assert "会治" in out and "可学=True" in out
    assert out.count("可学=True") == 3


def test_capability_map_has_six_items():
    out = capture("l131_capability_map")
    assert "最短板是「协作」" in out


def test_ten_deliverables_listed():
    out = capture("l141_deliverables")
    assert "10. 价值账" in out


def test_agent_three_parts():
    out = capture("l251_agent_parts")
    assert "模型" in out and "工具" in out and "记忆" in out
    assert "读任务 → 选工具 → 执行 → 写回记忆 → 判断是否继续" in out


def test_four_scenarios_and_tools():
    out = capture("l252_four_scenarios")
    assert "生成类" in out and "归因类" in out
    assert "四类里只有「执行类」必须真连环境" in out


def test_tool_boundaries_mnemonic():
    out = capture("l253_tool_boundaries")
    assert "写代码找 IDE" in out
    assert "企业平台端" in out


def test_compliance_veto_wins():
    out = capture("l254_fit_score")
    assert "① 安全合规一票否决：命中" in out
    assert "直接 PASS" in out


def test_three_tools_pipeline_has_one_entry_one_exit():
    out = capture("l255_three_tools_together")
    assert "入口是 Task Spec，出口是报告 + 待办" in out
    assert "谁的产出算数" in out
