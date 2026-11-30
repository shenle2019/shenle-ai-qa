from ch56_cases import (  # noqa: F401
    RISKY_ACTIONS,
    Task,
    boundary,
    choose_tool,
    plan_three,
    requires_confirm,
    safe_to_automate,
)

import pytest


def test_small_one_shot_goes_to_ide():
    assert choose_tool(Task("改错别字", files=1, one_shot=True)) == "ide"


def test_shell_task_goes_to_cli():
    assert choose_tool(Task("跑回归", needs_shell=True)) == "cli"


def test_plan_with_many_files_goes_to_agent():
    assert choose_tool(Task("补用例", files=9, needs_plan=True)) == "agent"


def test_plan_with_few_files_stays_on_cli():
    # 要规划但只动 2 个文件，CLI 就够，不必上 Agent
    assert choose_tool(Task("整理说明", files=2, needs_plan=True)) == "cli"


def test_plan_takes_priority_over_shell():
    t = Task("大改并跑命令", files=6, needs_shell=True, needs_plan=True)
    assert choose_tool(t) == "agent"


def test_default_is_ide():
    assert choose_tool(Task("随便看看", files=2)) == "ide"


def test_files_must_be_positive():
    with pytest.raises(ValueError):
        Task("空任务", files=0)


def test_destructive_requires_confirm():
    assert requires_confirm(Task("清库", destructive=True)) is True


def test_secret_touch_requires_confirm():
    assert requires_confirm(Task("打印环境变量", touches_secret=True)) is True


def test_risky_word_in_name_requires_confirm():
    t = Task("发布到生产环境", files=1)
    assert requires_confirm(t) is True
    assert "发布" in RISKY_ACTIONS


def test_plain_task_needs_no_confirm():
    assert requires_confirm(Task("写个用例", files=1)) is False


def test_boundary_reports_rollback_and_confirm():
    b = boundary(Task("清库", destructive=True))
    assert b["可回滚"] is False
    assert b["要人工确认"] is True


def test_boundary_marks_cross_repo_only_for_plan_tasks():
    small = boundary(Task("读代码", files=1))
    big = boundary(Task("重构", files=8, needs_plan=True))
    assert small["可跨仓库"] is False
    assert big["可跨仓库"] is True


def test_plan_three_counts_each_bucket():
    tasks = [
        Task("a", files=1, one_shot=True),
        Task("b", needs_shell=True),
        Task("c", files=7, needs_plan=True),
        Task("d", files=4, needs_plan=True),
    ]
    plan = plan_three(tasks)
    assert plan["counts"] == {"ide": 1, "cli": 1, "agent": 2}
    assert plan["ide"] == ["a"]


def test_plan_three_collects_confirm_list():
    tasks = [Task("发布版本", files=1), Task("写用例", files=1)]
    assert plan_three(tasks)["need_confirm"] == ["发布版本"]


def test_safe_to_automate_rejects_destructive():
    assert safe_to_automate(Task("删数据", destructive=True)) is False


def test_safe_to_automate_rejects_too_many_files():
    assert safe_to_automate(Task("大重构", files=8, needs_plan=True)) is False


def test_safe_to_automate_allows_normal_task():
    assert safe_to_automate(Task("补一个用例", files=2)) is True
